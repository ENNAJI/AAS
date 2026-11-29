# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Catalogue des revues scientifiques (OpenAlex), classées par discipline, quartile et impact ; enrichissement
facultatif par SCImago (fichier CSV) et Elsevier (SJR, SNIP, CiteScore) ; règles de review déduites de la revue."""

from __future__ import annotations

import contextlib
import csv
import gzip
import json
import time
from bisect import bisect_right
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx

from .config import CONFIG_PATH
from .review import EVALUATIONS, INDEXATIONS, NIVEAUX, ReviewConfig

CACHE = CONFIG_PATH.parent / "revues.json.gz"
API = "https://api.openalex.org/sources"
FILTER = "type:journal,works_count:>100,summary_stats.2yr_mean_citedness:>0"
SELECT = ("id,display_name,issn_l,issn,host_organization_name,country_code,summary_stats,works_count,cited_by_count,"
          "is_oa,is_in_doaj,apc_usd,is_core,listed_in")
# Tranches de volume publié téléchargées en parallèle ; sans clé, OpenAlex ne pagine que 10 000 résultats
# par requête : les tranches sont redécoupées jusqu'à passer sous cette limite.
SLICES = [(101, 300), (301, 700), (701, 1500), (1501, 3000), (3001, 7000), (7001, 20000), (20001, 10**8)]
MAX_PAGED = 9_800
RESERVE = 250  # requêtes OpenAlex gardées pour les recherches bibliographiques du jour
MEGA = ("plos one", "scientific reports", "peerj", "heliyon", "ieee access", "cureus", "f1000research", "bmj open",
        "sage open", "royal society open science", "frontiers in", "applied sciences", "sustainability", "sensors",
        "electronics", "buildings", "remote sensing", "materials", "energies", "processes", "machines", "symmetry",
        "mathematics", "water", "polymers", "molecules", "nutrients", "cells", "discover ")
LISTS = {"medline": "MEDLINE", "erih-plus": "ERIH PLUS", "doyens": "Liste des doyens", "cwts-core": "CWTS (cœur)",
         "norway-2": "Norvège niveau 2", "norway-1": "Norvège niveau 1", "jufo-3": "JUFO 3 (Finlande)",
         "jufo-2": "JUFO 2", "jufo-1": "JUFO 1", "anvur-class-a": "ANVUR classe A (Italie)",
         "anvur-scientific": "ANVUR scientifique", "ki-jl-3": "KI niveau 3", "vabb-shw": "VABB-SHW (Flandre)",
         "dongbi-a": "Dongbi A", "poland-200": "Pologne 200 pts", "poland-140": "Pologne 140 pts",
         "russia-white-list-1": "Liste blanche Russie 1", "doaj": "DOAJ"}

# Revues multidisciplinaires (leurs thèmes OpenAlex, très dispersés, les classeraient mal)
MULTI = {"nature", "science", "proceedings of the national academy of sciences", "plos one", "scientific reports",
         "science advances", "nature communications", "heliyon", "iscience", "royal society open science", "peerj",
         "national science review", "philosophical transactions of the royal society a", "sage open",
         "proceedings of the royal society b", "cell reports", "patterns", "pnas nexus", "plos biology"}
# Domaines OpenAlex, à part : « Social Sciences » est à la fois un domaine et une discipline
DOMAINES_FR = {"Health Sciences": "Sciences de la santé", "Life Sciences": "Sciences de la vie",
               "Physical Sciences": "Sciences physiques et ingénierie",
               "Social Sciences": "Sciences humaines et sociales"}
FR = {  # disciplines OpenAlex (classification ASJC de Scopus)
    "Agricultural and Biological Sciences": "Agronomie et biologie", "Arts and Humanities": "Arts et humanités",
    "Biochemistry, Genetics and Molecular Biology": "Biochimie, génétique et biologie moléculaire",
    "Business, Management and Accounting": "Gestion, management et comptabilité",
    "Chemical Engineering": "Génie chimique", "Chemistry": "Chimie", "Computer Science": "Informatique",
    "Decision Sciences": "Sciences de la décision", "Dentistry": "Odontologie",
    "Earth and Planetary Sciences": "Sciences de la Terre et des planètes",
    "Economics, Econometrics and Finance": "Économie, économétrie et finance", "Energy": "Énergie",
    "Engineering": "Ingénierie", "Environmental Science": "Sciences de l'environnement",
    "Health Professions": "Professions de santé", "Immunology and Microbiology": "Immunologie et microbiologie",
    "Materials Science": "Science des matériaux", "Mathematics": "Mathématiques", "Medicine": "Médecine",
    "Neuroscience": "Neurosciences", "Nursing": "Soins infirmiers",
    "Pharmacology, Toxicology and Pharmaceutics": "Pharmacologie, toxicologie et pharmacie",
    "Physics and Astronomy": "Physique et astronomie", "Psychology": "Psychologie",
    "Social Sciences": "Sciences sociales", "Veterinary": "Médecine vétérinaire",
}


def list_label(code: str) -> str:
    """Nom lisible d'une liste institutionnelle OpenAlex (ex. poland-100 → Pologne 100 pts)."""
    if code in LISTS:
        return LISTS[code]
    for prefix, name in (("poland-", "Pologne {} pts"), ("norway-", "Norvège niveau {}"), ("jufo-", "JUFO {}")):
        if code.startswith(prefix):
            return name.format(code[len(prefix):])
    return code


