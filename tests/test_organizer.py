"""Automatikus tesztek az organizer.py modulhoz.

Minden teszt a pytest által létrehozott ideiglenes mappában (tmp_path)
dolgozik, valódi felhasználói fájlokhoz nem nyúl. Grafikus felület nem kell.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

import config
import organizer
from organizer import FolderError


def make_file(folder: Path, name: str, content: bytes = b"adat") -> Path:
    """Segédfüggvény: létrehoz egy fájlt a megadott tartalommal."""
    path = folder / name
    path.write_bytes(content)
    return path


def snapshot(folder: Path) -> dict[str, bytes | None]:
    """A mappa teljes tartalma (útvonal -> tartalom; mappáknál None)."""
    result: dict[str, bytes | None] = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder).as_posix()
        result[relative] = path.read_bytes() if path.is_file() else None
    return result


# --- 1-5. Kategorizálás -------------------------------------------------------
def test_jpg_goes_to_kepek():  # 1. teszt
    assert organizer.get_category("nyaralas.jpg") == "Kepek"


def test_pdf_goes_to_dokumentumok():  # 2. teszt
    assert organizer.get_category("jelentes.pdf") == "Dokumentumok"


def test_unknown_extension_goes_to_egyeb():  # 3. teszt
    assert organizer.get_category("valami.xyz") == "Egyeb"


@pytest.mark.parametrize(
    "file_name, expected",
    [
        ("KEP.JPG", "Kepek"),
        ("Jelentes.PdF", "Dokumentumok"),
        ("ZENE.Mp3", "Zene"),
        ("ARCHIV.ZIP", "Tomoritett"),
    ],
)
def test_uppercase_extensions_work(file_name, expected):  # 4. teszt
    assert organizer.get_category(file_name) == expected


def test_file_without_extension_goes_to_configured_category(tmp_path):  # 5. teszt
    assert organizer.get_category("README") == config.NO_EXTENSION_CATEGORY
    assert config.NO_EXTENSION_CATEGORY == "Egyeb"

    make_file(tmp_path, "README", b"szoveg")
    result = organizer.organize_folder(tmp_path)

    assert len(result.moved) == 1
    assert (tmp_path / "Egyeb" / "README").read_bytes() == b"szoveg"


def test_multiple_dots_use_last_extension():
    assert organizer.get_category("mentes.tar.gz") == "Tomoritett"


# --- 6. Üres mappa ----------------------------------------------------------------
def test_empty_folder(tmp_path):  # 6. teszt
    scan = organizer.scan_folder(tmp_path)
    assert scan.files == []
    assert scan.skipped == []
    assert scan.subfolder_count == 0

    result = organizer.organize_files(scan)
    assert (len(result.moved), len(result.skipped), len(result.errors)) == (0, 0, 0)
    assert list(tmp_path.iterdir()) == []  # semmi sem jött létre


# --- 7. Előnézet ---------------------------------------------------------------------
def test_preview_does_not_modify_filesystem(tmp_path):  # 7. teszt
    make_file(tmp_path, "kep.jpg", b"1234")
    make_file(tmp_path, "jegyzet.txt", b"12")
    before = snapshot(tmp_path)

    scan = organizer.scan_folder(tmp_path)

    assert snapshot(tmp_path) == before  # semmi nem változott
    assert not (tmp_path / "Kepek").exists()  # a célmappa sem jött létre

    by_name = {item.name: item for item in scan.files}
    assert by_name["kep.jpg"].category == "Kepek"
    assert by_name["kep.jpg"].size == 4
    assert by_name["kep.jpg"].target_dir == tmp_path.resolve() / "Kepek"
    assert by_name["jegyzet.txt"].category == "Dokumentumok"


def test_preview_can_be_refreshed_when_folder_changes(tmp_path):
    make_file(tmp_path, "a.jpg")
    assert len(organizer.scan_folder(tmp_path).files) == 1

    make_file(tmp_path, "b.png")
    assert len(organizer.scan_folder(tmp_path).files) == 2


# --- 8. Biztonságos áthelyezés ------------------------------------------------------
def test_files_are_moved_safely(tmp_path):  # 8. teszt
    make_file(tmp_path, "kep.jpg", b"kepadat")
    make_file(tmp_path, "jelentes.pdf", b"pdfadat")
    make_file(tmp_path, "valami.xyz", b"egyeb")

    result = organizer.organize_folder(tmp_path)

    assert len(result.moved) == 3
    assert result.errors == []
    assert (tmp_path / "Kepek" / "kep.jpg").read_bytes() == b"kepadat"
    assert (tmp_path / "Dokumentumok" / "jelentes.pdf").read_bytes() == b"pdfadat"
    assert (tmp_path / "Egyeb" / "valami.xyz").read_bytes() == b"egyeb"
    assert not (tmp_path / "kep.jpg").exists()  # az eredeti helyről eltűnt


def test_nothing_is_moved_outside_selected_folder(tmp_path):
    selected = tmp_path / "rendezendo"
    selected.mkdir()
    make_file(selected, "kep.jpg")
    make_file(tmp_path, "mellette.jpg")  # a szülőmappában lévő fájl

    organizer.organize_folder(selected)

    assert (tmp_path / "mellette.jpg").exists()  # érintetlen
    assert not (tmp_path / "Kepek").exists()
    assert (selected / "Kepek" / "kep.jpg").exists()


# --- 9. Névütközés -------------------------------------------------------------------
def test_name_collision_never_overwrites(tmp_path):  # 9. teszt
    kepek = tmp_path / "Kepek"
    kepek.mkdir()
    make_file(kepek, "kep.jpg", b"regi")
    make_file(tmp_path, "kep.jpg", b"uj")

    result = organizer.organize_folder(tmp_path)

    assert (kepek / "kep.jpg").read_bytes() == b"regi"  # a régi sértetlen
    assert (kepek / "kep_1.jpg").read_bytes() == b"uj"
    assert result.renamed_count == 1
    assert len(result.moved) == 1


def test_repeated_collisions_get_increasing_numbers(tmp_path):
    kepek = tmp_path / "Kepek"
    kepek.mkdir()
    make_file(kepek, "kep.jpg", b"0")
    make_file(kepek, "kep_1.jpg", b"1")

    assert organizer.make_unique_path(kepek, "kep.jpg") == kepek / "kep_2.jpg"
    assert organizer.make_unique_path(kepek, "uj.jpg") == kepek / "uj.jpg"


def test_collision_for_file_without_extension(tmp_path):
    egyeb = tmp_path / "Egyeb"
    egyeb.mkdir()
    make_file(egyeb, "README", b"regi")
    make_file(tmp_path, "README", b"uj")

    organizer.organize_folder(tmp_path)

    assert (egyeb / "README").read_bytes() == b"regi"
    assert (egyeb / "README_1").read_bytes() == b"uj"


# --- 10. Már létező kategóriamappa -------------------------------------------------
def test_existing_category_folder_content_is_untouched(tmp_path):  # 10. teszt
    kepek = tmp_path / "Kepek"
    kepek.mkdir()
    make_file(kepek, "regi.png", b"regi")
    make_file(kepek, "dokumentum.pdf", b"nem-kell-athelyezni")  # "rossz" helyen lévő fájl
    make_file(tmp_path, "uj.jpg", b"uj")

    organizer.organize_folder(tmp_path)

    assert (kepek / "regi.png").read_bytes() == b"regi"
    # A kategóriamappa tartalmát a program nem rendezi át:
    assert (kepek / "dokumentum.pdf").read_bytes() == b"nem-kell-athelyezni"
    assert (kepek / "uj.jpg").read_bytes() == b"uj"
    assert not (tmp_path / "Dokumentumok").exists()


def test_other_subfolders_are_not_processed_or_moved(tmp_path):
    munka = tmp_path / "Munka"
    munka.mkdir()
    make_file(munka, "belso.jpg", b"belso")
    make_file(tmp_path, "kulso.jpg", b"kulso")

    scan = organizer.scan_folder(tmp_path)
    assert scan.subfolder_count == 1
    assert [item.name for item in scan.files] == ["kulso.jpg"]

    organizer.organize_files(scan)
    assert (munka / "belso.jpg").read_bytes() == b"belso"  # a helyén maradt
    assert munka.is_dir()  # a mappát sem mozgatta
    assert not (tmp_path / "Kepek" / "Munka").exists()


# --- 11. A program által létrehozott mappák kihagyása --------------------------------
def test_created_category_folders_are_skipped_on_second_run(tmp_path):  # 11. teszt
    make_file(tmp_path, "kep.jpg", b"1")
    make_file(tmp_path, "jelentes.pdf", b"2")
    organizer.organize_folder(tmp_path)
    after_first_run = snapshot(tmp_path)

    scan = organizer.scan_folder(tmp_path)
    assert scan.files == []  # a kategóriamappákban lévő fájlokat nem látja
    assert scan.subfolder_count == 2  # a két kategóriamappa

    result = organizer.organize_files(scan)
    assert len(result.moved) == 0
    assert snapshot(tmp_path) == after_first_run  # semmi sem változott


# --- 12. Hibás / nem elérhető könyvtár ------------------------------------------------
def test_nonexistent_folder_raises_folder_error(tmp_path):  # 12. teszt
    with pytest.raises(FolderError, match="nem létezik"):
        organizer.scan_folder(tmp_path / "nincs_ilyen_mappa")


def test_file_instead_of_folder_raises_folder_error(tmp_path):
    fajl = make_file(tmp_path, "nem_mappa.txt")
    with pytest.raises(FolderError, match="nem mappa"):
        organizer.scan_folder(fajl)


@pytest.mark.parametrize("value", ["", "   ", None])
def test_empty_folder_value_raises_folder_error(value):
    with pytest.raises(FolderError):
        organizer.validate_folder(value)


def test_filesystem_root_is_rejected():
    root = Path(Path.cwd().anchor)
    with pytest.raises(FolderError, match="gyökerét"):
        organizer.validate_folder(root)


def test_program_own_folder_is_rejected():
    with pytest.raises(FolderError, match="saját mappáját"):
        organizer.validate_folder(config.BASE_DIR)


# --- Hibatűrés: egy fájl hibája nem állítja meg a többit ------------------------------
def test_missing_file_is_reported_and_others_still_move(tmp_path):
    make_file(tmp_path, "a.jpg", b"a")
    eltunik = make_file(tmp_path, "b.jpg", b"b")
    make_file(tmp_path, "c.jpg", b"c")

    scan = organizer.scan_folder(tmp_path)
    eltunik.unlink()  # az előnézet után eltűnik a fájl (a teszt saját ideiglenes fájlja)

    result = organizer.organize_files(scan)

    assert len(result.moved) == 2
    assert len(result.errors) == 1
    assert result.errors[0].name == "b.jpg"
    assert (tmp_path / "Kepek" / "a.jpg").exists()
    assert (tmp_path / "Kepek" / "c.jpg").exists()


def test_permission_error_is_handled(tmp_path, monkeypatch):
    make_file(tmp_path, "jo.jpg", b"jo")
    make_file(tmp_path, "zarolt.jpg", b"zarolt")
    real_move = organizer.shutil.move

    def fake_move(source, destination):
        if "zarolt" in str(source):
            raise PermissionError("szimulált hozzáférési hiba")
        return real_move(source, destination)

    monkeypatch.setattr(organizer.shutil, "move", fake_move)
    result = organizer.organize_folder(tmp_path)

    assert [item.name for item in result.moved] == ["jo.jpg"]
    assert [error.name for error in result.errors] == ["zarolt.jpg"]
    assert "jogosultság" in result.errors[0].message
    assert (tmp_path / "zarolt.jpg").read_bytes() == b"zarolt"  # a fájl megmaradt


def test_category_name_taken_by_a_file_is_reported(tmp_path):
    make_file(tmp_path, "Kepek", b"ez egy fajl, nem mappa")
    make_file(tmp_path, "kep.jpg", b"kep")

    result = organizer.organize_folder(tmp_path)

    # A kep.jpg nem mozgatható (a "Kepek" név foglalt), ezt hibaként jelenti...
    assert len(result.errors) == 1
    assert result.errors[0].name == "kep.jpg"
    assert (tmp_path / "kep.jpg").exists()
    # ...a "Kepek" nevű fájl viszont maga is rendezendő fájl (kiterjesztés
    # nélkül -> Egyeb), ezért sértetlenül az Egyeb mappába kerül.
    assert (tmp_path / "Egyeb" / "Kepek").read_bytes() == b"ez egy fajl, nem mappa"


def test_symlinked_category_folder_pointing_outside_is_not_used(tmp_path):
    kulso = tmp_path / "kulso"
    kulso.mkdir()
    rendezendo = tmp_path / "rendezendo"
    rendezendo.mkdir()
    try:
        (rendezendo / "Kepek").symlink_to(kulso, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Szimbolikus link létrehozása nem támogatott ebben a környezetben.")
    make_file(rendezendo, "kep.jpg", b"kep")

    result = organizer.organize_folder(rendezendo)

    assert len(result.errors) == 1
    assert list(kulso.iterdir()) == []  # a külső mappába semmi nem került
    assert (rendezendo / "kep.jpg").exists()


# --- Kihagyott fájlok -------------------------------------------------------------------
def test_hidden_and_system_files_are_skipped(tmp_path):
    make_file(tmp_path, ".rejtett.jpg")
    make_file(tmp_path, "desktop.ini")
    make_file(tmp_path, "Thumbs.db")
    make_file(tmp_path, "kep.jpg")

    result = organizer.organize_folder(tmp_path)

    assert [item.name for item in result.moved] == ["kep.jpg"]
    assert len(result.skipped) == 3
    assert (tmp_path / ".rejtett.jpg").exists()
    assert (tmp_path / "desktop.ini").exists()


def test_config_changes_are_respected(tmp_path, monkeypatch):
    """A kategóriák egyetlen helyen (config.py) módosíthatók."""
    monkeypatch.setitem(config.EXTENSION_TO_CATEGORY, ".heic", "Kepek")
    assert organizer.get_category("foto.HEIC") == "Kepek"


# --- Naplózás -----------------------------------------------------------------------------
def test_log_file_is_written_outside_the_organized_folder(tmp_path):
    rendezendo = tmp_path / "rendezendo"
    rendezendo.mkdir()
    naplo_mappa = tmp_path / "naplok"
    make_file(rendezendo, "kep.jpg")

    log_path = organizer.setup_logging(naplo_mappa)
    package_logger = logging.getLogger("smart_file_organizer")
    try:
        organizer.organize_folder(rendezendo)
        for handler in package_logger.handlers:
            handler.flush()
        log_text = log_path.read_text(encoding="utf-8")
    finally:
        # Takarítás: ne maradjon nyitott naplófájl a többi teszt alatt.
        for handler in list(package_logger.handlers):
            if isinstance(handler, logging.FileHandler):
                handler.close()
                package_logger.removeHandler(handler)

    assert "A rendezés kezdete" in log_text
    assert "Áthelyezve: kep.jpg" in log_text
    assert log_path.parent == naplo_mappa
    assert not any(p.suffix == ".log" for p in rendezendo.rglob("*"))
