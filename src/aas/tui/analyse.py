# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Écran 3 : déroulement de l'analyse (étapes, progression, journal, aperçu en direct)."""

from __future__ import annotations

import time
from pathlib import Path

from rich.markup import escape
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Label,
    Markdown,
    ProgressBar,
    RichLog,
    Static,
)

from .. import CREDIT
from ..config import output_dir
from ..documents import ArticleDocument
from ..pipeline import ALL_STEPS, Analysis, Event, Options
from .commun import ICONS
from .resultats import ResultsScreen


class RunScreen(Screen):
    """Étape 2 : déroulement de l'analyse."""

    BINDINGS = [Binding("escape", "cancel", "Interrompre")]

    def __init__(self, doc: ArticleDocument, opts: Options, out_dir: Path | None = None,
                 review_dir: Path | None = None, report_name: str = "rapport_complet") -> None:
        super().__init__()
        self.doc, self.opts, self.out_dir = doc, opts, out_dir
        self.review_dir, self.report_name = review_dir, report_name
        self.analysis: Analysis | None = None
        # unités de progression : une par étape, une par appel pour la review (reviewers + éditeur)
        self.units = {sid: 1 for sid in opts.steps}
        if "review" in self.units:
            self.units["review"] = (opts.review.reviewers if opts.review else 2) + 1
        self.used: dict[str, int] = {}
        self.hinted = False  # indication de durée des appels : une seule fois
        self.current: tuple[str, str, float] | None = None  # (étape, titre, début)
        self.detail = ""

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(CREDIT, classes="credit")
        with Horizontal():
            with Vertical(id="steps"):
                yield Label(f"[b]3. Analyse de {self.doc.path.name}[/b]")
                for sid, _, title in ALL_STEPS:
                    if sid in self.opts.steps:
                        yield Static(f"{ICONS['wait']} {title}", id=f"s-{sid}")
                yield ProgressBar(total=sum(self.units.values()), show_eta=False, id="progress")
                yield Button("Voir les documents ▶", id="results", variant="primary", disabled=True)
            with Vertical(id="run-right"):
                yield RichLog(markup=True, wrap=True, id="log")
                yield Label("[b]Dernier document produit[/b] [dim](aperçu en direct)[/]", id="live-title")
                with VerticalScroll(id="live-box"):
                    yield Markdown("[dim]Le premier document s'affichera ici dès qu'il sera produit.[/]", id="live")
        yield Footer()

    def show_live(self, message: str) -> None:
        """Affiche le document que l'étape vient de produire (chemin en tête du message « done »)."""
        path = Path(message.split(" (repris")[0])
        if path.suffix == ".md" and path.exists():
            self.query_one("#live", Markdown).update(path.read_text(encoding="utf-8")[:30_000])
            self.query_one("#live-box").scroll_home(animate=False)

    def on_mount(self) -> None:
        self.analysis = Analysis(self.doc, self.app.provider, self.app.cfg, self.opts,
                                 output_dir(self.app.cfg),
                                 on_event=lambda e: self.app.call_from_thread(self.handle, e), out_dir=self.out_dir,
                                 review_dir=self.review_dir, report_name=self.report_name)
        self.query_one(RichLog).write(f"IA : {self.app.provider.label} — sortie : {self.analysis.out}")
        self.set_interval(1, self._tick)
        self.execute()

    def _tick(self) -> None:
        """Chronomètre de l'étape en cours : un appel à l'IA dure souvent plusieurs minutes."""
        if self.current:
            sid, title, t0 = self.current
            m, sec = divmod(int(time.monotonic() - t0), 60)
            extra = f"\n   [dim]{escape(self.detail)}[/]" if self.detail else ""
            self.query_one(f"#s-{sid}", Static).update(f"{ICONS['run']} [b]{title}[/b] — {m} min {sec:02d} s{extra}")

    def _advance(self, sid: str, n: int | None = None) -> None:
        left = self.units.get(sid, 1) - self.used.get(sid, 0)
        n = left if n is None else min(n, left)
        if n > 0:
            self.used[sid] = self.used.get(sid, 0) + n
            self.query_one(ProgressBar).advance(n)

    @work(thread=True, exclusive=True)
    def execute(self) -> None:
        self.analysis.run()

    def _title(self, sid: str) -> str:
        return next(t for s, _, t in ALL_STEPS if s == sid)

    def handle(self, e: Event) -> None:
        log = self.query_one(RichLog)
        if e.kind == "start":
            self.current, self.detail = (e.step, e.message, time.monotonic()), ""
            self._tick()
            hint = "" if self.hinted else " [dim](un appel à l'IA dure souvent 1 à 3 minutes)[/]"
            self.hinted = True
            log.write(f"[cyan]▶ {e.message}[/]{hint}")
        elif e.kind in ("done", "error"):
            elapsed = f" ({int(time.monotonic() - self.current[2])} s)" if self.current else ""
            self.current = None
            icon = f"[green]{ICONS['done']}[/]" if e.kind == "done" else f"[red]{ICONS['error']}[/]"
            self.query_one(f"#s-{e.step}", Static).update(f"{icon} {self._title(e.step)}{elapsed}")
            self._advance(e.step)
            log.write(f"[green]✔ {Path(e.message).name}[/]{elapsed}" if e.kind == "done"
                      else f"[red]✖ {self._title(e.step)} : {e.message}[/]")
            if e.kind == "done":
                self.show_live(e.message)
        elif e.kind == "advance":  # un appel terminé à l'intérieur d'une étape (review : un reviewer)
            self._advance(e.step, 1)
            log.write(f"  [green]✔[/] {e.message}")
        elif e.kind == "log":
            self.detail = e.message
            self._tick()
            log.write(f"  {e.message}")
        elif e.kind == "finished":
            log.write(f"[b green]Terminé.[/] Documents dans {e.message}")
            if set(self.opts.steps) & {"review", "recommandations"}:
                log.write("[b]Bilan et recommandations : onglet « Recommandations » (Échap pour revenir).[/]")
            self.query_one("#results", Button).disabled = False

    def action_cancel(self) -> None:
        if self.analysis and not self.query_one("#results", Button).disabled:
            self.app.pop_screen()
            return
        if self.analysis:
            self.analysis.cancelled = True
            self.query_one(RichLog).write("[yellow]Interruption demandée : fin de l'étape en cours…[/]")

    @on(Button.Pressed, "#results")
    def _results(self) -> None:
        self.app.push_screen(ResultsScreen(self.analysis.out))
