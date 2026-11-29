# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Exercices : un dossier par exercice (« Exercice3 (2026-11-28) »), un sous-dossier par activité, un document par
activité, historique et export (MD, DOCX, PDF)."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from . import CREDIT
from .documents import libelles

ACTIVITIES = ["Structure", "Contenu", "Analyse", "Review", "Recommandation"]
# Activité de chaque étape du pipeline
STEP_ACTIVITY = {"contexte": "Review", "prompt_review": "Review", "review": "Review",
                 "recommandations": "Recommandation"}
FORMATS = {"md": "Markdown (.md)", "docx": "Word (.docx)", "pdf": "PDF (.pdf)"}
_NAME = re.compile(r"^Exercice(\d+) \((\d{4}-\d{2}-\d{2})\)$")


def root_dir(cfg: dict) -> Path:
    return Path(cfg.get("exercices_dir") or "~/Documents/AAS/Exercices").expanduser()


def downloads_dir(cfg: dict) -> Path:
    """Articles téléchargés par DOI ou identifiant arXiv : à côté du dossier des exercices."""
    return root_dir(cfg).parent / "Téléchargements"


class Exercise:
    def __init__(self, path: Path):
        self.path = path
        m = _NAME.match(path.name)
        self.number = int(m.group(1)) if m else 0
        self.date = m.group(2) if m else ""
        f = path / "exercice.json"
        try:
            self.meta: dict = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except ValueError:
            self.meta = {}

    # -- création, liste ---------------------------------------------------
    @classmethod
    def create(cls, root: Path, article: Path) -> Exercise:
        root.mkdir(parents=True, exist_ok=True)
        n = max([e.number for e in list_all(root)] + [0]) + 1
        ex = cls(root / f"Exercice{n} ({datetime.now():%Y-%m-%d})")
        for a in ACTIVITIES:
            (ex.path / a).mkdir(parents=True, exist_ok=True)
        dst = ex.path / "Contenu" / article.name
        shutil.copy2(article, dst)  # l'exercice garde sa propre copie de l'article
        ex.meta = {"numero": n, "cree": datetime.now().isoformat(timespec="seconds"), "article": article.name,
                   "article_original": str(article)}
        ex.save()
        return ex

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def article(self) -> Path:
        return self.path / "Contenu" / self.meta.get("article", "")

    def save(self, **updates) -> None:
        self.meta.update(updates)
        self.meta["modifie"] = datetime.now().isoformat(timespec="seconds")
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "exercice.json").write_text(json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def dir(self, activity: str) -> Path:
        d = self.path / activity
        d.mkdir(parents=True, exist_ok=True)
        return d

    def document(self, activity: str) -> Path:
        """Document de synthèse de l'activité (Structure.md, Analyse.md…)."""
        return self.path / activity / f"{activity}.md"

    def done(self) -> dict[str, bool]:
        return {a: self.document(a).exists() for a in ACTIVITIES}

    def archive(self, activity: str) -> None:
        """Avant de refaire une activité : les documents précédents sont gardés dans « historique/<date> »."""
        d = self.path / activity
        files = [f for f in d.glob("*") if f.is_file() and f.suffix in (".md", ".json", ".docx", ".html")]
        if not files:
            return
        dest = d / "historique" / f"{datetime.now():%Y%m%d-%H%M%S}"
        dest.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.move(str(f), dest / f.name)

    # -- documents locaux (sans IA) ------------------------------------------
    def write_structure(self, doc) -> Path:
        s = doc.stats()
        lines = [f"# Structure de l'article — {self.name}", "", f"*{CREDIT}*", "",
                 f"**Fichier** : {s['fichier']} — {s['mots']} mots"
                 + (f", {s['pages']} pages" if s["pages"] else ""), f"**DOI** : {s['doi_article'] or '—'}", "",
                 "## Éléments principaux (IMRaD)", "", "| Élément | Présent | Mots | Observation |", "|---|---|---|---|"]
        for e in doc.elements().values():
            lines.append(f"| {e['libelle']} | {'oui' if e['present'] else '**non**'} | {e['mots']} | {e['note']} |")
        cit = s["appels_citations"]
        lines += ["", "## Indicateurs", "",
                  f"- Mots-clés : {', '.join(s['mots_cles']) or '—'}",
                  f"- Rubriques reconnues : {libelles(s['rubriques_detectees'])}",
                  f"- Rubriques absentes : {libelles(s['rubriques_absentes'])}",
                  f"- Figures citées : {', '.join(map(str, s['figures_citees'])) or '—'} ; tableaux : "
                  f"{', '.join(map(str, s['tableaux_cites'])) or '—'}",
                  f"- Références : {s['nb_references']} (dont {s['references_avec_doi']} avec DOI)",
                  f"- Années des références : {', '.join(f'{k} ({v})' for k, v in s['annees_references'].items()) or '—'}",
                  f"- Appels de citation hors liste : {cit['appels_hors_liste'] or '—'}",
                  f"- Références jamais citées : {cit['references_jamais_citees'] or '—'}"]
        d = self.dir("Structure")
        (d / "structure.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        self.document("Structure").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.document("Structure")

    def write_contenu(self, doc) -> Path:
        names = {"titre": "Titre", "resume": "Résumé", "mots_cles": "Mots-clés", "introduction": "Introduction",
                 "etat_de_l_art": "État de l'art", "methodes": "Méthodes", "resultats": "Résultats",
                 "discussion": "Discussion", "conclusion": "Conclusion", "references": "Références"}
        lines = [f"# Contenu de l'article — {self.name}", "", f"*{CREDIT}*", "",
                 f"Fichier : {doc.path.name}", "", "## Rubriques détectées", ""]
        for k, label in names.items():
            if doc.sections.get(k):
                lines += [f"### {label}", "", doc.sections[k].strip(), ""]
        d = self.dir("Contenu")
        (d / "texte_extrait.txt").write_text(doc.text, encoding="utf-8")
        self.document("Contenu").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.document("Contenu")

    def summary(self) -> str:
        marks = " ".join(f"{'✔' if v else '·'} {a}" for a, v in self.done().items())
        mod = self.meta.get("modifie", "")[:16].replace("T", " ")
        title = self.meta.get("titre") or self.meta.get("article", "?")
        return f"{self.name} · {title[:60]} · {marks} · modifié {mod}"


def list_all(root: Path) -> list[Exercise]:
    if not root.is_dir():
        return []
    out = [Exercise(p) for p in root.iterdir() if p.is_dir() and _NAME.match(p.name)]
    return sorted(out, key=lambda e: -e.number)


# --- export ----------------------------------------------------------------------------------------

def _browser() -> str | None:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "msedge", "chrome", "brave"):
        if shutil.which(name):
            return shutil.which(name)
    for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
        if os.path.exists(p):
            return p
    return None


def _inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", s)
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)


