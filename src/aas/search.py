# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Recherche bibliographique : OpenAlex, Semantic Scholar, arXiv, Crossref et recherche web menée par l'IA.
Vérification des références citées par l'article (Crossref)."""

from __future__ import annotations

import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path

import httpx

from . import __version__
from .jsonutil import extract_json
from .providers import Provider

USER_AGENT = f"AAS/{__version__} (analyse d'article scientifique - ENNAJI Moh)"  # en-tête HTTP : ASCII seulement


@dataclass
class Article:
    titre: str
    auteurs: str = ""
    annee: str = ""
    revue: str = ""
    doi: str = ""
    resume: str = ""
    citations: int | None = None  # nombre de citations reçues (OpenAlex, Semantic Scholar)
    url: str = ""
    source: str = ""
    verifie: bool = True  # False : référence proposée par l'IA sans vérification en base
    cite: bool = False  # True : l'article analysé le cite déjà dans sa bibliographie

    @property
    def ident(self) -> str:
        return self.doi or self.url or self.titre[:60]

    def to_dict(self) -> dict:
        return asdict(self)

    def brief(self, max_chars: int = 1500) -> str:
        txt = (f"[{self.ident}] {self.titre} — {self.auteurs} ({self.annee}, {self.revue})"
               f"{'' if self.verifie else ' [NON VÉRIFIÉ]'}{' [DÉJÀ CITÉ]' if self.cite else ''}\n"
               f"Résumé : {self.resume}")
        return txt[:max_chars]


def norm_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, norm_title(a), norm_title(b)).ratio()


def _client() -> httpx.Client:
    return httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def _get(c: httpx.Client, url: str, params: dict) -> httpx.Response:
    """GET avec deux nouveaux essais sur limite de débit (429), erreur serveur (5xx) ou coupure réseau passagère."""
    for attempt in range(3):
        try:
            r = c.get(url, params=params)
        except httpx.TransportError:  # délai dépassé, connexion refusée ou coupée
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code != 429 and r.status_code < 500:
            return r
        time.sleep(3 * (attempt + 1))
    if r.status_code == 429:
        raise httpx.HTTPStatusError(f"limite de débit atteinte ({url.split('/')[2]})", request=r.request, response=r)
    return r


def _authors(names: list[str]) -> str:
    return ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")


def _strip_tags(s: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", s or "").split())


class OpenAlexSource:
    """OpenAlex (gratuit, sans clé) : https://docs.openalex.org"""
    name = "openalex"

    def __init__(self, cfg: dict):
        self.cfg = cfg

    @staticmethod
    def _abstract(inv: dict | None) -> str:
        if not inv:
            return ""
        pos = sorted((p, w) for w, ps in inv.items() for p in ps)
        return " ".join(w for _, w in pos)

    def search(self, queries: list[str], limit: int) -> list[Article]:
        out: list[Article] = []
        params = {"per-page": min(limit, 50)}
        if self.cfg.get("contact_email"):
            params["mailto"] = self.cfg["contact_email"]
        if self.cfg.get("keys", {}).get("openalex"):
            params["api_key"] = self.cfg["keys"]["openalex"]
        with _client() as c:
            for q in queries:
                r = _get(c, "https://api.openalex.org/works", {**params, "search": q})
                r.raise_for_status()
                for w in r.json().get("results", []):
                    loc = w.get("primary_location") or {}
                    out.append(Article(
                        titre=w.get("title") or w.get("display_name") or "",
                        auteurs=_authors([a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])]),
                        annee=str(w.get("publication_year") or ""),
                        revue=(loc.get("source") or {}).get("display_name", "") or "",
                        doi=(w.get("doi") or "").replace("https://doi.org/", "").lower(),
                        resume=self._abstract(w.get("abstract_inverted_index"))[:2500],
                        citations=w.get("cited_by_count"), url=w.get("doi") or w.get("id", ""), source="openalex"))
        return out


