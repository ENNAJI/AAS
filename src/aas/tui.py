# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Interface texte (Textual) : connexion IA → choix de l'article → analyse → consultation des documents."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterable
from pathlib import Path

from rich import box
from rich.console import Group
from rich.markup import escape
from rich.table import Table
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import (
    Button,
    Checkbox,
    DirectoryTree,
    Footer,
    Header,
    Input,
    Label,
    Markdown,
    OptionList,
    ProgressBar,
    RadioButton,
    RadioSet,
    RichLog,
    Select,
    SelectionList,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)
from textual.widgets.option_list import Option

from . import CREDIT, exercises, journals, review, search
from .config import load_config, output_dir, save_config
from .documents import SUPPORTED, ArticleDocument, libelles, load_document
from .pipeline import ALL_STEPS, REVIEW_IDS, SOURCES, STEPS, Analysis, Event, Options
from .providers import PROVIDERS, Provider, Status, make_provider

ICONS = {"wait": "·", "run": "⏳", "done": "✔", "error": "✖"}


def bilan_rich(rv: dict, folder: str) -> str:
    """Bilan de l'exercice de review en barres de progression (balisage Rich)."""
    b = rv.get("bilan") or {}
    bar = lambda v, tot, good=True: (review.bar(v, review.color_for(1 - v / tot if good else v / tot), 30, tot)  # noqa: E731
                                     if isinstance(v, (int, float)) else "[dim]—[/]")
    p = rv.get("parametres") or {}
    lines = [f"[b]Bilan de la dernière review[/b] — {escape(folder)}",
             f"Revue cible : {escape((p.get('revue') or 'réglage manuel').split(' — ')[0])} · difficulté "
             f"{rv.get('difficulte', '—')}/100 ({rv.get('palier', '')})",
             f"Décision de l'éditeur : [b]{escape(str(b.get('decision') or '—'))}[/b] · consensus : "
             f"{escape(str(b.get('consensus') or '—'))}",
             f"Note globale pondérée        {bar(b.get('note_globale'), 5)}",
             f"Probabilité d'acceptation    {bar(b.get('probabilite_acceptation'), 100)}",
             f"Rejet direct (desk reject)   {bar(b.get('desk_reject'), 100, good=False)}", "", "[b]Notes par critère[/b]"]
    crit = b.get("notes_criteres") or []
    w = min(45, max([len(str(c.get("libelle"))) for c in crit] + [28])) + 1  # colonne à la largeur du plus long libellé
    lines += [f"{escape(str(c.get('libelle'))[:w - 1]):<{w}}{bar(c.get('note'), 5)}  [dim]poids {c.get('poids'):g}[/]"
              for c in crit]
    lines += ["", "[b]Reviewers[/b]"]
    lines += [f"{r.get('reviewer')}. {escape(str(r.get('profil')))} : {escape(str(r.get('recommandation') or '—'))} — "
              f"note {r.get('note') or '—'}/5, {r.get('majeures')} majeure(s), {r.get('mineures')} mineure(s)"
              for r in b.get("reviewers") or []]
    mods = [m for m in b.get("modifications") or [] if isinstance(m, dict)]
    if mods:
        lines += ["", f"[b]Modifications exigées ({len(mods)})[/b]"]
        lines += [f"• [{'red' if m.get('priorite') == 'bloquante' else 'yellow'}]{escape(str(m.get('priorite', '')))}[/] "
                  f"{escape(str(m.get('texte', ''))[:150])}" for m in mods[:10]]
    return "\n".join(lines)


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
        self.app.push_screen(DocumentScreen())


class ArticleTree(DirectoryTree):
    def filter_paths(self, paths: Iterable[Path]) -> Iterable[Path]:
        return [p for p in paths if not p.name.startswith(".")
                and (p.is_dir() or p.suffix.lower() in SUPPORTED)]


