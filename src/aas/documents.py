# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Lecture de l'article fourni (PDF, DOCX, DOC, ODT, RTF, TXT, MD, HTML) et pré-analyse locale de sa structure."""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

SUPPORTED = {".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt", ".md", ".html", ".htm"}

# Rubriques d'un article scientifique (IMRaD et variantes) : nom -> motifs de titre.
# L'ordre compte : la première rubrique qui correspond l'emporte.
SECTIONS = {
    "titre": r"titre|title",
    "resume": r"r(é|e)sum(é|e)|abstract|summary",
    "points_forts": r"highlights|graphical abstract|points (forts|cl(é|e)s)",
    "mots_cles": r"mots[- ]cl(é|e)s|key ?words|index terms",
    "introduction": r"introduction|contexte|background|motivation",
    "etat_de_l_art": r"(é|e)tat de l'art|travaux (connexes|ant(é|e)rieurs|existants)|revue de (la )?litt(é|e)rature"
                     r"|related works?|literature review|previous work|prior work",
    "methodes": r"(mat(é|e)riels? et )?m(é|e)thod(e|olog)(s|ie)?|mat(é|e)riels?|materials?( and methods)?|methods?"
                r"|methodology|experimental( setup| section| procedure| design)?|proc(é|e)dure exp(é|e)rimentale"
                r"|dispositif exp(é|e)rimental|protocole|approach|proposed (method|approach|model|framework)"
                r"|(the )?models?( construction| formulation| development| description| setup)?|modell?ing( approach)?"
                r"|mod(è|e)le( propos(é|e))?|mod(é|e)lisation|problem (formulation|statement)|formulation du probl(è|e)me"
                r"|system (model|description|design)|data( and methods| collection| sources)?|donn(é|e)es et m(é|e)thodes"
                r"|simulation (model|setup|framework)|research (design|framework)",
    "resultats": r"r(é|e)sultats( et discussions?)?|results( and discussions?)?|experiments?|exp(é|e)rimentations?"
                 r"|evaluation|(é|e)valuation",
    "discussion": r"discussions?|analyse des r(é|e)sultats|limit(es|ations)",
    "conclusion": r"conclusions?( et perspectives)?|conclusions? (and|et) .{3,50}|perspectives|concluding remarks"
                  r"|summary and (conclusions?|outlook)",
    "remerciements": r"remerciements|acknowledge?ments?|funding|financement",
    "declarations": r"conflicts? of interests?|competing interests?|conflits? d'int(é|e)r(ê|e)ts?|data availability"
                    r"|disponibilit(é|e) des donn(é|e)es|author contributions|contributions des auteurs|ethics.*",
    "references": r"r(é|e)f(é|e)rences( bibliographiques)?|bibliograph(ie|y)|works cited|literature cited",
    "annexes": r"annexes?|appendix|appendices|supplementary (material|information)|mat(é|e)riel suppl(é|e)mentaire",
    # métadonnées des plateformes de soumission (Editorial Manager, ScholarOne…) : isolées pour ne pas se mêler au texte
    "administratif": r"--manuscript draft--|manuscript number|article type|corresponding author|order of authors"
                     r"|suggested reviewers|opposed reviewers|cover letter|response to reviewers|funding information"
                     r"|manuscript region of origin|additional information|question|author agreement|declaration of interest.*",
}
# Rubriques gardées à leur première occurrence (page de garde et manuscrit répètent souvent titre et résumé)
# Libellés affichés (TUI, Structure.md) ; les clés de SECTIONS restent internes
LIBELLES = {"titre": "Titre", "resume": "Résumé", "points_forts": "Points forts", "mots_cles": "Mots-clés",
            "introduction": "Introduction", "etat_de_l_art": "État de l'art", "methodes": "Méthodes",
            "resultats": "Résultats", "discussion": "Discussion", "conclusion": "Conclusion",
            "remerciements": "Remerciements", "declarations": "Déclarations", "references": "Références",
            "annexes": "Annexes", "administratif": "Métadonnées de soumission", "autres": "Autres sections"}


def libelles(keys: list[str]) -> str:
    return ", ".join(LIBELLES.get(k, k) for k in keys) or "—"