class SemanticScholarSource:
    """Semantic Scholar Graph API (sans clé : débit limité ; clé gratuite sur demande)."""
    name = "semantic_scholar"

    def __init__(self, cfg: dict):
        self.cfg, self.key = cfg, cfg.get("keys", {}).get("semantic_scholar", "")

    def search(self, queries: list[str], limit: int) -> list[Article]:
        out: list[Article] = []
        fields = "title,authors,year,venue,abstract,externalIds,url,citationCount"
        with _client() as c:
            if self.key:
                c.headers["x-api-key"] = self.key
            for q in queries:
                r = _get(c, "https://api.semanticscholar.org/graph/v1/paper/search",
                         {"query": q, "limit": min(limit, 100), "fields": fields})
                if r.status_code == 429:
                    raise httpx.HTTPStatusError("débit limité sans clé : demander une clé gratuite (S2_API_KEY)",
                                                request=r.request, response=r)
                r.raise_for_status()
                for p in r.json().get("data", []) or []:
                    doi = ((p.get("externalIds") or {}).get("DOI") or "").lower()
                    out.append(Article(
                        titre=p.get("title") or "", auteurs=_authors([a.get("name", "") for a in p.get("authors") or []]),
                        annee=str(p.get("year") or ""), revue=p.get("venue") or "", doi=doi,
                        resume=(p.get("abstract") or "")[:2500], citations=p.get("citationCount"),
                        url=f"https://doi.org/{doi}" if doi else p.get("url", ""), source="semantic_scholar"))
        return out


class ArxivSource:
    """arXiv API (gratuit, sans clé, flux Atom)."""
    name = "arxiv"
    NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

    def __init__(self, cfg: dict):
        self.cfg = cfg

    def search(self, queries: list[str], limit: int) -> list[Article]:
        out: list[Article] = []
        with _client() as c:
            for n, q in enumerate(queries):
                if n:
                    time.sleep(3)  # consigne arXiv : une requête toutes les 3 s
                terms = " AND ".join(f"all:{w}" for w in re.findall(r"[\w-]+", q)[:8])
                r = c.get("https://export.arxiv.org/api/query",
                          params={"search_query": terms, "max_results": min(limit, 50), "sortBy": "relevance"})
                r.raise_for_status()
                for e in ET.fromstring(r.text).findall("a:entry", self.NS):
                    def get(tag: str, e: ET.Element = e) -> str:
                        return " ".join((e.findtext(tag, "", self.NS) or "").split())

                    doi = (e.findtext("arxiv:doi", "", self.NS) or "").lower()
                    out.append(Article(
                        titre=get("a:title"),
                        auteurs=_authors([a.findtext("a:name", "", self.NS) for a in e.findall("a:author", self.NS)]),
                        annee=get("a:published")[:4], revue="arXiv", doi=doi, resume=get("a:summary")[:2500],
                        url=get("a:id"), source="arxiv"))
        return out


# Notices Crossref (données Retraction Watch) qui invalident une publication citée ; les corrections simples n'alertent pas
ALERTES = {"retraction": "rétractée", "partial_retraction": "rétractée en partie", "withdrawal": "retirée",
           "removal": "supprimée", "expression_of_concern": "expression of concern"}


def retraction_alert(item: dict) -> str:
    """« rétractée (2010, notice 10.1016/…) » si Crossref signale une rétractation de la publication, sinon ""."""
    notes = []
    for u in item.get("updated-by") or []:
        label = ALERTES.get(u.get("type", ""))
        if label:
            year = ((u.get("updated") or {}).get("date-parts") or [[None]])[0][0]
            notes.append(f"{label} ({year or 'date ?'}, notice {u.get('DOI', '?')})")
    return " ; ".join(dict.fromkeys(notes))