@dataclass
class Journal:
    id: str
    nom: str
    issn: list[str] = field(default_factory=list)
    editeur: str = ""
    pays: str = ""
    citations_2ans: float = 0.0  # moyenne des citations à 2 ans (équivalent ouvert du facteur d'impact)
    h: int = 0
    i10: int = 0
    articles: int = 0
    citations: int = 0
    oa: bool = False
    doaj: bool = False
    apc: int | None = None
    coeur: bool = False  # CWTS : revue du cœur de la littérature internationale
    listes: list[str] = field(default_factory=list)
    domaine: str = ""
    discipline: str = ""
    sous_discipline: str = ""
    # calculés à partir du catalogue
    quartile: str = ""  # quartile estimé dans la discipline (citations à 2 ans)
    centile: float = 0.0  # rang dans la discipline (100 = meilleure)
    centile_h: float = 0.0
    # SCImago (CSV importé) / Elsevier
    sjr: float | None = None
    sjr_quartile: str = ""
    sjr_categories: str = ""
    snip: float | None = None
    citescore: float | None = None

    @property
    def q(self) -> str:
        return self.sjr_quartile or self.quartile

    def ligne(self) -> str:
        sjr = f" · SJR {self.sjr:.2f}" if self.sjr else ""
        return f"{self.q or '--'} · IF≈{self.citations_2ans:5.1f}{sjr} · h {self.h:<4} · {self.nom}"


def _record(s: dict, topics: dict | None = None) -> Journal:
    st = s.get("summary_stats") or {}
    j = Journal(id=s["id"].rsplit("/", 1)[-1], nom=s.get("display_name") or "", issn=s.get("issn") or [],
                editeur=s.get("host_organization_name") or "", pays=s.get("country_code") or "",
                citations_2ans=round(st.get("2yr_mean_citedness") or 0, 2), h=st.get("h_index") or 0,
                i10=st.get("i10_index") or 0, articles=s.get("works_count") or 0, citations=s.get("cited_by_count") or 0,
                oa=bool(s.get("is_oa")), doaj=bool(s.get("is_in_doaj")), apc=s.get("apc_usd"),
                coeur=bool(s.get("is_core")), listes=s.get("listed_in") or [])
    if topics:
        j.domaine, j.discipline, j.sous_discipline = topics
    return j


def _topics(s: dict) -> tuple[str, str, str]:
    """Discipline principale : champ qui cumule la plus grande part des thèmes de la revue."""
    share: dict[tuple[str, str], float] = {}
    sub: dict[str, tuple[str, float]] = {}
    for t in s.get("topic_share") or []:
        key = ((t.get("domain") or {}).get("display_name", ""), (t.get("field") or {}).get("display_name", ""))
        share[key] = share.get(key, 0) + (t.get("value") or 0)
        sname = (t.get("subfield") or {}).get("display_name", "")
        if (t.get("value") or 0) > sub.get(key[1], ("", -1))[1]:
            sub[key[1]] = (sname, t.get("value") or 0)
    if not share:
        return "", "", ""
    if (s.get("display_name") or "").lower() in MULTI:
        return "Multidisciplinaire", "Multidisciplinaire", ""
    dom, fld = max(share, key=share.get)
    return DOMAINES_FR.get(dom, dom), FR.get(fld, fld), sub.get(fld, ("", 0))[0]


