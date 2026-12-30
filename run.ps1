$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectDir

function Say($m) { Write-Host $m -ForegroundColor Cyan }

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "Docker n'est pas installe. Installez Docker Desktop : https://www.docker.com/products/docker-desktop/" -ForegroundColor Red
    Read-Host "Appuyez sur Entree pour fermer"
    exit 1
}

$dockerOk = $false
try {
    docker info 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $dockerOk = $true }
} catch { }
if (-not $dockerOk) {
    Write-Host "Docker Desktop ne semble pas demarre. Ouvrez Docker Desktop, attendez qu'il soit pret, puis relancez ce fichier." -ForegroundColor Red
    Read-Host "Appuyez sur Entree pour fermer"
    exit 1
}

Say "1/3 Demarrage de l'application (construction si necessaire, peut prendre plusieurs minutes la premiere fois)..."
docker compose up -d
if ($LASTEXITCODE -ne 0) {
    Write-Host "Echec du demarrage. Verifiez que Docker Desktop est bien lance puis reessayez." -ForegroundColor Red
    Read-Host "Appuyez sur Entree pour fermer"
    exit 1
}

Say "2/3 Telechargement du modele d'IA et chargement de la reconnaissance vocale..."
Write-Host "Merci de patienter, cela peut prendre quelques minutes (une seule fois)."
$url = "http://localhost:8080/api/health"
$deadline = (Get-Date).AddMinutes(25)
$ready = $false
while ((Get-Date) -lt $deadline) {
    try {
        $r = Invoke-RestMethod -Uri $url -TimeoutSec 3
        if ($r.llm_ready) { $ready = $true; break }
    } catch { }
    Start-Sleep -Seconds 5
}

if ($ready) {
    Say "3/3 L'assistante est prete ! Ouverture du navigateur..."
} else {
    Write-Host "Le modele est encore en cours de telechargement. Le navigateur va s'ouvrir : rechargez la page dans quelques minutes." -ForegroundColor Yellow
}
Start-Process "http://localhost:8080"
Write-Host ""
Write-Host "Adresse de l'application : http://localhost:8080"
Write-Host "Pour tout arreter : ouvrir un terminal dans ce dossier et taper  docker compose down"
Read-Host "Appuyez sur Entree pour fermer cette fenetre (l'application continue de tourner)"