FIRST_ONLY = {"titre", "resume", "mots_cles"}
# Étiquettes de métadonnées suivies de « : » en début de ligne (Editorial Manager)
ADMIN_INLINE = re.compile(r"^(manuscript number|article type|corresponding author|order of authors|suggested reviewers"
                          r"|opposed reviewers|funding information|manuscript region of origin|section/category"
                          r"|first author|corresponding author secondary information)\s*:", re.I)
MAX_ABSTRACT_WORDS = 450
# Pieds de page des plateformes de soumission : fin de la page de garde, bruit ailleurs
FOOTER = re.compile(r"^(powered by editorial manager|click here to (access/download|view linked references)"
                    r"|downloaded from |this article is protected by copyright)", re.I)
FRONT = {"titre", "resume", "mots_cles", "points_forts", "administratif"}
# Titre et résumé souvent écrits sur la même ligne que leur rubrique (« Abstract— … », « Keywords: … »)
INLINE = re.compile(r"^(abstract|r(?:é|e)sum(?:é|e)|summary|key ?words|mots[- ]cl(?:é|e)s|index terms)\s*[—–:.\-]+\s*(.{3,})",
                    re.I)
INLINE_MAP = {"abstract": "resume", "résumé": "resume", "resume": "resume", "summary": "resume"}

# Éléments principaux contrôlés et affichés en premier (structure IMRaD)
ELEMENTS = {"titre": "Titre", "resume": "Résumé", "introduction": "Introduction", "methodes": "Méthodes",
            "resultats": "Résultats", "discussion": "Discussion / conclusion", "references": "Références"}

DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>]+", re.I)
YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")


def clean_doi(doi: str) -> str:
    return doi.rstrip(".,;)]}").lower()


