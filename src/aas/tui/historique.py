# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Écran d'accueil : historique des exercices, reprise ou nouvel exercice."""

from __future__ import annotations

from pathlib import Path

from rich.markup import escape
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Label,
    OptionList,
    Static,
)
from textual.widgets.option_list import Option

from .. import CREDIT, exercises
from .commun import open_folder
from .connexion import ProviderScreen


class HistoryScreen(Screen):
    """Démarrage : historique des exercices ; reprendre un exercice ou en ouvrir un nouveau."""

    BINDINGS = [Binding("n", "new", "Nouvel exercice"), Binding("enter", "resume", "Continuer"),
                Binding("o", "open", "Ouvrir le dossier")]

    def compose(self) -> ComposeResult:
        root = exercises.root_dir(self.app.cfg)
        self.items = exercises.list_all(root)
        yield Header()
        yield Static(CREDIT, classes="credit")
        with Vertical(id="hist"):
            yield Label("[b]Historique des exercices[/b]")
            yield Static(f"Dossier : {escape(str(root))} — {len(self.items)} exercice(s). "
                         "✔ = activité réalisée (Structure, Contenu, Analyse, Review, Recommandation).", id="hist-info")
            yield OptionList(*[Option(escape(e.summary()), id=str(e.path)) for e in self.items], id="hist-list")
            yield Static("", id="hist-detail")
            with Horizontal(classes="buttons"):
                yield Button("Nouvel exercice ▶", id="hist-new", variant="primary")
                yield Button("Continuer l'exercice sélectionné ▶", id="hist-resume", disabled=not self.items)
                yield Button("Ouvrir le dossier", id="hist-open", disabled=not self.items)
        yield Footer()

    def selected(self) -> exercises.Exercise | None:
        ol = self.query_one("#hist-list", OptionList)
        if ol.highlighted is None:
            return None
        return exercises.Exercise(Path(ol.get_option_at_index(ol.highlighted).id))

    @on(OptionList.OptionHighlighted, "#hist-list")
    def _detail(self) -> None:
        ex = self.selected()
        if ex is None:
            return
        m = ex.meta
        rc = m.get("review") or {}
        lines = [f"[b]{escape(ex.name)}[/b] — article : {escape(m.get('article', '?'))}",
                 f"Titre : {escape(m.get('titre', '—'))}",
                 f"Créé le {m.get('cree', '')[:16].replace('T', ' ')} · modifié le "
                 f"{m.get('modifie', '')[:16].replace('T', ' ')} · dernière activité : {m.get('derniere_activite', '—')}"]
        if rc.get("revue"):
            lines.append(f"Revue cible : {escape(rc['revue'].split(' — ')[0])}")
        if m.get("domaine"):
            lines.append(f"Domaine : {escape(m['domaine'].get('discipline', ''))} › "
                         f"{escape(m['domaine'].get('sous_discipline', ''))}")
        self.query_one("#hist-detail", Static).update("\n".join(lines))

    @on(OptionList.OptionSelected, "#hist-list")
    @on(Button.Pressed, "#hist-resume")
    def action_resume(self) -> None:
        ex = self.selected()
        if ex is None:
            return
        self.app.exercise = ex
        self.app.push_screen(ProviderScreen())

    @on(Button.Pressed, "#hist-new")
    def action_new(self) -> None:
        self.app.exercise = None  # créé au choix de l'article
        self.app.push_screen(ProviderScreen())

    @on(Button.Pressed, "#hist-open")
    def action_open(self) -> None:
        ex = self.selected()
        if ex is not None:
            open_folder(ex.path)

    def on_screen_resume(self) -> None:
        self.app.exercise = None
        ol = self.query_one("#hist-list", OptionList)
        self.items = exercises.list_all(exercises.root_dir(self.app.cfg))
        ol.clear_options()
        ol.add_options([Option(escape(e.summary()), id=str(e.path)) for e in self.items])
        self.query_one("#hist-resume", Button).disabled = not self.items
        self.query_one("#hist-open", Button).disabled = not self.items
