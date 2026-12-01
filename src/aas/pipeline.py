# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Enchaînement des étapes de l'analyse et production des documents."""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import CREDIT, prompts, review
from .documents import ArticleDocument
from .jsonutil import extract_json, strip_json
from .providers import CACHE_BREAK, QUOTA, Provider
from .search import (
    AISource,
    Article,
    ArxivSource,
    CrossrefSource,
    OpenAlexSource,
    SemanticScholarSource,
    dedupe,
    dump,
    mark_cited,
)

# Rubriques envoyées aux étapes ciblées (le titre, le résumé et le début du document le sont toujours)
CONTRIBUTION_KEYS = {"mots_cles", "points_forts", "introduction", "etat_de_l_art", "discussion", "conclusion"}
METHODES_KEYS = {"methodes", "resultats", "discussion", "annexes", "autres"}

# (identifiant, fichier produit, titre)
STEPS = [
    ("structure", "01_analyse_structure", "Analyse de la structure de l'article"),
    ("contribution", "02_contribution", "Contribution, question de recherche et mots-clés"),
    ("recherche", "03_recherche_bibliographique", "Recherche bibliographique"),
    ("comparaison", "04_comparaison_articles", "Comparaison avec les articles trouvés"),
    ("originalite", "05_originalite_positionnement", "Originalité et positionnement"),
    ("methodologie", "06_methodologie_reproductibilite", "Méthodologie, validité et reproductibilité"),
    ("references", "07_verification_references", "Vérification des références"),
    ("ameliorations", "08_faiblesses_ameliorations", "Faiblesses et propositions d'amélioration"),
    ("rapport", "09_rapport_synthese", "Rapport de synthèse"),
]
STEP_IDS = [s[0] for s in STEPS]
# Review simulée : lancée depuis l'onglet Review, hors de l'analyse complète
REVIEW_STEPS = [
    ("contexte", "10_contexte_article", "Chargement du contexte de l'article"),
    ("prompt_review", "11_prompt_review", "Génération du prompt de review"),
    ("review", "12_review_simulee", "Review simulée et bilan de l'exercice"),
    ("recommandations", "13_recommandations", "Recommandations d'amélioration"),
]
REVIEW_IDS = ["contexte", "prompt_review", "review"]
ALL_STEPS = STEPS + REVIEW_STEPS
SOURCES = {"ia": "Recherche par l'IA (web si disponible)", "openalex": "OpenAlex (gratuit, sans clé)",
           "semantic_scholar": "Semantic Scholar (clé facultative)", "arxiv": "arXiv (préprints)",
           "crossref": "Crossref (métadonnées DOI)"}
API_SOURCES = {"openalex": OpenAlexSource, "semantic_scholar": SemanticScholarSource, "arxiv": ArxivSource,
               "crossref": CrossrefSource}
BATCH = 5  # articles comparés par appel à l'IA
TRANSIENT = re.compile(r"EAI_AGAIN|Can't reach|ECONNRESET|ETIMEDOUT|timed? ?out|overloaded|\b5\d\d\b", re.I)


@dataclass
class Event:
    kind: str  # start | done | log | error | finished
    step: str = ""
    message: str = ""


@dataclass
class Options:
    sources: list[str] = field(default_factory=lambda: ["ia", "openalex"])
    max_results: int = 15
    steps: list[str] = field(default_factory=lambda: list(STEP_IDS))
    export: bool = True  # rapport complet en .docx et .html via pandoc
    verify_refs: bool = True  # contrôle des références par Crossref (étape 7)
    review: review.ReviewConfig | None = None  # paramètres de la review simulée
    reprendre: bool = False  # analyse interrompue : les documents déjà produits dans le dossier sont gardés
    # manuscrit confidentiel : pas de recherche web par l'IA, seuls des mots-clés vont aux bases bibliographiques
    confidentiel: bool = False


