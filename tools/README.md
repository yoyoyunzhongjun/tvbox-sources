# tools · 建仓 / 推送 / 校验备忘

所有命令都在仓库根目录执行。示例用 PowerShell（Windows），`<TOKEN>` 请替换成自己的凭据，**任何时候都不要把真实 token 写进文件或提交**。

## 0. 一次性准备

```powershell
git init -b main
git config user.name  "<你的 GitHub 用户名>"
git config user.email "<你的 GitHub 邮箱>"

# 凭据只经环境变量传递，不落盘、不回显
$env:GH_TOKEN = "<TOKEN>"
```

## 1. 建仓库（二选一）

**A. 用 API 建（需要能建仓库的 token，如 classic PAT 勾 `repo`）**

```powershell
$h = @{ Authorization = "Bearer $env:GH_TOKEN"; "User-Agent" = "tvbox-sources"; Accept = "application/vnd.github+json" }
$body = '{"name":"tvbox-sources","private":false,"description":"电视盒子播放器源清单（manifest + sources/live/epg）","auto_init":false}'
Invoke-RestMethod -Method Post -Uri https://api.github.com/user/repos -Headers $h `
  -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

> 注：GitHub App 的 installation token（`ghs_...`）没有建仓权限，`POST /user/repos` 会返回 `403 Resource not accessible by integration`；这种情况走 B 或改用 classic PAT。

**B. 网页手动建空仓库**：https://github.com/new → 名称 `tvbox-sources`，公开，**不要**勾 README / .gitignore / license，然后：

```powershell
git remote add origin https://github.com/<OWNER>/tvbox-sources.git
```

## 2. 推送（token 不进 .git/config）

```powershell
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("x-access-token:$env:GH_TOKEN"))
git -c "http.https://github.com/.extraheader=Authorization: Basic $b64" push -u origin main
```

`-c` 只对本次命令生效，所以 token 不会被写进 `.git/config`；推送完可以复查：

```powershell
git config --local --list   # 不应出现 extraheader / token
```

## 3. 日常换源 → 推送 → 刷缓存

```powershell
# 1) 从应用内置清单同步（assets 更新后才需要）
Copy-Item "..\app\src\main\assets\default_sources.json"      ".\sources.json"      -Force
Copy-Item "..\app\src\main\assets\default_live_sources.json" ".\live.json"         -Force

# 2) 重算 sha256 / count，并自动 manifestVersion +1
python tools/gen_manifest.py
python tools/gen_manifest.py --check        # 自检，必须全「通过」

# 3) 提交推送
git add -A
git commit -m "chore: 更新源清单"
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("x-access-token:$env:GH_TOKEN"))
git -c "http.https://github.com/.extraheader=Authorization: Basic $b64" push

# 4) 刷 jsDelivr 缓存（@main 有约 12h 缓存，不刷则线上仍是旧数据）
foreach ($f in @("manifest.json","sources.json","live.json","epg.json")) {
  curl.exe -sS "https://purge.jsdelivr.net/gh/<OWNER>/tvbox-sources@main/$f"
}
```

## 4. 校验线上内容（必须 GET + 浏览器 UA）

`HEAD` 请求 jsDelivr 会返回 403，务必用 GET：

```powershell
$ua   = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
$base = "https://cdn.jsdelivr.net/gh/<OWNER>/tvbox-sources@main/"

foreach ($f in @("manifest.json","sources.json","live.json","epg.json")) {
  $out  = Join-Path $env:TEMP $f
  $code = & curl.exe -sS -A $ua -o $out -w "%{http_code}" --max-time 30 ($base + $f)
  $hash = (Get-FileHash $out -Algorithm SHA256).Hash.ToLower()
  "{0} HTTP={1} sha256={2}" -f $f, $code, $hash.Substring(0,16)
}

# 逐文件比对 sha256 与 manifest 里声明的是否一致
$m = Get-Content (Join-Path $env:TEMP "manifest.json") -Raw | ConvertFrom-Json
foreach ($k in @("sources","live","epg")) {
  $e = $m.files.$k
  $h = (Get-FileHash (Join-Path $env:TEMP $e.path) -Algorithm SHA256).Hash.ToLower()
  "{0}: {1} (count={2})" -f $k, $(if ($h -eq $e.sha256) { "MATCH" } else { "MISMATCH" }), $e.count
}
```

纯 JSON 合法性快速检查：

```powershell
Get-ChildItem *.json | ForEach-Object { $null = Get-Content $_.FullName -Raw | ConvertFrom-Json; "$($_.Name) OK" }
```

## 5. gen_manifest.py 参数

```bash
python tools/gen_manifest.py                        # 自动 +1；内容没变则跳过写入
python tools/gen_manifest.py --version 7            # 指定版本号
python tools/gen_manifest.py --base-url https://cdn.jsdelivr.net/gh/OWNER/tvbox-sources@main/
python tools/gen_manifest.py --tag v2026.12.28      # 生成 @tag 地址（tag 缓存不可变）
python tools/gen_manifest.py --check                # 只校验 sha256
python tools/gen_manifest.py --force                # 内容没变也重写 updatedAt
```

不传 `--base-url` 时按「环境变量 `TVBOX_MANIFEST_BASE` → `git remote get-url origin` → 相对路径」的顺序推导地址前缀。
