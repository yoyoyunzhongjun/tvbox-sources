# tvbox-sources · 电视盒子播放器源清单

电视盒子视频聚合应用（`tvbox`）使用的**公开源清单托管仓库**。只放清单 JSON 与生成脚本，不放应用源码，不含任何影片内容本体。

应用启动后按 `manifest.json` 里的版本号判断是否需要更新，再逐文件按 `sha256` 校验后导入本地数据库。

## 目录结构

```
manifest.json        聚合入口：清单版本号、更新时间、各清单地址与 sha256
sources.json         点播源清单（苹果 CMS v10 采集接口，字段与应用内置 default_sources.json 一致）
live.json            直播源清单（m3u 地址 / asset 离线快照，字段与应用内置 default_live_sources.json 一致）
epg.json             EPG 节目单地址清单（XMLTV）
tools/gen_manifest.py 生成 / 校验 manifest.json 的脚本
tools/README.md      建仓、推送、purge 与校验命令备查
```

> **内置清单更新后必须重新生成并推送**：应用 `app/src/main/assets/` 下的 `default_sources.json` / `default_live_sources.json` 一旦改动，要先把它们复制成本仓库的 `sources.json` / `live.json`，再跑一次 `python tools/gen_manifest.py` 刷新 `sha256` 与 `manifestVersion` 并推送，否则应用按新版本号拉到的是旧数据，或被 `sha256` 校验拦下。

## manifest.json 字段

| 字段 | 说明 |
| --- | --- |
| `schemaVersion` | manifest 结构版本，结构变更时 +1，应用据此决定解析器 |
| `manifestVersion` | 清单版本号，内容变化时由脚本自动 +1；应用只做「本地版本 < 远端版本」才拉取 |
| `updatedAt` | 本次生成时间，ISO 8601 带时区（`+08:00`） |
| `generator` | 生成脚本路径，便于排查 |
| `files.<key>` | `sources` / `live` / `epg` 三个键，每个包含 `kind`、`description`、`path`、`url`、`bytes`、`sha256`，有 `sources` 数组的还带 `count`，内层清单自带版本时附带 `contentVersion` / `generatedAt` |

`url` 是完整 jsDelivr 地址（脚本能从 git remote 推导 owner/repo 时）或相对路径（相对 manifest 自身解析，两者都可用）。

## 应用侧拉取

固定入口（`@main`，跟随默认分支最新提交）：

```
https://cdn.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/manifest.json
```

需要「一次发版、内容永久不变」的地址时，用 tag 形式（发 tag `v2026.12.28` 后）：

```
https://cdn.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@v2026.12.28/manifest.json
```

清单文件的地址同理：

```
https://cdn.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/sources.json
https://cdn.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/live.json
https://cdn.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/epg.json
```

### 缓存与刷新

- `@main` 在 jsDelivr 上有 CDN 缓存（通常 12 小时，按文件缓存），推送后**不会立刻生效**。
- 想立刻刷新，调用一次 purge 接口（返回 JSON 里的 `status: finished` 即已回源）：

```
https://purge.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/manifest.json
https://purge.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/sources.json
```

- `@tag` / `@<commit>` 地址是不可变缓存，适合「发一版钉死一版」；此时任何刷新都必须发新 tag。
- 应用侧建议：每次拉 manifest 走 `Cache-Control: no-cache` 或带随机参数打散缓存，单文件内容再按 `sha256` 校验，避免拿到半旧数据。

## 增删源

1. 直接编辑对应 JSON：
   - 点播源：往 `sources.json` 的 `sources` 数组里加 `{ "name", "baseUrl", "origin", "verifiedAt", "enabled" }`；`baseUrl` 是苹果 CMS v10 的 `api.php/provide/vod` 采集接口。停用某个源用 `"enabled": false`，不要直接删，方便回溯。
   - 直播源：`live.json` 里 `kind` 支持 `m3u`；`url` 可以是远程地址，也可以是 `asset://live/xxx.m3u` 指向应用内置快照。`epgUrl` 填节目单地址。
   - EPG：`epg.json` 的 `sources` 数组，`format` 目前只有 `xmltv`。
2. 顺手把三个文件顶部的 `version` +1、`generatedAt` 改成当天（`contentVersion` 会带进 manifest）。
3. 重新生成 manifest 并自检：

```bash
python tools/gen_manifest.py            # 内容有变化时自动 manifestVersion +1
python tools/gen_manifest.py --check    # 校验 manifest 里的 sha256 与文件是否一致
```

4. 提交并推送：

```bash
git add -A
git commit -m "chore: 更新源清单 v<version>"
git push
```

5. 需要立刻生效就 purge 上面两个 jsDelivr 地址。

### 常用脚本参数