def review_key(s: str) -> str:
    """Clé de critère normalisée (« Originalité » → « originalite »)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def latest_review(out_root: Path, doc_name: str) -> Path | None:
    """Dossier de la dernière review de cet article (contient review.json)."""
    found = sorted(out_root.glob(f"{slug(doc_name)}-*/review.json"), key=lambda f: f.stat().st_mtime)
    return found[-1].parent if found else None


def slug(s: str) -> str:
    return re.sub(r"[^\w-]+", "_", s, flags=re.A).strip("_")[:60] or "article"


class Analysis:
    def __init__(self, doc: ArticleDocument, provider: Provider, cfg: dict, options: Options,
                 out_root: Path, on_event: Callable[[Event], None] | None = None, out_dir: Path | None = None,
                 review_dir: Path | None = None, report_name: str = "rapport_complet"):
        self.doc, self.provider, self.cfg, self.opt = doc, provider, cfg, options
        # out_dir : dossier de l'activité dans l'exercice (Analyse, Review, Recommandation)
        self.out = out_dir or out_root / f"{slug(doc.name)}-{datetime.now():%Y%m%d-%H%M%S}"
        self.report_name = report_name  # document de synthèse de l'activité (Analyse.md, Review.md…)
        self.saved: dict = {}
        src = (review_dir or out_dir or self.out) / "review.json"
        if src.exists():
            self.saved = json.loads(src.read_text(encoding="utf-8"))
        self.on_event = on_event or (lambda e: None)
        self.md: dict[str, str] = {}
        self.data: dict[str, object] = {}
        self.found: list[Article] = []
        self.cancelled = False

    # -- utilitaires -------------------------------------------------------
    def emit(self, kind: str, step: str = "", message: str = "") -> None:
        self.on_event(Event(kind, step, message))

    def ask(self, prompt: str, web: bool = False) -> str:
        web = web and not self.opt.confidentiel
        if not getattr(self.provider, "caches_prompt", False):
            prompt = prompt.replace(CACHE_BREAK, "\n\n")
        for attempt in range(3):  # coupure réseau passagère : on réessaie avant d'abandonner l'étape
            try:
                return self.provider.complete(prompt, prompts.SYSTEM, web=web)
            except Exception as e:
                if attempt == 2 or not TRANSIENT.search(str(e)):
                    raise
                self.emit("log", "", f"Erreur réseau, nouvel essai dans {20 * (attempt + 1)} s…")
                time.sleep(20 * (attempt + 1))
        raise AssertionError("inatteignable")

    @property
    def limit(self) -> int:
        return int(self.cfg.get("max_chars", 120_000))

    @property
    def text(self) -> str:
        """Texte complet pour l'IA (sans bibliographie), raccourci rubrique par rubrique si besoin."""
        return self.doc.analysis_text(self.limit)

    def text_for(self, keys: set[str]) -> str:
        """Rubriques utiles à une étape ; texte complet si elles sont absentes ou mal détectées."""
        t = self.doc.analysis_text(self.limit, keys)
        return t if len(t) - len(self.doc.abstract) > 3000 else self.text

    @staticmethod
    def with_article(text: str, instructions: str) -> str:
        """Article en tête d'invite (préfixe identique d'une étape à l'autre : mis en cache), consignes ensuite."""
        return f"Texte de l'article :\n<<<\n{text}\n>>>{CACHE_BREAK}{instructions}"

    def article_summary(self) -> str:
        c = self.data.get("contribution") or {}
        if not isinstance(c, dict) or not c:
            return f"Titre : {self.doc.title or self.doc.name}\nRésumé : {self.doc.abstract[:3000] or self.text[:4000]}"
        contribs = "\n".join(f"- {x.get('id')}: {x.get('texte')} ({x.get('preuve', '')})"
                             for x in c.get("contributions", []) if isinstance(x, dict))
        return (f"Titre : {self.doc.title}\n{c.get('resume_article', '')}\n"
                f"Question de recherche : {c.get('question_recherche', '')}\nContributions :\n{contribs}")

    def not_cited(self) -> str:
        """Articles trouvés et non cités, jugés proches par la comparaison (sinon tous les non cités)."""
        cmp = {str(r.get("identifiant")): r for r in self.data.get("comparaison") or [] if isinstance(r, dict)}
        rows = []
        for a in self.found:
            if a.cite:
                continue
            r = cmp.get(a.ident, {})
            if cmp and r.get("categorie") == "C" and not r.get("a_citer"):
                continue
            rows.append(f"- {a.titre} — {a.auteurs} ({a.annee}) {a.doi and 'doi:' + a.doi}"
                        f"{' — catégorie ' + str(r['categorie']) if r.get('categorie') else ''}")
        return "\n".join(rows) or "(aucun)"

    def write(self, file: str, title: str, body: str) -> Path:
        self.out.mkdir(parents=True, exist_ok=True)
        head = (f"# {title}\n\n*Article analysé : {self.doc.path.name} — IA : {self.provider.label}"
                f"{' (' + self.provider.model + ')' if self.provider.model else ''} — "
                f"{datetime.now():%d/%m/%Y %H:%M}*\n\n<div align=\"right\"><i>{CREDIT}</i></div>\n\n")
        path = self.out / f"{file}.md"
        path.write_text(head + body.strip() + "\n", encoding="utf-8")
        return path

    # -- étapes ------------------------------------------------------------
    def _step_structure(self) -> str:
        stats = json.dumps(self.doc.stats(), ensure_ascii=False, indent=1)
        rep = self.ask(self.with_article(self.doc.analysis_text(self.limit, refs=True),
                                         prompts.STRUCTURE.format(stats=stats)))
        self.data["structure"] = extract_json(rep) or {}
        return strip_json(rep)

    def _step_contribution(self) -> str:
        rep = self.ask(self.with_article(self.text_for(CONTRIBUTION_KEYS), prompts.CONTRIBUTION))
        self.data["contribution"] = extract_json(rep) or {}
        return strip_json(rep)

    def _queries(self) -> dict[str, list[str]]:
        c = self.data.get("contribution")
        q = dict(c.get("requetes", {})) if isinstance(c, dict) else {}
        # mode confidentiel : jamais le titre du manuscrit en requête, seulement des mots-clés
        base = "" if self.opt.confidentiel else self.doc.title or self.doc.name
        if not q.get("libre"):
            q["libre"] = [base] if base else []
        if not q.get("api"):
            kw = " ".join(self.doc.keywords[:5]) or base
            q["api"] = [kw] if kw else []
        return q

    def _step_recherche(self) -> str:
        q, found, limit = self._queries(), [], self.opt.max_results
        for src in self.opt.sources:
            if self.opt.confidentiel and src == "ia":
                self.emit("log", "recherche", "Mode confidentiel : recherche web par l'IA désactivée.")
                continue
            if src in API_SOURCES and not q["api"]:
                self.emit("log", "recherche", f"{src} : aucun mot-clé à rechercher (mode confidentiel), source ignorée.")
                continue
            try:
                if src == "ia":
                    self.emit("log", "recherche", "Recherche par l'IA en cours…")
                    res = AISource(self.provider, prompts.SYSTEM).search(q["libre"], limit, self.article_summary())
                elif src in API_SOURCES:
                    self.emit("log", "recherche", f"Interrogation de {src}…")
                    res = API_SOURCES[src](self.cfg).search(q["api"], max(5, limit // max(1, len(q["api"]))))
                else:
                    continue
                self.emit("log", "recherche", f"{src} : {len(res)} article(s)")
                found += res
            except Exception as e:  # une source en panne ne bloque pas les autres
                self.emit("log", "recherche", f"{src} : échec ({e})")
        own = self.doc.doi
        found = [a for a in dedupe(found) if not (own and a.doi == own)
                 and not (self.doc.title and len(self.doc.title) > 20 and a.titre.lower() == self.doc.title.lower())]
        mark_cited(found, self.doc.references, self.doc.reference_dois())
        # les articles vérifiés et les plus cités d'abord quand il faut couper
        found.sort(key=lambda a: (not a.verifie, -(a.citations or 0)))
        self.found = found[:limit]
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "recherche.json").write_text(dump(self.found), encoding="utf-8")

        lines = ["## Stratégie de recherche", "",
                 f"Sources interrogées : {', '.join(SOURCES.get(s, s) for s in self.opt.sources)}.", ""]
        for kind, items in q.items():
            if items:
                lines += [f"**Requêtes {kind}** :", ""] + [f"- `{x}`" for x in items] + [""]
        lines += [f"## Articles retenus ({len(self.found)})", "",
                  "| # | Titre | Auteurs | Année | Revue | Citations | Cité par l'article | Source |",
                  "|---|---|---|---|---|---|---|---|"]
        for i, a in enumerate(self.found, 1):
            flag = "" if a.verifie else " ⚠"
            titre = f"[{a.titre}]({a.url})" if a.url else a.titre
            lines.append(f"| {i} | {titre}{flag} | {a.auteurs} | {a.annee} | {a.revue} | "
                         f"{'' if a.citations is None else a.citations} | {'oui' if a.cite else 'non'} | {a.source} |")
        if any(not a.verifie for a in self.found):
            lines += ["", "⚠ Référence proposée par l'IA sans accès web : à vérifier avant usage."]
        lines += ["", "## Résumés", ""]
        for a in self.found:
            lines += [f"### {a.titre}", "", f"*{a.auteurs} — {a.annee} — {a.revue}"
                      f"{' — doi:' + a.doi if a.doi else ''}*", "", a.resume or "_(résumé indisponible)_", ""]
        if not self.found:
            lines += ["Aucun article trouvé : vérifier les sources (réseau, clés) ou élargir les requêtes."]
        return "\n".join(lines)

    def _step_comparaison(self) -> str:
        if not self.found:
            self.data["comparaison"] = []
            return "Aucun article à comparer (la recherche bibliographique n'a rien retourné)."
        parts, results = [], []
        lots = [self.found[i:i + BATCH] for i in range(0, len(self.found), BATCH)]
        s = self.doc.sections
        for n, lot in enumerate(lots, 1):
            if self.cancelled:
                break
            self.emit("log", "comparaison", f"Lot {n}/{len(lots)} ({len(lot)} articles)")
            rep = self.ask(prompts.COMPARAISON.format(
                lot=f"{n}/{len(lots)}", contributions=self.article_summary(),
                titre=self.doc.title or "(absent)", resume=self.doc.abstract[:2500] or "(absent)",
                methodes=s.get("methodes", "")[:5000] or "(non détectées)",
                resultats=s.get("resultats", "")[:5000] or "(non détectés)",
                documents="\n\n".join(a.brief() for a in lot)))
            js = extract_json(rep)
            results += [r for r in js if isinstance(r, dict)] if isinstance(js, list) else []
            parts.append(strip_json(rep))
        results.sort(key=lambda r: -float(r.get("score") or 0))
        self.data["comparaison"] = results
        cited = {a.ident: a.cite for a in self.found}
        table = ["## Classement des articles", "",
                 "| Article | Catégorie | Score | Problème | Méthode | Données | Résultats | Couvertes | Cité |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for r in results:
            sim = r.get("similarite") or {}
            sims = " | ".join(str(sim.get(k, "—")) for k in ("probleme", "methode", "donnees", "resultats"))
            ident = str(r.get("identifiant"))
            table.append(f"| {ident} | {r.get('categorie')} | {r.get('score')} | {sims} | "
                         f"{', '.join(r.get('contributions_couvertes') or [])} | "
                         f"{'oui' if cited.get(ident) else 'non'} |")
        return "\n".join(table) + "\n\n## Comparaisons détaillées\n\n" + "\n\n".join(parts)

    def _comparison_text(self) -> str:
        return json.dumps(self.data.get("comparaison") or [], ensure_ascii=False, indent=1)[:20_000]

    def _step_originalite(self) -> str:
        rep = self.ask(prompts.ORIGINALITE.format(article=self.article_summary(),
                                                  comparaison=self._comparison_text(), non_cites=self.not_cited()))
        self.data["originalite"] = extract_json(rep) or {}
        return strip_json(rep)

    def _step_methodologie(self) -> str:
        rep = self.ask(self.with_article(self.text_for(METHODES_KEYS),
                                         prompts.METHODOLOGIE.format(article=self.article_summary())))
        self.data["methodologie"] = extract_json(rep) or {}
        return strip_json(rep)

    def _step_references(self) -> str:
        refs, check = self.doc.references, []
        if refs and self.opt.verify_refs:
            self.emit("log", "references", f"Vérification de {min(len(refs), 80)} référence(s) dans Crossref…")
            try:
                check = CrossrefSource(self.cfg).verify(refs)
            except Exception as e:
                self.emit("log", "references", f"Crossref : échec ({e})")
        self.data["verification_references"] = check
        stats = {k: v for k, v in self.doc.stats().items()
                 if k in ("nb_references", "references_avec_doi", "annees_references", "appels_citations")}
        rows = "\n".join(f"[{r['n']}] {r['statut']} — sim. {r['similarite']} — trouvé : {r['titre_trouve'][:120]}"
                         f" {r['doi_trouve']}" + (f" — ALERTE : {r['alerte']}" if r.get("alerte") else "")
                         for r in check) or "(non réalisé)"
        rep = self.ask(prompts.REFERENCES.format(
            stats=json.dumps(stats, ensure_ascii=False, indent=1), verification=rows[:15_000],
            non_cites=self.not_cited(), references=self.doc.references_text[:20_000] or "(bibliographie non détectée)"))
        self.data["references"] = extract_json(rep) or {}
        table = []
        if check:
            table = ["## Contrôle automatique (Crossref)", ""]
            alerts = [r for r in check if r.get("alerte")]
            if alerts:
                table += ["**⚠ Références rétractées ou retirées (Crossref / Retraction Watch) :**", ""]
                table += [f"- [{r['n']}] {r['titre_trouve'][:120]} — {r['alerte']}" for r in alerts] + [""]
            table += ["| N° | Statut | Similarité | Titre trouvé | DOI | Alerte |", "|---|---|---|---|---|---|"]
            table += [f"| {r['n']} | {r['statut']} | {r['similarite']} | {r['titre_trouve'][:90]} | {r['doi_trouve']} "
                      f"| {r.get('alerte', '')} |" for r in check]
            table += ["", "*Une référence non trouvée n'est pas forcément fausse (livre, rapport, actes non indexés).*",
                      "", ""]
        return "\n".join(table) + strip_json(rep)

    def _step_ameliorations(self) -> str:
        found = []
        for step in ("structure", "originalite", "methodologie", "references"):
            d = self.data.get(step)
            if isinstance(d, dict):
                found += d.get("anomalies", [])
        elements = "\n".join(f"- {e['libelle']} : {'présent' if e['present'] else 'ABSENT'} {e['note']}"
                             for e in self.doc.elements().values())
        rep = self.ask(prompts.AMELIORATIONS.format(
            elements=elements, anomalies=json.dumps(found, ensure_ascii=False, indent=1),
            originalite=self.md.get("originalite", "(non réalisée)")[:12_000],
            titre=self.doc.title or "(titre absent)", resume=self.doc.abstract[:3000] or "(résumé absent)"))
        self.data["ameliorations"] = extract_json(rep) or {"anomalies": found}
        return strip_json(rep)

    # -- review : contexte → prompt → reviewers et éditeur → recommandations ---------------
    def _review_cfg(self) -> review.ReviewConfig:
        return self.opt.review or review.ReviewConfig()

    def _fiche(self) -> str:
        """Fiche de contexte de l'article (étape « contexte »), sinon titre et résumé."""
        f = self.md.get("contexte") or (self.saved.get("contexte") or {}).get("fiche", "")
        return f[:20_000] if f else f"Titre : {self.doc.title}\nRésumé : {self.doc.abstract[:3000]}"

    def _step_contexte(self) -> str:
        rep = self.ask(self.with_article(self.text, review.CONTEXTE))
        self.data["contexte"] = {"fiche": strip_json(rep), "donnees": extract_json(rep) or {}}
        return strip_json(rep)

    def _step_prompt_review(self) -> str:
        c = self._review_cfg()
        profils = review.profiles_for(c)
        rep = self.ask(review.GENERATEUR.format(
            contexte=review.context(c), mission=review.MISSION, severite=review.severity(c), fiche=self._fiche(),
            profils="\n".join(f"- Reviewer {n} : {review.PROFILS[p][1]}" for n, p in enumerate(profils, 1))))
        js = extract_json(rep)
        js = js if isinstance(js, dict) else {}
        grille = [g for g in js.get("grille") or [] if isinstance(g, dict) and g.get("critere")]
        for g in grille:
            g["critere"] = review_key(g["critere"])
            g.setdefault("libelle", g["critere"])
            g["poids"] = float(g.get("poids") or 0) or 10
        self.data["prompt_review"] = {"prompt": js.get("prompt") or strip_json(rep), "grille": grille or review.GRILLE_DEFAUT,
                                      "focus": js.get("focus") or [], "seuils": js.get("seuils") or {},
                                      "points_de_vigilance": js.get("points_de_vigilance") or []}
        return strip_json(rep)

    def _step_review(self) -> str:
        c = self._review_cfg()
        score, label, _, details, alerts = review.difficulty(c)
        ctx, sev = review.context(c), review.severity(c)
        gen = self.data.get("prompt_review") or {}
        prompt = gen.get("prompt") or f"Tu es reviewer pour cette revue.\n{review.MISSION}\nSévérité : {sev}"
        grille = gen.get("grille") or review.GRILLE_DEFAUT
        focus = {int(f.get("reviewer", 0) or 0): f.get("focus", "") for f in gen.get("focus") or [] if isinstance(f, dict)}
        profils = review.profiles_for(c)
        grille_txt = "\n".join(f"- {g['critere']} ({g['libelle']}, poids {g['poids']:g}) : {g.get('attentes', '')}"
                               for g in grille)

        def reviewer(n: int, prof: str) -> tuple[str, dict] | None:
            if self.cancelled:  # interruption : les reviewers pas encore commencés ne partent pas
                return None
            self.emit("log", "review", f"Reviewer {n}/{len(profils)} : {review.PROFILS[prof][0]}")
            rep = self.ask(self.with_article(self.text, review.REVIEWER.format(
                n=n, total=len(profils), prompt=prompt, profil=review.PROFILS[prof][1],
                focus=focus.get(n) or review.PROFILS[prof][1], aveugle=review.AVEUGLE if c.evaluation == "double" else "",
                contexte=ctx, grille=grille_txt, fiche=self._fiche(),
                notes=", ".join(f'"{g["critere"]}": 0' for g in grille))))
            js = extract_json(rep)
            js = js if isinstance(js, dict) else {}
            notes = {review_key(k): v for k, v in (js.get("notes") or {}).items() if isinstance(v, (int, float))}
            self.emit("advance", "review", f"Rapport du reviewer {n} reçu"
                      f"{' : ' + str(js.get('recommandation')) if js.get('recommandation') else ''}")
            return (f"## Reviewer {n} — {review.PROFILS[prof][0]}\n\n{strip_json(rep)}",
                    {**js, "notes": notes, "reviewer": n, "profil": prof, "profil_libelle": review.PROFILS[prof][0],
                     "note_ponderee": review.weighted(notes, grille)})

        # Reviewers en parallèle (réglage « parallele », 2 par défaut) : le texte de l'article, déjà envoyé à
        # l'étape contexte, est relu depuis le cache de l'IA ; les rapports gardent l'ordre des reviewers.
        workers = max(1, min(int(self.cfg.get("parallele", 2) or 1), len(profils)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(reviewer, n, prof) for n, prof in enumerate(profils, 1)]
            results = [r for r in (f.result() for f in futures) if r]  # une erreur (quota…) remonte comme avant
        reports, data = [r for r, _ in results], [d for _, d in results]
        self.emit("log", "review", "Décision de l'éditeur…")
        scores = ", ".join(f"reviewer {d['reviewer']} : {d['note_ponderee']}" for d in data) or "—"
        rep = self.ask(review.EDITEUR.format(
            contexte=ctx, severite=sev, seuils=json.dumps(gen.get("seuils") or {}, ensure_ascii=False), scores=scores,
            fiche=self._fiche(), rapports="\n\n".join(reports)[:60_000], delai=review.DELAIS[c.delai][0]))
        editeur = extract_json(rep)
        editeur = editeur if isinstance(editeur, dict) else {}
        decision = strip_json(rep)
        # extraction des informations sur l'exercice de review
        b = review.bilan(data, editeur, grille, gen.get("seuils") or {})
        result = {"parametres": c.to_dict(), "difficulte": score, "palier": label, "bilan": b, "reviewers": data,
                  "editeur": editeur, "decision_texte": decision, "prompt_review": gen,
                  "contexte": self.data.get("contexte") or {}}
        self.data["review"] = result
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "review.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        head = ["## Paramètres de la review", "", ctx, "",
                f"**Difficulté estimée : {score}/100 — {label}** `{review.text_bar(score, 100)}`", "",
                "Détail : " + " ; ".join(details) + "."]
        head += [""] + [f"> ⚠ {a}" for a in alerts]
        return ("\n".join(head) + "\n\n" + review.bilan_md(b) + "\n\n# Décision de l'éditeur\n\n" + decision
                + "\n\n# Rapports des reviewers\n\n" + "\n\n".join(reports))

    def _step_recommandations(self) -> str:
        rv = self.data.get("review") or self.saved
        if not rv.get("bilan"):
            raise ValueError("aucune review à exploiter : lancer d'abord la review (onglet Review)")
        c = review.ReviewConfig.from_dict(rv.get("parametres") or {})
        preoc = "\n".join(f"- Reviewer {r.get('reviewer')} {m.get('id', '')} ({m.get('section', '')}) : "
                          f"{m.get('constat', '')} → {m.get('attendu', '')}"
                          for r in rv.get("reviewers") or [] for m in r.get("majeures") or [] if isinstance(m, dict))
        rep = self.ask(review.RECOMMANDATIONS.format(
            contexte=review.context(c), fiche=self._fiche(), bilan=review.bilan_md(rv["bilan"]),
            decision=(rv.get("decision_texte") or "")[:15_000], preoccupations=preoc[:15_000] or "(non extraites)",
            titre=self.doc.title or "(titre absent)", resume=self.doc.abstract[:3000] or "(résumé absent)",
            delai=review.DELAIS[c.delai][0]))
        js = extract_json(rep)
        self.data["recommandations"] = js if isinstance(js, dict) else {}
        return strip_json(rep)

    def _step_rapport(self) -> str:
        titles = {s[0]: s[2] for s in STEPS}
        sommaires = "\n\n".join(f"=== {titles[k]} ===\n{v[:5000]}" for k, v in self.md.items())
        return self.ask(prompts.RAPPORT.format(
            sommaires=sommaires, provider=self.provider.label,
            sources=", ".join(self.opt.sources) or "aucune", date=f"{datetime.now():%d/%m/%Y}"))

    # -- exécution ---------------------------------------------------------
    def _restore(self) -> None:
        """Reprise : données et articles trouvés des étapes déjà faites (donnees.json du dossier)."""
        f = self.out / "donnees.json"
        if not f.exists():
            return
        with contextlib.suppress(ValueError, TypeError):
            old = json.loads(f.read_text(encoding="utf-8"))
            self.data.update(old.get("donnees") or {})
            self.found = [Article(**a) for a in old.get("articles_trouves") or []]

    def _done_before(self, sid: str, file: str, title: str) -> bool:
        """Document de l'étape déjà produit (reprise) : relu sans nouvel appel à l'IA."""
        path = self.out / f"{file}.md"
        if not (self.opt.reprendre and path.exists()):
            return False
        body = path.read_text(encoding="utf-8")
        self.md[sid] = body.split(f"<i>{CREDIT}</i></div>", 1)[-1].strip()  # sans l'en-tête ajouté par write()
        self.emit("start", sid, title)
        self.emit("done", sid, f"{path} (repris, sans appel à l'IA)")
        return True

    def run(self) -> Path:
        if self.opt.confidentiel:
            local = self.provider.name == "ollama"
            self.emit("log", "", "Mode confidentiel : pas de recherche web par l'IA ; seuls des mots-clés vont aux bases "
                      "bibliographiques. " + ("IA locale (Ollama) : le texte reste sur la machine." if local else
                      f"Le texte du manuscrit est tout de même envoyé à {self.provider.label} ; seule l'IA locale "
                      "Ollama le garde sur la machine."))
        if self.opt.reprendre:
            self._restore()
        for sid, file, title in ALL_STEPS:
            if sid not in self.opt.steps:
                continue
            if self.cancelled:
                self.emit("log", "", "Analyse interrompue.")
                break
            if self._done_before(sid, file, title):
                continue
            self.emit("start", sid, title)
            try:
                body = getattr(self, f"_step_{sid}")()
                self.md[sid] = body
                path = self.write(file, title, body)
                self.emit("done", sid, str(path))
            except Exception as e:
                self.emit("error", sid, f"{type(e).__name__} : {e}")
                if QUOTA.search(str(e)):
                    self.emit("log", sid, "Limite d'usage de l'IA atteinte : analyse arrêtée. "
                              "Relancer plus tard ou choisir une autre IA.")
                    break
        self._finish()
        self.emit("finished", "", str(self.out))
        return self.out

    def _finish(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        data = dict(self.data)
        old = self.out / "donnees.json"
        if old.exists():  # dossier complété : on garde les données des étapes précédentes
            with contextlib.suppress(ValueError):
                data = {**json.loads(old.read_text(encoding="utf-8")).get("donnees", {}), **data}
        meta = {"article": str(self.doc.path), "statistiques": self.doc.stats(), "ia": self.provider.name,
                "modele": self.provider.model, "sources": self.opt.sources, "donnees": data,
                "articles_trouves": [a.to_dict() for a in self.found]}
        (self.out / "donnees.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        files = sorted(self.out.glob("[0-9][0-9]_*.md"))
        index = [f"# Analyse de l'article {self.doc.path.name}", ""] + [f"- [{f.stem}]({f.name})" for f in files]
        (self.out / "index.md").write_text("\n".join(index) + "\n", encoding="utf-8")
        if not files:
            return
        full = self.out / f"{self.report_name}.md"
        full.write_text("\n\n\\newpage\n\n".join(f.read_text(encoding="utf-8") for f in files), encoding="utf-8")
        if self.opt.export and shutil.which("pandoc"):
            for ext in ("docx", "html"):
                cmd = ["pandoc", str(full), "-o", str(full.with_suffix(f".{ext}")),
                       "--metadata", f"title=Analyse de l'article {self.doc.path.name}",
                       "--metadata", f"author={CREDIT}", "--toc"]
                if ext == "html":
                    cmd += ["--standalone", "--embed-resources"]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
                if r.returncode:
                    self.emit("log", "", f"export {ext} échoué : {r.stderr[:200]}")
