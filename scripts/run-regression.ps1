# 便携包 Windows 部署自动化回归（源码版本化脚本；替代原先散落在机器上的 regress\run-regression.ps1）。
#
# 用法：
#   pwsh -NoProfile -File scripts/run-regression.ps1 -Stage <便携包根目录> [-ResultFile <log>]
#
# 覆盖：便携 PG ensure → init_db → alembic head → 健康检查/根路径 → setup/login →
#       **Bearer** 调 /api/auth/me（旧脚本用 cookie 导致 401 的缺陷已修）→ 登出失效 →
#       安全头与 HSTS 条件 → 端口冲突退出码非 0 → 停库降级与恢复 → 强杀重启 →
#       backup → verify → drill（独立临时实例，不碰便携库）→ 全程逐项输出结果。
# 原则：全部走真实便携运行时（runtime\python、runtime\pgsql）与真实端口；任何一步失败立即非 0 退出。
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Stage,
    [int]$PgPort = 55442,
    [int]$ApiPort = 55443,
    [string]$ResultFile = '',
    [switch]$KeepTemp
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $Stage 'runtime\python\python.exe'
$pgBin = Join-Path $Stage 'runtime\pgsql\bin'
$backend = Join-Path $Stage 'backend'
$portableDb = Join-Path $backend 'scripts\portable_db.py'
$initDb = Join-Path $backend 'scripts\init_db.py'
$temp = Join-Path $env:TEMP ('jianji-regress-' + [guid]::NewGuid().ToString('N'))
$data = Join-Path $temp 'pgdata'
$pgLog = Join-Path $temp 'postgresql.log'
$backupDir = Join-Path $temp 'backups'
$drillDir = Join-Path $temp 'drill'
$outLog = Join-Path $temp 'backend.out.log'
$errLog = Join-Path $temp 'backend.err.log'
$adminPass = 'Regress#' + [guid]::NewGuid().ToString('N').Substring(0, 12)

$oldPath = $env:PATH
$oldPyPath = $env:PYTHONPATH
$oldPass = $env:JIANJI_PG_PASSWORD
$oldUrl = $env:JIANJI_DATABASE_URL
$oldPgBin = $env:JIANJI_PG_BIN
$oldWorker = $env:JIANJI_WORKER_ENABLED
$oldJobDir = $env:JIANJI_JOB_DATA_DIR
$proc = $null
$results = New-Object System.Collections.Generic.List[string]

function Add-Result([string]$name, [string]$detail) {
    $line = "PASS $name - $detail"
    $results.Add($line)
    Write-Host $line
}

function Assert-Regress([bool]$condition, [string]$message) {
    if (-not $condition) { throw $message }
}

function Invoke-Api {
    param(
        [string]$Method,
        [string]$Path,
        [hashtable]$Headers = @{},
        $Body = $null,
        [int]$TimeoutSec = 15
    )
    $uri = "http://127.0.0.1:$ApiPort$Path"
    $params = @{
        Uri = $uri
        Method = $Method
        Headers = $Headers
        TimeoutSec = $TimeoutSec
        SkipHttpErrorCheck = $true
        UseBasicParsing = $true
    }
    if ($null -ne $Body) {
        $params['Body'] = ($Body | ConvertTo-Json -Depth 8 -Compress)
        $params['ContentType'] = 'application/json'
    }
    return Invoke-WebRequest @params
}

function Wait-Health {
    param([int]$Seconds = 30, [bool]$ExpectDb = $true)
    for ($i = 0; $i -lt $Seconds; $i++) {
        if ($null -ne $script:proc -and $script:proc.HasExited) { return $null }
        try {
            $r = Invoke-Api -Method GET -Path '/api/health' -TimeoutSec 3
            $json = $r.Content | ConvertFrom-Json
            if ($ExpectDb) {
                if ($json.status -eq 'ok' -and $json.db -eq $true -and $json.schema_ok -eq $true) { return $json }
            } else {
                if ($json.db -eq $false) { return $json }
            }
        } catch { }
        Start-Sleep -Seconds 1
    }
    return $null
}

function Start-Backend {
    param([string]$OutFile = $outLog, [string]$ErrFile = $errLog)
    return Start-Process -FilePath $python `
        -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$ApiPort") `
        -WorkingDirectory $backend -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $OutFile -RedirectStandardError $ErrFile
}