class Catalogue:
    def __init__(self, journals: list[Journal] | None = None, updated: str = ""):
        self.journals = journals or []
        self.updated = updated
        self.sjr_source = ""
        self.rank()

    # -- persistance -------------------------------------------------------
    @classmethod
    def load(cls, path: Path = CACHE) -> Catalogue:
        if not path.exists():
            return cls()
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                d = json.load(f)
            return cls([Journal(**j) for j in d["revues"]], d.get("mis_a_jour", ""))
        except (OSError, ValueError, KeyError, TypeError):
            return cls()

    def save(self, path: Path = CACHE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump({"mis_a_jour": self.updated, "revues": [j.__dict__ for j in self.journals]}, f,
                      ensure_ascii=False)
        tmp.replace(path)

    # -- classement --------------------------------------------------------
    def rank(self) -> None:
        """Quartile et centile de chaque revue dans sa discipline (citations moyennes à 2 ans, indice h)."""
        groups: dict[str, list[Journal]] = {}
        for j in self.journals:
            groups.setdefault(j.discipline or "Non classée", []).append(j)
        for js in groups.values():
            cites = sorted(j.citations_2ans for j in js)
            hs = sorted(j.h for j in js)
            n = len(js)
            for j in js:
                j.centile = round(100 * bisect_right(cites, j.citations_2ans) / n, 1)
                j.centile_h = round(100 * bisect_right(hs, j.h) / n, 1)
                j.quartile = "Q1" if j.centile >= 75 else "Q2" if j.centile >= 50 else "Q3" if j.centile >= 25 else "Q4"

    def disciplines(self) -> list[tuple[str, int]]:
        """(« Domaine › Discipline », nombre de revues), triés par domaine puis discipline."""
        count: dict[str, int] = {}
        for j in self.journals:
            key = f"{j.domaine or 'Autre'} › {j.discipline or 'Non classée'}"
            count[key] = count.get(key, 0) + 1
        return sorted(count.items())

    def find(self, discipline: str = "", text: str = "", quartile: str = "", limit: int = 400) -> list[Journal]:
        text = text.lower().strip()
        out = []
        for j in self.journals:
            if discipline and f"{j.domaine or 'Autre'} › {j.discipline or 'Non classée'}" != discipline:
                continue
            if quartile and j.q != quartile:
                continue
            if text and text not in j.nom.lower() and not any(text.replace("-", "") in i.replace("-", "") for i in j.issn):
                continue
            out.append(j)
        out.sort(key=lambda j: (-(j.sjr or 0), -j.citations_2ans))
        return out[:limit]

    # -- SCImago -----------------------------------------------------------
    def merge_scimago(self, path: Path) -> int:
        """Ajoute SJR, quartile SJR et catégories depuis le CSV de scimagojr.com (téléchargé dans un navigateur)."""
        by_issn = {i.replace("-", ""): j for j in self.journals for i in j.issn}
        n = 0
        with path.open(encoding="utf-8", errors="replace", newline="") as f:
            for row in csv.DictReader(f, delimiter=";"):
                for issn in (row.get("Issn") or "").split(","):
                    j = by_issn.get(issn.strip())
                    if j:
                        try:
                            j.sjr = float((row.get("SJR") or "").replace(",", ".")) or None
                        except ValueError:
                            j.sjr = None
                        q = (row.get("SJR Best Quartile") or "").strip()
                        j.sjr_quartile = q if q in ("Q1", "Q2", "Q3", "Q4") else ""
                        j.sjr_categories = (row.get("Categories") or "")[:300]
                        n += 1
                        break
        self.sjr_source = f"{path.name} ({n} revues)"
        return n


def find_scimago() -> Path | None:
    """Dernier fichier scimagojr*.csv dans Téléchargements / Downloads / le dossier de configuration."""
    dirs = [Path.home() / "Téléchargements", Path.home() / "Downloads", CONFIG_PATH.parent]
    files = [f for d in dirs if d.is_dir() for f in d.glob("scimagojr*.csv")]
    return max(files, key=lambda f: f.stat().st_mtime) if files else None


# --- mise à jour depuis OpenAlex ------------------------------------------------------------------

def budget(cfg: dict) -> int | None:
    """Requêtes OpenAlex restantes aujourd'hui (None : inconnu)."""
    try:
        r = httpx.get(API, params=_params(cfg, {"filter": "type:journal", "per-page": 1, "select": "id"}), timeout=20)
        return int(r.headers.get("x-ratelimit-remaining", ""))
    except (httpx.HTTPError, ValueError):
        return None


def _params(cfg: dict, extra: dict) -> dict:
    p = dict(extra)
    if cfg.get("keys", {}).get("openalex"):
        p["api_key"] = cfg["keys"]["openalex"]
    if cfg.get("contact_email"):
        p["mailto"] = cfg["contact_email"]
    return p


def _get(c: httpx.Client, cfg: dict, params: dict) -> dict:
    for attempt in range(4):
        r = c.get(API, params=_params(cfg, params))
        if r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(2 * (attempt + 1))
    r.raise_for_status()
    return r.json()


def _count(cfg: dict, flt: str) -> int:
    with httpx.Client(timeout=60) as c:
        return _get(c, cfg, {"filter": flt, "per-page": 1, "select": "id"})["meta"]["count"]


def _slices(cfg: dict) -> list[str]:
    """Filtres de tranches ; sans clé, chaque tranche doit compter moins de 10 000 revues."""
    if cfg.get("keys", {}).get("openalex"):
        return [f"{FILTER},works_count:{a}-{b}" for a, b in SLICES]
    out, todo = [], list(SLICES)
    while todo:
        a, b = todo.pop()
        flt = f"{FILTER},works_count:{a}-{b}"
        if b - a < 2 or _count(cfg, flt) <= MAX_PAGED:
            out.append(flt)
        else:
            mid = int((a * b) ** 0.5) if b < 10**8 else a * 3
            todo += [(a, mid), (mid + 1, b)]
    return out


def _fetch(cfg: dict, flt: str, select: str, progress: Callable[[int], None]) -> list[dict]:
    """Curseur avec une clé ; sinon pages numérotées (limitées à 10 000 résultats)."""
    out, cursor, page = [], "*", 1
    key = bool(cfg.get("keys", {}).get("openalex"))
    with httpx.Client(timeout=60) as c:
        while True:
            params = {"filter": flt, "select": select, "per-page": 200}
            params.update({"cursor": cursor} if key else {"page": page})
            d = _get(c, cfg, params)
            res = d.get("results", [])
            out += res
            progress(len(res))
            cursor, page = d.get("meta", {}).get("next_cursor"), page + 1
            if not res or (key and not cursor) or (not key and (len(res) < 200 or page * 200 > 10_000)):
                return out


def update(cfg: dict, old: Catalogue, log: Callable[[str], None] = print) -> Catalogue | None:
    """Télécharge les métriques à jour de toutes les revues. Disciplines : téléchargées seulement pour les revues
    nouvelles (première construction : toutes). None si le budget OpenAlex du jour ne suffit pas."""
    known = {j.id: (j.domaine, j.discipline, j.sous_discipline) for j in old.journals if j.discipline}
    first = len(known) < 1000
    needed = 400 + (len(old.journals) // 2000 if not first else 0)  # pages, comptages, disciplines nouvelles
    left = budget(cfg)
    if left is not None and left < needed + RESERVE and not cfg.get("keys", {}).get("openalex"):
        log(f"mise à jour reportée : {left} requêtes OpenAlex restantes aujourd'hui, {needed} nécessaires "
            "(clé gratuite OpenAlex : 10 000 requêtes par jour)")
        return None
    done = [0]

    def progress(n: int) -> None:
        done[0] += n
        if done[0] % 5000 < n:
            log(f"{done[0]} revues téléchargées…")

    select = SELECT + (",topic_share" if first else "")  # display_name déjà inclus
    with ThreadPoolExecutor(6) as ex:
        parts = ex.map(lambda flt: _fetch(cfg, flt, select, progress), _slices(cfg))
        rows = [r for part in parts for r in part]
    new = [r for r in rows if r["id"].rsplit("/", 1)[-1] not in known] if not first else []
    for i in range(0, len(new), 100):  # disciplines des revues apparues depuis la dernière mise à jour
        ids = "|".join(r["id"].rsplit("/", 1)[-1] for r in new[i:i + 100])
        extra = _fetch(cfg, f"openalex:{ids}", "id,topic_share", lambda n: None)
        topics = {e["id"]: _topics(e) for e in extra}
        for r in new[i:i + 100]:
            r["_topics"] = topics.get(r["id"])
    journals = []
    for r in rows:
        t = _topics(r) if first else (r.get("_topics") or known.get(r["id"].rsplit("/", 1)[-1]))
        journals.append(_record(r, t))
    cat = Catalogue(journals, f"{datetime.now():%d/%m/%Y %H:%M}")
    cat.save()
    log(f"catalogue à jour : {len(journals)} revues")
    return cat


def elsevier_metrics(cfg: dict, j: Journal) -> dict:
    """SJR, SNIP et CiteScore par l'API Serial Title d'Elsevier (clé gratuite dev.elsevier.com)."""
    key = cfg.get("keys", {}).get("elsevier")
    if not key or not j.issn:
        return {}
    r = httpx.get(f"https://api.elsevier.com/content/serial/title/issn/{j.issn[0]}",
                  params={"apiKey": key, "view": "STANDARD"}, headers={"Accept": "application/json"}, timeout=30)
    if r.status_code != 200:
        return {}
    e = (r.json().get("serial-metadata-response", {}).get("entry") or [{}])[0]
    val = lambda lst: float(((e.get(lst) or {}).get(lst[:-4]) or [{}])[0].get("$") or 0) or None  # noqa: E731
    out = {"sjr": val("SJRList"), "snip": val("SNIPList")}
    with contextlib.suppress(ValueError):
        out["citescore"] = float(e.get("citeScoreYearInfoList", {}).get("citeScoreCurrentMetric") or 0) or None
    return out


# --- règles de review déduites de la revue ---------------------------------------------------------

def niveau(j: Journal) -> str:
    name = j.nom.lower()
    if any(name.startswith(m) for m in MEGA) or (j.oa and j.articles > 60_000 and j.q != "Q1"):
        return "validite"
    if (j.h >= 600 and j.citations_2ans >= 10) or j.citations_2ans >= 30:  # Nature, Science, Lancet, Cell…
        return "elite"
    if j.q == "Q1":
        return "premier_plan"
    if j.q in ("Q2", "Q3"):
        return "specialisee"
    return "validite"


def review_config(j: Journal) -> tuple[ReviewConfig, list[str]]:
    """Paramètres de review déduits des métriques de la revue, avec la justification de chaque règle."""
    n = niveau(j)
    why = [f"Sélectivité « {NIVEAUX[n][0]} » : {j.q or 'quartile inconnu'}, centile {j.centile:.0f} dans la discipline, h {j.h}"
           + (", mega-journal (validité technique)" if n == "validite" and j.q in ("Q1", "Q2") else "")]
    if n == "elite" and j.h >= 1000:
        idx = "prestige"
    elif j.sjr is not None:
        idx = "scopus"
    elif j.coeur:
        idx = "wos"
    elif "medline" in j.listes:
        idx = "specialisee"
    elif j.doaj and not j.apc:
        idx = "oa_diamant"
    elif j.oa:
        idx = "oa_apc"
    else:
        idx = "non_indexee"
    why.append(f"Indexation « {INDEXATIONS[idx][0]} » : " + ", ".join(filter(None, [
        "cœur CWTS" if j.coeur else "", f"SJR {j.sjr:.2f}" if j.sjr else "", "DOAJ" if j.doaj else "",
        f"APC {j.apc} $" if j.apc else ("sans frais" if j.oa else "")])) or "aucune indexation majeure détectée")
    social = j.domaine == "Sciences humaines et sociales"
    evaluation = "double" if social or n in ("elite", "premier_plan") else "simple"
    why.append(f"Évaluation « {EVALUATIONS[evaluation][0]} » : " + ("usage dominant en sciences humaines et sociales" if social else
                                                   "revue sélective" if evaluation == "double" else "usage courant"))
    reviewers = {"elite": 3, "premier_plan": 3, "specialisee": 2, "validite": 2}[n]
    pub = j.editeur.lower()
    delai = 15 if any(p in pub for p in ("mdpi", "frontiers", "hindawi")) else {"elite": 30, "premier_plan": 30,
                                                                               "specialisee": 60, "validite": 30}[n]
    why.append(f"{reviewers} reviewers, délai {delai} jours" + (" (éditeur aux délais courts)" if delai == 15 else ""))
    profil = {"elite": "specialiste", "premier_plan": "specialiste", "specialisee": "pair", "validite": "methodologiste"}[n]
    classement = ", ".join(list_label(x) for x in j.listes if x != "cwts-core")[:200]
    c = ReviewConfig(niveau=n, indexation=idx, discipline=" / ".join(filter(None, [j.discipline, j.sous_discipline])),
                     classement=classement, quartile=j.q, impact=j.citations_2ans or None, profil=profil,
                     evaluation=evaluation, reviewers=reviewers, delai=delai)
    return c, why


# --- domaine de l'article et revues cibles ---------------------------------------------------------

@dataclass
class Target:
    journal: Journal
    articles_theme: int  # articles publiés sur les thèmes de l'article depuis 5 ans (pondérés par thème)
    type: str  # « spécialisée » ou « généraliste »
    meme_sous_discipline: bool = False  # sous-discipline principale de la revue = celle de l'article


def detect_domain(cfg: dict, title: str, abstract: str) -> dict:
    """Domaine, discipline, thèmes et mots-clés de l'article (classification OpenAlex /text, sans IA).
    Seuls le titre et le résumé sont transmis à OpenAlex."""
    with httpx.Client(timeout=60) as c:
        r = c.get("https://api.openalex.org/text", params=_params(cfg, {"title": title[:400], "abstract": abstract[:3000]}))
        r.raise_for_status()
        d = r.json()
    topics = [{"id": t["id"].rsplit("/", 1)[-1], "theme": t.get("display_name", ""), "score": round(t.get("score") or 0, 3),
               "sous_discipline": (t.get("subfield") or {}).get("display_name", ""),
               "discipline": FR.get((t.get("field") or {}).get("display_name", ""), (t.get("field") or {}).get("display_name", "")),
               "domaine": DOMAINES_FR.get((t.get("domain") or {}).get("display_name", ""), (t.get("domain") or {}).get("display_name", ""))}
              for t in d.get("topics") or []]
    if not topics:
        raise ValueError("domaine non détecté (titre et résumé trop courts ?)")
    main = topics[0]
    return {"domaine": main["domaine"], "discipline": main["discipline"], "sous_discipline": main["sous_discipline"],
            "themes": topics, "mots_cles": [k.get("display_name", "") for k in d.get("keywords") or []]}


def target_journals(cfg: dict, cat: Catalogue, domain: dict, years: int = 5) -> list[Target]:
    """Revues du catalogue qui publient sur les thèmes de l'article, classées spécialisées / généralistes."""
    since = f"{datetime.now().year - years}-01-01"
    counts: dict[str, float] = {}
    with httpx.Client(timeout=60) as c:
        for t in domain["themes"][:3]:
            r = c.get("https://api.openalex.org/works", params=_params(cfg, {
                "filter": f"topics.id:{t['id']},from_publication_date:{since},type:article",
                "group_by": "primary_location.source.id"}))
            r.raise_for_status()
            weight = 1.0 if t is domain["themes"][0] else max(min(t["score"], 1.0), 0.15)  # thème principal en tête
            for g in r.json().get("group_by") or []:
                sid = str(g.get("key", "")).rsplit("/", 1)[-1]
                counts[sid] = counts.get(sid, 0) + g.get("count", 0) * weight
    by_id = {j.id: j for j in cat.journals}
    out = []
    for sid, n in counts.items():
        j = by_id.get(sid)
        if j is None:  # dépôts d'archives, revues hors catalogue
            continue
        # généraliste : multidisciplinaire, autre discipline, mega-journal ou très gros volume en libre accès
        generic = (j.discipline in ("Multidisciplinaire", "") or j.discipline != domain["discipline"]
                   or j.nom.lower().startswith(MEGA) or (j.oa and j.articles > 30_000))
        out.append(Target(j, int(n), "généraliste" if generic else "spécialisée",
                          j.sous_discipline == domain["sous_discipline"]))
    out.sort(key=lambda t: -t.articles_theme)
    return out
