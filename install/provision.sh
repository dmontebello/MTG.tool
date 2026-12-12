#!/usr/bin/env bash
# Provisioning of the MTGtool WSL distro (docs/10-install.md §4).
# Runs INSIDE the distro as root and is idempotent: it can be re-run for updates.
# Usage: provision.sh <repo path as seen from WSL, e.g. /mnt/c/GIT/MTG.tool/MTG.tool>
set -euo pipefail

SRC="${1:?usage: provision.sh <repo path in WSL>}"
U=mtg
H=/home/$U
UV="$H/.local/bin/uv"

echo "[provision] packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends ca-certificates curl git rsync sqlite3

echo "[provision] user $U"
id -u "$U" >/dev/null 2>&1 || useradd -m -s /bin/bash "$U"
# default user of the distro; no systemd; do not leak the Windows PATH into the distro
printf '[user]\ndefault=%s\n[boot]\nsystemd=false\n[interop]\nappendWindowsPath=false\n' "$U" > /etc/wsl.conf
# marker used by install.ps1 -Uninstall to be sure it only unregisters OUR distro
echo "mtgtool" > /etc/mtgtool-distro

echo "[provision] uv"
runuser -l "$U" -c 'test -x "$HOME/.local/bin/uv" || curl -LsSf https://astral.sh/uv/install.sh | sh'

echo "[provision] code sync (data, venv and git are never copied)"
runuser -l "$U" -c 'mkdir -p "$HOME/mtgtool" "$HOME/.local/share/mtgtool"'
rsync -a --delete --exclude .git --exclude .venv --exclude data --exclude '__pycache__' \
      --exclude .mypy_cache --exclude .ruff_cache "$SRC"/ "$H/mtgtool/"
chown -R "$U:$U" "$H/mtgtool"

echo "[provision] python environment"
runuser -l "$U" -c "cd \$HOME/mtgtool && $UV python install 3.12 && $UV sync --frozen --no-dev"

echo "[provision] done"
