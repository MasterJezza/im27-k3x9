#!/usr/bin/env bash
# Skicka veckosnitt från Apple Health till dashboarden. Körs på Carls Mac.
#
# HEALTH_EXPORT_DIR = mappen där Health Auto Export sparar JSON-filer i iCloud Drive,
# hos Carl "$HOME/Library/Mobile Documents/iCloud~com~ifunography~HealthExport/Documents/Health Data".
# Kan sättas i miljön eller i filen ~/.im27-halsa (en rad: HEALTH_EXPORT_DIR="...").
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"
[[ -f "$HOME/.im27-halsa" ]] && source "$HOME/.im27-halsa"
: "${HEALTH_EXPORT_DIR:?Sätt HEALTH_EXPORT_DIR (se kommentaren överst i skriptet).}"

if [[ ! -d "$HEALTH_EXPORT_DIR" ]]; then
  echo "Hittar inte $HEALTH_EXPORT_DIR" >&2
  exit 1
fi

# Under launchd kan macOS neka läsning av iCloud Drive utan att -d märker det.
if ! ls "$HEALTH_EXPORT_DIR" > /dev/null; then
  echo "Kan inte läsa $HEALTH_EXPORT_DIR. Ge /bin/bash Full Disk Access." >&2
  exit 1
fi

# Rör inte repot om något annat pågår här (osparade ändringar i index.html).
if ! git diff --quiet -- index.html; then
  echo "index.html har osparade ändringar; hoppar över Health-synken den här gången." >&2
  exit 0
fi

branch="$(git branch --show-current)"
if [[ "$branch" != "main" ]]; then
  echo "Står på $branch, inte main; hoppar över." >&2
  exit 0
fi

git pull --rebase --autostash --quiet origin main
python3 scripts/veckoutfall.py --endast-halsa --health "$HEALTH_EXPORT_DIR"

if git diff --quiet -- index.html; then
  echo "Inget nytt från Health."
  exit 0
fi
git commit --quiet --only -m "Health-snitt auto-synk $(date '+%Y-%m-%d %H:%M')" -- index.html
git push --quiet origin main
echo "Health-raden uppdaterad och pushad."
