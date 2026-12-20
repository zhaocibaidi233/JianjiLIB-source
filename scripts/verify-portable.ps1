# 便携包冒烟测试（BE-03 CI 复用）。
# 用法：
#   pwsh -File scripts/verify-portable.ps1 -Stage <便携包根目录>
# Stage 下需有 runtime\python\python.exe、runtime\pgsql\bin、backend\scripts\portable_db.py。
# 脚本起独立临时 PG（端口 55439）与临时后端（端口 55440），结束后清理临时目录与进程；
# 不占用开发 / 后端线测试可能使用的 55432。
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Stage,
    [string]$PortableDbScript = ''
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $Stage 'runtime\python\python.exe'
$pgBin = Join-Path $Stage 'runtime\pgsql\bin'
$backend = Join-Path $Stage 'backend'
$port = 55439
$apiPort = 55440
$temp = Join-Path $env:TEMP ('jianji-portable-smoke-' + [guid]::NewGuid().ToString('N'))
$data = Join-Path $temp 'pgdata'
$log = Join-Path $temp 'postgresql.log'
$backendOut = Join-Path $temp 'backend.out.log'
$backendErr = Join-Path $temp 'backend.err.log'
if ([String]::IsNullOrEmpty($PortableDbScript)) {
    $PortableDbScript = Join-Path $backend 'scripts\portable_db.py'
}
$oldPath = $env:PATH
$oldPyPath = $env:PYTHONPATH
$oldPass = $env:JIANJI_PG_PASSWORD
$oldUrl = $env:JIANJI_DATABASE_URL
$oldPgBin = $env:JIANJI_PG_BIN
$proc = $null

function Show-LogTail {
    # 失败清目录前先把后端 / PG 日志尾部打到 CI 日志里；否则临时目录一删，报错只剩一句 throw。
    # 注意：PowerShell 语法要求 try 与 finally 之间不能再插入 function 定义，故提前到这里；
    # 参数类型用 [string]（[Path] 不是 PowerShell 类型加速器，运行到 finally 会报 Unable to find type [Path]）。
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path $Path)) { return }
    Write-Host "----- tail: $Path -----"
    Get-Content $Path -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
}

try {
    if (-not (Test-Path $python)) { throw "缺少 Python：$python" }
    if (-not (Test-Path (Join-Path $pgBin 'postgres.exe'))) { throw "缺少 PostgreSQL：$pgBin" }
    if (-not (Test-Path $PortableDbScript)) { throw "缺少 portable_db.py：$PortableDbScript" }
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    $env:JIANJI_PG_PASSWORD = [guid]::NewGuid().ToString('N')
    $env:PATH = "$pgBin;$oldPath"
    $env:PYTHONPATH = $backend
    $env:PYTHONIOENCODING = 'utf-8'
    $env:JIANJI_PG_BIN = $pgBin

    & $python $PortableDbScript ensure --data-dir $data --port $port --log $log
    if ($LASTEXITCODE -ne 0) { throw 'portable_db.py ensure 失败' }

    $env:JIANJI_DATABASE_URL = "postgresql+psycopg2://postgres:$($env:JIANJI_PG_PASSWORD)@127.0.0.1:$port/jianji"
    & $python (Join-Path $backend 'scripts\init_db.py')
    if ($LASTEXITCODE -ne 0) { throw 'init_db.py 失败' }

    # worker 可导入性：独立 worker 进程（`python -m app.worker`）是 BE-06 的运行形态，
    # 导入失败会在正式启停时才暴露；这里先跑一次 import，挡住打包缺依赖。
    $workerCheck = & $python -c "import app.worker" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "worker 模块导入失败：`n$workerCheck" }

    $proc = Start-Process -FilePath $python `
        -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', $apiPort) `
        -WorkingDirectory $backend -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr
    $ok = $false
    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    if (-not (Test-Path $curl)) { $curl = 'curl.exe' }
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        # 进程提前退出就不再空等满 30 秒，直接进入失败分支读日志尾部。
        if ($null -ne $proc -and $proc.HasExited) { break }
        try {
            $raw = & $curl --noproxy '*' -s -m 3 "http://127.0.0.1:$apiPort/api/health"
            if ($LASTEXITCODE -ne 0) { continue }
            $health = $raw | ConvertFrom-Json
            if ($health.status -eq 'ok' -and $health.db -eq $true -and $health.schema_ok -eq $true) {
                $ok = $true
                break
            }
        } catch { }
    }
    if (-not $ok) { throw '后端健康检查未通过' }

    # 根路径可访问性：前端静态资源由后端单端口托管，`GET /` 应返回 200（HTML）。
    $root = & $curl --noproxy '*' -s -o NUL -w "%{http_code}" -m 3 "http://127.0.0.1:$apiPort/"
    if ($root -ne '200') { throw "根路径 GET / 返回 $root（期望 200）" }

    Write-Host '[portable] smoke OK'
}

finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        $proc.WaitForExit(5000) | Out-Null
    }
    # 先留日志，再停库；停库命令本身也要在 python 存在时才调用。
    if ((Test-Path $PortableDbScript) -and (Test-Path $python)) {
        & $python $PortableDbScript stop --data-dir $data --port $port --log $log 2>$null | Out-Null
    }
    Show-LogTail $backendErr
    Show-LogTail $backendOut
    Show-LogTail $log
    $env:PATH = $oldPath
    $env:PYTHONPATH = $oldPyPath
    $env:JIANJI_PG_PASSWORD = $oldPass
    $env:JIANJI_DATABASE_URL = $oldUrl
    $env:JIANJI_PG_BIN = $oldPgBin
    Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
}
