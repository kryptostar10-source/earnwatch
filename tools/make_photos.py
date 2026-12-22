#!/usr/bin/env python3
"""Bereitet die mitgelieferten Fotos auf: app/walls/<name>.webp (3200 px), -1600.webp, -m.webp (Hochformat fürs Handy), -t.webp (Vorschau).

Quellen (vorher nebeneinander in einen Ordner klonen und als Argument angeben):
  git clone https://github.com/elementary/wallpapers elementary
  git clone https://github.com/pop-os/wallpapers pop
  git clone https://github.com/BuddiesOfBudgie/budgie-backgrounds budgie
Urheber und Lizenzen: app/walls/QUELLEN.md
"""
import sys
from pathlib import Path

import cv2

E, P, B = "elementary/backgrounds/", "pop/original/", "budgie/backgrounds/"
# Name: Datei, Ausschnitt quer (Mitte x/y von 0 bis 1, Vergrößerung), Ausschnitt hoch (Mitte x/y, Vergrößerung)
PHOTOS = {
    "pier": (E + "Sunset by the Pier.jpg", (.5, .45, 1), (.5, .5, 1)),
    "antelope": (E + "Ashim DSilva.jpg", (.5, .5, 1), (.52, .5, 1)),
    "canyon": (P + "jad-limcaco-183877.jpg", (.5, .3, 1), (.62, .4, 1)),
    "duenen": (P + "jared-evans-119758.jpg", (.5, .5, 1), (.3, .5, 1)),
    "monument": (P + "jasper-van-der-meij-97274-edit.jpg", (.5, .35, 1), (.27, .4, 1)),
    "dolomiten": (P + "benjamin-voros-250200.jpg", (.5, .5, 1), (.42, .5, 1)),
    "bergsee": (P + "sean-afnan-244576.jpg", (.5, .5, 1), (.5, .5, 1)),
    "brandung": (E + "Nattu Adnan.jpg", (.5, .42, 1), (.6, .45, 1)),
    "farn": (E + "Morskie Oko.jpg", (.5, .5, 1), (.62, .5, 1)),
    "tee": (B + "tea-gardens.jpg", (.5, .5, 1), (.45, .5, 1)),
    "wuestenwind": (B + "extreme-desert-hike.jpg", (.5, .6, 1), (.42, .6, 1)),
    "halfdome": (E + "Snow-Capped Mountain.jpg", (.5, .5, 1), (.47, .5, 1)),
    "drangarnir": (E + "odin.jpg", (.4, .5, 1), (.27, .5, 1)),
    "dahlie": (E + "Tj Holowaychuk.jpg", (.4, .5, 1), (.32, .5, 1)),
    "erde": (P + "nasa-53884.jpg", (.5, .55, 1), (.5, .55, 1)),
    "blasennebel": (P + "nasa-89125.jpg", (.5, .42, 1), (.52, .45, 1.15)),
    "carina": (P + "nasa-89127.jpg", (.3, .5, 1), (.18, .5, 1)),
    "saturn": (B + "saturnian-profile.jpg", (.5, .5, .8), (.5, .5, .5)),
    "mond": (P + "tim-mccartney-39907.jpg", (.5, .5, 1), (.5, .5, 1.1)),
    "sternspuren": (P + "ahmadreza-sajadi-10140-edit.jpg", (.5, .5, 1), (.4, .5, 1)),
    "singapur": (B + "singaporean-cityscape.jpg", (.6, .5, 1), (.68, .5, 1)),
    "bruecke": (P + "tony-webster-97532.jpg", (.5, .6, 1), (.55, .6, 1)),
    "holzschnitt": (B + "ocean-waves.jpg", (.6, .5, 1), (.72, .5, 1)),
    "qualle": (P + "ng-32703.jpg", (.5, .4, 1), (.5, .45, 1)),
    "schindeln": (P + "ricardo-gomez-angel-180819-blue.jpg", (.45, .5, 1), (.5, .5, 1)),
}


def crop(im, ratio, fx, fy, zoom):
    h, w = im.shape[:2]
    if zoom < 1:   # Motiv vor Schwarz (Weltraum): Rand ansetzen, damit es ganz ins Bild passt
        pad = int(h * (1 / zoom - 1) / 2)
        im, zoom = cv2.copyMakeBorder(im, pad, pad, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0)), 1
        h, w = im.shape[:2]
    bw, bh = (w, w / ratio) if w / h < ratio else (h * ratio, h)
    bw, bh = bw / zoom, bh / zoom
    x, y = min(max(0, fx * w - bw / 2), w - bw), min(max(0, fy * h - bh / 2), h - bh)
    return im[int(y):int(y + bh), int(x):int(x + bw)]


def save(im, width, path, quality):
    if im.shape[1] > width:
        im = cv2.resize(im, (width, round(im.shape[0] * width / im.shape[1])), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path), im, [cv2.IMWRITE_WEBP_QUALITY, quality])
    px = im.shape[0] * im.shape[1]
    if path.stat().st_size < px * .06:   # sanfte Flächen (Himmel, Wasser): besser speichern, sonst sieht man Stufen
        for better in (93, 90, 87, 84):
            cv2.imwrite(str(path), im, [cv2.IMWRITE_WEBP_QUALITY, better])
            if path.stat().st_size < px * .1:
                break
    return path.stat().st_size // 1024


if __name__ == "__main__":
    src = Path(sys.argv[1])
    out = Path(__file__).resolve().parent.parent / "app" / "walls"
    out.mkdir(exist_ok=True)
    total = 0
    for name in sys.argv[2:] or PHOTOS:
        file, wide, tall = PHOTOS[name]
        im = cv2.imread(str(src / file))
        q, m = crop(im, 1.6, *wide), crop(im, .47, *tall)
        kb = [save(q, 3200, out / f"{name}.webp", 78), save(q, 1600, out / f"{name}-1600.webp", 80),
              save(m, 1080, out / f"{name}-m.webp", 76), save(q, 400, out / f"{name}-t.webp", 78)]
        total += sum(kb)
        print(f"{name:14} {q.shape[1]}x{q.shape[0]}  {kb} KB")
    print(total // 1024, "MB")
