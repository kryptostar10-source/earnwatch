#!/bin/bash
# Rendert die mitgelieferten 3D-Hintergründe neu (eigene Werke): app/earnwatch/static/walls/<name>.jpg + -t.jpg
set -euo pipefail
cd "$(dirname "$0")/.."
gcc -O3 -march=native -ffast-math -fopenmp tools/render3d.c -o /tmp/render3d -lm
i=0
for name in tropfen ringe welle kugeln band wuerfel neon abendberge; do
  i=$((i + 1))
  /tmp/render3d $i 1920 1200 2 > /tmp/wall.ppm
  python3 - "$name" <<'PY'
import sys, cv2, numpy as np
n = sys.argv[1]
im = cv2.imread("/tmp/wall.ppm").astype(np.float32)
im += np.random.default_rng(len(n)).normal(0, 1.6, im.shape[:2] + (1,)).astype(np.float32)  # feines Korn gegen Streifen
im = np.clip(im, 0, 255).astype(np.uint8)
cv2.imwrite(f"app/earnwatch/static/walls/{n}.jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 84, cv2.IMWRITE_JPEG_PROGRESSIVE, 1])
cv2.imwrite(f"app/earnwatch/static/walls/{n}-t.jpg", cv2.resize(im, (320, 200), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
PY
  echo "$name"
done
