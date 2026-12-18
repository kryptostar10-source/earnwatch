#!/bin/bash
# EarnWatch Desktop für den Mac installieren oder aktualisieren – ohne Warnmeldung beim Öffnen.
# Aufruf im Terminal:
#   curl -fsSL https://raw.githubusercontent.com/kryptostar10-source/earnwatch/main/desktop/install-mac.sh | bash
# Lädt die neueste Version aus den GitHub-Releases dieses Projekts, prüft die Prüfsumme (SHA-256)
# und legt EarnWatch in „Programme“. Braucht kein Administrator-Passwort.
set -euo pipefail

REPO="kryptostar10-source/earnwatch"
ASSET="EarnWatch_universal.app.tar.gz"

say() { printf '\033[1;32m▸\033[0m %s\n' "$1"; }
fail() { printf '\033[1;31m✗ %s\033[0m\n' "$1" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "Dieses Skript ist nur für macOS."

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

say "Suche die neueste EarnWatch-Version …"
curl -fsSL -o "$TMP/releases.json" "https://api.github.com/repos/$REPO/releases?per_page=30" \
  || fail "GitHub ist gerade nicht erreichbar."
TAG=$(grep -o '"tag_name": *"desktop-v[0-9][0-9.]*"' "$TMP/releases.json" | sed -n '1s/.*"\(desktop-v[0-9.]*\)"/\1/p')
[ -n "$TAG" ] || fail "Keine Desktop-Version gefunden."
BASE="https://github.com/$REPO/releases/download/$TAG"

say "Lade EarnWatch ${TAG#desktop-v} …"
curl -fL --progress-bar -o "$TMP/$ASSET" "$BASE/$ASSET" || fail "Download fehlgeschlagen."
curl -fsSL -o "$TMP/SHA256SUMS.txt" "$BASE/SHA256SUMS.txt" || fail "Prüfsummen-Datei fehlt – Abbruch."

WANT=$(awk -v f="$ASSET" '$2 == f || $2 == "*"f {print $1}' "$TMP/SHA256SUMS.txt")
HAVE=$(shasum -a 256 "$TMP/$ASSET" | awk '{print $1}')
[ -n "$WANT" ] && [ "$WANT" = "$HAVE" ] || fail "Prüfsumme stimmt nicht – die Datei wurde NICHT installiert."
say "Prüfsumme stimmt."

tar -xzf "$TMP/$ASSET" -C "$TMP"
[ -d "$TMP/EarnWatch.app" ] || fail "Im Download fehlt EarnWatch.app."

DEST="/Applications"
[ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }

if pgrep -xq EarnWatch; then
  say "Beende laufendes EarnWatch …"
  osascript -e 'quit app "EarnWatch"' >/dev/null 2>&1 || true
  sleep 2
fi
rm -rf "$DEST/EarnWatch.app"
mv "$TMP/EarnWatch.app" "$DEST/EarnWatch.app"

say "Fertig: EarnWatch liegt in $DEST und startet jetzt."
open "$DEST/EarnWatch.app"
