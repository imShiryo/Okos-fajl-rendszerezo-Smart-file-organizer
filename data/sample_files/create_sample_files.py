"""create_sample_files.py – mintafájlok létrehozása a program kipróbálásához.

Futtatás (a projekt főmappájából):
    python data/create_sample_files.py

A fájlok a data/sample_files mappába kerülnek. A szkript SOHA nem ír felül
meglévő fájlt: ha egy fájl már létezik, kihagyja.

A mintában szerepel:
- többféle kiterjesztés (képek, dokumentumok, táblázatok, videó, zene...);
- nagybetűs kiterjesztés (FOTO2.PNG);
- kiterjesztés nélküli fájl (README);
- rejtett fájl (.rejtett), amit a program nem mozgat;
- már létező Kepek mappa egy foto1.jpg fájllal -> névütközést okoz;
- egy alkönyvtár (Regi_munkak), amit a program nem érint.

A fájlok tartalma érdemben értelmetlen, csak "töltelék" – nem valódi képek vagy
dokumentumok, de a rendezéshez a kiterjesztésük és a méretük számít.
"""

from __future__ import annotations

import sys
from pathlib import Path

# (relatív útvonal, méret bájtban)
SAMPLE_FILES: list[tuple[str, int]] = [
    ("foto1.jpg", 3_000),
    ("FOTO2.PNG", 20_000),
    ("jelentes.pdf", 150_000),
    ("jegyzet.txt", 1_200),
    ("adatok.csv", 900),
    ("film.mp4", 2_500_000),
    ("dal.mp3", 4_000),
    ("script.py", 500),
    ("archiv.zip", 70_000),
    ("ismeretlen.xyz", 10),
    ("README", 42),
    (".rejtett", 1),
    # Már meglévő kategóriamappa: a foto1.jpg itt ütközést fog okozni.
    ("Kepek/foto1.jpg", 111),
    # Alkönyvtár, amelynek tartalmát a program nem érintheti.
    ("Regi_munkak/regi.txt", 300),
]


def create_sample_files(target: Path) -> tuple[int, int]:
    """Létrehozza a hiányzó mintafájlokat. Visszaadja: (létrehozott, kihagyott)."""
    created = 0
    skipped = 0
    for relative_path, size in SAMPLE_FILES:
        path = target / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            skipped += 1
            continue
        path.write_bytes(b"x" * size)
        created += 1
    return created, skipped


def main() -> int:
    default_target = Path(__file__).resolve().parent / "sample_files"
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else default_target
    created, skipped = create_sample_files(target)
    print(f"Mappa: {target}")
    print(f"Létrehozott fájlok: {created}, már létezett (kihagyva): {skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
