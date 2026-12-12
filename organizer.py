"""organizer.py – a fájlrendezés logikája (grafikus felület nélkül).

A modul három fő lépést valósít meg:

1. get_category()   – egy fájlnévből meghatározza a kategóriát.
2. scan_folder()    – ELŐNÉZET: megvizsgálja a mappát és tervet készít.
                      Semmit nem módosít a fájlrendszeren.
3. organize_files() – a terv alapján ténylegesen áthelyezi a fájlokat.

Biztonsági elvek (részletesen a README-ben):
- csak a kiválasztott mappa KÖZVETLEN fájljait dolgozza fel;
- alkönyvtárakat és azok tartalmát nem érinti;
- soha nem ír felül és nem töröl fájlt (ütközésnél új nevet ad);
- egy fájl hibája nem állítja meg a többit.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
from dataclasses import dataclass, field
from pathlib import Path

import config

# A naplózást a setup_logging() állítja be. Amíg nincs beállítva (pl. a
# tesztek alatt), a NullHandler miatt nem kerül kiírásra semmi.
logger = logging.getLogger("smart_file_organizer.organizer")
logging.getLogger("smart_file_organizer").addHandler(logging.NullHandler())


# --- Hibák ------------------------------------------------------------------
class OrganizerError(Exception):
    """A program saját, felhasználónak szánt (magyar nyelvű) hibaüzenetei."""


class FolderError(OrganizerError):
    """A kiválasztott mappa érvénytelen vagy nem használható."""


# --- Adatszerkezetek --------------------------------------------------------
@dataclass
class FileInfo:
    """Egy fájl és a hozzá tervezett áthelyezés."""

    name: str  # eredeti fájlnév
    category: str  # pl. "Kepek"
    size: int  # méret bájtban
    source: Path  # a fájl jelenlegi helye
    target_dir: Path  # a tervezett célmappa (pl. <mappa>/Kepek)


@dataclass
class SkippedItem:
    """Egy kihagyott elem és a kihagyás oka."""

    name: str
    reason: str


@dataclass
class ErrorItem:
    """Egy fájl, amelyet hiba miatt nem sikerült áthelyezni."""

    name: str
    message: str


@dataclass
class ScanResult:
    """Az előnézet eredménye."""

    folder: Path
    files: list[FileInfo] = field(default_factory=list)  # mozgatásra váró fájlok
    skipped: list[SkippedItem] = field(default_factory=list)  # kihagyott fájlok
    subfolder_count: int = 0  # érintetlenül hagyott alkönyvtárak száma


@dataclass
class MoveResult:
    """A tényleges rendezés eredménye."""

    folder: Path
    moved: list[FileInfo] = field(default_factory=list)
    skipped: list[SkippedItem] = field(default_factory=list)
    errors: list[ErrorItem] = field(default_factory=list)
    renamed_count: int = 0  # hány fájl kapott új nevet névütközés miatt


# --- Naplózás ---------------------------------------------------------------
def setup_logging(log_dir: str | Path | None = None) -> Path:
    """Beállítja a naplózást, és visszaadja a naplófájl elérési útját.

    A naplófájl alapértelmezés szerint a projekt logs mappájába kerül
    (config.LOG_DIR), nem a rendezendő mappába.
    """
    directory = Path(log_dir) if log_dir is not None else config.LOG_DIR
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / config.LOG_FILE_NAME

    package_logger = logging.getLogger("smart_file_organizer")
    package_logger.setLevel(logging.INFO)

    # Ne adjuk hozzá kétszer ugyanazt a naplófájlt, ha a függvényt
    # többször hívják.
    for handler in package_logger.handlers:
        if isinstance(handler, logging.FileHandler) and Path(
            handler.baseFilename
        ) == log_path.resolve():
            return log_path

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    )
    package_logger.addHandler(handler)
    return log_path


# --- Kategorizálás ------------------------------------------------------------
def get_category(file_name: str) -> str:
    """Visszaadja a fájl kategóriáját a kiterjesztése alapján.

    - A kis- és nagybetű nem számít (".JPG" == ".jpg").
    - Kiterjesztés nélküli fájl: config.NO_EXTENSION_CATEGORY ("Egyeb").
    - Ismeretlen kiterjesztés: config.DEFAULT_CATEGORY ("Egyeb").
    - Több pontos név esetén az utolsó rész számít (pl. "a.tar.gz" -> ".gz").
    """
    extension = Path(file_name).suffix.lower()
    if not extension:
        return config.NO_EXTENSION_CATEGORY
    return config.EXTENSION_TO_CATEGORY.get(extension, config.DEFAULT_CATEGORY)


# --- Mappa ellenőrzése --------------------------------------------------------
def validate_folder(folder: str | Path | None) -> Path:
    """Ellenőrzi, hogy a mappa használható-e, és feloldott útvonalat ad vissza.

    FolderError-t dob érthető magyar üzenettel, ha a mappa:
    - nincs megadva, nem létezik vagy nem könyvtár;
    - nem olvasható;
    - egy meghajtó/fájlrendszer gyökere (túl veszélyes lenne);
    - maga a program mappája.
    """
    if folder is None or str(folder).strip() == "":
        raise FolderError("Nincs mappa kiválasztva.")

    path = Path(folder)
    try:
        if not path.exists():
            raise FolderError(f"A megadott mappa nem létezik: {path}")
        if not path.is_dir():
            raise FolderError(f"A megadott útvonal nem mappa: {path}")
        resolved = path.resolve()
    except OSError as error:
        raise FolderError(f"A mappa nem érhető el: {path} ({error})") from error

    if not os.access(resolved, os.R_OK | os.X_OK):
        raise FolderError(f"A mappa olvasásához nincs jogosultság: {resolved}")
    if resolved.parent == resolved:
        raise FolderError(
            "Meghajtó vagy fájlrendszer gyökerét nem lehet rendezni. "
            "Válassz egy konkrét mappát."
        )
    if resolved == config.BASE_DIR:
        raise FolderError(
            "A program saját mappáját nem lehet rendezni. Válassz másik mappát."
        )
    return resolved


# --- Segédfüggvények ----------------------------------------------------------
def _is_ignored(name: str, file_stat: os.stat_result) -> bool:
    """Igaz, ha a fájlt a beállítások szerint nem szabad mozgatni."""
    if name.lower() in config.IGNORED_FILE_NAMES:
        return True
    if not config.SKIP_HIDDEN_FILES:
        return False
    if name.startswith("."):
        return True
    # Windowson a "rejtett" attribútumot a st_file_attributes mutatja.
    # Más rendszereken ez az attribútum nem létezik, ott 0 az érték.
    attributes = getattr(file_stat, "st_file_attributes", 0)
    hidden_flag = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0)
    return bool(attributes & hidden_flag)


def _is_inside(path: Path, folder: Path) -> bool:
    """Igaz, ha a path a folder mappán belül van (a linkeket feloldva)."""
    try:
        path.resolve().relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def make_unique_path(target_dir: Path, file_name: str) -> Path:
    """Olyan útvonalat ad a célmappában, amely még nem létezik.

    Ha a név szabad, változatlanul marad. Ha foglalt, számot kap:
    kep.jpg -> kep_1.jpg -> kep_2.jpg ...
    Így a program soha nem ír felül meglévő fájlt.
    """
    candidate = target_dir / file_name
    # lexists: a "törött" szimbolikus linket is foglaltnak tekinti.
    if not os.path.lexists(candidate):
        return candidate

    stem = Path(file_name).stem
    suffix = Path(file_name).suffix
    counter = 1
    while True:
        candidate = target_dir / f"{stem}_{counter}{suffix}"
        if not os.path.lexists(candidate):
            return candidate
        counter += 1


def describe_error(error: Exception) -> str:
    """Érthető magyar hibaüzenetet készít egy kivételből."""
    if isinstance(error, OrganizerError):
        return str(error)
    if isinstance(error, FileNotFoundError):
        return "A fájl nem található (közben törölték vagy áthelyezték?)."
    if isinstance(error, PermissionError):
        return "Nincs jogosultság, vagy a fájlt egy másik program használja."
    if isinstance(error, FileExistsError):
        return "A célhely már létezik, a program nem ír felül fájlt."
    if isinstance(error, OSError):
        return f"Fájlrendszeri hiba: {error.strerror or error}"
    return f"Váratlan hiba: {error}"


# --- 1. lépés: előnézet ---------------------------------------------------------
def scan_folder(folder: str | Path | None) -> ScanResult:
    """Előnézetet készít: megmondja, melyik fájl hová kerülne.

    FONTOS: ez a függvény csak olvas, a fájlrendszeren semmit nem módosít
    (még a kategóriamappákat sem hozza létre).

    Csak a mappa közvetlen fájljait vizsgálja. Az alkönyvtárakat (köztük a
    korábban létrehozott kategóriamappákat is) kihagyja és megszámolja.
    """
    folder_path = validate_folder(folder)
    scan = ScanResult(folder=folder_path)

    try:
        entries = sorted(folder_path.iterdir(), key=lambda p: p.name.lower())
    except OSError as error:
        raise FolderError(f"A mappa tartalma nem olvasható: {error}") from error

    for entry in entries:
        try:
            if entry.is_symlink():
                scan.skipped.append(SkippedItem(entry.name, "szimbolikus link"))
                continue
            if entry.is_dir():
                scan.subfolder_count += 1
                continue
            if not entry.is_file():
                scan.skipped.append(SkippedItem(entry.name, "nem szokványos fájl"))
                continue
            file_stat = entry.stat()
        except OSError as error:
            scan.skipped.append(
                SkippedItem(entry.name, f"nem olvasható ({describe_error(error)})")
            )
            continue

        if _is_ignored(entry.name, file_stat):
            scan.skipped.append(SkippedItem(entry.name, "rejtett vagy rendszerfájl"))
            continue

        category = get_category(entry.name)
        scan.files.append(
            FileInfo(
                name=entry.name,
                category=category,
                size=file_stat.st_size,
                source=entry,
                target_dir=folder_path / category,
            )
        )
    return scan


# --- 2. lépés: tényleges mozgatás -----------------------------------------------
def _move_one_file(item: FileInfo, folder: Path) -> Path:
    """Egyetlen fájlt biztonságosan áthelyez; visszaadja az új útvonalát.

    Hibánál kivételt dob (OrganizerError vagy OSError) – ezt az
    organize_files() fogja el, így egy hiba nem állítja meg a többit.
    """
    source = item.source

    # Az előnézet óta változhatott a mappa: újra ellenőrzünk mindent.
    if not os.path.lexists(source) or source.is_symlink() or not source.is_file():
        raise OrganizerError("A fájl már nem létezik, vagy megváltozott az előnézet óta.")
    if source.parent.resolve() != folder.resolve():
        raise OrganizerError("A fájl nem a kiválasztott mappában található.")

    target_dir = item.target_dir
    if target_dir.is_symlink() or not _is_inside(target_dir, folder):
        raise OrganizerError(
            f"A(z) '{target_dir.name}' célmappa nem a kiválasztott mappán belül van, "
            "ezért a program nem használja."
        )
    if target_dir.exists() and not target_dir.is_dir():
        raise OrganizerError(
            f"A(z) '{target_dir.name}' célmappa helyén egy azonos nevű fájl van."
        )

    target_dir.mkdir(exist_ok=True)  # meglévő mappát békén hagy
    final_path = make_unique_path(target_dir, item.name)
    shutil.move(str(source), str(final_path))
    return final_path


def organize_files(scan: ScanResult) -> MoveResult:
    """Végrehajtja az előnézetben látott tervet.

    Minden fájlnál külön try/except van: ha egy fájl áthelyezése nem sikerül
    (pl. nincs jogosultság), a hiba bekerül az eredménybe, a program pedig
    folytatja a következő fájllal.
    """
    folder = scan.folder
    result = MoveResult(folder=folder, skipped=list(scan.skipped))

    logger.info("A rendezés kezdete.")
    logger.info("Kiválasztott könyvtár: %s", folder)
    for skipped in result.skipped:
        logger.info("Kihagyva: %s (%s)", skipped.name, skipped.reason)

    for item in scan.files:
        try:
            final_path = _move_one_file(item, folder)
        except (OrganizerError, OSError, shutil.Error) as error:
            message = describe_error(error)
            result.errors.append(ErrorItem(item.name, message))
            logger.error("Hiba: %s – %s", item.name, message)
            continue

        result.moved.append(item)
        if final_path.name != item.name:
            result.renamed_count += 1
        logger.info(
            "Áthelyezve: %s -> %s/%s", item.name, item.category, final_path.name
        )

    logger.info(
        "A rendezés vége: %d áthelyezve, %d kihagyva, %d hiba.",
        len(result.moved),
        len(result.skipped),
        len(result.errors),
    )
    return result


def organize_folder(folder: str | Path | None) -> MoveResult:
    """Kényelmi függvény: előnézet + rendezés egy lépésben (tesztekhez)."""
    return organize_files(scan_folder(folder))
