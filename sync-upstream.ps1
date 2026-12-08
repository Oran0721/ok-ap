# 一键同步上游 ok-ap dev，并推送 fork master。
# 用法：.\sync-upstream.ps1

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $MyInvocation.MyCommand.Path)

function Say([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }

# 代理
$env:HTTP_PROXY = 'http://127.0.0.1:10808'
$env:HTTPS_PROXY = $env:HTTP_PROXY
$env:http_proxy = $env:HTTP_PROXY
$env:https_proxy = $env:HTTP_PROXY

# 本地保留文件：AGENTS.md 走 keepmine（rebase 下方向相反，所以只能用 merge）
git config merge.keepmine.driver 'true'
if ((Get-Content -LiteralPath '.gitattributes' -Raw) -notmatch 'merge=keepmine') {
    Add-Content -LiteralPath '.gitattributes' -Value "`nAGENTS.md merge=keepmine" -Encoding UTF8
}

# 他人 skill 目录不进工作区（删除会冲突并复活，只能用稀疏检出）
if (-not (Test-Path -LiteralPath '.git\info\sparse-checkout') -or
    (Get-Content -LiteralPath '.git\info\sparse-checkout' -Raw) -notmatch '!/\.pre-commit-config\.yaml') {
    git sparse-checkout set --no-cone '/*' '!/.agents' '!/.claude' `
        '!/.pre-commit-config.yaml' '!/.rumdl.toml' `
        '!/.github/workflows/pr-lint.yml' '!/.github/workflows/pr-test.yml'
}

Say 'fetch origin dev'
git fetch origin dev --no-tags
if ($LASTEXITCODE -ne 0) { Say 'fetch 失败'; exit 1 }

$behind = [int](git rev-list --count 'HEAD..origin/dev')
Say "落后 $behind 个提交"

if ($behind -gt 0) {
    Say 'merge origin/dev'
    git merge origin/dev --no-edit
    if ($LASTEXITCODE -ne 0) {
        Say '合并冲突，需手工解决：'
        git diff --name-only --diff-filter=U | ForEach-Object { Write-Host "    $_" -ForegroundColor Red }
        Say '解决后：git add <文件>; git merge --continue; 再运行本脚本'
        exit 1
    }
}

Say 'push fork master'
git push fork HEAD:refs/heads/master
if ($LASTEXITCODE -ne 0) { Say '推送失败'; exit 1 }

Say "完成 HEAD=$(git rev-parse --short HEAD)"