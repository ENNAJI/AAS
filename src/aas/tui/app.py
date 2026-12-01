# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Application Textual : feuille de style, catalogue des revues, thème mémorisé."""

from __future__ import annotations

from pathlib import Path

from textual import work
from textual.app import App
from textual.binding import Binding

from .. import exercises, journals
from ..config import load_config, save_config
from ..providers import Provider
from .article import DocumentScreen
from .historique import HistoryScreen


class AasApp(App):
    TITLE = "AAS — Analyse d'Article Scientifique"
    CSS = """
    .credit { height: 1; width: 100%; text-align: right; padding: 0 2;
              color: $text-muted; background: $boost; text-style: italic; }
    #box { width: 100; max-height: 100%; margin: 1 2; padding: 1 2; border: round $accent; }
    #box > * { margin-bottom: 1; }
    #info { border: round $primary; padding: 0 1; }
    #keybox { height: auto; }
    #model_select { width: 60; }
    .buttons { height: auto; }
    .buttons Button { margin-right: 2; }
    #left { width: 45%; padding: 0 1; }
    #tabs { width: 1fr; }
    #right { padding: 0 1; }
    #content { height: 1fr; }
    #right > Label, #review > Label { margin-top: 1; text-style: bold; }
    #review { padding: 0 1; }
    #review Select { width: 70; }
    #review Input { width: 70; }
    #rv-auto { height: auto; }
    #reco, #exo { padding: 0 1; }
    #exo > Label { margin-top: 1; text-style: bold; }
    #ex-info, #ex-result { border: round $primary; padding: 0 1; height: auto; }
    #hist { padding: 1 2; }
    #hist-list { height: 1fr; border: round $accent; }
    #hist-detail { border: round $primary; padding: 0 1; height: auto; min-height: 5; }
    #rc-bilan { border: round $primary; padding: 0 1; height: auto; }
    #rv-journals { height: 14; width: 100%; border: round $accent; }
    #rv-journal, #rv-rules { border: round $primary; padding: 0 1; margin-top: 1; }
    #preview { border: round $accent; padding: 0 1; height: auto; }
    #steps { width: 45; padding: 1; }
    #steps Static { margin-bottom: 1; }
    #log { border: round $accent; height: 1fr; }
    #live-box { border: round $primary; height: 1fr; padding: 0 1; }
    #live-title { margin-top: 1; }
    #files { width: 36; }
    #viewer { padding: 0 2; }
    SelectionList { height: auto; max-height: 12; width: 100%; }
    """
    BINDINGS = [Binding("ctrl+q", "quit", "Quitter")]

    def __init__(self, provider_name: str | None = None, start: Path | None = None) -> None:
        super().__init__()
        self.cfg = load_config()
        self.provider_name = provider_name or self.cfg["provider"]
        self.provider: Provider | None = None
        self.start_dir = start or Path.cwd()
        self.catalogue = journals.Catalogue()
        self.catalogue_status = "Catalogue des revues : chargement…"
        self.exercise: exercises.Exercise | None = None

    def on_mount(self) -> None:
        if self.cfg.get("theme") in self.available_themes:
            self.theme = self.cfg["theme"]
        self.theme_changed_signal.subscribe(self, self._theme_changed)
        self.push_screen(HistoryScreen())
        self.load_catalogue()

    def _theme_changed(self, theme) -> None:
        if self.cfg.get("theme") != theme.name:  # thème choisi dans la palette : gardé pour la prochaine fois
            self.cfg["theme"] = theme.name
            save_config(self.cfg)

    @work(thread=True, group="catalogue")
    def load_catalogue(self) -> None:
        """Charge le catalogue en cache, puis le met à jour depuis OpenAlex (à chaque lancement, selon le budget)."""
        def status(msg: str) -> None:
            self.catalogue_status = msg
            self.call_from_thread(self._catalogue_changed)

        cat = journals.Catalogue.load()
        sjr = journals.find_scimago()
        if sjr:
            cat.merge_scimago(sjr)
        self.catalogue = cat
        base = (f"Catalogue : {len(cat.journals)} revues (mise à jour du {cat.updated})" if cat.journals
                else "Catalogue vide")
        base += f" · SJR : {cat.sjr_source}" if cat.sjr_source else " · SJR : non importé"
        status(base + " · mise à jour en cours…")
        try:
            new = journals.update(self.cfg, cat, lambda m: status(f"{base} · {m}"))
        except Exception as e:
            status(f"{base} · mise à jour impossible ({type(e).__name__})")
            return
        if new is None:
            return
        if sjr:
            new.merge_scimago(sjr)
        self.catalogue = new
        status(f"Catalogue : {len(new.journals)} revues, à jour ({new.updated})"
               + (f" · SJR : {new.sjr_source}" if new.sjr_source else " · SJR : non importé"))

    def _catalogue_changed(self) -> None:
        for scr in self.screen_stack:
            if isinstance(scr, DocumentScreen) and scr.is_mounted:
                scr.fill_catalogue()


def run_tui(provider: str | None = None, start: Path | None = None) -> None:
    AasApp(provider, start).run()
