# 生成简籍启动器 HTTPS 用的自签证书（PEM 格式：证书 .crt + 私钥 .key）。
#
# 用法：
#   pwsh -File scripts/make-self-signed-cert.ps1 -CertPath <crt> -KeyPath <key> [-DnsName jianji.local]
#
# 优先使用系统/PATH 上的 OpenSSL（含 Git for Windows 自带的 openssl）；找不到 OpenSSL
# 时不强行导出私钥（Windows 证书库导出私钥在 PowerShell 5.1 / .NET 4.8 下不可靠），
# 直接退出非零，由启动器提示手工放置证书与私钥。
#
# 浏览器首次访问会提示「证书不受信任」：自签证书不被系统根证书信任属正常现象。
# 现场若要消除告警，把生成的 .crt 导入「受信任的根证书颁发机构」即可（见 README）。
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$CertPath,
    [Parameter(Mandatory = $true)][string]$KeyPath,
    [string]$DnsName = 'jianji.local'
)

$ErrorActionPreference = 'Stop'

if ($DnsName -notmatch '^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$') {
    Write-Error "DnsName 格式无效：$DnsName（仅允许字母、数字、连字符和点号）。"
    exit 1
}

function Resolve-OpenSsl {
    $cmd = Get-Command openssl -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        'C:\Program Files\Git\usr\bin\openssl.exe',
        'C:\Program Files\OpenSSL-Win64\bin\openssl.exe'
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    return $null
}

$openssl = Resolve-OpenSsl
if (-not $openssl) {
    Write-Error "未找到 OpenSSL，无法自动生成私钥。请手工把证书 .crt 与私钥 .key 放到 data\cert 目录（文件名见启动器配置）。"
    exit 1
}

$certDir = Split-Path -Parent $CertPath
$keyDir = Split-Path -Parent $KeyPath
if ($certDir) { New-Item -ItemType Directory -Force -Path $certDir | Out-Null }
if ($keyDir) { New-Item -ItemType Directory -Force -Path $keyDir | Out-Null }

$subj = "/CN=$DnsName"
# SAN 同时覆盖本机名、localhost 与回环地址；只写单个 DNS 时浏览器对 127.0.0.1 /
# localhost 的访问会判证书域名不匹配。有效期收到 397 天（证书透明度 / 常见受信口径），
# 不再签 10 年长寿命自签证书。
$san = "subjectAltName=DNS:$DnsName,DNS:localhost,IP:127.0.0.1"
& $openssl req -x509 -newkey rsa:2048 -nodes `
    -keyout $KeyPath -out $CertPath -days 397 `
    -subj $subj -addext $san
if ($LASTEXITCODE -ne 0) {
    Write-Error "OpenSSL 生成证书失败（退出码 $LASTEXITCODE）。"
    exit 1
}

if (-not (Test-Path $CertPath) -or -not (Test-Path $KeyPath)) {
    Write-Error "证书或私钥未生成。"
    exit 1
}

# 收紧私钥 ACL：去掉继承，只给当前用户读权限；证书本身公开可读。
$currentUser = $env:USERNAME
& icacls $KeyPath /inheritance:r /grant:r "${currentUser}:R" | Out-Null

Write-Host "证书已生成：$CertPath"
Write-Host "私钥已生成：$KeyPath"