@dataclass
class ArticleDocument:
    path: Path
    text: str
    pages: int = 0
    sections: dict[str, str] = field(default_factory=dict)
    references: list[str] = field(default_factory=list)
    title_inferred: bool = False  # titre déduit de la première ligne, sans rubrique explicite

    @property
    def name(self) -> str:
        return self.path.stem

    @property
    def title(self) -> str:
        return self.sections.get("titre", "").strip().split("\n")[0].strip()

    @property
    def abstract(self) -> str:
        return self.sections.get("resume", "").strip()

    @property
    def keywords(self) -> list[str]:
        raw = self.sections.get("mots_cles", "").strip().split("\n\n")[0]
        raw = re.sub(r"(\w)-\n(\w)", r"\1\2", raw)  # césure de fin de ligne (« crack de-\ntection »)
        return [k.strip(" .") for k in re.split(r"[;,·•\n]", raw) if 1 < len(k.strip(" .")) < 60][:15]

    def analysis_text(self, limit: int, keys: set[str] | None = None, refs: bool = False) -> str:
        """Texte envoyé à l'IA : rubriques dans l'ordre du document, sans bibliographie ni métadonnées de soumission
        (traitées à part) ; `keys` limite aux rubriques utiles à une étape ; `refs` garde le début de la bibliographie
        (style, appels). Trop long : chaque rubrique longue est raccourcie en proportion (début conservé), au lieu de
        couper la fin de l'article."""
        skip = {"administratif"} | (set() if refs else {"references"})
        blocks = [(n, b) for n, b in section_blocks(self.text)
                  if b and n not in skip and (keys is None or n in keys or n in ("debut", "titre", "resume"))]
        if not blocks:  # aucune rubrique reconnue : texte brut
            blocks = [("debut", self.text)]
        blocks = [(n, b[:6000] + "\n[… suite de la bibliographie omise …]" if n == "references" and len(b) > 6000 else b)
                  for n, b in blocks]
        total = sum(len(b) for _, b in blocks)
        if total > limit:
            small = sum(len(b) for _, b in blocks if len(b) <= 2000)  # rubriques courtes gardées entières
            ratio = max(0.05, (limit - small) / max(1, total - small))
            cut = []
            for n, b in blocks:
                if len(b) > 2000 and len(b) * ratio < len(b):
                    keep = int(len(b) * ratio)
                    b = b[:keep].rstrip() + f"\n[… {len(b) - keep} caractères omis dans cette rubrique …]"
                cut.append((n, b))
            blocks = cut
        return "\n\n".join(b for _, b in blocks)

    @property
    def body(self) -> str:
        keys = ("introduction", "etat_de_l_art", "methodes", "resultats", "discussion", "conclusion")
        return "\n\n".join(self.sections[k] for k in keys if self.sections.get(k)).strip()

    @property
    def doi(self) -> str:
        """DOI de l'article : premier DOI trouvé avant la bibliographie."""
        head = self.text.split(self.sections.get("references", "") or "\0")[0][:6000]
        m = DOI.search(head)
        return clean_doi(m.group(0)) if m else ""

    @property
    def references_text(self) -> str:
        return "\n".join(f"[{i}] {r}" for i, r in enumerate(self.references, 1))

    def reference_dois(self) -> list[str]:
        return list(dict.fromkeys(clean_doi(m) for r in self.references for m in DOI.findall(r)))

    def elements(self) -> dict[str, dict]:
        """Présence et extrait des éléments principaux d'un article (IMRaD)."""
        s = self.sections
        values = {"titre": self.title, "resume": self.abstract, "introduction": s.get("introduction", ""),
                  "methodes": s.get("methodes", ""), "resultats": s.get("resultats", ""),
                  "discussion": (s.get("discussion", "") + "\n" + s.get("conclusion", "")).strip(),
                  "references": self.references_text or s.get("references", "")}
        out = {}
        for key, label in ELEMENTS.items():
            v = values[key]
            note = ""
            if key == "titre" and v and self.title_inferred:
                note = "déduit de la première ligne (pas de rubrique « Titre »)"
            elif key == "resume" and v:
                note = f"{len(v.split())} mots" + (f", mots-clés : {', '.join(self.keywords[:6])}" if self.keywords else "")
            elif key == "references" and v:
                note = f"{len(self.references)} référence(s), {len(self.reference_dois())} avec DOI"
            elif key == "discussion" and v:
                note = "rubriques : " + ", ".join(k for k in ("discussion", "conclusion") if s.get(k))
            out[key] = {"libelle": label, "present": bool(v), "mots": len(v.split()), "extrait": v[:400],
                        "note": note}
        return out

    def citation_stats(self) -> dict:
        """Appels de références dans le corps : numéros cités, numéros hors liste, références jamais citées."""
        body = self.text.split(self.sections.get("references", "") or "\0")[0]
        nums = set()
        for grp in re.findall(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]", body):
            for part in re.split(r"\s*,\s*", grp):
                m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part)
                if m and 0 <= int(m[2]) - int(m[1]) < 50:  # plage « [3-6] »
                    nums.update(range(int(m[1]), int(m[2]) + 1))
                elif part.isdigit():
                    nums.add(int(part))
        n = len(self.references)
        return {"style": "numérique" if nums else "auteur-année ou inconnu",
                "appels_distincts": len(nums),
                "appels_hors_liste": sorted(x for x in nums if n and x > n),
                "references_jamais_citees": sorted(set(range(1, n + 1)) - nums) if nums else []}

    def stats(self) -> dict:
        figs = sorted({int(n) for n in re.findall(r"\b(?:fig(?:ure)?s?\.?)\s*(\d+)", self.text, re.I)})
        tabs = sorted({int(n) for n in re.findall(r"\b(?:tab(?:le|leau)?x?\.?)\s*(\d+)", self.text, re.I)})
        years = [int(y) for r in self.references for y in YEAR.findall(r)[:1]]
        return {
            "fichier": self.path.name,
            "pages": self.pages,
            "mots": len(self.text.split()),
            "doi_article": self.doi,
            "elements_principaux": {k: v["present"] for k, v in self.elements().items()},
            "titre_deduit": self.title_inferred,
            "mots_resume": len(self.abstract.split()),
            "mots_cles": self.keywords,
            "rubriques_detectees": [k for k, v in self.sections.items() if v and k not in ("administratif", "autres")],
            "rubriques_absentes": [k for k in SECTIONS if not self.sections.get(k) and k != "administratif"],
            "figures_citees": figs,
            "tableaux_cites": tabs,
            "nb_references": len(self.references),
            "references_avec_doi": len(self.reference_dois()),
            "annees_references": dict(sorted(Counter(years).items())),
            "appels_citations": self.citation_stats(),
        }


