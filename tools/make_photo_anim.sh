#!/bin/bash
# Animierte Hintergründe aus Fotos (12-s-Schleifen, 1920 × 1200): app/walls/<name>-a.mp4 + Standbild -a.webp + Handy -a-m.webp + Vorschau -a-t.webp und -a-t.mp4
# Nur ein Schlüsselbild (ganz vorn), sonst springt die Körnung ruhiger Flächen mitten in der Schleife und an der Naht.
#   tools/make_photo_anim.sh <Ordner mit den Quellen, siehe make_photos.py> [Szene …]
set -euo pipefail
SRC=$(cd "$1" && pwd); shift
cd "$(dirname "$0")/.."
OUT=app/walls; TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
gcc -O3 -march=native -ffast-math -fopenmp tools/anim.c -o "$TMP/anim" -lm
for name in "${@:-qualle polarlicht blasennebel sternennacht schnee singapur}"; do for s in $name; do
  python3 - "$SRC" "$s" "$TMP" <<'PY'
import sys, cv2
sys.path.insert(0, "tools")
import make_photos as m
src, s, tmp = sys.argv[1:]
m.PHOTOS["nacht"] = (m.E + "odin-dark.jpg", m.PHOTOS["drangarnir"][1], None)
def roh(k, ziel):
    datei, quer, _ = m.PHOTOS[k]
    b = cv2.resize(m.crop(cv2.imread(f"{src}/{datei}"), 1.6, *quer), (1920, 1200), interpolation=cv2.INTER_AREA)
    cv2.cvtColor(b, cv2.COLOR_BGR2RGB).tofile(f"{tmp}/{ziel}.rgb")
roh({"sternennacht": "duenen", "schnee": "dolomiten", "polarlicht": "nacht"}.get(s, s), "a")
roh("drangarnir", "b")   # nur für das Polarlicht: dasselbe Motiv bei Tag trennt Himmel, Fels und Meer
PY
  B=""; [ "$s" = polarlicht ] && B="$TMP/b.rgb"
  FARBE="-colorspace bt709 -color_primaries bt709 -color_trc bt709"
  "$TMP/anim" "$s" "$TMP/a.rgb" $B 288 0 288 | ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s 1920x1200 -framerate 24 -i - \
    -vf scale=out_color_matrix=bt709:out_range=tv,format=yuv420p $FARBE -c:v libx264 -preset slow -crf "${CRF:-24}" -profile:v high -x264-params aq-mode=3:keyint=288:min-keyint=288:scenecut=0 -movflags +faststart -an "$OUT/$s-a.mp4"
  "$TMP/anim" "$s" "$TMP/a.rgb" $B 288 0 1 > "$TMP/erstes.rgb"
  python3 - "$TMP/erstes.rgb" "$OUT/$s-a" "$s" <<'PY'
import sys, cv2, numpy as np
sys.path.insert(0, "tools")
import make_photos as m
b = np.fromfile(sys.argv[1], np.uint8).reshape(1200, 1920, 3)[:, :, ::-1]
hoch = m.PHOTOS.get({"sternennacht": "duenen", "schnee": "dolomiten", "polarlicht": "drangarnir"}.get(sys.argv[3], sys.argv[3]))[2]
m.save(b, 1920, m.Path(sys.argv[2] + ".webp"), 84); m.save(m.crop(b, .47, *hoch), 1080, m.Path(sys.argv[2] + "-m.webp"), 84); m.save(b, 400, m.Path(sys.argv[2] + "-t.webp"), 78)
PY
  ffmpeg -loglevel error -y -i "$OUT/$s-a.mp4" -vf "fps=12,scale=320:200:flags=area" $FARBE -c:v libx264 -preset veryslow -crf 30 -pix_fmt yuv420p -movflags +faststart -an "$OUT/$s-a-t.mp4"
  echo "$s $(du -h "$OUT/$s-a.mp4" | cut -f1), Vorschau $(du -h "$OUT/$s-a-t.mp4" | cut -f1)"
done; done
