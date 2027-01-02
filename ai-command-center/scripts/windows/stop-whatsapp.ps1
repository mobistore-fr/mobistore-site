$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
Set-Location $ProjectRoot
docker compose --profile whatsapp-stack down
if ($LASTEXITCODE -ne 0) { throw "Arrêt Docker Compose échoué." }
Write-Host "Services Directeur IA WhatsApp arrêtés. Le volume SQLite persistant a été conservé."