class DocumentScreen(Screen):
    """Étape 1 : choisir l'article et les options d'analyse."""

    BINDINGS = [Binding("escape", "app.pop_screen", "Retour"), Binding("h", "history", "Historique"),
                Binding("ctrl+o", "toggle_files", "Ouvrir un article")]

    def action_history(self) -> None:
        self.save_state()
        while not isinstance(self.app.screen, HistoryScreen) and len(self.app.screen_stack) > 2:
            self.app.pop_screen()

    def __init__(self) -> None:
        super().__init__()
        self.doc: ArticleDocument | None = None

    def compose(self) -> ComposeResult:
        cfg = self.app.cfg
        yield Header()
        yield Static(CREDIT, classes="credit")
        with Horizontal():
            with Vertical(id="left"):
                yield Label("[b]2. Article scientifique[/b]")
                yield Label(f"[dim]{', '.join(sorted(SUPPORTED))}[/]")
                yield Input(placeholder="Chemin du fichier, DOI ou identifiant arXiv, puis Entrée", id="path")
                yield ArticleTree(self.app.start_dir, id="tree")
            with TabbedContent(id="tabs"):
                with TabPane("Structure", id="tab-structure"), VerticalScroll():
                    yield Static("Aucun document sélectionné.", id="preview")
                with TabPane("Contenu", id="tab-content"):
                    yield TextArea("", read_only=True, soft_wrap=True, show_line_numbers=True, id="content")
                with TabPane("Analyse", id="tab-run"):
                    with VerticalScroll(id="right"):
                        yield Label("Sources de recherche bibliographique")
                        yield SelectionList[str](*[(label, k, k in cfg["search"]["sources"])
                                                   for k, label in SOURCES.items()], id="sources")
                        yield Label("Nombre maximal d'articles à comparer")
                        yield Input(str(cfg["search"]["max_results"]), id="max", type="integer")
                        yield Label("Documents à générer")
                        yield SelectionList[str](*[(title, sid, True) for sid, _, title in STEPS], id="steps")
                        yield Checkbox("Vérifier les références citées (Crossref)", True, id="verify")
                        yield Checkbox("Exporter le rapport complet en DOCX et HTML (pandoc)", True, id="export")
                        yield Checkbox("Reprendre l'analyse interrompue (documents déjà produits gardés, sans appel à l'IA)",
                                       False, id="resume")
                        yield Checkbox("Manuscrit confidentiel : pas de recherche web par l'IA ni de détection du domaine ; "
                                       "seuls des mots-clés sortent (Ollama : rien ne sort)",
                                       bool(self.app.cfg.get("confidentiel")), id="confid")
                        with Horizontal(classes="buttons"):
                            yield Button("Lancer l'analyse complète ▶", id="run", variant="primary", disabled=True)
                            yield Button("Diagnostic rapide : structure, méthodologie et améliorations", id="quick", disabled=True)
                with TabPane("Review", id="tab-review"):
                    rc = review.ReviewConfig.from_dict(cfg.get("review", {}))
                    with VerticalScroll(id="review"):
                        yield Label("Difficulté estimée de la review")
                        yield Static("", id="rv-bar")
                        yield Label("Paramètres réglant la review (points de difficulté)")
                        yield Static("", id="rv-params")
                        yield Static("", id="rv-detail")
                        yield Label("Mode")
                        with RadioSet(id="rv-mode"):
                            yield RadioButton("Automatique : choisir la revue de destination", name="auto",
                                              value=self.app.cfg.get("review", {}).get("mode", "auto") == "auto")
                            yield RadioButton("Manuel : régler chaque paramètre", name="manuel",
                                              value=self.app.cfg.get("review", {}).get("mode", "auto") == "manuel")
                        with Vertical(id="rv-auto"):
                            yield Static("", id="rv-cat")
                            yield Button("Détecter le domaine de l'article et proposer des revues cibles ▶",
                                         id="rv-detect", disabled=True)
                            yield Static("[dim]Classification OpenAlex sans IA : seuls le titre et le résumé de "
                                         "l'article sont envoyés à OpenAlex.[/]", id="rv-domain")
                            yield Select([("Catalogue complet (filtres ci-dessous)", "tout"),
                                          ("Revues cibles de l'article : toutes", "cibles"),
                                          ("Revues cibles : spécialisées", "spécialisée"),
                                          ("Revues cibles : généralistes / multidisciplinaires", "généraliste")],
                                         value="tout", allow_blank=False, id="rv-cible")
                            yield Select([], prompt="Toutes les disciplines", id="rv-disc")
                            yield Select([(f"{q} uniquement", q) for q in ("Q1", "Q2", "Q3", "Q4")],
                                         prompt="Tous les quartiles", id="rv-qfilter")
                            yield Input(placeholder="Rechercher une revue (nom ou ISSN)", id="rv-search")
                            yield OptionList(id="rv-journals")
                            yield Static("", id="rv-journal")
                            yield Static("", id="rv-rules")
                        yield Label("Paramètres de la review (déduits de la revue en mode automatique, modifiables)")
                        yield Label("Type de revue (sélectivité)")
                        yield Select([(v[0], k) for k, v in review.NIVEAUX.items()], value=rc.niveau,
                                     allow_blank=False, id="rv-niveau")
                        yield Label("Classification : indexation et prestige")
                        yield Select([(v[0], k) for k, v in review.INDEXATIONS.items()], value=rc.indexation,
                                     allow_blank=False, id="rv-indexation")
                        yield Label("Quartile de la revue")
                        yield Select([(v[0], k) for k, v in review.QUARTILES.items()], value=rc.quartile,
                                     allow_blank=False, id="rv-quartile")
                        yield Label("Facteur d'impact cible (IF, ou SJR à défaut)")
                        yield Input(f"{rc.impact:g}" if rc.impact else "", placeholder="ex. 3.5", type="number",
                                    id="rv-impact")
                        yield Label("Discipline")
                        yield Input(rc.discipline, placeholder="ex. génie civil, apprentissage automatique",
                                    id="rv-discipline")
                        yield Label("Classement disciplinaire ou institutionnel (facultatif)")
                        yield Input(rc.classement, placeholder="ex. FNEGE rang 2, CORE A, liste HCERES",
                                    id="rv-classement")
                        yield Label("Profil du reviewer principal")
                        yield Select([(v[0], k) for k, v in review.PROFILS.items()], value=rc.profil,
                                     allow_blank=False, id="rv-profil")
                        yield Label("Forme d'évaluation")
                        yield Select([(v[0], k) for k, v in review.EVALUATIONS.items()], value=rc.evaluation,
                                     allow_blank=False, id="rv-evaluation")
                        yield Label("Nombre de reviewers")
                        yield Select([(str(n), n) for n in review.REVIEWERS], value=rc.reviewers,
                                     allow_blank=False, id="rv-reviewers")
                        yield Label("Délai de révision accordé aux auteurs")
                        yield Select([(v[0], k) for k, v in review.DELAIS.items()], value=rc.delai,
                                     allow_blank=False, id="rv-delai")
                        with Horizontal(classes="buttons"):
                            yield Button("Lancer la review ▶ (contexte → prompt → reviewers → éditeur)",
                                         id="review-run", variant="primary", disabled=True)
                with TabPane("Exercice", id="tab-ex"), VerticalScroll(id="exo"):
                    yield Static("Aucun exercice : choisir un article (un exercice est créé automatiquement).",
                                 id="ex-info")
                    yield Label("Documents à exporter (un document par activité)")
                    yield SelectionList[str](*[(a, a, True) for a in exercises.ACTIVITIES], id="ex-acts")
                    yield Label("Formats")
                    yield SelectionList[str](*[(v, k, k in ("md", "pdf")) for k, v in exercises.FORMATS.items()],
                                             id="ex-formats")
                    yield Label("Dossier de destination")
                    yield Input(str(Path(cfg.get("export_dir") or "~/Documents").expanduser()), id="ex-dest")
                    with Horizontal(classes="buttons"):
                        yield Button("Exporter ▶", id="ex-export", variant="primary", disabled=True)
                        yield Button("Ouvrir le dossier de l'exercice", id="ex-open", disabled=True)
                        yield Button("Voir les documents", id="ex-docs", disabled=True)
                    yield Static("", id="ex-result")
                with TabPane("Recommandations", id="tab-reco"), VerticalScroll(id="reco"):
                    yield Static("Choisir un article puis lancer la review (onglet Review).", id="rc-bilan")
                    with Horizontal(classes="buttons"):
                        yield Button("Générer les recommandations ▶", id="rec-run", variant="primary",
                                     disabled=True)
                        yield Button("Voir tous les documents", id="rec-docs", disabled=True)
                    yield Markdown("", id="rc-md")
        yield Footer()

    def on_mount(self) -> None:
        self.journal: journals.Journal | None = None
        self.metrics: dict = {}
        self.domain: dict = {}
        self.targets: list[journals.Target] = []
        self.pending: tuple[str, list] = ("", [])
        self._mode()
        self.fill_catalogue()
        self._review_changed()
        ex = self.app.exercise
        if ex is not None and ex.article.exists():  # reprise d'un exercice choisi dans l'historique
            self.query_one("#path", Input).value = str(ex.article)
            self.load(ex.article)
        self.refresh_exercise()

    # -- mode automatique : catalogue des revues ----------------------------
    def auto(self) -> bool:
        btn = self.query_one("#rv-mode", RadioSet).pressed_button
        return btn is not None and btn.name == "auto"

    @on(RadioSet.Changed, "#rv-mode")
    def _mode(self) -> None:
        self.query_one("#rv-auto").display = self.auto()
        self._review_changed()

    def fill_catalogue(self) -> None:
        """Appelé au montage et à chaque chargement ou mise à jour du catalogue par l'application."""
        cat = self.app.catalogue
        self.query_one("#rv-cat", Static).update(self.app.catalogue_status)
        self.refresh_reco()
        disc = self.query_one("#rv-disc", Select)
        current = disc.value
        disc.set_options([(f"{d} ({n})", d) for d, n in cat.disciplines()])
        if current in {d for d, _ in cat.disciplines()}:
            disc.value = current
        self._journals()
        self._restore_catalogue_state()

    @on(Select.Changed, "#rv-disc")
    @on(Select.Changed, "#rv-qfilter")
    @on(Select.Changed, "#rv-cible")
    @on(Input.Changed, "#rv-search")
    def _journals(self) -> None:
        val = lambda i: "" if self.query_one(i, Select).is_blank() else self.query_one(i, Select).value  # noqa: E731
        text, quart, cible = self.query_one("#rv-search", Input).value.lower().strip(), val("#rv-qfilter"), val("#rv-cible")
        ol = self.query_one("#rv-journals", OptionList)
        ol.clear_options()
        if cible != "tout" and self.targets:  # revues qui publient sur les thèmes de l'article
            rows = [t for t in self.targets if (cible == "cibles" or t.type == cible)
                    and (not quart or t.journal.q == quart) and (not text or text in t.journal.nom.lower())]
            ol.add_options([Option(f"{'[green]S[/]' if t.type == 'spécialisée' else '[cyan]G[/]'}"
                                   f"{'★' if t.meme_sous_discipline else ' '} {t.articles_theme:>5} art. · "
                                   f"{escape(t.journal.ligne())}", id=t.journal.id) for t in rows[:400]])
            return
        found = self.app.catalogue.find(val("#rv-disc"), text, quart)
        ol.add_options([Option(escape(j.ligne()), id=j.id) for j in found])

    def confidentiel(self) -> bool:
        return self.query_one("#confid", Checkbox).value

    @on(Checkbox.Changed, "#confid")
    def _confid(self, event: Checkbox.Changed) -> None:
        self.app.cfg["confidentiel"] = event.value
        save_config(self.app.cfg)

    @on(Button.Pressed, "#rv-detect")
    def _detect(self) -> None:
        if self.confidentiel():  # la détection envoie le titre et le résumé à OpenAlex
            self.notify("Mode confidentiel : la détection du domaine enverrait le titre et le résumé à OpenAlex. "
                        "Choisir la revue cible en mode manuel, ou décocher « Manuscrit confidentiel ».",
                        severity="warning", timeout=8)
            return
        if not self.doc or not self.app.catalogue.journals:
            self.notify("Catalogue des revues pas encore chargé.", severity="warning")
            return
        self.query_one("#rv-detect", Button).disabled = True
        self.query_one("#rv-domain", Static).update("Détection du domaine et recherche des revues qui publient sur "
                                                    "ces thèmes (OpenAlex)…")
        self.detect(self.doc)

    @work(thread=True, exclusive=True, group="domaine")
    def detect(self, doc: ArticleDocument) -> None:
        try:
            dom = journals.detect_domain(self.app.cfg, doc.title, doc.abstract or doc.body[:3000] or doc.text[:3000])
            targets, err = journals.target_journals(self.app.cfg, self.app.catalogue, dom), ""
        except Exception as e:
            dom, targets, err = {}, [], f"{type(e).__name__} : {e}"
        self.app.call_from_thread(self._detected, dom, targets, err)

    def _detected(self, dom: dict, targets: list, err: str) -> None:
        self.query_one("#rv-detect", Button).disabled = self.doc is None
        info = self.query_one("#rv-domain", Static)
        if err:
            if "429" in err:
                err = ("limite de requêtes OpenAlex atteinte pour aujourd'hui (1 000 par jour et par adresse IP sans "
                       "clé). Réessayer demain, ou ajouter une clé gratuite OPENALEX_API_KEY (openalex.org/settings/api).")
            info.update(f"[red]Détection impossible : {escape(err)}[/]")
            return
        self.domain, self.targets = dom, targets
        spec = sum(t.type == "spécialisée" for t in targets)
        themes = " · ".join(f"{escape(t['theme'])} ({t['sous_discipline']})" for t in dom["themes"][:3])
        info.update(f"[b]Domaine détecté :[/b] {escape(dom['domaine'])} › [b]{escape(dom['discipline'])}[/b] › "
                    f"{escape(dom['sous_discipline'])}\nThèmes : {themes}\n"
                    f"Mots-clés : {escape(', '.join(dom['mots_cles'][:8]))}\n"
                    f"[b]{len(targets)} revues cibles[/b] : [green]{spec} spécialisées (S)[/], "
                    f"[cyan]{len(targets) - spec} généralistes (G)[/] ; ★ = même sous-discipline ; "
                    "nombre d'articles publiés sur ces thèmes depuis 5 ans.")
        self.query_one("#rv-discipline", Input).value = f"{dom['discipline']} / {dom['sous_discipline']}"
        self.query_one("#rv-cible", Select).value = "cibles"
        self._journals()
        self.save_state()

    @on(OptionList.OptionHighlighted, "#rv-journals")
    def _journal(self, event: OptionList.OptionHighlighted) -> None:
        j = next((x for x in self.app.catalogue.journals if x.id == event.option.id), None)
        if j is None:
            return
        self.journal, self.metrics = j, {}
        c, why = journals.review_config(j)
        for k in ("niveau", "indexation", "quartile", "profil", "evaluation", "reviewers", "delai"):
            self.query_one(f"#rv-{k}", Select).value = getattr(c, k)
        self.query_one("#rv-impact", Input).value = f"{c.impact:g}" if c.impact else ""
        self.query_one("#rv-discipline", Input).value = c.discipline
        self.query_one("#rv-classement", Input).value = c.classement
        self.query_one("#rv-rules", Static).update(
            "[b]Règles déduites de la revue[/b]\n" + "\n".join(f"• {escape(w)}" for w in why))
        self._card()
        self.save_state()
        if self.app.cfg["keys"].get("elsevier"):
            self._elsevier(j)

    @work(thread=True, exclusive=True, group="elsevier")
    def _elsevier(self, j: journals.Journal) -> None:
        try:
            m = journals.elsevier_metrics(self.app.cfg, j)
        except Exception:
            m = {}
        self.app.call_from_thread(self._elsevier_done, j, m)

    def _elsevier_done(self, j: journals.Journal, m: dict) -> None:
        if self.journal is j:
            self.metrics = m
            self._card()

    def _card(self) -> None:
        j, m = self.journal, self.metrics
        if j is None:
            return
        b = lambda v, tot, txt: review.bar(v, review.color_for(1 - v / tot) if tot else "dim", 30, tot, txt)  # noqa: E731
        sjr = m.get("sjr") or j.sjr
        qn = {"Q1": 4, "Q2": 3, "Q3": 2, "Q4": 1}.get(j.q, 0)
        lines = [f"[b]{escape(j.nom)}[/b] — {escape(j.editeur or 'éditeur inconnu')} ({j.pays or '?'}) · ISSN "
                 f"{', '.join(j.issn) or '—'}",
                 f"Discipline : {escape(' › '.join(filter(None, [j.domaine, j.discipline, j.sous_discipline])))}",
                 f"IF≈ (citations moyennes à 2 ans) {b(j.centile, 100, f'{j.citations_2ans:g} — centile {j.centile:.0f}')}",
                 f"Indice h                        {b(j.centile_h, 100, f'{j.h} — centile {j.centile_h:.0f}')}",
                 f"Quartile {'SJR' if j.sjr_quartile else 'estimé'}                 "
                 f"{b(qn, 4, j.q or '—')}",
                 "SJR (SCImago)                   " + (b(min(sjr, 10), 10, f'{sjr:.3f}') if sjr else
                                                       "[dim]non disponible : importer le CSV de scimagojr.com ou clé Elsevier[/]"),
                 ]
        snip, cs = m.get("snip") or j.snip, m.get("citescore") or j.citescore
        if snip:
            lines.append(f"SNIP                            {b(min(snip, 3), 3, f'{snip:.3f}')}")
        if cs:
            lines.append(f"CiteScore (Scopus)              {b(min(cs, 30), 30, f'{cs:g}')}")
        lines += ["[dim]Facteur d'impact JCR (Clarivate) : non diffusé librement ; IF≈ en est l'équivalent ouvert "
                  "(même calcul sur deux ans, base OpenAlex).[/]",
                  f"Articles publiés : {j.articles:,} · citations reçues : {j.citations:,} · indice i10 : {j.i10:,}"
                  .replace(",", " "),
                  "Accès : " + ", ".join(filter(None, ["libre accès" if j.oa else "abonnement", "DOAJ" if j.doaj else "",
                                                      f"APC {j.apc} $" if j.apc else ("sans frais" if j.oa else ""),
                                                      "cœur CWTS" if j.coeur else ""])),
                  "Listes : " + (escape(", ".join(journals.list_label(x) for x in j.listes)) or "—")]
        if j.sjr_categories:
            lines.append(f"Catégories SJR : {escape(j.sjr_categories)}")
        self.query_one("#rv-journal", Static).update("\n".join(lines))
        self._review_changed()

    def review_config(self) -> review.ReviewConfig:
        get = lambda i: self.query_one(f"#rv-{i}")  # noqa: E731
        try:
            impact = float(get("impact").value.replace(",", ".")) if get("impact").value.strip() else None
        except ValueError:
            impact = None
        return review.ReviewConfig(
            niveau=get("niveau").value, indexation=get("indexation").value, quartile=get("quartile").value,
            impact=impact, discipline=get("discipline").value.strip(), classement=get("classement").value.strip(),
            profil=get("profil").value, evaluation=get("evaluation").value, reviewers=int(get("reviewers").value),
            delai=int(get("delai").value), revue=self._revue_text())

    def _revue_text(self) -> str:
        j = self.journal if getattr(self, "journal", None) and self.auto() else None
        if j is None:
            return ""
        sjr = self.metrics.get("sjr") or j.sjr
        return (f"{j.nom} ({j.editeur}) — {j.domaine} › {j.discipline} ; {j.q or 'quartile inconnu'} ; citations "
                f"moyennes à 2 ans {j.citations_2ans:g} (centile {j.centile:.0f}) ; indice h {j.h}"
                + (f" ; SJR {sjr:.2f}" if sjr else "") + ("; libre accès" if j.oa else "")
                + (f" ; APC {j.apc} $" if j.apc else ""))

    @on(Select.Changed)
    @on(Input.Changed, "#rv-impact")
    def _review_changed(self) -> None:
        if not self.query("#rv-delai"):
            return
        c = self.review_config()
        score, label, color, details, alerts = review.difficulty(c)
        self.query_one("#rv-bar", Static).update(f"{review.bar(score, color)}  [b {color}]{label}[/]")
        self.query_one("#rv-params", Static).update("\n".join(
            f"{n:<17}{review.bar(pts, review.color_for(pts / mx), 24, mx, f'{pts:g}/{mx}')}  {escape(v)}"
            for n, v, pts, mx in review.parts(c)))
        lines = [(f"Revue cible : [b]{escape(c.revue.split(' — ')[0])}[/b]" if c.revue else "Revue cible : non choisie"),
                 f"Appels à l'IA : {c.reviewers + 1} ({c.reviewers} reviewer(s) + décision de l'éditeur)"]
        lines += [f"[yellow]⚠ {escape(a)}[/]" for a in alerts]
        self.query_one("#rv-detail", Static).update("\n".join(lines))

    @on(Button.Pressed, "#review-run")
    def _review(self) -> None:
        c = self.review_config()
        self.app.cfg["review"] = {**c.to_dict(), "mode": "auto" if self.auto() else "manuel"}
        save_config(self.app.cfg)
        opts = Options(sources=[], steps=list(REVIEW_IDS), export=self.query_one("#export", Checkbox).value, review=c,
                       confidentiel=self.confidentiel())
        self.save_state()
        self.start(opts, "Review")

    def start(self, opts: Options, activity: str) -> None:
        """Lance une activité dans son dossier de l'exercice ; les documents précédents sont archivés."""
        ex = self.app.exercise
        if not opts.reprendre:  # reprise : on complète le dossier au lieu de l'archiver
            ex.archive(activity)
        ex.save(derniere_activite=activity)
        self.app.push_screen(RunScreen(self.doc, opts, out_dir=ex.dir(activity), review_dir=ex.dir("Review"),
                                       report_name=activity))

    def save_state(self) -> None:
        """Réglages de review, revue choisie, domaine et revues cibles mémorisés dans l'exercice."""
        ex = self.app.exercise
        if ex is None or not self.is_mounted:
            return
        ex.save(review={**self.review_config().to_dict(), "mode": "auto" if self.auto() else "manuel"},
                revue_id=self.journal.id if self.journal else "", domaine=self.domain,
                cibles=[[t.journal.id, t.articles_theme, t.type, t.meme_sous_discipline] for t in self.targets])

    def restore_state(self) -> None:
        """Reprise d'un exercice : réglages de review, domaine, revues cibles et revue choisie."""
        m = self.app.exercise.meta if self.app.exercise else {}
        rc = m.get("review")
        if rc:
            c = review.ReviewConfig.from_dict(rc)
            for k in ("niveau", "indexation", "quartile", "profil", "evaluation", "reviewers", "delai"):
                self.query_one(f"#rv-{k}", Select).value = getattr(c, k)
            self.query_one("#rv-impact", Input).value = f"{c.impact:g}" if c.impact else ""
            self.query_one("#rv-discipline", Input).value = c.discipline
            self.query_one("#rv-classement", Input).value = c.classement
            mode = self.query_one("#rv-mode", RadioSet)
            mode._nodes[0 if rc.get("mode", "auto") == "auto" else 1].value = True
        self.domain = m.get("domaine") or {}
        self.pending = (m.get("revue_id") or "", m.get("cibles") or [])
        self._restore_catalogue_state()

    def _restore_catalogue_state(self) -> None:
        jid, cibles = getattr(self, "pending", ("", []))
        if not self.app.catalogue.journals or not (jid or cibles):
            return
        by_id = {j.id: j for j in self.app.catalogue.journals}
        self.targets = [journals.Target(by_id[i], n, t, same) for i, n, t, same in cibles if i in by_id]
        if self.domain:
            self.query_one("#rv-domain", Static).update(
                f"[b]Domaine détecté :[/b] {escape(self.domain.get('domaine', ''))} › "
                f"[b]{escape(self.domain.get('discipline', ''))}[/b] › {escape(self.domain.get('sous_discipline', ''))}"
                f"\n{len(self.targets)} revues cibles (enregistrées dans l'exercice).")
            self.query_one("#rv-cible", Select).value = "cibles"
        if jid in by_id:
            self.journal = by_id[jid]
            self._card()
        self.pending = ("", [])
        self._journals()

    # -- onglet Exercice -----------------------------------------------------
    def refresh_exercise(self) -> None:
        ex = self.app.exercise
        for b in ("#ex-export", "#ex-open", "#ex-docs"):
            self.query_one(b, Button).disabled = ex is None
        if ex is None:
            return
        done = ex.done()
        lines = [f"[b]{escape(ex.name)}[/b] — {escape(ex.meta.get('titre') or ex.meta.get('article', ''))}",
                 f"Dossier : {escape(str(ex.path))}", ""]
        lines += [f"{'[green]✔[/]' if done[a] else '[dim]·[/]'} {a:<15} "
                  f"{escape(str(ex.document(a).relative_to(ex.path))) if done[a] else '[dim]pas encore réalisé[/]'}"
                  for a in exercises.ACTIVITIES]
        self.query_one("#ex-info", Static).update("\n".join(lines))
        # analyse commencée mais incomplète (quota atteint, interruption) : reprise proposée par défaut
        faits = len(list(ex.dir("Analyse").glob("0[1-9]_*.md")))
        resume = self.query_one("#resume", Checkbox)
        resume.value = 0 < faits < len(STEPS)
        resume.label = (f"Reprendre l'analyse interrompue ({faits}/{len(STEPS)} documents déjà produits, gardés sans "
                        "appel à l'IA)" if faits else "Reprendre l'analyse interrompue (aucun document produit)")

    @on(Button.Pressed, "#ex-export")
    def _export(self) -> None:
        acts = list(self.query_one("#ex-acts", SelectionList).selected)
        fmts = list(self.query_one("#ex-formats", SelectionList).selected)
        dest = Path(self.query_one("#ex-dest", Input).value.strip() or "~/Documents").expanduser()
        if not acts or not fmts:
            self.notify("Choisir au moins une activité et un format.", severity="warning")
            return
        self.app.cfg["export_dir"] = str(dest)
        save_config(self.app.cfg)
        self.query_one("#ex-result", Static).update("Export en cours…")
        self.export_worker(acts, fmts, dest)

    @work(thread=True, exclusive=True, group="export")
    def export_worker(self, acts: list[str], fmts: list[str], dest: Path) -> None:
        made, errors = exercises.export(self.app.exercise, acts, fmts, dest)
        self.app.call_from_thread(self._exported, made, errors, dest)

    def _exported(self, made: list[Path], errors: list[str], dest: Path) -> None:
        lines = [f"[green]{len(made)} fichier(s) exporté(s) dans {escape(str(dest))}[/]"]
        lines += [f"  {escape(f.name)}" for f in made]
        lines += [f"[yellow]⚠ {escape(e)}[/]" for e in errors]
        self.query_one("#ex-result", Static).update("\n".join(lines))

    @on(Button.Pressed, "#ex-open")
    def _open_ex(self) -> None:
        open_folder(self.app.exercise.path)

    @on(Button.Pressed, "#ex-docs")
    def _ex_docs(self) -> None:
        self.app.push_screen(ResultsScreen(self.app.exercise.path))

    # -- onglet Recommandations --------------------------------------------
    def on_screen_resume(self) -> None:
        self.refresh_reco()
        self.refresh_exercise()

    def refresh_reco(self) -> None:
        """Bilan de la review de l'exercice et recommandations déjà générées."""
        ex = self.app.exercise
        self.review_dir = ex.dir("Review") if ex and self.doc and (ex.path / "Review" / "review.json").exists() else None
        info, md = self.query_one("#rc-bilan", Static), self.query_one("#rc-md", Markdown)
        self.query_one("#rec-run", Button).disabled = self.review_dir is None
        self.query_one("#rec-docs", Button).disabled = self.review_dir is None
        if self.review_dir is None:
            info.update("Aucune review pour cet article : régler puis lancer la review dans l'onglet Review."
                        if self.doc else "Choisir un article puis lancer la review (onglet Review).")
            md.update("")
            return
        rv = json.loads((self.review_dir / "review.json").read_text(encoding="utf-8"))
        info.update(bilan_rich(rv, ex.name))
        reco = ex.path / "Recommandation" / "13_recommandations.md"
        md.update(reco.read_text(encoding="utf-8") if reco.exists() else
                  "*Recommandations pas encore générées : bouton « Générer les recommandations ».*")

    @on(Button.Pressed, "#rec-run")
    def _reco(self) -> None:
        rv = json.loads((self.review_dir / "review.json").read_text(encoding="utf-8"))
        opts = Options(sources=[], steps=["recommandations"], export=self.query_one("#export", Checkbox).value,
                       review=review.ReviewConfig.from_dict(rv.get("parametres") or {}))
        self.start(opts, "Recommandation")

    @on(Button.Pressed, "#rec-docs")
    def _reco_docs(self) -> None:
        self.app.push_screen(ResultsScreen(self.app.exercise.path))

    def load(self, path: Path) -> None:
        self.query_one("#preview", Static).update(f"Lecture de {path.name}…")
        self.read(path)

    @work(thread=True, exclusive=True)
    def read(self, path: Path) -> None:  # .doc/.rtf passent par LibreOffice : hors du fil de l'interface
        try:
            doc, err = load_document(path), ""
        except Exception as e:
            doc, err = None, str(e)
        self.app.call_from_thread(self._loaded, path, doc, err)

    def _loaded(self, path: Path, doc: ArticleDocument | None, err: str) -> None:
        self.doc = doc
        preview, content = self.query_one("#preview", Static), self.query_one("#content", TextArea)
        for b in ("#run", "#quick", "#review-run", "#rv-detect"):
            self.query_one(b, Button).disabled = doc is None
        if self.targets:  # revues cibles propres à l'article précédent
            self.domain, self.targets = {}, []
            self.query_one("#rv-cible", Select).value = "tout"
            self.query_one("#rv-domain", Static).update("Nouvel article : relancer la détection du domaine.")
        if doc is None:
            preview.update(f"[red]{path.name} : {err}[/]")
            content.load_text("")
            return
        content.load_text(doc.text)
        ex = self.app.exercise
        same = ex is not None and ex.article.exists() and ex.article.resolve() == path.resolve()
        if not same:  # nouvel article : nouvel exercice
            ex = self.app.exercise = exercises.Exercise.create(exercises.root_dir(self.app.cfg), path)
            self.notify(f"{ex.name} créé dans {ex.path.parent}")
        ex.write_structure(doc)
        ex.write_contenu(doc)
        ex.save(titre=doc.title)
        if same:
            self.restore_state()
        self.refresh_reco()
        self.refresh_exercise()
        content.language = "markdown" if path.suffix.lower() == ".md" else None
        s = doc.stats()
        table = Table(box=box.SIMPLE_HEAD, expand=True, show_edge=False, pad_edge=False)
        table.add_column("Élément (IMRaD)", style="bold", no_wrap=True)
        table.add_column("État", justify="center", no_wrap=True)
        table.add_column("Mots", justify="right", no_wrap=True)
        table.add_column("Remarque et extrait", ratio=1)
        missing = []
        for e in doc.elements().values():
            extrait = " ".join(e["extrait"].split())[:180] + ("…" if e["mots"] > 35 else "")
            if e["present"]:
                table.add_row(e["libelle"], "[green]✔[/]", str(e["mots"]),
                              Text.assemble((e["note"] + "\n" if e["note"] else "", "italic"), (extrait, "dim")))
            else:
                missing.append(e["libelle"])
                table.add_row(e["libelle"], "[red]✖[/]", "—", Text("non détecté", style="red"))
        head = Text.from_markup(f"[b]{escape(s['fichier'])}[/b] — {str(s['pages']) + ' page(s), ' if s['pages'] else ''}"
                                f"{s['mots']} mots · {len(doc.elements()) - len(missing)}/{len(doc.elements())} "
                                "éléments principaux présents")
        lines = [""]
        if missing:
            lines.append(f"[b yellow]Écart à la structure IMRaD :[/] élément(s) non détecté(s) : {', '.join(missing)}. "
                         "Vérifier l'onglet Contenu (titres de rubriques non standard ? article de synthèse ?).")
        else:
            lines.append("[green]Tous les éléments principaux sont présents.[/]")
        lines += ["", "[b]Rubriques reconnues[/b] : " + libelles(s["rubriques_detectees"]),
                  "[yellow]Rubriques absentes[/] : " + libelles(s["rubriques_absentes"]),
                  f"DOI de l'article : {s['doi_article'] or '—'}",
                  f"Figures citées : {', '.join(map(str, s['figures_citees'])) or '—'} — "
                  f"tableaux : {', '.join(map(str, s['tableaux_cites'])) or '—'}"]
        cit = s["appels_citations"]
        if cit["appels_hors_liste"]:
            lines.append(f"[red]Appels vers des références absentes de la liste : {cit['appels_hors_liste']}[/]")
        if cit["references_jamais_citees"]:
            lines.append(f"[yellow]Références jamais appelées dans le texte : {cit['references_jamais_citees']}[/]")
        self.structure_text = "\n".join([head.plain] + [ln for ln in lines if ln])  # version texte (tests, export)
        preview.update(Group(head, table, Text.from_markup("\n".join(lines))))
        self.query_one("#left").display = False  # article chargé : les onglets prennent toute la largeur
        self.notify("Ctrl+O : choisir un autre article", timeout=4)
        self.query_one(TabbedContent).active = "tab-structure"

    def action_toggle_files(self) -> None:
        left = self.query_one("#left")
        left.display = not left.display
        if left.display:
            self.query_one("#path", Input).focus()

    @on(DirectoryTree.FileSelected)
    def _file(self, event: DirectoryTree.FileSelected) -> None:
        self.query_one("#path", Input).value = str(event.path)
        self.load(event.path)

    @on(Input.Submitted, "#path")
    def _typed(self, event: Input.Submitted) -> None:
        path = Path(event.value.strip()).expanduser()
        if not path.exists() and search.parse_identifier(event.value):
            self.query_one("#preview", Static).update(f"Recherche du PDF en accès ouvert de {escape(event.value.strip())}…")
            self.fetch(event.value.strip())
            return
        self.load(path)

    @work(thread=True, exclusive=True)
    def fetch(self, ident: str) -> None:  # téléchargement hors du fil de l'interface
        try:
            path = search.fetch_open_access(ident, self.app.cfg, exercises.downloads_dir(self.app.cfg))
        except Exception as e:
            self.app.call_from_thread(self.query_one("#preview", Static).update, f"[red]{escape(str(e))}[/]")
            return
        self.app.call_from_thread(self._fetched, path)

    def _fetched(self, path: Path) -> None:
        self.query_one("#path", Input).value = str(path)
        self.notify(f"Article téléchargé : {path.name}")
        self.load(path)

    @on(Button.Pressed, "#run")
    def _run(self) -> None:
        cfg = self.app.cfg
        sources = list(self.query_one("#sources", SelectionList).selected)
        steps = list(self.query_one("#steps", SelectionList).selected)
        if not steps:
            self.notify("Choisir au moins un document à générer.", severity="warning")
            return
        try:
            n = max(1, int(self.query_one("#max", Input).value))
        except ValueError:
            n = cfg["search"]["max_results"]
        cfg["search"].update(sources=sources, max_results=n)
        save_config(cfg)
        opts = Options(sources=sources or ["ia"], max_results=n, steps=steps,
                       export=self.query_one("#export", Checkbox).value,
                       verify_refs=self.query_one("#verify", Checkbox).value,
                       reprendre=self.query_one("#resume", Checkbox).value, confidentiel=self.confidentiel())
        self.start(opts, "Analyse")

    @on(Button.Pressed, "#quick")
    def _quick(self) -> None:
        """Sans recherche bibliographique : structure, méthodologie, puis faiblesses et améliorations."""
        opts = Options(sources=[], steps=["structure", "methodologie", "ameliorations"],
                       export=self.query_one("#export", Checkbox).value, confidentiel=self.confidentiel())
        self.start(opts, "Analyse")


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
        while not isinstance(self.app.screen, DocumentScreen) and len(self.app.screen_stack) > 2:
            self.app.pop_screen()  # retour à l'écran de l'article


def doc_label(stem: str) -> str:
    """« 06_methodologie_reproductibilite » → « 06 Méthodologie, validité et reproductibilité »."""
    title = next((t for _, f, t in ALL_STEPS if f == stem), None)
    return f"{stem[:2]} {title}" if title else stem.replace("_", " ")


def open_folder(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(folder)  # type: ignore[attr-defined]
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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