try {
    Assert-Regress (Test-Path $python) "缺少 Python：$python"
    Assert-Regress (Test-Path (Join-Path $pgBin 'postgres.exe')) "缺少 PostgreSQL：$pgBin"
    Assert-Regress (Test-Path $portableDb) "缺少 portable_db.py：$portableDb"
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

    $env:JIANJI_PG_PASSWORD = [guid]::NewGuid().ToString('N')
    $env:PATH = "$pgBin;$oldPath"
    $env:PYTHONPATH = $backend
    $env:PYTHONIOENCODING = 'utf-8'
    $env:JIANJI_PG_BIN = $pgBin
    $env:JIANJI_JOB_DATA_DIR = (Join-Path $temp 'jobdata')
    # 回归脚本用单进程 BackgroundTasks 跑后台任务：不依赖另行拉起 worker，行为可重复。
    $env:JIANJI_WORKER_ENABLED = '0'

    # 1) 便携 PG + 空库初始化 + 迁移 head
    & $python $portableDb ensure --data-dir $data --port $PgPort --log $pgLog | Out-Null
    Assert-Regress ($LASTEXITCODE -eq 0) 'portable_db.py ensure 失败'
    $env:JIANJI_DATABASE_URL = "postgresql+psycopg2://postgres:$($env:JIANJI_PG_PASSWORD)@127.0.0.1:$PgPort/jianji"
    & $python $initDb | Out-Null
    Assert-Regress ($LASTEXITCODE -eq 0) 'init_db.py 失败'
    Push-Location $backend
    try {
        $headOut = (& $python -m alembic current 2>&1 | Out-String)
    } finally {
        Pop-Location
    }
    Assert-Regress ($LASTEXITCODE -eq 0) "alembic current 失败：$headOut"
    Assert-Regress ($headOut -match 'f2a3b4c5d6e7') "alembic 当前版本不是 head f2a3b4c5d6e7：$headOut"
    Add-Result 'alembic' 'head f2a3b4c5d6e7'

    # 2) 启动后端 + 健康检查 + 根路径
    $proc = Start-Backend
    $health = Wait-Health -Seconds 30
    Assert-Regress ($null -ne $health) '后端健康检查未通过（status=ok/db=true/schema_ok=true）'
    Add-Result 'health' 'status=ok db=true schema_ok=true'
    $root = Invoke-Api -Method GET -Path '/'
    Assert-Regress ($root.StatusCode -eq 200) "GET / 返回 $($root.StatusCode)（期望 200）"
    Add-Result 'root' 'GET / 200'

    # 3) 安全头：纯 HTTP 不下发 HSTS；声明 X-Forwarded-Proto: https 时下发
    $h = $health.Headers
    Assert-Regress (([string]($h['X-Content-Type-Options'])) -eq 'nosniff') '缺少 X-Content-Type-Options: nosniff'
    Assert-Regress (-not [string]::IsNullOrEmpty(([string]($h['X-Frame-Options'])))) '缺少 X-Frame-Options'
    Assert-Regress (-not [string]::IsNullOrEmpty(([string]($h['Referrer-Policy'])))) '缺少 Referrer-Policy'
    Assert-Regress (-not [string]::IsNullOrEmpty(([string]($h['Content-Security-Policy'])))) '缺少 Content-Security-Policy'
    Assert-Regress ([string]::IsNullOrEmpty(([string]($h['Strict-Transport-Security'])))) '纯 HTTP 不应下发 HSTS'
    $httpsResp = Invoke-Api -Method GET -Path '/api/health' -Headers @{ 'X-Forwarded-Proto' = 'https' }
    Assert-Regress (-not [string]::IsNullOrEmpty(([string]($httpsResp.Headers['Strict-Transport-Security'])))) 'X-Forwarded-Proto: https 时应下发 HSTS'
    Add-Result 'security-headers' '安全头齐全；HSTS 仅 HTTPS 声明下发'

    # 4) 首次 setup → login → Bearer 调 /api/auth/me（item 11：旧脚本用 cookie 得到 401）
    $setup = Invoke-Api -Method POST -Path '/api/auth/setup' -Body @{ username = 'admin'; password = $adminPass; display_name = '回归管理员' }
    Assert-Regress ($setup.StatusCode -eq 200) "auth/setup 返回 $($setup.StatusCode)：$($setup.Content)"
    $login = Invoke-Api -Method POST -Path '/api/auth/login' -Body @{ username = 'admin'; password = $adminPass }
    Assert-Regress ($login.StatusCode -eq 200) "auth/login 返回 $($login.StatusCode)：$($login.Content)"
    $token = ($login.Content | ConvertFrom-Json).token
    Assert-Regress (-not [string]::IsNullOrEmpty($token)) '登录响应缺少 token'
    $authHeaders = @{ Authorization = "Bearer $token" }
    $me = Invoke-Api -Method GET -Path '/api/auth/me' -Headers $authHeaders
    Assert-Regress ($me.StatusCode -eq 200) "Bearer /api/auth/me 返回 $($me.StatusCode)（期望 200）：$($me.Content)"
    $meJson = $me.Content | ConvertFrom-Json
    Assert-Regress ($meJson.username -eq 'admin') 'auth/me 返回的 username 不是 admin'
    # 只带 cookie（无 Authorization）不应通过：明确锁死「Bearer 才是正确通道」这个回归点
    $cookieOnly = Invoke-Api -Method GET -Path '/api/auth/me' -Headers @{ Cookie = "jianji_session=$token" }
    Assert-Regress ($cookieOnly.StatusCode -eq 401) "仅 Cookie 调 /api/auth/me 应 401，实际 $($cookieOnly.StatusCode)"
    Add-Result 'auth-bearer-me' 'setup/login 200；Bearer /api/auth/me 200；仅 Cookie 401'

    # 4.5) 导入任务在途去重：同操作人+同文件+同参数重复提交复用同一 job（deduplicated）
    $isoFile = Join-Path $temp 'regress-dedupe.iso'
    [IO.File]::WriteAllBytes($isoFile, [Text.Encoding]::UTF8.GetBytes('REGRESS-ISO-DEDUPE'))
    $isoUri = "http://127.0.0.1:$ApiPort/api/jobs/import-iso?source=iso-upload&target=records"
    $iso1 = Invoke-WebRequest -Uri $isoUri -Method POST -Headers $authHeaders -Form @{ file = Get-Item $isoFile } -SkipHttpErrorCheck -UseBasicParsing -TimeoutSec 30
    Assert-Regress ($iso1.StatusCode -eq 200) "首次 import-iso 返回 $($iso1.StatusCode)：$($iso1.Content)"
    $isoJob1 = $iso1.Content | ConvertFrom-Json
    Assert-Regress ($isoJob1.deduplicated -eq $false) '首次 import-iso 不应标记 deduplicated'
    $iso2 = Invoke-WebRequest -Uri $isoUri -Method POST -Headers $authHeaders -Form @{ file = Get-Item $isoFile } -SkipHttpErrorCheck -UseBasicParsing -TimeoutSec 30
    Assert-Regress ($iso2.StatusCode -eq 200) "重复 import-iso 返回 $($iso2.StatusCode)：$($iso2.Content)"
    $isoJob2 = $iso2.Content | ConvertFrom-Json
    Assert-Regress ($isoJob2.deduplicated -eq $true) '重复 import-iso 应返回 deduplicated=true'
    Assert-Regress ($isoJob2.job_id -eq $isoJob1.job_id) "重复 import-iso 未复用任务：$($isoJob1.job_id) vs $($isoJob2.job_id)"
    Add-Result 'import-dedupe' "重复提交复用任务 #$($isoJob1.job_id)（deduplicated=true）"

    # 5) 登出后同令牌失效
    $logout = Invoke-Api -Method POST -Path '/api/auth/logout' -Headers $authHeaders
    Assert-Regress ($logout.StatusCode -eq 200) "auth/logout 返回 $($logout.StatusCode)"
    $meAfter = Invoke-Api -Method GET -Path '/api/auth/me' -Headers $authHeaders
    Assert-Regress ($meAfter.StatusCode -eq 401) "登出后 /api/auth/me 应 401，实际 $($meAfter.StatusCode)"
    Add-Result 'logout' '登出后同令牌 401'

    # 6) 端口冲突：同端口第二个后端进程必须快速失败（退出码非 0），不挂起
    $conflict = Start-Backend -OutFile (Join-Path $temp 'conflict.out.log') -ErrFile (Join-Path $temp 'conflict.err.log')
    $conflictExited = $conflict.WaitForExit(20000)
    Assert-Regress ($conflictExited) '同端口第二个后端进程 20s 内未退出（应因端口占用立即失败）'
    Assert-Regress ($conflict.ExitCode -ne 0) '同端口第二个后端进程退出码为 0（期望非 0）'
    Add-Result 'port-conflict' "第二实例退出码 $($conflict.ExitCode)"

    # 7) 停库降级（/api/health 不再 db:true 且服务不崩）→ 起库恢复
    & $python $portableDb stop --data-dir $data --port $PgPort --log $pgLog | Out-Null
    $degraded = Wait-Health -Seconds 20 -ExpectDb $false
    Assert-Regress ($null -ne $degraded) '停库后 /api/health 未反映 db=false'
    & $python $portableDb start --data-dir $data --port $PgPort --log $pgLog | Out-Null
    Assert-Regress ($LASTEXITCODE -eq 0) 'portable_db.py start 恢复失败'
    $recovered = Wait-Health -Seconds 30
    Assert-Regress ($null -ne $recovered) '恢复数据库后 /api/health 未回到 db=true'
    Add-Result 'db-degrade-recover' '停库 db=false；起库恢复 db=true'

    # 8) 强杀重启
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    $proc.WaitForExit(5000) | Out-Null
    $proc = Start-Backend
    $health2 = Wait-Health -Seconds 30
    Assert-Regress ($null -ne $health2) '强杀后重启未恢复健康'
    Add-Result 'kill-restart' '强杀后重启 health ok'

    # 9) 备份 → 校验 → 独立实例演练（drill）
    $backupOut = (& $python $portableDb backup --data-dir $data --port $PgPort --db-name jianji --backup-dir $backupDir --retain 2 2>&1 | Out-String)
    Assert-Regress ($LASTEXITCODE -eq 0) "portable_db.py backup 失败：$backupOut"
    $dump = Get-ChildItem -Path $backupDir -Filter '*.dump' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    Assert-Regress ($null -ne $dump) 'backup 未生成 .dump 文件'
    $verifyOut = (& $python $portableDb verify --data-dir $data --port $PgPort --backup-file $dump.FullName 2>&1 | Out-String)
    Assert-Regress ($LASTEXITCODE -eq 0) "portable_db.py verify 失败：$verifyOut"
    Assert-Regress ($verifyOut -match '"checksum_match":\s*true') "verify 未确认 checksum_match=true：$verifyOut"
    $drillOut = (& $python $portableDb drill --data-dir $data --port $PgPort --db-name jianji --backup-file $dump.FullName --temp-dir $drillDir 2>&1 | Out-String)
    Assert-Regress ($LASTEXITCODE -eq 0) "portable_db.py drill 失败：$drillOut"
    Assert-Regress ($drillOut -match '"ok":\s*true') "drill 未返回 ok:true：$drillOut"
    Add-Result 'backup-verify-drill' "dump=$($dump.Name) checksum_match=true drill ok"

    Write-Host '[regression] ALL PASS'
    if ($ResultFile) {
        Set-Content -Path $ResultFile -Value $results -Encoding UTF8
    }
}
finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        $proc.WaitForExit(5000) | Out-Null
    }
    if ((Test-Path $portableDb) -and (Test-Path $python)) {
        & $python $portableDb stop --data-dir $data --port $PgPort --log $pgLog 2>$null | Out-Null
    }
    foreach ($f in @($errLog, $outLog, $pgLog)) {
        if (Test-Path $f) {
            Write-Host "----- tail: $f -----"
            Get-Content $f -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
        }
    }
    $env:PATH = $oldPath
    $env:PYTHONPATH = $oldPyPath
    $env:JIANJI_PG_PASSWORD = $oldPass
    $env:JIANJI_DATABASE_URL = $oldUrl
    $env:JIANJI_PG_BIN = $oldPgBin
    $env:JIANJI_WORKER_ENABLED = $oldWorker
    $env:JIANJI_JOB_DATA_DIR = $oldJobDir
    if (-not $KeepTemp) {
        Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}
