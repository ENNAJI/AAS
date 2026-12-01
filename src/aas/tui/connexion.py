# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Écran 1 : choix de l'IA, test de la connexion, clé d'API et modèle."""

from __future__ import annotations

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    RadioButton,
    RadioSet,
    Select,
    Static,
)

from .. import CREDIT
from ..config import save_config
from ..providers import PROVIDERS, Provider, Status, make_provider


class ProviderScreen(Screen):
    """Étape 0 : choisir l'IA, vérifier la connexion, saisir la clé d'API si besoin, choisir le modèle."""

    BINDINGS = [Binding("k", "change_key", "Changer la clé d'API"),
                Binding("r", "probe", "Revérifier"),
                Binding("escape", "app.pop_screen", "Historique")]

    def __init__(self) -> None:
        super().__init__()
        self.token = 0  # ignore les résultats d'une vérification devenue obsolète

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(CREDIT, classes="credit")
        with VerticalScroll(id="box"):
            yield Label("[b]1. Connexion à l'IA[/b]")
            with RadioSet(id="providers"):
                for name, cls in PROVIDERS.items():
                    yield RadioButton(cls.label, value=name == self.app.provider_name, name=name)
            yield Static("", id="info")
            with Vertical(id="keybox"):
                yield Label("Clé d'API (enregistrée après connexion réussie)")
                yield Input(placeholder="Coller la clé puis Entrée", password=True, id="key")
            yield Label("Modèle", id="model_label")
            yield Select([], prompt="Par défaut", id="model_select")
            yield Input(placeholder="Modèle (vide = défaut)", id="model")
            with Horizontal(classes="buttons"):
                yield Button("Tester la connexion", id="test")
                yield Button("Continuer ▶", id="next", variant="primary", disabled=True)
        yield Footer()

    def on_mount(self) -> None:
        self.action_probe()

    def selected(self) -> str:
        btn = self.query_one(RadioSet).pressed_button
        return btn.name if btn else self.app.provider_name

    def model(self) -> str:
        sel = self.query_one("#model_select", Select)
        if sel.display:
            return "" if sel.is_blank() else str(sel.value)
        return self.query_one("#model", Input).value.strip()

    @on(RadioSet.Changed)
    def _changed(self) -> None:
        self.query_one("#key", Input).value = ""
        self.action_probe()

    @on(Button.Pressed, "#test")
    @on(Input.Submitted, "#key")
    def action_probe(self) -> None:
        name, cfg = self.selected(), self.app.cfg
        typed = self.query_one("#key", Input).value.strip()
        if typed:  # clé saisie : testée sur une copie, enregistrée seulement si elle fonctionne
            cfg = {**cfg, "keys": {**cfg["keys"], name: typed}}
        provider = make_provider(name, cfg)  # le modèle choisi est appliqué à « Continuer »
        self.token += 1
        self.query_one("#keybox").display = provider.uses_key and not provider.key
        self.query_one("#next", Button).disabled = True
        self.query_one("#test", Button).disabled = True
        self.query_one("#info", Static).update(f"[b]{provider.label}[/b]\nVérification en cours…")
        self.probe(provider, self.token, typed)

    @work(thread=True)
    def probe(self, provider: Provider, token: int, typed: str) -> None:
        status = provider.probe()
        self.app.call_from_thread(self._probed, provider, status, token, typed)

    def _probed(self, provider: Provider, st: Status, token: int, typed: str) -> None:
        if token != self.token:
            return
        state = "[green]● Disponible — connecté[/]" if st.ok else "[red]● Non disponible[/]"
        self.query_one("#info", Static).update(
            f"[b]{provider.label}[/b]  {state}\n" + "\n".join(f"  {ln}" for ln in st.lines))
        self.query_one("#test", Button).disabled = False
        keybox = self.query_one("#keybox")
        keybox.display = st.needs_key
        if st.needs_key:
            self.query_one("#key", Input).focus()
        self._models(provider, st.models)
        if not st.ok:
            return
        if typed:  # clé validée : mémorisée pour les sessions suivantes
            self.app.cfg["keys"][provider.name] = typed
            self.query_one("#key", Input).value = ""
            save_config(self.app.cfg)
            self.notify("Clé d'API enregistrée.")
        self.app.provider = provider
        self.query_one("#next", Button).disabled = False

    def _models(self, provider: Provider, models: list[str]) -> None:
        sel, inp = self.query_one("#model_select", Select), self.query_one("#model", Input)
        saved = self.app.cfg["models"].get(provider.name, "")
        sel.display, inp.display = bool(models), not models
        if models:
            options = list(dict.fromkeys(([saved] if saved and provider.name != "ollama" else []) + models))
            sel.set_options([(m, m) for m in options])
            if saved in options:
                sel.value = saved
            elif provider.name == "ollama":  # pas de « défaut » pour Ollama : premier modèle installé
                sel.value = options[0]
        else:
            inp.value = saved

    def action_change_key(self) -> None:
        if PROVIDERS[self.selected()].uses_key:
            self.query_one("#keybox").display = True
            self.query_one("#key", Input).focus()

    @on(Button.Pressed, "#next")
    def _next(self) -> None:
        name, model = self.selected(), self.model()
        self.app.provider = make_provider(name, self.app.cfg, model)
        self.app.cfg["provider"] = name
        self.app.cfg["models"][name] = model
        save_config(self.app.cfg)
        from .article import DocumentScreen  # import local : article importe déjà ce module (cycle)

        self.app.push_screen(DocumentScreen())
