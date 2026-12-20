#!/usr/bin/env bash
# =============================================================================
#  EarnWatch komplett entfernen – inklusive sicherem Löschen aller Zugangsdaten
#
#  Was passiert (in dieser Reihenfolge):
#   1. Schlüssel vernichten: Die Zugangsdaten in EarnWatch sind verschlüsselt.
#      Zuerst werden die Schlüssel-Dateien (.fernet.key, .session.key) und die
#      Datenbank überschrieben und gelöscht – ohne Schlüssel sind eventuelle
#      Reste auf der Festplatte nicht mehr lesbar ("Crypto-Erase").
#   2. Alle EarnWatch-Container stoppen und löschen (auch Caddy, Tailscale,
#      Honeygain & Co., falls sie über EarnWatch gestartet wurden).
#   3. Docker-Volumes, Netzwerke und Images von EarnWatch löschen.
#   4. Backups (/var/backups/earnwatch) überschreiben und löschen.
#   5. Zeitpläne (Backup, Update, Wächter) und die LAN-Sperre entfernen.
#   6. Den Installationsordner samt .env überschreiben und löschen.
#
#  Aufruf (als root):   sudo bash /opt/earnwatch/uninstall.sh
#  Nichts wird gelöscht, bevor du LÖSCHEN eintippst.
# =============================================================================
set -uo pipefail