def md_to_html(md: str, title: str) -> str:
    """Conversion Markdown → HTML minimale (titres, listes, tableaux, code), utilisée sans pandoc."""
    out, in_list, in_code, table = [], False, False, []

    def flush_table():
        if table:
            rows = [r for r in table if not re.fullmatch(r"\|?[\s:|-]+\|?", r)]
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            out.append("<table>" + "".join(
                "<tr>" + "".join(f"<{'th' if i == 0 else 'td'}>{_inline(c)}</{'th' if i == 0 else 'td'}>" for c in row)
                + "</tr>" for i, row in enumerate(cells)) + "</table>")
            table.clear()

    for line in md.splitlines():
        if line.startswith("```"):
            out.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if line.lstrip().startswith("|"):
            table.append(line)
            continue
        flush_table()
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        li = re.match(r"^\s*(?:[-*•]|\d+\.)\s+(.*)", line)
        if in_list and not li:
            out.append("</ul>")
            in_list = False
        if m:
            out.append(f"<h{len(m.group(1))}>{_inline(m.group(2))}</h{len(m.group(1))}>")
        elif li:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(li.group(1))}</li>")
        elif line.strip() in ("\\newpage", ""):
            out.append("")
        elif line.startswith(">"):
            out.append(f"<blockquote>{_inline(line.lstrip('> '))}</blockquote>")
        else:
            out.append(f"<p>{_inline(line)}</p>")
    flush_table()
    if in_list:
        out.append("</ul>")
    css = ("body{font:10pt/1.45 'Noto Sans','DejaVu Sans',sans-serif;max-width:180mm;margin:auto;color:#1f2937}"
           "h1{color:#1d4ed8;border-bottom:2px solid #1d4ed8}table{border-collapse:collapse;width:100%;margin:6pt 0}"
           "th,td{border:1px solid #d1d5db;padding:3pt 5pt;text-align:left;vertical-align:top}th{background:#f3f4f6}"
           "code,pre{font-family:'DejaVu Sans Mono',monospace;background:#f3f4f6}pre{padding:6pt;white-space:pre-wrap}"
           "blockquote{border-left:4px solid #b45309;background:#fffbeb;margin:6pt 0;padding:4pt 8pt}")
    return (f"<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<style>{css}</style></head><body>{''.join(out)}<p style='text-align:right;color:#6b7280'>"
            f"<i>{html.escape(CREDIT)}</i></p></body></html>")


