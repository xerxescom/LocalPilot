<#
.SYNOPSIS
启动 LocalPilot 本地开发所需的 Ollama 与 FastAPI 服务。

.DESCRIPTION
脚本先检查 Ollama API 是否可用；只有在未运行时才启动 `ollama serve`。
等待 Ollama 就绪后，通过 LocalPilot Conda 环境以前台方式启动 Uvicorn。
当脚本退出时，只停止由本脚本创建的 Ollama 进程。

.PARAMETER ApiPort
LocalPilot API 监听端口，默认使用 8001，避免与本机 ComfyUI 的 8000 冲突。

.PARAMETER CondaEnvironment
运行 Uvicorn 的 Conda 环境名称，默认是 LocalPilot。

.PARAMETER OllamaStartupTimeoutSeconds
等待新启动的 Ollama 健康检查通过的最长秒数，默认是 30 秒。

.PARAMETER NoReload
关闭 Uvicorn 自动重载。开发时默认开启，排查多进程问题时可以关闭。

.EXAMPLE
.\scripts\start-dev.cmd

.EXAMPLE
.\scripts\start-dev.cmd -ApiPort 8010 -NoReload
#>

[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$ApiPort = 8001,

    [ValidateNotNullOrEmpty()]
    [string]$CondaEnvironment = "LocalPilot",

    [ValidateRange(1, 120)]
    [int]$OllamaStartupTimeoutSeconds = 30,

    [switch]$NoReload
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$apiAddress = "127.0.0.1"
$ollamaHealthUrl = "http://127.0.0.1:11434/api/tags"
$projectRoot = Split-Path -Parent $PSScriptRoot
$ollamaProcess = $null
$ollamaStartedByScript = $false

function Test-OllamaReady {
    <# 使用真实 HTTP API 判断可用性，不能只检查同名进程是否存在。 #>
    try {
        $response = Invoke-WebRequest `
            -Uri $script:ollamaHealthUrl `
            -Method Get `
            -UseBasicParsing `
            -TimeoutSec 2
        return $response.StatusCode -eq 200
    }
    catch {
        return $false
    }
}

function Assert-ApiPortAvailable {
    param(
        [Parameter(Mandatory)]
        [int]$Port
    )

    # 短暂绑定后立即释放端口。这样能在启动其他服务之前给出明确错误，
    # 而不是让用户面对缺少上下文的 WinError 10013。
    $listener = [System.Net.Sockets.TcpListener]::new(
        [System.Net.IPAddress]::Parse($script:apiAddress),
        $Port
    )

    try {
        $listener.Start()
    }
    catch {
        throw "端口 $Port 无法绑定，请使用 -ApiPort 指定其他端口。原始错误：$($_.Exception.Message)"
    }
    finally {
        $listener.Stop()
    }
}

function Wait-OllamaReady {
    param(
        [Parameter(Mandatory)]
        [System.Diagnostics.Process]$Process,

        [Parameter(Mandatory)]
        [int]$TimeoutSeconds
    )

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Test-OllamaReady) {
            return
        }

        if ($Process.HasExited) {
            throw "ollama serve 在完成启动前退出，退出码：$($Process.ExitCode)"
        }

        Start-Sleep -Milliseconds 500
    }

    throw "等待 Ollama 就绪超时（$TimeoutSeconds 秒），请检查 11434 端口和 Ollama 日志。"
}

if (-not (Get-Command conda -ErrorAction SilentlyContinue)) {
    throw "未找到 conda 命令，请先完成 Miniconda 初始化。"
}

$ollamaCommand = Get-Command ollama -CommandType Application -ErrorAction SilentlyContinue
if ($null -eq $ollamaCommand) {
    throw "未找到 ollama 命令，请确认 Ollama 已安装并加入 PATH。"
}

Assert-ApiPortAvailable -Port $ApiPort

Push-Location $projectRoot
try {
    if (Test-OllamaReady) {
        Write-Host "[LocalPilot] Ollama 已运行，复用现有服务。" -ForegroundColor Green
    }
    else {
        Write-Host "[LocalPilot] 正在启动 Ollama..." -ForegroundColor Cyan
        $ollamaProcess = Start-Process `
            -FilePath $ollamaCommand.Source `
            -ArgumentList "serve" `
            -WindowStyle Hidden `
            -PassThru
        $ollamaStartedByScript = $true

        Wait-OllamaReady `
            -Process $ollamaProcess `
            -TimeoutSeconds $OllamaStartupTimeoutSeconds
        Write-Host "[LocalPilot] Ollama 已就绪。" -ForegroundColor Green
    }

    $uvicornArguments = @(
        "run",
        "--name", $CondaEnvironment,
        "--no-capture-output",
        "python", "-m", "uvicorn",
        "localpilot.main:app",
        "--app-dir", "src",
        "--host", $apiAddress,
        "--port", $ApiPort.ToString()
    )
    if (-not $NoReload) {
        $uvicornArguments += "--reload"
    }

    Write-Host "[LocalPilot] API: http://${apiAddress}:$ApiPort" -ForegroundColor Green
    Write-Host "[LocalPilot] 按 Ctrl+C 停止开发服务。" -ForegroundColor DarkGray

    # 使用 conda run 而不是依赖当前 Shell 已激活环境，使脚本可以直接执行。
    & conda @uvicornArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Uvicorn 异常退出，退出码：$LASTEXITCODE"
    }
}
finally {
    Pop-Location

    if (
        $ollamaStartedByScript `
        -and $null -ne $ollamaProcess `
        -and -not $ollamaProcess.HasExited
    ) {
        Write-Host "[LocalPilot] 正在停止由脚本启动的 Ollama..." -ForegroundColor DarkGray
        Stop-Process -Id $ollamaProcess.Id
        [void]$ollamaProcess.WaitForExit(5000)
    }
}
