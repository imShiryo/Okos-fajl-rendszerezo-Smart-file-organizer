"""config.py – A Smart File Organizer beállításai.

Itt található minden, amit a program működésének módosításához
érdemes átírni: a kategóriák, a hozzájuk tartozó fájlkiterjesztések,
a naplófájl és az eredménymappa helye.

Új kategória felvétele: adj hozzá egy új sort a CATEGORIES szótárhoz.
Új kiterjesztés felvétele: írd be a megfelelő kategória listájába,
kisbetűvel és ponttal együtt (pl. ".heic").
"""

from __future__ import annotations

from pathlib import Path

APP_NAME = "Smart File Organizer"

# --- Könyvtárak -------------------------------------------------------------
# A projekt főmappája (ahol ez a fájl van).
BASE_DIR = Path(__file__).resolve().parent

# A naplófájl a projekt saját logs mappájába kerül, SOHA nem a rendezendő
# mappába – különben a program a saját naplófájlját is rendezné.
LOG_DIR = BASE_DIR / "logs"
LOG_FILE_NAME = "smart_file_organizer.log"

# A diagramok (PNG képek) ide kerülnek mentésre.
RESULTS_DIR = BASE_DIR / "results"

# --- Kategóriák és kiterjesztések -----------------------------------------
# A mappanevek szándékosan ékezet nélkül szerepelnek, hogy ne legyen gond
# a különböző operációs rendszerek és kódolások miatt.
CATEGORIES: dict[str, tuple[str, ...]] = {
    "Kepek": (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"),
    "Dokumentumok": (".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt"),
    "Tablazatok": (".csv", ".xls", ".xlsx", ".ods"),
    "Videok": (".mp4", ".avi", ".mov", ".mkv", ".webm"),
    "Zene": (".mp3", ".wav", ".flac", ".aac", ".ogg"),
    "Programok": (".py", ".ipynb", ".java", ".cpp", ".c", ".js", ".html", ".css"),
    "Tomoritett": (".zip", ".rar", ".7z", ".tar", ".gz"),
}

# Ide kerül minden, ami egyik fenti kategóriába sem illik.
DEFAULT_CATEGORY = "Egyeb"

# A kiterjesztés nélküli fájlok (pl. "README", "Makefile") kategóriája.
# Alapértelmezés: ugyanaz, mint az ismeretlen kiterjesztéseké.
NO_EXTENSION_CATEGORY = DEFAULT_CATEGORY

# Az összes kategórianév a megjelenítés sorrendjében (az Egyeb a végén).
ALL_CATEGORIES: list[str] = list(CATEGORIES) + [DEFAULT_CATEGORY]

# --- Kihagyott fájlok -------------------------------------------------------
# Rejtett fájlokat (".gitignore", Windowson a "rejtett" attribútumú fájlok)
# nem mozgatunk, mert általában a rendszer vagy más programok használják őket.
SKIP_HIDDEN_FILES = True

# Ezeket a fájlneveket sosem mozgatjuk (kisbetűvel kell megadni).
IGNORED_FILE_NAMES = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})


def _build_extension_map() -> dict[str, str]:
    """Megfordítja a CATEGORIES szótárat: kiterjesztés -> kategórianév.

    Így egy fájl kategóriája egyetlen szótár-kereséssel megtalálható.
    Ha egy kiterjesztés több kategóriában is szerepelne, az első nyer.
    """
    extension_map: dict[str, str] = {}
    for category, extensions in CATEGORIES.items():
        for extension in extensions:
            extension_map.setdefault(extension.lower(), category)
    return extension_map


EXTENSION_TO_CATEGORY: dict[str, str] = _build_extension_map()
