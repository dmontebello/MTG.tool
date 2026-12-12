> **SUPERATO (2026-12-12)** da `docs/11-desktop-app.md`: il tool gira nativo su Windows (x64/ARM64)
> e si installa con un MSI. WSL non è più richiesto. Il contenuto sotto resta solo come storico; la fase H
> rimuove `install/` e i riferimenti a WSL dal codice di runtime.

# 10 — Installazione e runtime (Windows + WSL2)

Decisione (2026-12-12): su Windows il tool gira **dentro WSL2**, in una distribuzione Ubuntu
dedicata chiamata `MTGtool`. Motivo: OR-Tools non ha wheel per Windows ARM64; in WSL2
(Linux aarch64/x86_64) sì. Su Linux e macOS il tool gira nativo (nessun installer).

L'utente usa il comando `mtgtool` da PowerShell/cmd come se fosse nativo: uno shim lo inoltra a WSL.

## 1. File

```
install/
  install.ps1          # installer/aggiornamento/disinstallazione Windows
  provision.sh         # eseguito DENTRO la distro come root (idempotente)
  mtgtool.cmd          # shim Windows (template)
```

## 2. install.ps1 — parametri

`install.ps1 [-Update] [-Uninstall] [-Resume] [-DistroName MTGtool] [-SkipWslInstall]`

PowerShell 5.1+ (quello di Windows). `Set-StrictMode -Version Latest; $ErrorActionPreference = 'Stop'`.
Log in `%LOCALAPPDATA%\MTGtool\install.log` (Start-Transcript). Ogni passo stampa `[n/8] descrizione`.

## 3. Algoritmo di installazione (idempotente: si può rilanciare in qualunque momento)

1. **Prerequisiti Windows**: `[Environment]::OSVersion.Version.Build -ge 19041`, altrimenti errore
   "Serve Windows 10 2004+ o Windows 11". Architettura da `$env:PROCESSOR_ARCHITECTURE` (ARM64/AMD64), solo per il log.
2. **WSL presente?** Eseguire `wsl.exe --status` (exit code 0 = WSL installato e funzionante).
   - Se manca o fallisce:
     - se il processo non è elevato (`[Security.Principal.WindowsPrincipal]...IsInRole(Administrator)`),
       rilanciare se stesso elevato: `Start-Process powershell -Verb RunAs -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`""` e uscire;
     - `wsl.exe --install --no-distribution` (abilita le funzionalità, installa WSL dallo Store);
     - registrare la ripresa dopo il riavvio: chiave `HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce`
       valore `MTGtoolInstall` = `powershell.exe -ExecutionPolicy Bypass -File "<percorso install.ps1>" -Resume`;
     - messaggio "Riavvia il PC: l'installazione riprenderà da sola" e chiedere `Restart-Computer` (S/N). Uscire.
   - Se l'output di `wsl --status` indica versione predefinita 1: `wsl.exe --set-default-version 2`.
   - `wsl.exe --update` (non bloccante: warning se fallisce).
   - Errore di virtualizzazione (messaggio contenente `HCS_E_HYPERV_NOT_INSTALLED` o `0x80370102`):
     stampare "Abilita la virtualizzazione nel BIOS/UEFI" e uscire con codice 2.
3. **Distro dedicata**: se `wsl.exe -l -q` (output UTF-16: leggere con
   `[Console]::OutputEncoding = [Text.Encoding]::Unicode` durante la chiamata) non contiene `MTGtool`:
   `wsl.exe --install Ubuntu-24.04 --name MTGtool --location $env:LOCALAPPDATA\MTGtool\wsl --no-launch`
   (`--name` richiede WSL recente: prima eseguire `wsl.exe --update`). Fallback se `--name` non è
   riconosciuto: installare `Ubuntu-24.04` solo se non già presente, `wsl --export Ubuntu-24.04 $tmp\u.tar`,
   `wsl --import MTGtool $env:LOCALAPPDATA\MTGtool\wsl $tmp\u.tar --version 2`, poi
   `wsl --unregister Ubuntu-24.04` SOLO se l'ha installata l'installer.
   Verificare `wsl.exe -l -v`: `MTGtool` deve avere VERSION 2.
4. **Provisioning**: copiare `provision.sh` e lanciarlo come root:
   `wsl.exe -d MTGtool -u root -- bash /mnt/<drive>/<path>/install/provision.sh "<percorso WSL del repo>"`
   (percorso WSL ottenuto con `wsl.exe -d MTGtool -- wslpath -a "<percorso Windows>"`).
5. **Codice**: `provision.sh` sincronizza il codice dal repo Windows alla home Linux (vedi §4).
6. **Shim**: creare `%LOCALAPPDATA%\MTGtool\bin\mtgtool.cmd` (§5) e aggiungere la cartella al PATH
   **utente** (`[Environment]::SetEnvironmentVariable('Path', ..., 'User')`) se non presente.
7. **Primo sync**: chiedere "Scaricare ora i dati (≈ 150 MB, qualche minuto)? (S/N)" → `mtgtool sync --cards` poi `mtgtool classify`.
8. **Verifica**: `mtgtool --version` e `mtgtool card "Sol Ring"`; stampare "Installazione completata".

## 4. provision.sh (dentro la distro, come root, idempotente)

```bash
set -euo pipefail
SRC="$1"                                   # repo Windows visto da WSL, es. /mnt/c/GIT/MTG.tool/MTG.tool
U=mtg; H=/home/$U
apt-get update -y && apt-get install -y --no-install-recommends ca-certificates curl git rsync sqlite3
id -u $U >/dev/null 2>&1 || useradd -m -s /bin/bash $U
# utente predefinito della distro
printf '[user]\ndefault=%s\n[boot]\nsystemd=false\n[interop]\nappendWindowsPath=false\n' $U > /etc/wsl.conf
# uv per l'utente
sudo -u $U bash -lc 'command -v ~/.local/bin/uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh'
# codice: sincronizzazione senza dati, venv e git
sudo -u $U mkdir -p $H/mtgtool $H/.local/share/mtgtool
rsync -a --delete --exclude .git --exclude .venv --exclude data --exclude '__pycache__' \
      --exclude .mypy_cache --exclude .ruff_cache "$SRC"/ $H/mtgtool/
