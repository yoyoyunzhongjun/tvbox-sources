#!/usr/bin/env python3
"""重新生成 manifest.json：统计各清单的条数/体积/sha256，并递增清单版本号。

日常用法（在仓库根目录执行）：

    python tools/gen_manifest.py

改完 sources.json / live.json / epg.json 后跑一次即可，脚本会：
  1. 校验三个清单都是合法 JSON；
  2. 计算 sha256、字节数、条数；
  3. 内容有变化时把 manifestVersion +1 并刷新 updatedAt（内容没变化则跳过写入）；
  4. 按 --base-url / git remote / 相对路径 的顺序生成各清单的访问地址。

其它用法：

    python tools/gen_manifest.py --version 7                # 指定清单版本号
    python tools/gen_manifest.py --base-url https://cdn.jsdelivr.net/gh/USER/tvbox-sources@main/
    python tools/gen_manifest.py --tag v2026.12.28          # 生成 @tag 形式的地址（tag 不走 jsDelivr 长缓存）
    python tools/gen_manifest.py --check                    # 只校验：manifest 里的 sha256 与文件是否一致
    python tools/gen_manifest.py --force                    # 内容没变化也重写 manifest

只依赖标准库。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA_VERSION = 1
TZ_CN = timezone(timedelta(hours=8))

# (manifest 里的键, 文件名, 类型, 说明)
FILES = [
    ("sources", "sources.json", "vod", "点播源清单（苹果 CMS v10 采集接口）"),
    ("live", "live.json", "live", "直播源清单（m3u 地址或 asset 离线快照）"),
    ("epg", "epg.json", "epg", "EPG 节目单地址清单（XMLTV）"),
]

MANIFEST_NOTE = (
    "电视盒子播放器使用的公开源清单聚合入口。应用只需定时拉取本文件，"
    "比对 manifestVersion 后按 sha256 校验并下载需要的清单。"
)


def repo_root() -> Path:
    here = Path(__file__).resolve()
    if here.parent.name == "tools":
        return here.parent.parent
    return here.parent


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_entries(data: object) -> int | None:
    if isinstance(data, dict):
        sources = data.get("sources")
        if isinstance(sources, list):
            return len(sources)
    if isinstance(data, list):
        return len(data)
    return None


def resolve_base_url(explicit: str | None, tag: str, root: Path) -> str | None:
    """按 --base-url → 环境变量 → git remote 的顺序推导 jsDelivr 目录前缀。"""
    candidate = explicit or os.environ.get("TVBOX_MANIFEST_BASE")
    if not candidate:
        try:
            remote = subprocess.run(
                ["git", "remote", "get-url", "origin"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            remote = ""
        match = re.search(r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?$", remote)
        if match:
            candidate = (
                f"https://cdn.jsdelivr.net/gh/{match.group('owner')}/{match.group('repo')}@{tag}/"
            )
    if not candidate:
        return None
    if not candidate.endswith("/"):
        candidate += "/"
    # 允许传入不带 @ref 的地址，补上默认分支
    if "@" not in candidate.rsplit("/", 2)[-2]:
        candidate = candidate.rstrip("/") + f"@{tag}/"
    return candidate


def load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:  # 明确报错位置，避免把坏文件推上去
        raise SystemExit(f"[错误] {path.name} 不是合法 JSON：{exc}") from exc


def build_manifest(root: Path, base_url: str | None, version: int) -> dict:
    files: dict[str, dict] = {}
    for key, name, kind, desc in FILES:
        path = root / name
        if not path.is_file():
            raise SystemExit(f"[错误] 缺少 {name}，请先放入仓库根目录")
        data = load_json(path)
        entry = {
            "kind": kind,
            "description": desc,
            "path": name,
            "url": (base_url + name) if base_url else name,
            "bytes": path.stat().st_size,
            "sha256": sha256_of(path),
        }
        count = count_entries(data)
        if count is not None:
            entry["count"] = count
        if isinstance(data, dict):
            if isinstance(data.get("version"), int):
                entry["contentVersion"] = data["version"]
            if isinstance(data.get("generatedAt"), str):
                entry["generatedAt"] = data["generatedAt"]
        files[key] = entry
    return {
        "schemaVersion": SCHEMA_VERSION,
        "manifestVersion": version,
        "updatedAt": datetime.now(TZ_CN).isoformat(timespec="seconds"),
        "generator": "tools/gen_manifest.py",
        "note": MANIFEST_NOTE,
        "files": files,
    }


def write_manifest(path: Path, manifest: dict) -> None:
    path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def check(root: Path, manifest_path: Path) -> int:
    if not manifest_path.is_file():
        print("[失败] manifest.json 不存在，先跑一次生成")
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failed = 0
    for key, name, _, _ in FILES:
        entry = (manifest.get("files") or {}).get(key) or {}
        path = root / name
        if not path.is_file():
            print(f"[失败] {name} 缺失")
            failed += 1
            continue
        actual = sha256_of(path)
        expected = entry.get("sha256")
        if actual != expected:
            print(f"[失败] {name} sha256 不一致：manifest={expected} 实际={actual}")
            failed += 1
        else:
            print(f"[通过] {name} sha256={actual}")
    if failed:
        print(f"\n{failed} 个文件与 manifest 不一致，请运行 python tools/gen_manifest.py")
    else:
        print(f"\nmanifestVersion={manifest.get('manifestVersion')} 校验通过")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成/更新源清单仓库的 manifest.json")
    parser.add_argument("--root", default=None, help="仓库根目录，默认自动定位")
    parser.add_argument("--version", type=int, default=None, help="指定清单版本号（默认自动 +1）")
    parser.add_argument("--base-url", default=None, help="清单访问地址前缀，如 https://cdn.jsdelivr.net/gh/USER/tvbox-sources@main/")
    parser.add_argument("--tag", default="main", help="地址前缀里使用的 ref，默认 main")
    parser.add_argument("--check", action="store_true", help="只校验 sha256，不写文件")
    parser.add_argument("--force", action="store_true", help="内容未变化时也重写 manifest")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else repo_root()
    manifest_path = root / "manifest.json"

    if args.check:
        return check(root, manifest_path)

    previous: dict = {}
    if manifest_path.is_file():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
    prev_version = previous.get("manifestVersion") if isinstance(previous.get("manifestVersion"), int) else 0

    base_url = resolve_base_url(args.base_url, args.tag, root)
    if base_url is None:
        print("[提示] 未能推导 jsDelivr 地址前缀（没有 git remote origin），清单地址退化为相对路径。")
        print("       可用 --base-url https://cdn.jsdelivr.net/gh/USER/tvbox-sources@main/ 指定。")

    # 先用上一版版本号试算，用于判断内容是否真的变化
    probe = build_manifest(root, base_url, prev_version or 1)
    unchanged = bool(prev_version) and all(
        (previous.get("files") or {}).get(k, {}).get("sha256") == v.get("sha256")
        and (previous.get("files") or {}).get(k, {}).get("url") == v.get("url")
        for k, v in probe["files"].items()
    )

    if unchanged and args.version is None and not args.force:
        print(f"内容未变化，manifestVersion 保持 {prev_version}，未写入。")
        return 0

    version = args.version if args.version is not None else (prev_version + 1 if prev_version else 1)
    manifest = build_manifest(root, base_url, version)
    write_manifest(manifest_path, manifest)

    print(f"已写入 {manifest_path.name}：manifestVersion={version} updatedAt={manifest['updatedAt']}")
    for key, entry in manifest["files"].items():
        count = f" count={entry['count']}" if "count" in entry else ""
        print(f"  {key:<8} {entry['path']:<13} {entry['bytes']:>7}B{count} sha256={entry['sha256'][:16]}…")
        print(f"           url={entry['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
