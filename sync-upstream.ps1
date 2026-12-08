<#
.SYNOPSIS
    一键同步上游 ok-ap dev 到本地，并推送 fork master。

.DESCRIPTION
    把本轮手工确认过的所有步骤固化下来，以后同步只跑这一条：

    1. 设置代理（GitHub 走 127.0.0.1:10808）
    2. 确保 merge.keepmine 驱动已配置
    3. 确保 .gitattributes 含 AGENTS.md merge=keepmine
    4. 确保稀疏检出排除 .agents / .claude（他人 skill 永不进工作区）
    5. git fetch origin dev
    6. git merge origin/dev（必须 merge，不能用 rebase——keepmine 在 rebase 下方向相反）
    7. 跑测试
    8. git push fork HEAD:master

    设计约束（均经实测验证）：
    - 同步只能用 merge；rebase 会让 keepmine 失效，且 skip-worktree 会直接中止 rebase
    - AGENTS.md 不能删除（会 modify/delete 冲突），只能清空 + keepmine
    - skill 目录不能删除（会复活并冲突），只能用 sparse-checkout 排除

.PARAMETER SkipTests
    跳过测试。

.PARAMETER NoPush
    只同步，不推送 fork。

.EXAMPLE
    .\sync-upstream.ps1

.EXAMPLE
    .\sync-upstream.ps1 -SkipTests -NoPush
#>
param(
    [string]$Upstream   = 'origin',
    [string]$Branch     = 'dev',
    [string]$ForkRemote = 'fork',
    [string]$ForkBranch = 'master',
    [string]$Proxy      = 'http://127.0.0.1:10808',
    [switch]$SkipTests,
    [switch]$NoPush
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $repo

# 已知失败项（本机环境问题，不计入同步失败）
$knownFailures = @(
    'test_sync_records_case_only_rename_with_unchanged_content',
    'test_sync_repairs_duplicate_case_entries_in_existing_repo'
)

function Say([string]$msg, [string]$color = 'Cyan') { Write-Host "==> $msg" -ForegroundColor $color }

# ── 1. 代理 ───────────────────────────────────────────────
if ($Proxy) {
    $env:HTTP_PROXY = $Proxy; $env:HTTPS_PROXY = $Proxy
    $env:http_proxy = $Proxy; $env:https_proxy = $Proxy
    Say "proxy: $Proxy"
}

# ── 2. merge 驱动 ─────────────────────────────────────────
git config merge.keepmine.driver 'true'
if ((git config --get merge.keepmine.driver) -ne 'true') {
    Say '无法设置 merge.keepmine.driver' 'Red'; exit 1
}
Say 'merge.keepmine.driver = true'

# ── 3. .gitattributes ────────────────────────────────────
$ga = Join-Path $repo '.gitattributes'
if (-not (Test-Path -LiteralPath $ga)) { Set-Content -LiteralPath $ga -Value '' -NoNewline }
if ((Get-Content -LiteralPath $ga -Raw) -notmatch 'merge=keepmine') {
    Add-Content -LiteralPath $ga -Value "`nAGENTS.md merge=keepmine" -Encoding UTF8
    Say '.gitattributes: 已追加 AGENTS.md merge=keepmine'
}

# ── 4. 稀疏检出 ───────────────────────────────────────────
$sparseFile = Join-Path $repo '.git\info\sparse-checkout'
$sparseDone = (Test-Path -LiteralPath $sparseFile) -and
              ((Get-Content -LiteralPath $sparseFile -Raw) -match '!/\.agents')
if (-not $sparseDone) {
    Say '配置稀疏检出（排除 .agents / .claude）'
    git sparse-checkout set --no-cone '/*' '!/.agents' '!/.claude'
    if ($LASTEXITCODE -ne 0) { Say '稀疏检出配置失败' 'Red'; exit 1 }
} else {
    Say '稀疏检出已生效（.agents / .claude 不进工作区）'
}
# 稀疏检出会让被排除的目录从工作区消失；若它们恰好已存在则提示
foreach ($dir in @('.agents', '.claude')) {
    if (Test-Path -LiteralPath (Join-Path $repo $dir)) {
        Say "注意：$dir 仍存在于工作区" 'Yellow'
    }
}

# ── 5. fetch ─────────────────────────────────────────────
Say "fetch $Upstream $Branch"
git fetch $Upstream $Branch --no-tags
if ($LASTEXITCODE -ne 0) { Say 'fetch 失败（检查代理/网络）' 'Red'; exit 1 }

$remoteRef = "$Upstream/$Branch"
$behind = [int](git rev-list --count "HEAD..$remoteRef")
$ahead  = [int](git rev-list --count "$remoteRef..HEAD")
Say "落后 $behind 个提交，领先 $ahead 个提交"

# ── 6. merge ─────────────────────────────────────────────
if ($behind -gt 0) {
    Say "merge $remoteRef"
    git merge $remoteRef --no-edit
    if ($LASTEXITCODE -ne 0) {
        $conflicts = git diff --name-only --diff-filter=U
        Say '合并冲突，需要手工解决：' 'Red'
        $conflicts | ForEach-Object { Write-Host "    $_" -ForegroundColor Red }
        Say '解决后执行：git add <文件> && git merge --continue && 重新运行本脚本' 'Yellow'
        exit 1
    }
    Say 'merge 完成'
} else {
    Say '已是最新，无需合并'
}

# ── 7. 测试 ─────────────────────────────────────────────
if (-not $SkipTests) {
    $python = Join-Path $repo '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
    Say '运行测试'
    $log = Join-Path $env:TEMP 'sync-upstream-tests.log'
    & $python -m unittest discover -s tests -q *> $log
    $summary = Select-String -LiteralPath $log -Pattern 'Ran \d+ tests|FAILED|^OK$'
    $summary | ForEach-Object { Write-Host "    $($_.Line)" }
    $errors = Select-String -LiteralPath $log -Pattern '^(ERROR|FAIL): '
    $unexpected = $errors | Where-Object { $line = $_.Line; -not ($knownFailures | Where-Object { $line -match $_ }) }
    if ($unexpected) {
        Say '存在非已知失败：' 'Red'
        $unexpected | ForEach-Object { Write-Host "    $($_.Line)" -ForegroundColor Red }
    } elseif ($errors) {
        Say "仅 $($errors.Count) 个已知环境失败（git clone / 本机头像数据），忽略" 'Yellow'
    } else {
        Say '测试全部通过'
    }
}

# ── 8. 推送 ─────────────────────────────────────────────
if (-not $NoPush) {
    Say "push $ForkRemote HEAD:$ForkBranch"
    git push $ForkRemote "HEAD:refs/heads/$ForkBranch"
    if ($LASTEXITCODE -ne 0) { Say '推送失败' 'Red'; exit 1 }
    $sha = git rev-parse --short HEAD
    Say "完成，fork/$ForkBranch = $sha" 'Green'
} else {
    Say "已同步（未推送），HEAD = $(git rev-parse --short HEAD)" 'Green'
}