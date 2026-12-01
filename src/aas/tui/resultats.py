# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Écran 4 : consultation des documents produits."""

from __future__ import annotations

from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import (
    Footer,
    Header,
    Markdown,
    OptionList,
    Static,
)
from textual.widgets.option_list import Option

from .. import CREDIT, exercises
from .commun import doc_label, open_folder


class ResultsScreen(Screen):
    """Étape 3 : consultation des documents générés."""

    BINDINGS = [Binding("escape", "app.pop_screen", "Retour"),
                Binding("o", "open_folder", "Ouvrir le dossier"),
                Binding("n", "new", "Nouvelle analyse")]

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.folder = folder

    def compose(self) -> ComposeResult:
        if (self.folder / "exercice.json").exists():  # exercice complet : documents de chaque activité
            files = []
            for act in exercises.ACTIVITIES:
                d = self.folder / act
                files += [p for p in [d / f"{act}.md"] if p.exists()] + sorted(d.glob("[0-9][0-9]_*.md"))
        else:
            files = sorted(self.folder.glob("[0-9][0-9]_*.md"))
            files += [f for f in self.folder.glob("*.md") if f.stem in exercises.ACTIVITIES + ["rapport_complet"]]
        yield Header()
        yield Static(CREDIT, classes="credit")
        with Horizontal():
            yield OptionList(*[Option(f"{f.parent.name} › {doc_label(f.stem)}"
                                      if f.parent != self.folder else doc_label(f.stem), id=str(f))
                               for f in files], id="files")
            with VerticalScroll(id="viewer"):
                yield Markdown("Choisir un document à gauche.")
        yield Footer()

    @on(OptionList.OptionHighlighted)
    def _show(self, event: OptionList.OptionHighlighted) -> None:
        self.query_one(Markdown).update(Path(event.option.id).read_text(encoding="utf-8"))
        self.query_one("#viewer").scroll_home(animate=False)

    def action_open_folder(self) -> None:
        open_folder(self.folder)

    def action_new(self) -> None:
        from .article import DocumentScreen  # import local : article importe déjà ce module (cycle)

        while not isinstance(self.app.screen, DocumentScreen) and len(self.app.screen_stack) > 2:
            self.app.pop_screen()  # retour à l'écran de l'article
