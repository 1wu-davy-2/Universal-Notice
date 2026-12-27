# 一键本地验收（MainAgent 所有）：起临时 server → 跑 e2e/acceptance.py → 清理
# 用法（仓库根目录）：
#   pwsh -File e2e\run_local.ps1
# 前置：已按任务 01 在 server\ 下建好 .venv 并 `pip install -e ".[dev]"`。
param(
    [int]$Port = 18080,
    [string]$Password = "acceptpass123"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Server = Join-Path $Root "server"
$VenvPy = Join-Path $Server ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Write-Output "未找到 $VenvPy，请先在 server\ 下建 venv 并安装依赖。"
    exit 3
}
$DataDir = Join-Path $env:TEMP ("unotify-e2e-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $DataDir | Out-Null
$env:UNOTIFY_DATA_DIR = $DataDir
$env:UNOTIFY_ADMIN_USERNAME = "admin"
$env:UNOTIFY_ADMIN_PASSWORD = $Password
$env:UNOTIFY_RATE_LIMIT_PER_MIN = "600"
$outLog = Join-Path $DataDir "uvicorn.out.log"
$errLog = Join-Path $DataDir "uvicorn.err.log"
$proc = Start-Process -FilePath $VenvPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $Server -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog -WindowStyle Hidden
$code = 2
try {
    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/healthz" -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
    }
    if (-not $ready) {
        Write-Output "server 未能在 20s 内启动，stderr 末尾："
        Get-Content $errLog -ErrorAction SilentlyContinue | Select-Object -Last 30
        exit 2
    }
    & $VenvPy (Join-Path $PSScriptRoot "acceptance.py") --base "http://127.0.0.1:$Port" --password $Password
    $code = $LASTEXITCODE
} finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 300
    Remove-Item -Recurse -Force $DataDir -ErrorAction SilentlyContinue
}
exit $code