# --- lecture des formats ------------------------------------------------------------------------

def _read_pdf(path: Path) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    return "\n".join(p.extract_text() or "" for p in reader.pages), len(reader.pages)


def _read_docx(path: Path) -> str:
    import docx

    return "\n".join(p.text for p in docx.Document(path).paragraphs)


def _read_odt(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("content.xml").decode("utf-8")
    xml = re.sub(r"</text:(p|h)>", "\n", xml)
    xml = re.sub(r"<text:(line-break|tab)/>", " ", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


class _HTMLText(HTMLParser):
    BLOCKS = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _read_html(path: Path) -> str:
    p = _HTMLText()
    p.feed(path.read_text(encoding="utf-8", errors="replace"))
    return "".join(p.parts)


def _read_rtf_basic(path: Path) -> str:
    """Repli sans LibreOffice : retire les commandes RTF (suffisant pour du texte simple)."""
    rtf = path.read_text(encoding="latin-1", errors="replace")
    rtf = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1252", "replace"), rtf)
    rtf = re.sub(r"\\par[d]?\b", "\n", rtf)
    rtf = re.sub(r"\{\\\*[^{}]*\}|\\[a-z]+-?\d* ?|[{}]", "", rtf)
    return rtf


def _soffice_txt(path: Path) -> str:
    """Conversion en texte par LibreOffice (formats .doc, .rtf…), profil isolé pour ne pas gêner une instance ouverte."""
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        raise ValueError(f"lecture des fichiers {path.suffix} : installer LibreOffice (commande soffice) "
                         "ou enregistrer le document en .docx / .pdf")
    with tempfile.TemporaryDirectory(prefix="aas-lo-") as tmp:
        profile = Path(tmp, "profil").as_uri()
        subprocess.run([exe, f"-env:UserInstallation={profile}", "--headless", "--convert-to",
                        "txt:Text (encoded):UTF8", "--outdir", tmp, str(path)],
                       capture_output=True, timeout=180, check=False)
        out = Path(tmp) / (path.stem + ".txt")
        if not out.exists():
            raise ValueError(f"conversion de {path.name} par LibreOffice impossible")
        return out.read_text(encoding="utf-8", errors="replace")


def read_text(path: Path) -> tuple[str, int]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _read_pdf(path)
    if ext == ".docx":
        return _read_docx(path), 0
    if ext == ".odt":
        return _read_odt(path), 0
    if ext in (".html", ".htm"):
        return _read_html(path), 0
    if ext == ".doc":
        return _soffice_txt(path), 0
    if ext == ".rtf":
        try:
            return _soffice_txt(path), 0
        except ValueError:
            return _read_rtf_basic(path), 0
    return path.read_text(encoding="utf-8", errors="replace"), 0


# --- structure -------------------------------------------------------------------------------------

# Numérotation de titre : « 2. », « 2.1 », « II. », « A. »
_NUM = r"(?:(?:\d+(?:\.\d+)*|[IVX]+|[A-H])[.)]?\s+)?"


def section_blocks(text: str) -> list[tuple[str, str]]:
    """Blocs (rubrique, texte) dans l'ordre du document ; « debut » = ce qui précède la première rubrique reconnue."""
    lines = text.splitlines()
    marks = []  # (n° de ligne, rubrique, texte placé sur la même ligne)
    parent_known = False  # dernière section numérotée de premier niveau reconnue ?
    for i, line in enumerate(lines):
        s = line.strip().lstrip("#").strip()
        if FOOTER.match(s):
            if all(name in FRONT for _, name, _ in marks):  # encore dans la page de garde : elle s'arrête ici
                marks.append((i, "administratif", ""))
            lines[i] = ""
            continue
        if ADMIN_INLINE.match(s):
            marks.append((i, "administratif", ""))
            continue
        m = INLINE.match(s)
        if m:
            key = m.group(1).lower()
            marks.append((i, INLINE_MAP.get(key, "resume" if key[0] in "ars" else "mots_cles"), m.group(2)))
            continue
        s = s.strip(":").strip()
        if not s or len(s) > 80:
            continue
        sub = re.match(r"^(\d+(\.\d+)+\.?|[A-H]\.)\s", s)  # sous-section : 5.1, 4.2.3, A.
        if sub and parent_known:
            continue  # reste dans la rubrique parente reconnue (« 5.1 Data sources » sous « 5 Results »)
        name = next((n for n, pat in SECTIONS.items() if re.fullmatch(rf"{_NUM}({pat})[\s:.]*", s, re.I)), None)
        top = re.match(r"^(\d{1,2}\.?|[IVX]+\.)\s+\S", s) and not sub
        in_refs = bool(marks) and marks[-1][1] == "references"
        if top and not in_refs:  # dans la bibliographie, « 19. Brändle M, … » ou « 12256 PMID » ne sont pas des titres
            parent_known = name is not None
            if name is None and re.match(r"^(\d{1,2}\.?|[IVX]+\.)\s+[A-ZÀ-Ý]", s) and len(s) < 70:
                name = "autres"  # section de premier niveau non standard : isolée
        if name:
            marks.append((i, name, ""))
    blocks = [("debut", "\n".join(lines[:marks[0][0] if marks else len(lines)]).strip())]
    for n, (i, name, inline) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(lines)
        blocks.append((name, "\n".join([inline] + lines[i + 1:end]).strip()))
    return blocks


def split_sections(text: str) -> dict[str, str]:
    """Découpe le texte selon les titres de rubriques reconnus (ligne courte, éventuellement numérotée)."""
    out = {k: "" for k in SECTIONS}
    out["autres"] = ""
    for name, body in section_blocks(text)[1:]:
        if name == "references" and out[name]:  # « References » répété en pied de page : on garde la liste la plus longue
            if len(body) > len(out[name]):
                out[name] = body
            continue
        if name in FIRST_ONLY and out[name]:
            continue
        out[name] = (out[name] + "\n" + body).strip()
    if not out["mots_cles"]:  # « … drone images. Keywords: crack, UAV » : mots-clés collés à la fin du résumé
        m = re.search(r"(?:^|(?<=[.\s]))(?:key ?words|mots[- ]cl(?:é|e)s|index terms)\s*[—–:.\-]+\s*", out["resume"], re.I)
        if m:
            out["resume"], out["mots_cles"] = out["resume"][:m.start()].strip(), out["resume"][m.end():].strip()
    words = out["resume"].split()
    if len(words) > MAX_ABSTRACT_WORDS:  # rubrique suivante non reconnue : le résumé déborderait sur le texte
        out["resume"] = " ".join(words[:MAX_ABSTRACT_WORDS]) + " […]"
    return out


def editorial_title(text: str) -> str:
    """Titre d'une page de garde Editorial Manager : lignes entre le nom de la revue et « --Manuscript Draft-- »."""
    lines = [ln.strip() for ln in text.splitlines()[:15]]
    for i, ln in enumerate(lines):
        if re.fullmatch(r"-*\s*manuscript draft\s*-*", ln, re.I) and i >= 2:
            return " ".join(x for x in lines[1:i] if x)
    m = re.search(r"(?im)^(?:full )?title\s*:\s*(.{15,300})$", "\n".join(text.splitlines()[:60]))
    return m.group(1).strip() if m else ""


def split_references(block: str) -> list[str]:
    """Découpe la bibliographie : [1] …, 1. …, sinon une référence par paragraphe ou par ligne datée."""
    block = block.strip()
    if not block:
        return []
    for pat in (r"(?m)^\s*\[(\d{1,3})\]\s*", r"(?m)^\s*(\d{1,3})[.)]\s+"):
        parts = re.split(pat, block)
        refs, expected = [], 1
        for num, body in zip(parts[1::2], parts[2::2], strict=False):
            if int(num) == expected:
                refs.append(" ".join(body.split()))
                expected += 1
            elif refs:
                refs[-1] += f" {num}. " + " ".join(body.split())
        if len(refs) >= 2:
            return refs
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n", block) if p.strip()]
    if len(paras) >= 2:
        return paras
    # Style auteur-année sans ligne vide : nouvelle référence sur une ligne « Nom, I. » ou « Nom I, »
    refs: list[str] = []
    for line in block.splitlines():
        line = line.strip()
        if not line:
            continue
        if not refs or (re.match(r"^[A-ZÀ-Ý][\w'’\-]+,?\s+(?:[A-Z]\.|[A-Z]{1,3}\b)", line) and YEAR.search(refs[-1])):
            refs.append(line)
        else:
            refs[-1] += " " + line
    return refs


def strip_line_numbers(text: str) -> str:
    """Retire la numérotation des lignes d'un manuscrit soumis (marge Word / LaTeX lineno), en fin ou en début de ligne.

    Un nombre n'est retiré que s'il suit la séquence (précédent + 1 à + 3, ou reprise à 1 sur une nouvelle page)
    et seulement si la séquence couvre au moins la moitié des lignes non vides : une année ou une page isolée reste.
    """
    lines = text.split("\n")
    filled = sum(1 for ln in lines if ln.strip())
    for pat in (re.compile(r"^(.*?)\s*(?<!\S)(\d{1,5})\s*$"), re.compile(r"^\s*(\d{1,5})(?!\S)\s?(.*)$")):
        trailing = pat.pattern.startswith("^(.*?)")
        hits, prev = [], 0
        for i, ln in enumerate(lines):
            m = pat.match(ln)
            if not m:
                continue
            n = int(m.group(2) if trailing else m.group(1))
            if prev < n <= prev + 3 or (n == 1 and prev >= 1):  # reprise à 1 : nouvelle page (ou n° de page 1 en tête)
                hits.append((i, m.group(1) if trailing else m.group(2)))
                prev = n
        if filled >= 20 and len(hits) >= filled / 2:
            for i, rest in hits:
                lines[i] = rest.rstrip()
            break
    return "\n".join(lines)


# Bandeaux d'éditeur au-dessus du titre (« RESEARCH ARTICLE » chez PLOS, « Original Article », « Open Access »…)
BANNER = re.compile(r"^(research|original|review|short|brief|technical|full|regular)?\s*(research\s+)?"
                    r"(article|paper|communication|report|note|letter)s?$|^open access$|^(article|review|editorial)$", re.I)


def first_line_title(text: str) -> str:
    """Première ligne non vide hors bandeau ; une ligne suivante qui continue la phrase (minuscule) y est jointe."""
    lines = [ln.strip().lstrip("#").strip() for ln in text.splitlines()[:40]]
    lines = [ln for ln in lines if ln and not BANNER.match(ln)]
    if not lines:
        return ""
    title = lines[0]
    for nxt in lines[1:3]:  # titre sur deux ou trois lignes
        if title.endswith((".", ":", "?", "!")) or len(title) > 200:
            break
        connector = re.search(r"\b(of|and|for|in|on|the|a|an|to|with|from|by|de|des|du|et|la|le|les|pour|sur|en)$", title, re.I)
        lower = re.match(r"^[a-zà-ÿ]", nxt)  # « … over 27 years in » + « total flying insect biomass … »
        short = len(title) >= 30 and len(nxt) < 80 and not re.search(r"[,\d@*†‡]|\band\b", nxt)  # pas une ligne d'auteurs
        if not (connector or lower or short):
            break
        title += " " + nxt
    return title if len(title) <= 250 else ""


def load_document(path: str | Path) -> ArticleDocument:
    path = Path(path).expanduser()
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(f"format non pris en charge : {ext} (accepté : {', '.join(sorted(SUPPORTED))})")
    text, pages = read_text(path)
    text = text.replace("\ufeff", "")  # BOM laissé par certaines conversions (LibreOffice, Bloc-notes)
    text = strip_line_numbers(text)
    if not text.strip():
        raise ValueError("aucun texte extrait (PDF scanné ? passer d'abord un OCR, ex. ocrmypdf)")
    sections = split_sections(text)
    inferred = False
    if not sections["titre"]:
        sections["titre"] = editorial_title(text)
    if not sections["titre"]:  # repli : première ligne du document hors bandeau d'éditeur
        sections["titre"] = first_line_title(text)
        inferred = bool(sections["titre"])
    return ArticleDocument(path, text, pages, sections, split_references(sections["references"]), inferred)
