# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Éléments partagés par les écrans : icônes, bilan de review, libellés des documents, ouverture de dossier."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from rich.markup import escape

from .. import review
from ..pipeline import ALL_STEPS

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
