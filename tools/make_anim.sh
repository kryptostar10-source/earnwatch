#!/bin/bash
# Rendert die animierten 3D-Hintergründe (10-s-Schleifen): app/walls/<name>-a.mp4 + Standbild -a.webp + Vorschau -a-t.webp und -a-t.mp4
set -euo pipefail
cd "$(dirname "$0")/.."
gcc -O3 -march=native -ffast-math -fopenmp tools/render3d.c -o /tmp/render3d -lm
OUT=app/walls
FARBE="-colorspace bt709 -color_primaries bt709 -color_trc bt709"   # ohne Angabe raten Browser – Standbild und Video sähen verschieden aus
declare -A SCENE=([tropfen]=1 [ringe]=2 [welle]=3 [neon]=7)
for name in "$@"; do
  s=${SCENE[$name]}
  /tmp/render3d "$s" 1600 1000 1 240 | ffmpeg -loglevel error -y -f image2pipe -vcodec ppm -framerate 24 -i - \
    -vf scale=out_color_matrix=bt709:out_range=tv,format=yuv420p $FARBE -c:v libx264 -preset slow -crf 25 -x264-params keyint=240:min-keyint=240:scenecut=0 -movflags +faststart -an "$OUT/$name-a.mp4"
  ffmpeg -loglevel error -y -i "$OUT/$name-a.mp4" -frames:v 1 -c:v libwebp -quality 84 "$OUT/$name-a.webp"
  ffmpeg -loglevel error -y -i "$OUT/$name-a.webp" -vf scale=400:250 -c:v libwebp -quality 78 "$OUT/$name-a-t.webp"
  ffmpeg -loglevel error -y -i "$OUT/$name-a.mp4" -vf "fps=12,scale=320:200:flags=area" $FARBE -c:v libx264 -preset veryslow -crf 30 -pix_fmt yuv420p -movflags +faststart -an "$OUT/$name-a-t.mp4"
  echo "$name $(du -h "$OUT/$name-a.mp4" | cut -f1)"
done
