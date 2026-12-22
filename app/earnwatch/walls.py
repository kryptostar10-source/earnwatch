"""Hintergründe für die Stile Folio und Desktop: Fotos, Animationen, 3D-Bilder, Farbverläufe und das eigene Bild.

Die Bilddateien liegen in app/walls/ (eigene Schicht im Docker-Image, damit Updates klein bleiben):
  <id>.webp  -1600.webp (kleine Bildschirme)  -m.webp (Handy, hochkant)  -t.webp (Vorschau)
  bei animierten zusätzlich <id>.mp4 und -t.mp4 (Vorschau); <id>.webp ist dann das erste Bild des Videos
Woher die Bilder kommen und unter welcher Lizenz sie stehen: app/walls/QUELLEN.md, tools/make_photos.py
"""
from __future__ import annotations

from typing import NamedTuple

FREE = "gemeinfrei"
UNSPLASH = ("Unsplash-Lizenz", "https://unsplash.com/license")
PEXELS = ("Pexels-Lizenz", "https://www.pexels.com/license/")
BYSA = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/")


class Wall(NamedTuple):
    name: str
    group: str
    kind: str                       # foto | video | bild (3D) | css (Farbverlauf) | eigen (Foto des Nutzers) | std
    dark: bool = False              # dunkles Motiv: Text, der direkt auf dem Bild steht, wird weiß
    by: str = ""                    # Urheber
    lic: str | tuple[str, str] = ""  # Lizenz, bei Bedarf mit Link
    tall: bool = True               # eigenes Hochformat fürs Handy vorhanden


GROUPS = {"animiert": "Animiert", "natur": "Natur", "weltall": "Weltall", "stadt": "Stadt & Kunst", "3d": "3D",
          "farben": "Farben", "eigen": "Eigenes"}

WALLS: dict[str, Wall] = {
    # aus Fotos animiert (tools/anim.c)
    "polarlicht-a": Wall("Polarlicht", "animiert", "video", True, "Ryan Gorley mit Brendon Porter, von EarnWatch animiert", BYSA),
    "qualle-a": Wall("Qualle", "animiert", "video", True, "NG, von EarnWatch animiert", FREE),
    "blasennebel-a": Wall("Blasennebel", "animiert", "video", True, "NASA, ESA und Hubble, von EarnWatch animiert", FREE),
    "sternennacht-a": Wall("Sternennacht", "animiert", "video", True, "Jared Evans, von EarnWatch animiert", FREE),
    "schnee-a": Wall("Schneefall", "animiert", "video", True, "Benjamin Voros, von EarnWatch animiert", FREE),
    "singapur-a": Wall("Lichter der Stadt", "animiert", "video", True, "Romain Guy, von EarnWatch animiert", FREE),
    # selbst gerendert (tools/render3d.c)
    "welle-a": Wall("Welle", "animiert", "video", True, tall=False),
    "neon-a": Wall("Neon", "animiert", "video", True, tall=False),
    "tropfen-a": Wall("Tropfen", "animiert", "video", tall=False),
    "ringe-a": Wall("Ringe", "animiert", "video", tall=False),

    "pier": Wall("Steg im Abendrot", "natur", "foto", True, "Paul Carmona", FREE),
    "antelope": Wall("Antelope Canyon", "natur", "foto", True, "Ashim D’Silva", FREE),
    "canyon": Wall("Grand Canyon", "natur", "foto", True, "Jad Limcaco", FREE),
    "duenen": Wall("Dünen unter Sternen", "natur", "foto", True, "Jared Evans", FREE),
    "drangarnir": Wall("Drangarnir, Färöer", "natur", "foto", True, "Ryan Gorley mit Brendon Porter", BYSA),
    "halfdome": Wall("Half Dome bei Nacht", "natur", "foto", True, "Ian Beckley", PEXELS),
    "brandung": Wall("Brandung", "natur", "foto", True, "Nattu Adnan", UNSPLASH),
    "bergsee": Wall("Bergsee", "natur", "foto", False, "Sean Afnan", FREE),
    "dolomiten": Wall("Dolomiten", "natur", "foto", False, "Benjamin Voros", FREE),
    "monument": Wall("Monument Valley", "natur", "foto", True, "Jasper van der Meij", FREE),
    "wuestenwind": Wall("Wüstenwind", "natur", "foto", False, "Budgie-Sammlung", FREE),
    "tee": Wall("Teeberge", "natur", "foto", False, "Budgie-Sammlung", FREE),
    "farn": Wall("Farn", "natur", "foto", True, "Nick Cooper", UNSPLASH),
    "dahlie": Wall("Dahlie", "natur", "foto", True, "TJ Holowaychuk", UNSPLASH),

    "erde": Wall("Erde bei Nacht", "weltall", "foto", True, "NASA", FREE),
    "blasennebel": Wall("Blasennebel", "weltall", "foto", True, "NASA, ESA und Hubble", FREE),
    "carina": Wall("Carinanebel", "weltall", "foto", True, "NASA, ESA und Hubble", FREE),
    "saturn": Wall("Saturn", "weltall", "foto", True, "NASA", FREE),
    "mond": Wall("Vollmond", "weltall", "foto", True, "Tim McCartney", FREE),
    "sternspuren": Wall("Sternspuren", "weltall", "foto", True, "Ahmadreza Sajadi", FREE),

    "singapur": Wall("Singapur", "stadt", "foto", True, "Romain Guy", FREE),
    "bruecke": Wall("Neonbrücke", "stadt", "foto", True, "Tony Webster", FREE),
    "holzschnitt": Wall("Wellen, Holzschnitt", "stadt", "foto", False, "Uehara Konen", FREE),
    "qualle": Wall("Qualle", "stadt", "foto", True, "NG", FREE),
    "schindeln": Wall("Schindeln", "stadt", "foto", True, "Ricardo Gomez Angel", FREE),

    "tropfen": Wall("Tropfen", "3d", "bild", tall=False),
    "ringe": Wall("Ringe", "3d", "bild", tall=False),
    "welle": Wall("Welle", "3d", "bild", True, tall=False),
    "kugeln": Wall("Kugeln", "3d", "bild", tall=False),
    "band": Wall("Band", "3d", "bild", True, tall=False),
    "wuerfel": Wall("Würfel", "3d", "bild", True, tall=False),
    "neon": Wall("Neon", "3d", "bild", True, tall=False),
    "abendberge": Wall("Abendberge", "3d", "bild", tall=False),

    "std": Wall("Standard", "farben", "std"),
    "sonoma": Wall("Sonoma", "farben", "css"),
    "sunset": Wall("Abendrot", "farben", "css"),
    "ocean": Wall("Ozean", "farben", "css"),
    "forest": Wall("Wald", "farben", "css"),
    "aurora": Wall("Aurora", "farben", "css"),
    "lavender": Wall("Lavendel", "farben", "css"),
    "graphite": Wall("Graphit", "farben", "css"),

    "photo": Wall("Dein Bild", "eigen", "eigen"),
}
STYLES = ("folio", "desktop")       # nur diese Stile zeigen Hintergründe


def credit(w: Wall) -> str:
    """Kurzer Bildnachweis, z. B. „Foto: Paul Carmona, gemeinfrei“. Hat die Lizenz einen Link, hängt ihn die Seite an."""
    if w.kind == "eigen" or w.kind in ("css", "std"):
        return ""
    if not w.by:
        return "Von EarnWatch selbst gerendert"
    return f"{'Bild' if w.name.endswith('Holzschnitt') else 'Foto'}: {w.by}, {w.lic if isinstance(w.lic, str) else ''}".rstrip()
