$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
Set-Location $ProjectRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI introuvable. Installe et démarre Docker Desktop avant de continuer."
}
if (-not (Test-Path ".env")) {
    throw "Fichier .env absent. Copie .env.example vers .env et renseigne les secrets côté machine."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop n'est pas démarré." }

$envContent = Get-Content ".env" -Raw
$required = @(
    "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_ALLOWED_SENDER",
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_GRAPH_API_VERSION",
    "COMMAND_CENTER_API_TOKENS_JSON",
    "COMMAND_CENTER_APPROVER_IDS_JSON"
)
$missing = @()
foreach ($key in $required) {
    $match = [regex]::Match($envContent, "(?m)^\s*" + [regex]::Escape($key) + "\s*=\s*(.+?)\s*$")
    if (-not $match.Success -or [string]::IsNullOrWhiteSpace($match.Groups[1].Value.Trim([char[]]@([char]39, [char]34, [char]32)))) {
        $missing += $key
    }
}
if ($missing.Count -gt 0) {
    throw ("Configuration .env incomplète : " + ($missing -join ", ") + ". Aucun secret n'a été affiché.")
}

$modelMatch = [regex]::Match($envContent, "(?m)^\\s*OLLAMA_MODEL\\s*=\\s*(.+?)\\s*$")
$modelName = if ($modelMatch.Success) { $modelMatch.Groups[1].Value.Trim([char[]]@([char]39, [char]34, [char]32)) } else { "qwen2.5:3b" }
try {
    $ollama = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    $modelFound = @($ollama.models | ForEach-Object { $_.name }) -contains $modelName
    if (-not $modelFound) {
        Write-Warning ("Le modèle " + $modelName + " n'est pas détecté. Télécharge-le avec 'ollama pull " + $modelName + "'.")
    }
} catch {
    Write-Warning "Ollama ne répond pas sur 127.0.0.1:11434. Le worker ne pourra pas générer de réponses tant qu'Ollama n'est pas joignable."
}

docker compose --profile whatsapp-stack up -d --build
if ($LASTEXITCODE -ne 0) { throw "Le démarrage Docker Compose a échoué." }

docker compose ps
Write-Host ""
Write-Host "Directeur IA WhatsApp démarré en local."
Write-Host "Interface de validation : http://127.0.0.1:8088/"
Write-Host "Webhook Meta : http://127.0.0.1:8088/webhooks/whatsapp"
Write-Host ""
Write-Host "Pour un test public temporaire, ouvre un second PowerShell et lance :"
Write-Host "  cloudflared tunnel --url http://localhost:8088"
Write-Host "Le nom trycloudflare.com est temporaire : ne l'utilise pas comme garantie de production."
