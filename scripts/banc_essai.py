# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Banc d'essai des invites : l'analyse retrouve-t-elle les anomalies volontaires de l'article d'exemple ?

  uv run python scripts/banc_essai.py --dossier <dossier d'analyse>     # note une analyse existante (gratuit)
  uv run python scripts/banc_essai.py -p claude-cli                     # lance l'analyse puis la note (QUOTA !)
  uv run python scripts/banc_essai.py -p ollama -e structure,methodologie,references

Sortie : rappel (anomalies retrouvées / 8) et détail ; --json pour comparer deux versions des invites.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
EXEMPLE = RACINE / "exemples" / "article_exemple_drone_inspection.txt"

# Anomalies volontaires de l'exemple : (identifiant, description, motifs dont l'un doit apparaître dans l'analyse)
ANOMALIES = [
    ("hors_liste", "appel [9] vers une référence absente de la liste",
     [r"\[9\][^.\n]{0,120}(absent|inexist|hors|manqu|introuvable|pas dans)", r"(absent|inexist|hors liste|manqu)[^.\n]{0,120}\[9\]"]),
    ("jamais_citee", "référence [5] jamais citée dans le texte",
     [r"\[5\][^.\n]{0,120}(jamais|non|pas) (cit|appel)", r"(jamais|non) (cit|appel)\w*[^.\n]{0,120}\[5\]"]),
    ("mal_appelee", "référence [2] (U-Net) appelée à tort pour les drones",
     [r"\[2\][^.\n]{0,200}(u-net|segmentation biom|ne (porte|traite) pas|mal (attribu|cit)|inadapt|incorrect)",
      r"(u-net|ronneberger)[^.\n]{0,200}(drone|mal|incorrect|inadapt|ne (porte|traite))"]),
    ("figures", "figure 4 citée sans figures 1 et 3",
     [r"(fig\w*\.? ?(1|3)[^.\n]{0,80}(absent|manqu|jamais|non cit))", r"(numerot\w+|ordre)[^.\n]{0,80}fig",
      r"fig\w*\.? ?4[^.\n]{0,120}(sans|avant|absent)"]),
    ("fuite", "découpage aléatoire après augmentation : fuite de données",
     [r"fuite de donn", r"data leakage", r"(augment\w+)[^.\n]{0,150}(avant|apres)[^.\n]{0,80}(decoup|separ|split)",
      r"(decoup|separ|split)\w*[^.\n]{0,100}(apres|aleatoire)[^.\n]{0,100}augment"]),
    ("surpasse", "« surpasse toutes les méthodes » sans comparaison chiffrée",
     [r"surpasse[^.\n]{0,150}(sans|non|aucun|pas de)[^.\n]{0,60}(compar|preuve|demontr|etay)",
      r"(affirmation|revendication)\w*[^.\n]{0,80}(excessive|non etay|non demontr|non justifi)"]),
    ("limites", "aucune discussion des limites",
     [r"(absence|pas|aucune?|manque)[^.\n]{0,40}(de |des )?(discussion des )?limites", r"limites[^.\n]{0,60}(absent|non discut|pas discut)"]),
    ("autocitation", "autocitation [4] au DOI fictif",
     [r"\[4\][^.\n]{0,150}(doi|autocit|introuvable|fictif|inexist)", r"autocit\w*[^.\n]{0,120}\[4\]"]),
]


def normaliser(texte: str) -> str:
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[ \t]+", " ", texte)


def noter(dossier: Path) -> dict:
    """Rappel des anomalies volontaires dans les documents Markdown d'un dossier d'analyse."""
    docs = sorted(dossier.glob("[0-9][0-9]_*.md"))
    if not docs:
        raise SystemExit(f"aucun document d'analyse (01_… .md) dans {dossier}")
    texte = normaliser("\n".join(d.read_text(encoding="utf-8") for d in docs))
    detail = []
    for ident, desc, motifs in ANOMALIES:
        trouve = next((m for m in motifs if re.search(m, texte)), None)
        detail.append({"anomalie": ident, "description": desc, "retrouvee": bool(trouve)})
    n = sum(d["retrouvee"] for d in detail)
    return {"dossier": str(dossier), "documents": len(docs), "retrouvees": n, "total": len(ANOMALIES),
            "rappel": round(n / len(ANOMALIES), 2), "detail": detail}


def analyser(provider: str, etapes: str | None, modele: str | None) -> Path:
    sys.path.insert(0, str(RACINE / "src"))
    from aas.config import load_config
    from aas.documents import load_document
    from aas.pipeline import STEP_IDS, Analysis, Options
    from aas.providers import make_provider

    cfg = load_config()
    ia = make_provider(provider, cfg, modele)
    out = Path(tempfile.mkdtemp(prefix="aas-banc-"))
    opts = Options(sources=["ia"], steps=etapes.split(",") if etapes else list(STEP_IDS), export=False)
    Analysis(load_document(EXEMPLE), ia, cfg, opts, out, out_dir=out,
             on_event=lambda e: print(e.kind, e.message[:100], flush=True) if e.kind != "log" else None).run()
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dossier", help="dossier d'une analyse déjà faite de l'article d'exemple (aucun appel à l'IA)")
    ap.add_argument("-p", "--provider", help="IA pour lancer une analyse (consomme le quota)")
    ap.add_argument("-m", "--model")
    ap.add_argument("-e", "--etapes", help="étapes séparées par des virgules (défaut : toutes)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not a.dossier and not a.provider:
        ap.error("--dossier ou -p obligatoire")
    dossier = Path(a.dossier).expanduser() if a.dossier else analyser(a.provider, a.etapes, a.model)
    res = noter(dossier)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    print(f"Rappel : {res['retrouvees']}/{res['total']} anomalies volontaires retrouvées ({res['documents']} documents)")
    for d in res["detail"]:
        print(f"  {'✔' if d['retrouvee'] else '✖'} {d['description']}")


if __name__ == "__main__":
    main()