rot(){ printf '\033[1;31m%s\033[0m\n' "$*"; }
gruen(){ printf '\033[1;32m%s\033[0m\n' "$*"; }
info(){ printf '  • %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { rot "Bitte als root ausführen (z. B. mit: sudo bash $0)"; exit 1; }
command -v docker >/dev/null || { rot "Docker nicht gefunden."; exit 1; }

# --- Herausfinden, wo EarnWatch liegt --------------------------------------
C=earnwatch
DIR=""; PROJECT=""; IMG=""; DATAVOL=""
if docker inspect "$C" >/dev/null 2>&1; then
  DIR=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$C" 2>/dev/null || true)
  PROJECT=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$C" 2>/dev/null || true)
  IMG=$(docker inspect -f '{{.Config.Image}}' "$C" 2>/dev/null || true)
  DATAVOL=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$C" 2>/dev/null || true)
fi
[ -z "$DIR" ] && [ -f /opt/earnwatch/docker-compose.yml ] && DIR=/opt/earnwatch
[ -z "$PROJECT" ] && PROJECT=earnwatch

echo
rot "ACHTUNG: Das entfernt EarnWatch KOMPLETT und UNWIDERRUFLICH."
echo "  Container-Projekt : ${PROJECT}"
echo "  Ordner            : ${DIR:-(nicht gefunden)}"
echo "  Daten-Volume      : ${DATAVOL:-(nicht gefunden)}"
echo "  Backups           : /var/backups/earnwatch"
echo
echo "  Alle Kontostände, der Verlauf, deine Zugangsdaten zu Honeygain & Co.,"
echo "  die Rechner-Schlüssel und alle Backups sind danach weg."
echo "  Deine Konten bei Honeygain, EarnApp usw. selbst bleiben bestehen."
echo
read -r -p "Zum Bestätigen LÖSCHEN eintippen: " ok
[ "$ok" = "LÖSCHEN" ] || [ "$ok" = "LOESCHEN" ] || { echo "Abgebrochen – nichts wurde gelöscht."; exit 0; }

# Datei sicher überschreiben und löschen (shred, sonst mit Zufallsdaten überschreiben)
wipe_file(){
  local f="$1"; [ -f "$f" ] || return 0
  if command -v shred >/dev/null; then shred -f -n 2 -z -u "$f" 2>/dev/null && return 0; fi
  local s; s=$(stat -c %s "$f" 2>/dev/null || echo 0)
  [ "$s" -gt 0 ] && dd if=/dev/urandom of="$f" bs=1 count="$s" conv=notrunc status=none 2>/dev/null
  rm -f "$f"
}
wipe_dir(){ [ -d "$1" ] || return 0; find "$1" -type f -print0 2>/dev/null | while IFS= read -r -d '' f; do wipe_file "$f"; done; rm -rf "$1"; }

# --- 1. Schlüssel und Datenbank im Volume vernichten -----------------------
echo; echo "1/6 Schlüssel und Zugangsdaten vernichten …"
if [ -n "$DATAVOL" ] && [ -n "$IMG" ]; then
  docker stop "$C" >/dev/null 2>&1 || true
  # Wichtigstes zuerst: die Schlüssel, dann alles andere im Volume
  docker run --rm --user 0 --network none -v "$DATAVOL":/d --entrypoint sh "$IMG" -c '
    for f in /d/.fernet.key /d/.session.key /d/.setup.token; do [ -f "$f" ] && shred -f -n 2 -z -u "$f"; done
    find /d -type f -exec shred -f -n 2 -z -u {} + 2>/dev/null; find /d -mindepth 1 -delete 2>/dev/null; true' \
    && info "Schlüssel, Datenbank und Zugangsdaten überschrieben" \
    || rot "  Konnte das Volume nicht überschreiben – es wird in Schritt 3 trotzdem gelöscht."
else
  info "Kein laufender EarnWatch-Container gefunden – überspringe (Volume wird unten gesucht)"
fi

# --- 2./3. Container, Volumes, Netzwerke, Images ---------------------------
echo "2/6 Container stoppen und löschen …"
if [ -n "$DIR" ] && [ -f "$DIR/docker-compose.yml" ]; then
  ( cd "$DIR" || exit 0
    profiles=$(docker compose config --profiles 2>/dev/null | tr '\n' ',' | sed 's/,$//')
    COMPOSE_PROFILES="$profiles" docker compose -p "$PROJECT" down --volumes --remove-orphans --rmi all >/dev/null 2>&1 ) \
    && info "Compose-Projekt entfernt (Container, Volumes, Netzwerke, Images)"
fi
# Übrig gebliebene Container des Projekts (oder unter festen Namen)
for id in $(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT"); do docker rm -f "$id" >/dev/null 2>&1; done
for n in earnwatch earnwatch-caddy earnwatch-tailscale; do docker rm -f "$n" >/dev/null 2>&1 && info "Container $n gelöscht"; done

echo "3/6 Volumes, Netzwerke und Images aufräumen …"
for v in $(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT") ${DATAVOL:+$DATAVOL}; do
  docker volume rm -f "$v" >/dev/null 2>&1 && info "Volume $v gelöscht"; done
for v in $(docker volume ls -q | grep -E '^(earnwatch_)'); do docker volume rm -f "$v" >/dev/null 2>&1 && info "Volume $v gelöscht"; done
for n in $(docker network ls -q --filter "label=com.docker.compose.project=$PROJECT"); do docker network rm "$n" >/dev/null 2>&1; done
for i in ${IMG:+$IMG} earnwatch:local ghcr.io/kryptostar10-source/earnwatch:latest; do
  docker image rm -f "$i" >/dev/null 2>&1 && info "Image $i gelöscht"; done

# --- 4. Backups -------------------------------------------------------------
echo "4/6 Backups sicher löschen …"
wipe_dir /var/backups/earnwatch && info "/var/backups/earnwatch gelöscht"

# --- 5. Zeitpläne und LAN-Sperre --------------------------------------------
echo "5/6 Zeitpläne und LAN-Sperre entfernen …"
if command -v systemctl >/dev/null; then
  for u in earnwatch-backup earnwatch-update earnwatch-health; do
    systemctl disable --now "$u.timer" >/dev/null 2>&1
    rm -f "/etc/systemd/system/$u.timer" "/etc/systemd/system/$u.service"
  done
  systemctl disable --now earnwatch-lan-guard.service >/dev/null 2>&1   # entfernt dabei die iptables-Regeln
  rm -f /etc/systemd/system/earnwatch-lan-guard.service
  systemctl daemon-reload
fi
[ -n "$DIR" ] && [ -x "$DIR/lan-guard.sh" ] && "$DIR/lan-guard.sh" remove >/dev/null 2>&1
wipe_dir /var/lib/earnwatch-health
info "Zeitpläne und LAN-Sperre entfernt"

# --- 6. Installationsordner -------------------------------------------------
echo "6/6 Installationsordner mit .env sicher löschen …"
case "$DIR" in *earnwatch*|*EarnWatch*) safe=1 ;; *) safe=0 ;; esac
if [ "$safe" = 0 ] && [ -n "$DIR" ]; then
  rot "  Ordner $DIR heißt nicht 'earnwatch' – zur Sicherheit NICHT gelöscht. Bitte selbst prüfen und löschen."
elif [ -n "$DIR" ] && [ -d "$DIR" ] && [ "$DIR" != "/" ] && [ -f "$DIR/docker-compose.yml" ]; then
  for f in "$DIR"/.env "$DIR"/.env.* "$DIR"/zugangsdaten*; do wipe_file "$f"; done
  wipe_dir "$DIR" && info "$DIR gelöscht"
fi

echo
docker ps -a --format '{{.Names}}' | grep -i earnwatch >/dev/null \
  && rot "Hinweis: Es gibt noch Container mit 'earnwatch' im Namen: $(docker ps -a --format '{{.Names}}' | grep -i earnwatch | tr '\n' ' ')" \
  || gruen "Fertig. EarnWatch ist vollständig entfernt."
echo "  Tipp: Auf SSDs kann Überschreiben einzelne Blöcke nicht garantiert erreichen."
echo "  Da die Schlüssel zuerst vernichtet wurden, sind die verschlüsselten Zugangsdaten"
echo "  trotzdem nicht mehr lesbar."
echo "  Nicht vergessen: Agenten auf deinen PCs separat entfernen (siehe EarnWatch-Anleitung)"
echo "  und – falls genutzt – EarnWatch auf Umbrel über den App-Store deinstallieren."