chown -R $U:$U $H/mtgtool
sudo -u $U bash -lc 'cd ~/mtgtool && ~/.local/bin/uv python install 3.12 && ~/.local/bin/uv sync --frozen --no-dev'
```

- **Dati fuori dal codice**: il database e la cache stanno in `~/.local/share/mtgtool/` (filesystem
  ext4 di WSL, veloce; mai SQLite su `/mnt/c`). Il codice risolve il percorso così (in `config.py`):
  variabile `MTGTOOL_DATA_DIR` se presente → altrimenti, se esiste `$XDG_DATA_HOME` o siamo su Linux,
  `~/.local/share/mtgtool` → altrimenti `./data` (sviluppo). Chiave config `[paths] data_dir = ""` (vuoto = automatico).
- Il token CardTrader sta in `~/.config/mtgtool/secrets.env` (permessi 600), riga `CARDTRADER_TOKEN=...`;
  comando `mtgtool config set-token` per scriverlo. `config.py` lo carica se la variabile d'ambiente manca.

## 5. Shim Windows (mtgtool.cmd)

Generato da template sostituendo `MTGtool` con `-DistroName`.

```bat
@echo off
wsl.exe -d MTGtool --cd /home/mtg/mtgtool -e /home/mtg/.local/bin/uv run --no-sync mtgtool %*
```

- `-e` esegue senza shell: gli argomenti (nomi con apostrofi, virgole) arrivano intatti.
- `stdin` passa attraverso: `type lista.txt | mtgtool deck import Liesa -` funziona.
- **Percorsi Windows negli argomenti**: in `cli.py`, ogni argomento di tipo file passa per
  `to_local_path(p)`: se `p` corrisponde a `^[A-Za-z]:[\\/]` e la variabile `WSL_DISTRO_NAME` è
  definita, convertirlo con `subprocess.run(["wslpath","-u",p])`. Su sistemi non-WSL restituire `p`.
- **Appunti** (`--clip`): se `WSL_DISTRO_NAME` è definita, scrivere su `clip.exe` via
  `/mnt/c/Windows/System32/clip.exe` con il testo codificato `utf-16-le` preceduto dal BOM `﻿`
  **[VERIFY]**; altrimenti `pyperclip`.
- **Web UI (fase G)**: `mtgtool web` ascolta su `127.0.0.1:8765` dentro WSL; WSL2 inoltra localhost,
  quindi si apre da Windows con `http://localhost:8765`. Lo shim con argomento `web` lancia anche
  `start http://localhost:8765` dopo 2 s.

## 6. Aggiornamento e disinstallazione

- `install.ps1 -Update`: salta i passi 1–3, riesegue 4–6 (rsync del codice + `uv sync`), poi
  `mtgtool db migrate` (applica migrazioni). I dati non vengono toccati.
- `install.ps1 -Uninstall`: chiede conferma scrivendo `ELIMINA` (cancella anche i mazzi salvati);
  prima propone `mtgtool backup <file>` (§7); poi `wsl.exe --unregister MTGtool`, rimuove lo shim e la
  voce dal PATH. Non disinstalla WSL.

## 7. Backup

`mtgtool backup [DEST]`: copia consistente del DB con `sqlite3.Connection.backup()` in
`DEST` (default: cartella Windows dell'utente `/mnt/c/Users/<user>/Documents/MTGtool/backup-YYYYMMDD-HHMM.sqlite`,
utente ricavato da `cmd.exe /c echo %USERNAME%`). `mtgtool restore FILE` fa l'operazione inversa
(con conferma).

## 8. Sviluppo

- Fasi A–D possono continuare in nativo Windows (`uv run` nel repo; OR-Tools escluso dal marker).
- Dalla fase E (ottimizzatore) i comandi di sviluppo e test si eseguono nella distro:
  `wsl -d MTGtool --cd /mnt/c/GIT/MTG.tool/MTG.tool -- ~/.local/bin/uv run mtgtool ...`
  (venv separato in WSL: impostare `UV_PROJECT_ENVIRONMENT=/home/mtg/.venv-dev` per non
  scontrarsi con la `.venv` Windows nel repo).
- Test dell'installer: su macchina pulita o con `-DistroName MTGtoolTest` (tutti i nomi parametrizzati),
  poi `wsl --unregister MTGtoolTest`.
