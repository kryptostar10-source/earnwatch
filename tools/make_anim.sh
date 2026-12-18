#!/bin/bash
# Rendert die animierten 3D-Hintergründe (10-s-Schleifen): static/walls/<name>-a.mp4 + Standbild -a.jpg + Vorschau -a-t.jpg
set -euo pipefail
cd "$(dirname "$0")/.."
gcc -O3 -march=native -ffast-math -fopenmp tools/render3d.c -o /tmp/render3d -lm
OUT=app/earnwatch/static/walls
declare -A SCENE=([tropfen]=1 [ringe]=2 [welle]=3 [neon]=7)
for name in "$@"; do
  s=${SCENE[$name]}
  /tmp/render3d "$s" 1600 1000 1 240 | ffmpeg -loglevel error -y -f image2pipe -vcodec ppm -framerate 24 -i - \
    -c:v libx264 -preset veryfast -crf 25 -pix_fmt yuv420p -movflags +faststart -an "$OUT/$name-a.mp4"
  ffmpeg -loglevel error -y -i "$OUT/$name-a.mp4" -frames:v 1 -q:v 3 "$OUT/$name-a.jpg"
  ffmpeg -loglevel error -y -i "$OUT/$name-a.jpg" -vf scale=320:200 -q:v 4 "$OUT/$name-a-t.jpg"
  echo "$name $(du -h "$OUT/$name-a.mp4" | cut -f1)"
done