class CrossrefSource:
    """Crossref REST API (gratuit, sans clé) : métadonnées de toutes les publications à DOI."""
    name = "crossref"
    BASE = "https://api.crossref.org/works"
    MAX_ERREURS = 3  # erreurs réseau consécutives avant d'abandonner la vérification (Crossref indisponible)

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.params = {"mailto": cfg["contact_email"]} if cfg.get("contact_email") else {}

    @staticmethod
    def to_article(it: dict, source: str = "crossref") -> Article:
        date = (it.get("issued") or {}).get("date-parts") or [[None]]
        names = [f"{a.get('family', '')} {a.get('given', '')[:1]}".strip() for a in it.get("author") or []]
        doi = (it.get("DOI") or "").lower()
        return Article(titre=" ".join(it.get("title") or []), auteurs=_authors(names),
                       annee=str(date[0][0] or ""), revue=" ".join(it.get("container-title") or []), doi=doi,
                       resume=_strip_tags(it.get("abstract", ""))[:2500], citations=it.get("is-referenced-by-count"),
                       url=f"https://doi.org/{doi}" if doi else "", source=source)

    def search(self, queries: list[str], limit: int) -> list[Article]:
        out: list[Article] = []
        with _client() as c:
            for q in queries:
                r = _get(c, self.BASE, {**self.params, "query": q, "rows": min(limit, 50)})
                r.raise_for_status()
                out += [self.to_article(it) for it in r.json().get("message", {}).get("items", [])]
        return out

    def verify(self, references: list[str], max_refs: int = 80) -> list[dict]:
        """Contrôle chaque référence : DOI résolu (titre comparé) ou recherche bibliographique (meilleur score).
        Signale aussi les publications rétractées ou retirées (champ `alerte`)."""
        from .documents import DOI, clean_doi

        out, errors = [], 0
        with _client() as c:
            for i, ref in enumerate(references[:max_refs], 1):
                m = DOI.search(ref)
                row = {"n": i, "reference": ref[:300], "doi": clean_doi(m.group(0)) if m else "", "statut": "",
                       "titre_trouve": "", "doi_trouve": "", "annee_trouvee": "", "similarite": 0.0, "alerte": ""}
                if errors >= self.MAX_ERREURS:
                    row["statut"] = "non vérifiée (Crossref indisponible)"
                    out.append(row)
                    continue
                try:
                    if row["doi"]:
                        r = _get(c, f"{self.BASE}/{row['doi']}", self.params)
                        if r.status_code == 404:
                            row["statut"], errors = "DOI introuvable", 0
                            out.append(row)
                            continue
                        r.raise_for_status()
                        item = r.json()["message"]
                    else:
                        r = _get(c, self.BASE, {**self.params, "query.bibliographic": ref[:400], "rows": 1})
                        r.raise_for_status()
                        items = r.json().get("message", {}).get("items", [])
                        if not items:
                            row["statut"], errors = "non trouvée", 0
                            out.append(row)
                            continue
                        item = items[0]
                    errors = 0
                    a = self.to_article(item)
                    # le titre trouvé doit apparaître dans la référence citée (sans le préfixe « RETRACTED: »)
                    titre = re.sub(r"^(retracted|withdrawn)\s*(article)?\s*:\s*", "", a.titre, flags=re.I)
                    sim = max(similarity(titre, ref), _contains(titre, ref))
                    row.update(titre_trouve=a.titre, doi_trouve=a.doi, annee_trouvee=a.annee, similarite=round(sim, 2))
                    if row["doi"]:
                        row["statut"] = "vérifiée" if sim >= 0.6 else "DOI ne correspond pas au titre cité"
                    else:
                        row["statut"] = "trouvée (sans DOI dans la référence)" if sim >= 0.75 else "non trouvée"
                    if row["statut"] != "non trouvée" and sim >= 0.6:  # alerte seulement si c'est bien la référence citée
                        row["alerte"] = retraction_alert(item)
                except httpx.HTTPError as e:
                    errors += 1
                    row["statut"] = f"erreur de vérification ({type(e).__name__})"
                out.append(row)
        return out


def _contains(title: str, ref: str) -> float:
    """1.0 si le titre normalisé figure tel quel dans la référence (cas des références longues)."""
    t, r = norm_title(title), norm_title(ref)
    return 1.0 if len(t) > 15 and t in r else 0.0


class AISource:
    """L'IA cherche elle-même (WebSearch pour Claude/Codex) ; sinon propose des références à vérifier."""
    name = "ia"

    def __init__(self, provider: Provider, system: str):
        self.provider, self.system = provider, system

    def search(self, queries: list[str], limit: int, article: str = "") -> list[Article]:
        web = self.provider.web_search
        consigne = (
            "Effectue une recherche bibliographique sur le web (Google Scholar, Semantic Scholar, OpenAlex, arXiv, "
            "PubMed, sites des éditeurs) avec les requêtes ci-dessous et vérifie chaque article en ouvrant sa page."
            if web else
            "Tu n'as pas accès au web : propose uniquement des articles que tu connais avec certitude "
            "(titre exact, auteurs, année) ; ils seront marqués « non vérifiés »."
        )
        prompt = (
            f"{consigne}\n\nArticle analysé :\n{article}\n\nRequêtes :\n"
            + "\n".join(f"- {q}" for q in queries)
            + f"\n\nRetourne au plus {limit} articles scientifiques pertinents (les plus proches d'abord), "
            "uniquement sous forme d'un bloc ```json contenant une liste d'objets avec les clés : "
            "titre, auteurs (3 premiers + et al.), annee, revue (revue ou conférence), doi (sans https://doi.org/, "
            "vide si inconnu), resume (3-5 phrases), url."
        )
        data = extract_json(self.provider.complete(prompt, self.system, web=web))
        out = []
        for d in data if isinstance(data, list) else []:
            if not isinstance(d, dict) or not d.get("titre"):
                continue
            a = Article(**{k: str(d.get(k, "") or "") for k in ("titre", "auteurs", "annee", "revue", "doi", "resume", "url")})
            a.doi = a.doi.lower().replace("https://doi.org/", "").strip()
            a.url = a.url or (f"https://doi.org/{a.doi}" if a.doi else "")
            a.source, a.verifie = "ia-web" if web else "ia", web
            out.append(a)
        return out[:limit]


