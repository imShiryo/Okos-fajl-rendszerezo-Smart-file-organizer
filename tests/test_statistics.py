"""Automatikus tesztek a stats.py modulhoz (statisztikák és diagram).

A tesztek ideiglenes mappában dolgoznak, grafikus felület nem kell.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from matplotlib.figure import Figure

import organizer
import stats


def make_file(folder: Path, name: str, size: int) -> Path:
    path = folder / name
    path.write_bytes(b"x" * size)
    return path


@pytest.fixture
def sample_folder(tmp_path: Path) -> Path:
    """Ismert méretű fájlokkal teli mappa."""
    make_file(tmp_path, "a.jpg", 1000)
    make_file(tmp_path, "b.PNG", 500)
    make_file(tmp_path, "c.pdf", 2048)
    make_file(tmp_path, "d.xyz", 10)
    make_file(tmp_path, ".rejtett", 1)  # kihagyott fájl
    (tmp_path / "Almappa").mkdir()  # alkönyvtár: nem fájl, nem számít bele
    return tmp_path


# --- 13. A statisztikák helyessége -------------------------------------------------
def test_preview_statistics_are_correct(sample_folder):  # 13. teszt
    scan = organizer.scan_folder(sample_folder)
    result = stats.preview_statistics(scan)

    assert result.is_result is False
    assert result.total_files == 5  # 4 mozgatható + 1 kihagyott
    assert result.skipped_count == 1
    assert result.moved_count == 0
    assert result.categories["Kepek"].count == 2
    assert result.categories["Kepek"].size == 1500
    assert result.categories["Dokumentumok"].count == 1
    assert result.categories["Dokumentumok"].size == 2048
    assert result.categories["Egyeb"].count == 1
    assert result.total_size == 1500 + 2048 + 10
    assert "Videok" not in result.categories  # üres kategória nem szerepel


def test_result_statistics_are_correct(sample_folder):  # 13. teszt
    move_result = organizer.organize_folder(sample_folder)
    result = stats.result_statistics(move_result)

    assert result.is_result is True
    assert result.total_files == 5
    assert result.moved_count == 4
    assert result.skipped_count == 1
    assert result.error_count == 0
    assert result.categories["Kepek"].count == 2
    assert result.categories["Kepek"].size == 1500
    assert result.total_size == 3558


def test_result_statistics_count_only_really_moved_files(sample_folder):
    scan = organizer.scan_folder(sample_folder)
    (sample_folder / "c.pdf").unlink()  # eltűnik az előnézet után
    move_result = organizer.organize_files(scan)
    result = stats.result_statistics(move_result)

    assert result.moved_count == 3
    assert result.error_count == 1
    assert "Dokumentumok" not in result.categories  # a hibás fájl nem számít bele
    assert result.total_files == 5


def test_statistics_of_empty_folder(tmp_path):
    result = stats.preview_statistics(organizer.scan_folder(tmp_path))
    assert result.total_files == 0
    assert result.categories == {}
    assert result.total_size == 0


def test_categories_follow_config_order(sample_folder):
    scan = organizer.scan_folder(sample_folder)
    names = list(stats.preview_statistics(scan).categories)
    assert names == ["Kepek", "Dokumentumok", "Egyeb"]


# --- Méretformázás -----------------------------------------------------------------------
@pytest.mark.parametrize(
    "size, expected",
    [
        (0, "0 B"),
        (512, "512 B"),
        (1024, "1,0 KB"),
        (1536, "1,5 KB"),
        (1024**2, "1,0 MB"),
        (int(2.5 * 1024**2), "2,5 MB"),
        (3 * 1024**3, "3,0 GB"),
    ],
)
def test_format_size(size, expected):
    assert stats.format_size(size) == expected


def test_statistics_text_contains_the_numbers(sample_folder):
    move_result = organizer.organize_folder(sample_folder)
    text = stats.format_statistics_text(stats.result_statistics(move_result))

    assert "Összes vizsgált fájl: 5" in text
    assert "Kepek: 2 fájl" in text
    assert "Sikeresen áthelyezve: 4" in text
    assert "Kihagyott fájlok: 1" in text
    assert "Hibák: 0" in text


def test_preview_text_has_no_moved_line(sample_folder):
    text = stats.format_statistics_text(
        stats.preview_statistics(organizer.scan_folder(sample_folder))
    )
    assert "Sikeresen áthelyezve" not in text


# --- Diagram ---------------------------------------------------------------------------------
def test_chart_uses_the_real_data(sample_folder):
    scan = organizer.scan_folder(sample_folder)
    figure = stats.create_bar_chart(stats.preview_statistics(scan))

    assert isinstance(figure, Figure)
    count_axes, size_axes = figure.axes
    heights = [bar.get_height() for bar in count_axes.patches]
    assert heights == [2, 1, 1]  # Kepek, Dokumentumok, Egyeb
    size_heights = [bar.get_height() for bar in size_axes.patches]
    assert size_heights[0] == pytest.approx(1500 / 1024**2)


def test_chart_for_empty_statistics_does_not_fail(tmp_path):
    figure = stats.create_bar_chart(stats.preview_statistics(organizer.scan_folder(tmp_path)))
    assert len(figure.axes) == 2


def test_chart_can_be_saved_as_png(sample_folder, tmp_path):
    scan = organizer.scan_folder(sample_folder)
    figure = stats.create_bar_chart(stats.preview_statistics(scan))
    output = tmp_path / "eredmenyek" / "diagram.png"

    saved = stats.save_figure(figure, output)

    assert saved == output
    assert output.read_bytes().startswith(b"\x89PNG")
