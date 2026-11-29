# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
# AAS — lanceur PowerShell (Windows PowerShell 5.1, PowerShell 7 sous Windows, Linux ou macOS).
# Au premier lancement : installe Python 3.12 et les dépendances dans le dossier « .runtime » (via uv).
$ErrorActionPreference = "Stop"
$Dir = $PSScriptRoot
$Runtime = Join-Path $Dir ".runtime"
function Test-Writable($d) {
    try { $t = Join-Path $d (".aas-test-" + [guid]::NewGuid()); [IO.File]::WriteAllText($t, ""); Remove-Item $t; $true }
    catch { $false }
}
if (-not (Test-Path $Runtime) -and -not (Test-Writable $Dir)) {
    # Dossier en lecture seule (ISO, CD, partage réseau) : environnement installé dans le profil utilisateur
    $Base = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $HOME ".local/share" }
    $Runtime = Join-Path (Join-Path $Base "AAS") "runtime"
    New-Item -ItemType Directory -Force -Path (Split-Path $Runtime) | Out-Null
}
$Stamp = Join-Path $Runtime ".installe"
$OnWindows = ($PSVersionTable.PSVersion.Major -lt 6) -or $IsWindows
if ($OnWindows) {
    $Python = Join-Path $Runtime "Scripts\python.exe"; $Aas = Join-Path $Runtime "Scripts\aas.exe"; $UvName = "uv.exe"
} else {
    $Python = Join-Path $Runtime "bin/python"; $Aas = Join-Path $Runtime "bin/aas"; $UvName = "uv"
}
if ($OnWindows) {
    # Consoles Windows : accents et symboles affichés correctement
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
}

$Wheel = Get-ChildItem -Path (Join-Path $Dir "app") -Filter "aas-*.whl" | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $Wheel) { Write-Error "Paquet introuvable dans $Dir\app"; exit 1 }

$Uv = (Get-Command uv -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $Uv) {
    foreach ($c in @((Join-Path $HOME ".local/bin/$UvName"), (Join-Path $HOME ".cargo/bin/$UvName"))) {
        if (Test-Path $c) { $Uv = $c; break }
    }
}
if (-not $Uv) {
    Write-Host "AAS a besoin de « uv » (gestionnaire Python d'Astral, https://docs.astral.sh/uv)."
    $rep = Read-Host "L'installer maintenant dans ~/.local/bin ? [o/N]"
    if ($rep -notmatch '^[oOyY]') { Write-Host "Installation annulée."; exit 1 }
    if ($OnWindows) {
        powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    } else {
        sh -c "curl -LsSf https://astral.sh/uv/install.sh | sh"
    }
    $Uv = Join-Path $HOME ".local/bin/$UvName"
}

$NeedInstall = -not (Test-Path $Aas) -or -not (Test-Path $Stamp)
if (-not $NeedInstall) { $NeedInstall = $Wheel.LastWriteTime -gt (Get-Item $Stamp).LastWriteTime }
if ($NeedInstall) {
    Write-Host "Préparation d'AAS (premier lancement ou mise à jour)…"
    if (-not (Test-Path $Python)) {
        & $Uv venv --quiet --python 3.12 $Runtime
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    & $Uv pip install --quiet --python $Python --reinstall-package aas $Wheel.FullName
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    Set-Content -Path $Stamp -Value (Get-Date -Format o)
}

& $Aas @args
exit $LASTEXITCODE