def dedupe(items: list[Article]) -> list[Article]:
    """Fusionne les doublons (même DOI, ou titres quasi identiques : préprint arXiv et version publiée)."""
    out: list[Article] = []
    for it in items:
        twin = next((o for o in out if (it.doi and it.doi == o.doi) or norm_title(it.titre) == norm_title(o.titre)
                     or similarity(it.titre, o.titre) > 0.92), None)
        if twin is None:
            out.append(it)
            continue
        for k in ("doi", "resume", "revue", "auteurs", "annee"):  # complète la fiche conservée
            if not getattr(twin, k) and getattr(it, k):
                setattr(twin, k, getattr(it, k))
        if twin.citations is None:
            twin.citations = it.citations
        twin.verifie = twin.verifie or it.verifie
    return out


def mark_cited(items: list[Article], references: list[str], ref_dois: list[str]) -> None:
    """Signale les articles trouvés que l'article analysé cite déjà (DOI ou titre présent dans la bibliographie)."""
    refs = norm_title(" ".join(references))
    for a in items:
        t = norm_title(a.titre)
        a.cite = bool((a.doi and a.doi in ref_dois) or (len(t) > 15 and t in refs))


def dump(items: list[Article]) -> str:
    return json.dumps([i.to_dict() for i in items], ensure_ascii=False, indent=2)


# --- import d'un article par DOI ou identifiant arXiv (PDF en accès ouvert) -----------------------

ARXIV_ID = re.compile(r"^(?:arxiv:\s*|https?://arxiv\.org/(?:abs|pdf)/)?(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+(?:\.[a-z]{2})?/\d{7}(?:v\d+)?)"
                      r"(?:\.pdf)?$", re.I)


def parse_identifier(text: str) -> tuple[str, str] | None:
    """(« arxiv », id) ou (« doi », doi) si le texte saisi est un identifiant plutôt qu'un chemin, sinon None."""
    from .documents import DOI, clean_doi

    s = text.strip()
    m = ARXIV_ID.match(s)
    if m:
        return "arxiv", m.group(1)
    s = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", s, flags=re.I)
    m = DOI.fullmatch(s)
    if not m:
        return None
    doi = clean_doi(m.group(0))
    arx = re.fullmatch(r"10\.48550/arxiv\.(.+)", doi)  # DOI attribué par arXiv
    return ("arxiv", arx.group(1)) if arx else ("doi", doi)


def fetch_open_access(text: str, cfg: dict, dest: Path) -> Path:
    """Télécharge le PDF en accès ouvert d'un DOI (OpenAlex) ou d'un article arXiv dans `dest` ; renvoie son chemin."""
    ident = parse_identifier(text)
    if ident is None:
        raise ValueError(f"« {text} » n'est ni un DOI ni un identifiant arXiv")
    kind, value = ident
    with _client() as c:
        if kind == "arxiv":
            url, page = f"https://arxiv.org/pdf/{value}", f"https://arxiv.org/abs/{value}"
        else:
            params = {"mailto": cfg["contact_email"]} if cfg.get("contact_email") else {}
            r = _get(c, f"https://api.openalex.org/works/doi:{value}", params)
            if r.status_code == 404:
                raise ValueError(f"DOI {value} inconnu d'OpenAlex")
            r.raise_for_status()
            w = r.json()
            oa = w.get("open_access") or {}
            page = oa.get("oa_url") or f"https://doi.org/{value}"
            locs = [w.get("best_oa_location") or {}] + (w.get("locations") or [])
            url = next((loc["pdf_url"] for loc in locs if loc.get("pdf_url")), "")
            if not url:
                raise ValueError(f"pas de PDF en accès ouvert pour {value}"
                                 f"{'' if oa.get('is_oa') else ' (article payant)'} : le télécharger depuis {page}")
        r = c.get(url)
        if r.status_code >= 400 or not r.content.startswith(b"%PDF"):  # page d'accueil ou mur de connexion
            raise ValueError(f"le PDF de {value} n'a pas pu être téléchargé automatiquement : l'ouvrir depuis {page}")
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / (re.sub(r"[^\w.-]+", "_", f"{'arXiv' if kind == 'arxiv' else 'doi'}_{value}").strip("_") + ".pdf")
    out.write_bytes(r.content)
    return out
