param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8765,
    [string]$Token = $env:SOLIDWORKS_MCP_HTTP_TOKEN
)

$ErrorActionPreference = "Stop"
$exe = Join-Path $PSScriptRoot "solidworks-mcp.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    Write-Host "solidworks-mcp.exe not found next to this script: $exe"
    Read-Host "Press Enter to exit"
    exit 1
}

$loopback = @("127.0.0.1", "localhost", "::1") -contains $BindHost
if (-not $Token -and -not $loopback) {
    $Token = [guid]::NewGuid().ToString("N")
}

$mcpArgs = @("--transport", "streamable-http", "--host", $BindHost, "--port", "$Port")
if ($Token) {
    $mcpArgs += @("--token", $Token)
}

$displayHost = $BindHost
if ($BindHost -eq "0.0.0.0") { $displayHost = "<this-PC-LAN-IP>" }
Write-Host ""
Write-Host "SolidWorks MCP URL : http://${displayHost}:${Port}/mcp"
Write-Host "Health check       : http://${displayHost}:${Port}/healthz"
if ($Token) {
    Write-Host "Bearer token       : $Token"
    Write-Host "Header example     : Authorization: Bearer $Token"
} else {
    Write-Host "Auth               : none (loopback only)"
}
Write-Host ""
Write-Host "Keep this window open; press Ctrl+C to stop the MCP server."
Write-Host ""

& $exe @mcpArgs
