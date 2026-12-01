# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Écran 2 : choix de l'article et onglets Structure, Contenu, Analyse, Review, Exercice, Recommandations."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from rich import box
from rich.console import Group
from rich.markup import escape
from rich.table import Table
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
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
    RadioButton,
    RadioSet,
    Select,
    SelectionList,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)
from textual.widgets.option_list import Option

from .. import CREDIT, exercises, journals, review, search
from ..config import save_config
from ..documents import SUPPORTED, ArticleDocument, libelles, load_document
from ..pipeline import REVIEW_IDS, SOURCES, STEPS, Options
from .analyse import RunScreen
from .commun import bilan_rich, open_folder
from .historique import HistoryScreen
from .resultats import ResultsScreen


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
