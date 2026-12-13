"""stats.py – statisztikák és diagram.

FONTOS: a feladat statistics.py nevet javasolt, de ez a fájl szándékosan
"stats.py". A Python beépített könyvtárában is van egy "statistics" nevű
modul; ha a projektben is lenne ilyen nevű fájl, az "elfedhetné" a beépítettet,
és más könyvtárak (pl. matplotlib) importja furcsa hibákkal elromolhatna.

A statisztikák mindig a ténylegesen megvizsgált / áthelyezett fájlokból
készülnek, nincsenek benne előre megadott számok.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

import config
from organizer import FileInfo, MoveResult, ScanResult


# --- Adatszerkezetek ----------------------------------------------------------
@dataclass
class CategoryStats:
    """Egy kategória összesítése."""

    count: int = 0  # fájlok száma
    size: int = 0  # összméret bájtban


@dataclass
class Statistics:
    """A teljes statisztika."""

    total_files: int  # összes vizsgált fájl
    categories: dict[str, CategoryStats] = field(default_factory=dict)
    moved_count: int = 0  # sikeresen áthelyezett fájlok
    skipped_count: int = 0  # kihagyott fájlok
    error_count: int = 0  # hibás fájlok
    is_result: bool = False  # False: előnézet, True: elvégzett rendezés

    @property
    def total_size(self) -> int:
        """Az összes kategória összméretének összege bájtban."""
        return sum(category.size for category in self.categories.values())


# --- Méret formázása ------------------------------------------------------------
def format_size(size_bytes: int) -> str:
    """Ember által olvasható méret: pl. 512 B, 1,5 KB, 2,0 MB."""
    if size_bytes < 0:
        size_bytes = 0
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024**2:
        value, unit = size_bytes / 1024, "KB"
    elif size_bytes < 1024**3:
        value, unit = size_bytes / 1024**2, "MB"
    else:
        value, unit = size_bytes / 1024**3, "GB"
    return f"{value:.1f} {unit}".replace(".", ",")  # magyar tizedesvessző


# --- Statisztikák számítása -------------------------------------------------------
def _category_totals(files: list[FileInfo]) -> dict[str, CategoryStats]:
    """Kategóriánként összeszámolja a fájlokat és a méretüket."""
    totals: dict[str, CategoryStats] = {}
    for file_info in files:
        entry = totals.setdefault(file_info.category, CategoryStats())
        entry.count += 1
        entry.size += file_info.size

    # A config-beli sorrendben adjuk vissza (szebb a listában és a diagramon).
    ordered = {name: totals[name] for name in config.ALL_CATEGORIES if name in totals}
    for name, entry in totals.items():  # ha a config közben megváltozott
        ordered.setdefault(name, entry)
    return ordered


def preview_statistics(scan: ScanResult) -> Statistics:
    """Statisztika az előnézetből (még nem történt mozgatás)."""
    return Statistics(
        total_files=len(scan.files) + len(scan.skipped),
        categories=_category_totals(scan.files),
        skipped_count=len(scan.skipped),
        is_result=False,
    )


def result_statistics(result: MoveResult) -> Statistics:
    """Statisztika az elvégzett rendezésből.

    A kategóriánkénti adatok csak a TÉNYLEGESEN áthelyezett fájlokból állnak.
    """
    return Statistics(
        total_files=len(result.moved) + len(result.skipped) + len(result.errors),
        categories=_category_totals(result.moved),
        moved_count=len(result.moved),
        skipped_count=len(result.skipped),
        error_count=len(result.errors),
        is_result=True,
    )


def format_statistics_text(stats: Statistics) -> str:
    """A statisztika szöveges változata a felületen való megjelenítéshez."""
    lines = [
        f"Összes vizsgált fájl: {stats.total_files}",
        f"Összméret: {format_size(stats.total_size)}",
        "",
        "Kategóriánként:",
    ]
    if stats.categories:
        for name, entry in stats.categories.items():
            lines.append(f"  {name}: {entry.count} fájl, {format_size(entry.size)}")
    else:
        lines.append("  (nincs fájl)")

    lines.append("")
    if stats.is_result:
        lines.append(f"Sikeresen áthelyezve: {stats.moved_count}")
    lines.append(f"Kihagyott fájlok: {stats.skipped_count}")
    lines.append(f"Hibák: {stats.error_count}")
    return "\n".join(lines)


# --- Diagram ------------------------------------------------------------------------
def create_bar_chart(stats: Statistics, title: str = "Fájlok kategóriánként") -> Figure:
    """Két oszlopdiagramot készít: fájlszám és összméret kategóriánként.

    A Figure objektumot a pyplot nélkül hozzuk létre, így a diagram
    grafikus felület nélkül (pl. tesztekben) is előállítható, a tkinter
    ablakba pedig be lehet ágyazni.
    """
    figure = Figure(figsize=(9, 4.5), dpi=100)
    figure.suptitle(title)
    count_axes, size_axes = figure.subplots(1, 2)

    names = list(stats.categories)
    if not names:
        for axes in (count_axes, size_axes):
            axes.text(
                0.5, 0.5, "Nincs megjeleníthető adat",
                ha="center", va="center", transform=axes.transAxes,
            )
            axes.set_axis_off()
        return figure

    counts = [stats.categories[name].count for name in names]
    sizes_mb = [stats.categories[name].size / 1024**2 for name in names]

    count_bars = count_axes.bar(names, counts, color="#4C78A8")
    count_axes.set_title("Fájlok száma")
    count_axes.set_ylabel("db")
    count_axes.yaxis.set_major_locator(MaxNLocator(integer=True))
    count_axes.bar_label(count_bars)

    size_bars = size_axes.bar(names, sizes_mb, color="#F58518")
    size_axes.set_title("Összméret")
    size_axes.set_ylabel("MB")
    size_axes.bar_label(size_bars, fmt="%.2f")

    for axes in (count_axes, size_axes):
        axes.tick_params(axis="x", labelrotation=45)
        for label in axes.get_xticklabels():
            label.set_horizontalalignment("right")

    figure.tight_layout(rect=(0, 0, 1, 0.94))
    return figure


def save_figure(figure: Figure, path: str | Path) -> Path:
    """Elmenti a diagramot PNG képként; visszaadja a fájl útvonalát."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path)
    return output_path