```bash
# 手工指定版本号与地址前缀（脚本推导不到 git remote 时用）
python tools/gen_manifest.py --version 7 --base-url https://cdn.jsdelivr.net/gh/yoyoyunzhongjun/tvbox-sources@main/

# 按 tag 生成地址
python tools/gen_manifest.py --tag v2026.12.28

# 内容没变但想重写 updatedAt
python tools/gen_manifest.py --force
```

## 收录标准

只收录**公开可访问的接口地址**，并在 `origin` / `verifiedAt` 里记录来源与实测日期。

- 点播源：搜索能返回结果、详情含直链 `m3u8`/`mp4`、首个切片 200/206 且大于 1KB，三项都过才进清单。
- **实测基准是真机盒子**（MagicBox M20C，Android 7.0.6，adb + 盒内 curl），不是 PC：接口在 PC 上通、但盒子拉不到媒体分片的，一律不收录。
- 盒子侧 TLS 校验也算判定条件之一：若媒体域名的证书链在 Android 7 系统根证书库里没有对应 CA（`unable to get local issuer certificate`），播放器同样会失败，故不收录。
- 直播源：`m3u8` 返回 200 且首个切片 200/206 且体积大于 1KB 才收录；4K/8K 与港台境外台不进内置清单。
- EPG：盒子实测可达才收录（`epg.pw`、`live.fanmingming.com` 在 2026-12-27 实测不可达）。
- 不收录带签名 token、短时效参数或明显会过期的地址。

接口可用性会随时间变化，清单只是「某天实测可用」的快照，不保证长期有效。

## 变更记录

### 2026-12-28 · sources.json v3（15 → 7：保留 4 / 移除 11 / 新增 3）

全量复测口径：盒子（MagicBox M20C，`adb` + 盒内 `curl`）与本机双端各跑一遍，标准为「搜索返回结果 + 详情含直链 + 首片 200/206 且 >1KB」，失败项隔轮重测排除偶发。

**移除 11 个**

| 源 | baseUrl | 移除原因 |
| --- | --- | --- |
| 电影天堂 | `http://caiji.dyttzyapi.com/api.php/provide/vod` | 搜索连接被重置（盒子与本机均失败），域名已不可用 |
| 量子资源 | `https://cj.lzcaiji.com/api.php/provide/vod` | 443 端口 SSL 协议错误 / 连接重置，本机同样失败 |
| 极速资源 | `https://jszyapi.com/api.php/provide/vod` | 443 连接超时（两轮各 20s/35s 均超时） |
| 速播资源 | `https://subocaiji.com/api.php/provide/vod` | 443 连接超时 |
| 如意资源 | `https://cj.rycjapi.com/api.php/provide/vod` | 443 连接超时 |
| iKun资源 | `https://ikunzyapi.com/api.php/provide/vod` | 连接重置 / 超时 |
| 光速资源 | `https://api.guangsuapi.com/api.php/provide/vod` | 接口正常，但媒体域 `v.gsuus.com` 在盒子侧 TLS 校验失败（`-k` 可拉 200） |
| 豪华资源 | `https://hhzyapi.com/api.php/provide/vod` | 接口正常，媒体域 `play.hhuus.com` 盒子侧 TLS 校验失败 |
| 虎牙资源 | `https://www.huyaapi.com/api.php/provide/vod` | 接口正常，媒体域 `1080p.huyall.com` 盒子侧 TLS 校验失败 |
| 无尽资源 | `https://api.wujinapi.com/api.php/provide/vod` | 盒子侧媒体域 TLS 校验失败；本机详情接口也时好时坏 |
| 速播资源（备线） | `https://subocj.com/api.php/provide/vod` | 接口正常，媒体域 `play.xluuss.com` 盒子侧 TLS 校验失败 |

后 5 个不是站点挂了，而是盒子系统根证书库（Android 7.0.6，148 张 CA）缺对应根证书；换新系统或给应用补 CA 后可重新评估。

**新增 3 个**（均首片 206/2049B）

| 源 | baseUrl | 来源 | 媒体域 |
| --- | --- | --- | --- |
| 百度资源 | `https://api.apibdzy.com/api.php/provide/vod` | gao `0821.json`（百度┃采集） | `b2.bdzybf22.com` |
| 魔都资源 | `https://www.mdzyapi.com/api.php/provide/vod` | LibreTV 双源合集 | `play.modujx16.com` |
| 魔都动漫 | `https://caiji.moduapi.cc/api.php/provide/vod` | LibreTV 双源合集 | `play.modujx16.com` |

另有一个候选 `https://360zyzz.com/api.php/provide/vod` 两轮结果互相矛盾（一次通过、一次详情失败），按「不稳定即不收录」处理，暂不加入。

## 免责声明

本仓库仅收集公开的接口地址与节目单地址，不存储、不转码、不分发任何音视频内容；所有内容版权归原站点与权利人所有。请自行判断所在地区的合规要求。
