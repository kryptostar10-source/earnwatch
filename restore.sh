#!/usr/bin/env bash
# EarnWatch aus einem Backup wiederherstellen.
# Aufruf: sudo bash /opt/earnwatch/restore.sh /var/backups/earnwatch/earnwatch-JJJJ-MM-TT_HHMM.tar.gz
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen"; exit 1; }
FILE="${1:-}"
if [ -z "$FILE" ]; then
  echo "Verfügbare Backups:"; ls -1t /var/backups/earnwatch/earnwatch-*.tar.gz 2>/dev/null || echo "  (keine)"
  echo "Aufruf: sudo bash restore.sh <Datei>"; exit 1
fi
[ -f "$FILE" ] || { echo "Datei nicht gefunden: $FILE"; exit 1; }
gzip -t "$FILE"
tar tzf "$FILE" | grep -x "earnwatch.db" >/dev/null || { echo "Das ist kein EarnWatch-Backup"; exit 1; }
read -rp "Aktuelle Daten werden durch das Backup ersetzt. Fortfahren? [j/N] " ok
[[ "${ok,,}" == j* ]] || exit 1
VOL="$(docker compose config --format json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["volumes"]["earnwatch_data"]["name"])' 2>/dev/null || echo earnwatch_earnwatch_data)"
docker compose stop earnwatch
# Entpackt wird mit dem EarnWatch-Image selbst: kein fremdes Image, kein Netzwerk, nur die drei bekannten Dateien
IMG="$(docker inspect -f '{{.Image}}' earnwatch)"
docker run --rm -i --network none --read-only --user 0 --entrypoint python \
  -v "$VOL":/d -v "$(realpath "$FILE")":/b.tgz:ro "$IMG" - <<'PY'
import os, tarfile
with tarfile.open("/b.tgz", "r:gz") as tar:
    files = {n: tar.extractfile(n).read() for n in ("earnwatch.db", ".fernet.key", ".session.key") if n in tar.getnames()}
for n in ("earnwatch.db-wal", "earnwatch.db-shm"):
    if os.path.lexists(f"/d/{n}"):
        os.remove(f"/d/{n}")
for n, data in files.items():
    tmp = f"/d/{n}.neu"
    if os.path.lexists(tmp):
        os.remove(tmp)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    os.chown(tmp, 10001, 10001)
    os.replace(tmp, f"/d/{n}")
PY
docker compose start earnwatch
echo "Wiederhergestellt aus $FILE"
