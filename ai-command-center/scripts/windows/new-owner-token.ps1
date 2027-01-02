$ErrorActionPreference = "Stop"
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$token = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+","-").Replace("/","_")
$sha = [System.Security.Cryptography.SHA256]::Create()
try {
    $digestBytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($token))
    $digest = ([BitConverter]::ToString($digestBytes)).Replace("-","").ToLowerInvariant()
} finally { $sha.Dispose() }
Write-Host "JETON À CONSERVER PRIVÉMENT (il ne sera pas stocké dans .env) :"
Write-Host $token
Write-Host ""
Write-Host "À placer dans .env (empreinte uniquement) :"
Write-Host ('COMMAND_CENTER_API_TOKENS_JSON={"owner":"' + $digest + '"}')
Write-Host 'COMMAND_CENTER_APPROVER_IDS_JSON=["owner"]'
Write-Warning "Copie le jeton brut dans un gestionnaire de mots de passe. Ne l'envoie jamais dans Git ou dans une conversation."
