"""gui.py – a tkinter alapú grafikus felület.

A felület semmilyen fájlkezelési logikát nem tartalmaz: ezt az organizer.py
és a stats.py végzi. Itt csak a gombok, a lista és a feliratok vannak.

Hogyan nem fagy le a felület?
-----------------------------
A mappa vizsgálata és a fájlok mozgatása külön szálon (threading.Thread)
fut. A szál NEM nyúl a tkinter elemekhez (azt csak a fő szál teheti),
hanem az eredményt egy queue.Queue-ba teszi. A fő szál 100 ezredmásodpercenként
megnézi (root.after), érkezett-e eredmény, és csak ekkor frissíti a felületet.
"""

from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any, Callable

import config
import organizer
import stats

logger = logging.getLogger("smart_file_organizer.gui")

MAX_LISTED_ITEMS = 30  # ennyi kihagyott elemet/hibát listázunk ki részletesen


class OrganizerApp:
    """A fő ablak és az eseménykezelők."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.folder: Path | None = None
        self.scan: organizer.ScanResult | None = None
        self.current_stats: stats.Statistics | None = None
        self.current_stats_title = ""
        self.is_busy = False
        self.result_queue: queue.Queue[tuple[str, Any]] = queue.Queue()

        self.folder_var = tk.StringVar(value="Még nincs mappa kiválasztva.")
        self.info_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="Válassz egy mappát a kezdéshez.")

        root.title(config.APP_NAME)
        root.geometry("980x800")
        root.minsize(820, 640)
        self._build_widgets()
        self._update_buttons()

    # --- Felület felépítése -------------------------------------------------
    def _build_widgets(self) -> None:
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        ttk.Label(main, text=config.APP_NAME, font=("TkDefaultFont", 18, "bold")).pack(anchor=tk.W)
        ttk.Label(
            main,
            text="Fájlok rendezése típus szerint – előnézettel és megerősítéssel.",
        ).pack(anchor=tk.W, pady=(0, 10))

        # Mappaválasztó sor
        folder_row = ttk.Frame(main)
        folder_row.pack(fill=tk.X)
        self.choose_button = ttk.Button(
            folder_row, text="Mappa kiválasztása…", command=self.choose_folder
        )
        self.choose_button.pack(side=tk.LEFT)
        self.refresh_button = ttk.Button(
            folder_row, text="Előnézet frissítése", command=self.refresh_preview
        )
        self.refresh_button.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Label(main, textvariable=self.folder_var, wraplength=900).pack(
            anchor=tk.W, pady=(6, 6)
        )

        # Fájllista (Treeview)
        list_frame = ttk.Frame(main)
        list_frame.pack(fill=tk.BOTH, expand=True)
        columns = ("name", "category", "size", "target")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=8)
        headings = {
            "name": ("Fájlnév", 330),
            "category": ("Kategória", 120),
            "size": ("Méret", 90),
            "target": ("Tervezett célmappa", 200),
        }
        for column, (title, width) in headings.items():
            self.tree.heading(column, text=title)
            self.tree.column(
                column, width=width, anchor=tk.E if column == "size" else tk.W
            )
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Label(main, textvariable=self.info_var).pack(anchor=tk.W, pady=(4, 6))

        # Műveleti gombok és folyamatjelző
        action_row = ttk.Frame(main)
        action_row.pack(fill=tk.X)
        self.organize_button = ttk.Button(
            action_row, text="Rendezés indítása", command=self.start_organizing
        )
        self.organize_button.pack(side=tk.LEFT)
        self.chart_button = ttk.Button(
            action_row, text="Diagram megjelenítése", command=self.show_chart
        )
        self.chart_button.pack(side=tk.LEFT, padx=(8, 0))
        # A folyamatjelző csak munka közben látszik (lásd _run_in_background).
        self.progress = ttk.Progressbar(action_row, mode="indeterminate", length=180)

        # Statisztikák és eredmény egymás mellett
        bottom = ttk.Frame(main)
        bottom.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        bottom.columnconfigure(0, weight=1)
        bottom.columnconfigure(1, weight=1)
        bottom.rowconfigure(0, weight=1)

        stats_box = ttk.LabelFrame(bottom, text="Statisztikák", padding=4)
        stats_box.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        self.stats_text = ScrolledText(stats_box, height=14, width=40, state=tk.DISABLED)
        self.stats_text.pack(fill=tk.BOTH, expand=True)

        result_box = ttk.LabelFrame(bottom, text="Eredmény és üzenetek", padding=4)
        result_box.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        self.result_text = ScrolledText(result_box, height=14, width=40, state=tk.DISABLED)
        self.result_text.tag_configure("error", foreground="#B00020")
        self.result_text.pack(fill=tk.BOTH, expand=True)

        # Állapotsor
        self.status_label = ttk.Label(main, textvariable=self.status_var)
        self.status_label.pack(anchor=tk.W, pady=(6, 0))

    # --- Segédfüggvények a felülethez --------------------------------------------
    def _update_buttons(self) -> None:
        """A gombok engedélyezése/tiltása az aktuális állapot szerint."""
        idle = not self.is_busy
        has_files = self.scan is not None and len(self.scan.files) > 0
        has_chart_data = self.current_stats is not None and bool(self.current_stats.categories)

        self._set_state(self.choose_button, idle)
        self._set_state(self.refresh_button, idle and self.folder is not None)
        # A rendezés csak akkor indítható, ha van mappa ÉS van előnézet fájlokkal.
        self._set_state(self.organize_button, idle and has_files)
        self._set_state(self.chart_button, idle and has_chart_data)

    @staticmethod
    def _set_state(button: ttk.Button, enabled: bool) -> None:
        button.configure(state=tk.NORMAL if enabled else tk.DISABLED)

    @staticmethod
    def _set_text(widget: ScrolledText, text: str, error_lines: list[str] | None = None) -> None:
        """Egy csak olvasható szövegmező tartalmát cseréli le."""
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, text)
        for line in error_lines or []:
            widget.insert(tk.END, "\n" + line, "error")
        widget.configure(state=tk.DISABLED)

    def show_error(self, message: str) -> None:
        """A hibát a felületen is megjeleníti (nem csak a terminálon)."""
        logger.error("Felületen megjelenített hiba: %s", message)
        self.status_var.set("Hiba: " + message)
        self._set_text(self.result_text, "", error_lines=["HIBA: " + message])
        messagebox.showerror("Hiba", message)

    def _clear_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())

    def _show_stats(self, statistics: stats.Statistics, title: str) -> None:
        self.current_stats = statistics
        self.current_stats_title = title
        self._set_text(
            self.stats_text, title + "\n\n" + stats.format_statistics_text(statistics)
        )

    # --- Háttérszálon futó műveletek ------------------------------------------------
    def _run_in_background(
        self,
        work: Callable[[], Any],
        on_success: Callable[[Any], None],
        status_text: str,
    ) -> None:
        """A work() függvényt külön szálon futtatja, majd a fő szálon hívja
        az on_success(eredmény) függvényt."""
        self.is_busy = True
        self.status_var.set(status_text)
        self.progress.pack(side=tk.RIGHT)
        self.progress.start(12)
        self._update_buttons()

        def worker() -> None:
            # Ez a függvény a MELLÉKSZÁLON fut: tkinter elemhez itt nem nyúlunk!
            try:
                self.result_queue.put(("ok", work()))
            except Exception as error:  # noqa: BLE001 – minden hibát megmutatunk
                logger.exception("Hiba a háttérműveletben")
                self.result_queue.put(("error", error))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, lambda: self._poll_queue(on_success))

    def _poll_queue(self, on_success: Callable[[Any], None]) -> None:
        """A fő szálon megnézi, megérkezett-e a háttérszál eredménye."""
        try:
            kind, payload = self.result_queue.get_nowait()
        except queue.Empty:
            self.root.after(100, lambda: self._poll_queue(on_success))
            return

        self.is_busy = False
        self.progress.stop()
        self.progress.pack_forget()
        if kind == "error":
            self._update_buttons()
            self.show_error(organizer.describe_error(payload))
            return
        on_success(payload)
        self._update_buttons()

    # --- Gombok eseménykezelői -------------------------------------------------------
    def choose_folder(self) -> None:
        """Mappaválasztó ablak megnyitása."""
        start = str(self.folder) if self.folder else str(Path.home())
        selected = filedialog.askdirectory(
            title="Válaszd ki a rendezendő mappát", initialdir=start, mustexist=True
        )
        if not selected:  # a felhasználó a Mégse gombra kattintott
            return
        try:
            folder = organizer.validate_folder(selected)
        except organizer.FolderError as error:
            self.show_error(str(error))
            return

        self.folder = folder
        self.scan = None
        self.folder_var.set(f"Kiválasztott mappa: {folder}")
        self._clear_tree()
        self._set_text(self.result_text, "")
        self.refresh_preview()

    def refresh_preview(self, status_after: str | None = None) -> None:
        """Új előnézetet készít. Ez NEM mozgat és nem hoz létre semmit.

        Ha a status_after meg van adva (a rendezés utáni újraellenőrzésnél),
        akkor az előnézet csak a fájllistát frissíti: az állapotsor ezt a
        szöveget kapja, a statisztika és az eredmény mező pedig érintetlen marad.
        """
        if self.is_busy:
            return
        if self.folder is None:
            self.show_error("Először válassz egy mappát!")
            return
        folder = self.folder
        self._run_in_background(
            work=lambda: organizer.scan_folder(folder),
            on_success=lambda scan: self._on_preview_ready(scan, status_after),
            status_text="Előnézet készítése…",
        )

    def _on_preview_ready(self, scan: organizer.ScanResult, status_after: str | None) -> None:
        self.scan = scan
        self._clear_tree()
        for item in scan.files:
            self.tree.insert(
                "",
                tk.END,
                values=(
                    item.name,
                    item.category,
                    stats.format_size(item.size),
                    item.category + "/",
                ),
            )

        if scan.files:
            self.info_var.set(
                f"{len(scan.files)} fájl rendezhető. "
                f"Érintetlenül hagyott alkönyvtárak: {scan.subfolder_count}. "
                f"Kihagyott fájlok: {len(scan.skipped)}."
            )
        else:
            self.info_var.set(
                f"Nincs rendezhető fájl a mappában. "
                f"(Alkönyvtárak: {scan.subfolder_count}, kihagyott fájlok: {len(scan.skipped)}.)"
            )

        if status_after is not None:
            # Rendezés utáni újraellenőrzés: az eredmény-statisztikát és az
            # eredménymezőt nem írjuk felül.
            self.status_var.set(status_after)
        else:
            if scan.files:
                self.status_var.set("Az előnézet kész. A rendezés még nem történt meg.")
            else:
                self.status_var.set("Nincs mit rendezni ebben a mappában.")
            self._show_stats(stats.preview_statistics(scan), "Előnézet (még nem történt mozgatás)")
            lines = ["Az előnézet nem módosította a fájlokat."]
            for skipped in scan.skipped[:MAX_LISTED_ITEMS]:
                lines.append(f"Kihagyva: {skipped.name} ({skipped.reason})")
            if len(scan.skipped) > MAX_LISTED_ITEMS:
                lines.append(f"… és még {len(scan.skipped) - MAX_LISTED_ITEMS} kihagyott elem.")
            self._set_text(self.result_text, "\n".join(lines))

    def start_organizing(self) -> None:
        """A Rendezés indítása gomb: megerősítés, majd rendezés háttérszálon."""
        if self.is_busy:
            return
        if self.scan is None or not self.scan.files:
            messagebox.showinfo("Nincs mit rendezni", "Előbb készíts előnézetet rendezhető fájlokkal.")
            return

        scan = self.scan
        question = (
            f"{len(scan.files)} fájl kerül áthelyezésre kategóriamappákba a következő mappán belül:\n\n"
            f"{scan.folder}\n\n"
            "A program nem ír felül és nem töröl fájlt, az alkönyvtárakat nem érinti.\n\n"
            "Elindítható a rendezés?"
        )
        confirmed = messagebox.askyesno(
            "Rendezés megerősítése", question, default=messagebox.NO
        )
        if not confirmed:
            self.status_var.set("A rendezést megszakítottad, semmi nem változott.")
            return

        self._run_in_background(
            work=lambda: organizer.organize_files(scan),
            on_success=self._on_organizing_done,
            status_text="Rendezés folyamatban…",
        )

    def _on_organizing_done(self, result: organizer.MoveResult) -> None:
        statistics = stats.result_statistics(result)
        self._show_stats(statistics, "A rendezés eredménye")

        summary = (
            "A rendezés befejeződött.\n"
            f"Sikeresen áthelyezett fájlok: {len(result.moved)}\n"
            f"Ütközés miatt átnevezett fájlok: {result.renamed_count}\n"
            f"Kihagyott fájlok: {len(result.skipped)}\n"
            f"Hibák: {len(result.errors)}"
        )
        error_lines = [
            f"HIBA – {error.name}: {error.message}"
            for error in result.errors[:MAX_LISTED_ITEMS]
        ]
        if len(result.errors) > MAX_LISTED_ITEMS:
            error_lines.append(f"… és még {len(result.errors) - MAX_LISTED_ITEMS} hiba.")
        self._set_text(self.result_text, summary, error_lines)
        final_status = (
            f"Kész: {len(result.moved)} áthelyezve, {len(result.skipped)} kihagyva, "
            f"{len(result.errors)} hiba."
        )
        self.status_var.set(final_status)

        # A régi előnézet már nem érvényes.
        self.scan = None
        self._clear_tree()
        self._update_buttons()

        if result.errors:
            messagebox.showwarning(
                "Rendezés hibákkal",
                f"{len(result.moved)} fájl áthelyezve, de {len(result.errors)} fájlnál hiba történt.\n"
                "A részleteket az „Eredmény és üzenetek” mezőben találod.",
            )
        else:
            messagebox.showinfo(
                "Rendezés kész", f"{len(result.moved)} fájl sikeresen áthelyezve."
            )

        # Újra megnézzük a mappát (pl. a hibás fájlok még ott lehetnek),
        # de az eredmény-statisztikát nem írjuk felül.
        if self.folder is not None:
            self.refresh_preview(status_after=final_status)

    def show_chart(self) -> None:
        """A statisztika diagramját megjeleníti új ablakban és PNG-be menti."""
        if self.current_stats is None or not self.current_stats.categories:
            messagebox.showinfo("Nincs adat", "Még nincs megjeleníthető statisztika.")
            return

        try:
            # Csak itt importáljuk: így a program a diagram nélkül is elindul.
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except ImportError:
            self.show_error("A diagram megjelenítéséhez telepíteni kell a matplotlib csomagot.")
            return

        figure = stats.create_bar_chart(self.current_stats, self.current_stats_title)
        file_name = datetime.now().strftime("diagram_%Y%m%d_%H%M%S.png")
        saved_text = ""
        try:
            saved_path = stats.save_figure(figure, config.RESULTS_DIR / file_name)
            saved_text = f"A diagram elmentve: {saved_path}"
        except OSError as error:
            saved_text = f"A diagramot nem sikerült elmenteni: {error}"

        window = tk.Toplevel(self.root)
        window.title("Diagram")
        canvas = FigureCanvasTkAgg(figure, master=window)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        ttk.Label(window, text=saved_text, wraplength=860).pack(anchor=tk.W, padx=8, pady=6)
        window.figure_canvas = canvas  # hivatkozás, hogy ne törlődjön idő előtt
        self.status_var.set(saved_text)