def _docx_fallback(md: str, dst: Path) -> None:
    """DOCX sans pandoc (python-docx) : titres, listes, paragraphes et tableaux."""
    import docx

    d = docx.Document()
    rows: list[list[str]] = []

    def flush():
        if rows:
            t = d.add_table(rows=len(rows), cols=max(len(r) for r in rows))
            t.style = "Table Grid"
            for i, r in enumerate(rows):
                for j, c in enumerate(r):
                    t.cell(i, j).text = re.sub(r"[*`]", "", c)
            rows.clear()

    for line in md.splitlines():
        if line.lstrip().startswith("|"):
            if not re.fullmatch(r"\|?[\s:|-]+\|?", line.strip()):
                rows.append([c.strip() for c in line.strip().strip("|").split("|")])
            continue
        flush()
        clean = re.sub(r"\*\*|`", "", line)
        m = re.match(r"^(#{1,6})\s+(.*)", clean)
        if m:
            d.add_heading(m.group(2), level=min(len(m.group(1)), 4))
        elif re.match(r"^\s*(?:[-*•])\s+", clean):
            d.add_paragraph(re.sub(r"^\s*[-*•]\s+", "", clean), style="List Bullet")
        elif clean.strip() and clean.strip() != "\\newpage" and not clean.startswith("```"):
            d.add_paragraph(clean)
    flush()
    d.save(dst)


def export(ex: Exercise, activities: list[str], formats: list[str], dest: Path) -> tuple[list[Path], list[str]]:
    """Exporte le document de chaque activité dans les formats demandés. Renvoie (fichiers, erreurs)."""
    dest.mkdir(parents=True, exist_ok=True)
    made, errors = [], []
    pandoc = shutil.which("pandoc")
    for act in activities:
        src = ex.document(act)
        if not src.exists():
            errors.append(f"{act} : pas encore de document")
            continue
        md = src.read_text(encoding="utf-8")
        title = f"{act} — {ex.name}"
        base = dest / f"{ex.name.replace(' ', '_')}_{act}"
        for fmt in formats:
            out = base.with_suffix(f".{fmt}")
            try:
                if fmt == "md":
                    shutil.copy2(src, out)
                elif fmt == "docx":
                    if pandoc:
                        subprocess.run([pandoc, str(src), "-o", str(out), "--metadata", f"title={title}"],
                                       check=True, capture_output=True, timeout=180)
                    else:
                        _docx_fallback(md, out)
                elif fmt == "pdf":
                    browser = _browser()
                    if not browser:
                        raise RuntimeError("navigateur Chrome / Chromium / Edge introuvable pour produire le PDF")
                    with tempfile.TemporaryDirectory(prefix="aas-pdf-") as tmp:
                        page = Path(tmp) / "page.html"
                        if pandoc:
                            subprocess.run([pandoc, str(src), "-o", str(page), "--standalone", "--metadata",
                                            f"title={title}"], check=True, capture_output=True, timeout=180)
                        else:
                            page.write_text(md_to_html(md, title), encoding="utf-8")
                        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                                        f"--user-data-dir={Path(tmp) / 'profil'}", f"--print-to-pdf={out}",
                                        page.as_uri()], capture_output=True, timeout=180, check=False)
                    if not out.exists():
                        raise RuntimeError("le navigateur n'a pas produit le PDF")
                made.append(out)
            except Exception as e:
                errors.append(f"{act} ({fmt}) : {e}")
    return made, errors
