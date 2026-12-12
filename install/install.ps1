<#
.SYNOPSIS
  Installer / aggiornamento / disinstallazione di MTG.tool su Windows (WSL2) - docs/10-install.md

.DESCRIPTION
  Crea (se manca) una distro Ubuntu 24.04 dedicata, ci installa MTG.tool con provision.sh e crea lo
  shim 'mtgtool.cmd' nel PATH utente. Idempotente: si puo' rilanciare in qualunque momento.

.PARAMETER Update          Salta i passi 1-3: risincronizza il codice, uv sync, poi 'mtgtool db migrate'.
.PARAMETER Uninstall       Elimina la distro, lo shim e la voce nel PATH (chiede conferma 'ELIMINA').
.PARAMETER Resume          Ripresa automatica dopo il riavvio richiesto dall'abilitazione di WSL.
.PARAMETER DistroName      Nome della distro (default MTGtool). Usare MTGtoolTest per le prove.
.PARAMETER SkipWslInstall  Non tenta di installare/abilitare WSL (assume che funzioni).
#>
[CmdletBinding()]
param(
    [switch]$Update,
    [switch]$Uninstall,
    [switch]$Resume,
    [string]$DistroName = 'MTGtool',
    [switch]$SkipWslInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# ----------------------------------------------------------------------------- costanti
$MinBuild = 19041
$UbuntuImage = 'Ubuntu-24.04'
$LinuxUser = 'mtg'
$TotalSteps = 8
$RunOnceKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
$RunOnceName = 'MTGtoolInstall'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$InstallRoot = Join-Path $env:LOCALAPPDATA $DistroName
$BinDir = Join-Path $InstallRoot 'bin'
$WslDir = Join-Path $InstallRoot 'wsl'
$LogFile = Join-Path $InstallRoot 'install.log'
$ShimPath = Join-Path $BinDir 'mtgtool.cmd'
$MarkerFile = '/etc/mtgtool-distro'

if ($DistroName -notmatch '^[A-Za-z0-9_.-]+$') {
    throw "DistroName non valido: '$DistroName' (ammessi lettere, cifre, _ . -)"
}

# ----------------------------------------------------------------------------- helper
function Write-Step([int]$Number, [string]$Text) {
    Write-Host ("[{0}/{1}] {2}" -f $Number, $TotalSteps, $Text) -ForegroundColor Cyan
}

function Invoke-Wsl {
    <# Esegue wsl.exe e restituisce ExitCode/Text/Lines. -Unicode per i comandi di gestione (UTF-16). #>
    param([string[]]$WslArgs, [switch]$Unicode, [switch]$Echo, [string]$InputText)
    $prevEncoding = [Console]::OutputEncoding
    $prevPreference = $ErrorActionPreference
    $lines = @()
    $code = 0
    try {
        $ErrorActionPreference = 'Continue'
        if ($Unicode) { [Console]::OutputEncoding = [Text.Encoding]::Unicode }
        else { [Console]::OutputEncoding = New-Object Text.UTF8Encoding($false) }
        $source = if ($PSBoundParameters.ContainsKey('InputText')) { , $InputText } else { , @() }
        $lines = @($source | & wsl.exe @WslArgs 2>&1 | ForEach-Object {
                $line = ("$_" -replace "`0", '').TrimEnd("`r")
                if ($Echo -and $line.Trim()) { Write-Host "    $line" -ForegroundColor DarkGray }
                $line
            })
        $code = $LASTEXITCODE
    }
    finally {
        [Console]::OutputEncoding = $prevEncoding
        $ErrorActionPreference = $prevPreference
    }
    return [pscustomobject]@{ ExitCode = $code; Text = ($lines -join "`n"); Lines = $lines }
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-DistroNames {
    $r = Invoke-Wsl -WslArgs @('-l', '-q') -Unicode
    if ($r.ExitCode -ne 0) { return @() }
    return @($r.Lines | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

function Test-DistroPresent([string]$Name) {
    return [bool](@(Get-DistroNames) | Where-Object { $_ -ieq $Name })
}

function Get-DistroVersion([string]$Name) {
    $r = Invoke-Wsl -WslArgs @('-l', '-v') -Unicode
    foreach ($line in $r.Lines) {
        if ($line -match '^\s*\*?\s*(\S+)\s+\S+\s+(\d)\s*$' -and $Matches[1] -ieq $Name) { return [int]$Matches[2] }
    }
    return 0
}

function Assert-NoVirtualizationError([string]$Text) {
    if ($Text -match 'HCS_E_HYPERV_NOT_INSTALLED|0x80370102') {
        Write-Host 'Abilita la virtualizzazione nel BIOS/UEFI (e la piattaforma "Hyper-V"/"Piattaforma macchina virtuale"), poi rilancia.' -ForegroundColor Red
        exit 2
    }
}

function ConvertTo-WslPath([string]$WindowsPath) {
    $r = Invoke-Wsl -WslArgs @('-d', $DistroName, '-u', 'root', '-e', 'wslpath', '-a', $WindowsPath)
    if ($r.ExitCode -ne 0 -or -not $r.Text.Trim()) { throw "wslpath ha fallito per '$WindowsPath': $($r.Text)" }
    return $r.Text.Trim()
}

function Read-YesNo([string]$Question) {
    $answer = Read-Host "$Question (S/N)"
    return ($answer -match '^[sSyY]')
}

function Invoke-Shim([string[]]$ShimArgs) {
    $prevPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $ShimPath @ShimArgs | Out-Host   # l'output non deve finire nel valore restituito
        return $LASTEXITCODE
    }
    finally { $ErrorActionPreference = $prevPreference }
}

# ----------------------------------------------------------------------------- passi
function Step-Prerequisites {
    Write-Step 1 'Prerequisiti Windows'
    $build = [Environment]::OSVersion.Version.Build
    if ($build -lt $MinBuild) { throw 'Serve Windows 10 2004+ o Windows 11' }
    Write-Host "    build $build, architettura $env:PROCESSOR_ARCHITECTURE"
}

function Step-Wsl {
    Write-Step 2 'WSL2'
    if ($SkipWslInstall) { Write-Host '    -SkipWslInstall: salto la verifica/installazione di WSL'; return }
    $status = Invoke-Wsl -WslArgs @('--status') -Unicode
    Assert-NoVirtualizationError $status.Text
    if ($status.ExitCode -ne 0) {
        if (-not (Test-Admin)) {
            Write-Host '    WSL non e'' installato: riavvio lo script come amministratore...' -ForegroundColor Yellow
            $argList = "-ExecutionPolicy Bypass -File `"$PSCommandPath`" -DistroName `"$DistroName`""
            if ($Resume) { $argList += ' -Resume' }
            Start-Process powershell -Verb RunAs -ArgumentList $argList
            exit 0
        }
        $install = Invoke-Wsl -WslArgs @('--install', '--no-distribution') -Unicode -Echo
        Assert-NoVirtualizationError $install.Text
        if (-not (Test-Path $RunOnceKey)) { New-Item -Path $RunOnceKey -Force | Out-Null }
        $resume = "powershell.exe -ExecutionPolicy Bypass -File `"$PSCommandPath`" -DistroName `"$DistroName`" -Resume"
        Set-ItemProperty -Path $RunOnceKey -Name $RunOnceName -Value $resume
        Write-Host 'Riavvia il PC: l''installazione riprenderà da sola.' -ForegroundColor Yellow
        if (Read-YesNo 'Riavviare ora?') { Restart-Computer }
        exit 0
    }
    # versione predefinita: il testo e' localizzato, quindi in dubbio imposto 2 (idempotente)
    if ($status.Text -notmatch '(?m):\s*2\s*$' -or $status.Text -match '(?m):\s*1\s*$') {
        $null = Invoke-Wsl -WslArgs @('--set-default-version', '2') -Unicode
    }
    $update = Invoke-Wsl -WslArgs @('--update') -Unicode
    if ($update.ExitCode -ne 0) { Write-Warning "wsl --update non riuscito (non bloccante): $($update.Text)" }
}

function Step-Distro {
    Write-Step 3 "Distro dedicata '$DistroName'"
    if (Test-DistroPresent $DistroName) { Write-Host '    gia'' presente'; return }
    New-Item -ItemType Directory -Force -Path $WslDir | Out-Null
    $r = Invoke-Wsl -WslArgs @('--install', $UbuntuImage, '--name', $DistroName, '--location', $WslDir, '--no-launch') -Unicode -Echo
    Assert-NoVirtualizationError $r.Text
    if ($r.ExitCode -ne 0 -or -not (Test-DistroPresent $DistroName)) {
        Write-Warning "wsl --install --name non disponibile o non riuscito (codice $($r.ExitCode)): provo export/import"
        Install-DistroViaImport
    }
    if (-not (Test-DistroPresent $DistroName)) { throw "La distro '$DistroName' non risulta registrata." }
    if ((Get-DistroVersion $DistroName) -ne 2) { throw "La distro '$DistroName' non e'' WSL2 (VERSION != 2)." }
}

function Install-DistroViaImport {
    $installedHere = $false
    if (-not (Test-DistroPresent $UbuntuImage)) {
        $null = Invoke-Wsl -WslArgs @('--install', $UbuntuImage, '--no-launch') -Unicode -Echo
        $installedHere = $true
    }
    $tmp = Join-Path $env:TEMP 'mtgtool-ubuntu.tar'
    try {
        $e = Invoke-Wsl -WslArgs @('--export', $UbuntuImage, $tmp) -Unicode -Echo
        if ($e.ExitCode -ne 0) { throw "wsl --export fallito: $($e.Text)" }
        New-Item -ItemType Directory -Force -Path $WslDir | Out-Null
        $i = Invoke-Wsl -WslArgs @('--import', $DistroName, $WslDir, $tmp, '--version', '2') -Unicode -Echo
        if ($i.ExitCode -ne 0) { throw "wsl --import fallito: $($i.Text)" }
    }
    finally {
        Remove-Item -Force -ErrorAction SilentlyContinue $tmp
        if ($installedHere) { $null = Invoke-Wsl -WslArgs @('--unregister', $UbuntuImage) -Unicode }
    }
}

function Step-Provision {
    Write-Step 4 'Provisioning della distro'
    New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
    # Lo script viene passato via stdin (con fine riga LF) e salvato DENTRO la distro: nessuna
    # dipendenza da cartelle Windows (es. %LOCALAPPDATA% puo' essere virtualizzata) ne' da CRLF.
    $content = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'provision.sh')) -replace "`r`n", "`n"
    $remoteScript = '/tmp/mtgtool-provision.sh'
    $prevEncoding = $OutputEncoding
    $OutputEncoding = New-Object Text.UTF8Encoding($false)
    try {
        $copy = Invoke-Wsl -WslArgs @('-d', $DistroName, '-u', 'root', '-e', 'sh', '-c', "cat > $remoteScript") -InputText $content
    }
    finally { $OutputEncoding = $prevEncoding }
    if ($copy.ExitCode -ne 0) { throw "copia di provision.sh nella distro fallita: $($copy.Text)" }
    # la pipeline di Windows PowerShell 5.1 aggiunge un CR finale: lo tolgo dentro la distro
    $null = Invoke-Wsl -WslArgs @('-d', $DistroName, '-u', 'root', '-e', 'sed', '-i', 's/\r$//', $remoteScript)
    $repoWsl = ConvertTo-WslPath $RepoRoot
    $r = Invoke-Wsl -WslArgs @('-d', $DistroName, '-u', 'root', '-e', 'bash', $remoteScript, $repoWsl) -Echo
    if ($r.ExitCode -ne 0) { throw "provision.sh fallito (codice $($r.ExitCode))" }
    # wsl.conf (utente predefinito, interop) si applica al riavvio della distro
    $null = Invoke-Wsl -WslArgs @('--terminate', $DistroName) -Unicode
}

function Step-Code {
    Write-Step 5 'Codice sincronizzato nella home Linux (fatto da provision.sh)'
    $r = Invoke-Wsl -WslArgs @('-d', $DistroName, '-u', $LinuxUser, '-e', 'test', '-f', "/home/$LinuxUser/mtgtool/pyproject.toml")
    if ($r.ExitCode -ne 0) { throw 'Il codice non risulta nella home della distro.' }
}

function Step-Shim {
    Write-Step 6 'Shim mtgtool.cmd e PATH utente'
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
    $template = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'mtgtool.cmd'))
    $shim = $template.Replace('MTGtool', $DistroName) -replace "`r?`n", "`r`n"
    [IO.File]::WriteAllText($ShimPath, $shim, (New-Object Text.ASCIIEncoding))
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $entries = @(); if ($userPath) { $entries = $userPath.Split(';') | Where-Object { $_ } }
    if (-not ($entries | Where-Object { $_.TrimEnd('\') -ieq $BinDir })) {
        [Environment]::SetEnvironmentVariable('Path', (($entries + $BinDir) -join ';'), 'User')
        Write-Host "    aggiunto $BinDir al PATH utente (apri un nuovo terminale)"
    }
    if (-not (($env:Path.Split(';')) | Where-Object { $_.TrimEnd('\') -ieq $BinDir })) { $env:Path = "$env:Path;$BinDir" }
}

function Step-FirstSync {
    Write-Step 7 'Primo sync dei dati'
    if (Read-YesNo 'Scaricare ora i dati (circa 150 MB, qualche minuto)?') {
        if ((Invoke-Shim @('sync', '--cards')) -ne 0) { throw 'mtgtool sync --cards fallito' }
        if ((Invoke-Shim @('classify')) -ne 0) { throw 'mtgtool classify fallito' }
        $script:Synced = $true
    }
    else { Write-Host '    saltato: esegui piu'' tardi "mtgtool sync --cards"' }
}

function Step-Verify {
    Write-Step 8 'Verifica'
    if ((Invoke-Shim @('--version')) -ne 0) { throw 'mtgtool --version fallito' }
    if ($script:Synced) {
        if ((Invoke-Shim @('card', 'Sol Ring')) -ne 0) { throw 'mtgtool card "Sol Ring" fallito' }
    }
    else {
        if ((Invoke-Shim @('db', 'migrate')) -ne 0) { throw 'mtgtool db migrate fallito' }
    }
    Write-Host 'Installazione completata' -ForegroundColor Green
}

function Invoke-Uninstall {
    Write-Host "Disinstallazione di '$DistroName'" -ForegroundColor Yellow
    if (-not (Test-DistroPresent $DistroName)) {
        Write-Host "    la distro '$DistroName' non esiste: rimuovo solo shim e PATH"
    }
    else {
        $marker = Invoke-Wsl -WslArgs @('-d', $DistroName, '-u', 'root', '-e', 'test', '-f', $MarkerFile)
        if ($marker.ExitCode -ne 0) {
            throw "La distro '$DistroName' non e'' una distro MTGtool (manca $MarkerFile): rifiuto di eliminarla."
        }
        Write-Host 'Questo cancella ANCHE i mazzi salvati e i dati scaricati.' -ForegroundColor Red
        $confirm = Read-Host 'Scrivi ELIMINA per confermare'
        if ($confirm -cne 'ELIMINA') { Write-Host 'Annullato.'; return }
        if ((Test-Path $ShimPath) -and (Read-YesNo 'Salvare prima un backup del database?')) {
            $docs = [Environment]::GetFolderPath('MyDocuments')
            $dest = Join-Path $docs ("MTGtool\backup-{0}.sqlite" -f (Get-Date -Format 'yyyyMMdd-HHmm'))
            New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
            if ((Invoke-Shim @('backup', $dest)) -ne 0) { throw 'Backup fallito: disinstallazione interrotta.' }
        }
        $r = Invoke-Wsl -WslArgs @('--unregister', $DistroName) -Unicode -Echo
        if ($r.ExitCode -ne 0) { throw "wsl --unregister fallito: $($r.Text)" }
    }
    Remove-Item -Force -ErrorAction SilentlyContinue $ShimPath
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $WslDir
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($userPath) {
        $kept = $userPath.Split(';') | Where-Object { $_ -and ($_.TrimEnd('\') -ine $BinDir) }
        [Environment]::SetEnvironmentVariable('Path', ($kept -join ';'), 'User')
    }
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $BinDir
    Write-Host 'Disinstallato (WSL non e'' stato toccato).' -ForegroundColor Green
}

# ----------------------------------------------------------------------------- main
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
$transcribing = $false
try { Start-Transcript -Path $LogFile -Append | Out-Null; $transcribing = $true } catch { Write-Warning "log non disponibile: $_" }
$script:Synced = $false
$exitCode = 0
try {
    Write-Host "MTG.tool installer - distro '$DistroName' - repo $RepoRoot"
    if ($Resume) {
        Remove-ItemProperty -Path $RunOnceKey -Name $RunOnceName -ErrorAction SilentlyContinue
        Write-Host 'Ripresa dopo il riavvio.'
    }
    if ($Uninstall) { Invoke-Uninstall }
    elseif ($Update) {
        Step-Provision; Step-Code; Step-Shim
        Write-Step 7 'Migrazioni del database'
        if ((Invoke-Shim @('db', 'migrate')) -ne 0) { throw 'mtgtool db migrate fallito' }
        Write-Host 'Aggiornamento completato' -ForegroundColor Green
    }
    else {
        Step-Prerequisites; Step-Wsl; Step-Distro; Step-Provision; Step-Code; Step-Shim; Step-FirstSync; Step-Verify
    }
}
catch {
    Write-Host "ERRORE: $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 1
}
finally {
    if ($transcribing) { Stop-Transcript | Out-Null }
}
exit $exitCode
