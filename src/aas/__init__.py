# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""AAS — Analyse d'Article Scientifique assistée par IA."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

__version__ = "0.3.0"
CREDIT = "AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)"


def _cmd_analyse(args, cfg) -> int:
    from .documents import load_document
    from .pipeline import SOURCES, STEP_IDS, Analysis, Options
    from .providers import make_provider

    # Contrôles avant la connexion : une erreur d'argument ou de fichier ne coûte aucun appel à l'IA
    steps = args.etapes.split(",") if args.etapes else STEP_IDS
    sources = [s for s in args.sources.split(",") if s]
    for kind, given, allowed in (("étapes", steps, STEP_IDS), ("sources", sources, list(SOURCES))):
        unknown = set(given) - set(allowed)
        if unknown:
            print(f"{kind} inconnues : {', '.join(unknown)} (choix : {', '.join(allowed)})", file=sys.stderr)
            return 2
    fichier = Path(args.fichier).expanduser()
    if not fichier.exists():
        from .exercises import downloads_dir
        from .search import fetch_open_access, parse_identifier

        if parse_identifier(args.fichier):  # DOI ou arXiv : PDF en accès ouvert (sources gratuites, sans IA)
            print(f"Téléchargement de {args.fichier}…", flush=True)
            fichier = fetch_open_access(args.fichier, cfg, downloads_dir(cfg))
            print(f"  {fichier}", flush=True)
    if args.reprendre and not Path(args.reprendre).expanduser().is_dir():
        print(f"dossier à reprendre introuvable : {args.reprendre}", file=sys.stderr)
        return 2
    doc = load_document(fichier)
    provider = make_provider(args.provider or cfg["provider"], cfg, args.model)
    print(f"Connexion à {provider.label}…", flush=True)
    print(f"  réponse : {provider.check()[:80]}", flush=True)
    opts = Options(sources=sources, max_results=args.max, steps=steps,
                   export=not args.no_export, verify_refs=not args.no_verif, reprendre=bool(args.reprendre),
                   confidentiel=args.confidentiel or bool(cfg.get("confidentiel")))

    def show(e):
        if e.kind in ("start", "log", "advance", "error", "finished"):
            print({"start": "▶ ", "log": "  ", "advance": "  ✔ ", "error": "✖ ", "finished": "✔ Terminé : "}[e.kind]
                  + e.message,
                  flush=True)

    if args.reprendre:  # analyse interrompue : on complète son dossier
        out = Path(args.reprendre).expanduser()
        name = out.name if out.name in ("Analyse", "Review") else "rapport_complet"
        Analysis(doc, provider, cfg, opts, out, show, out_dir=out, report_name=name).run()
        return 0
    if args.sortie:  # dossier imposé : pas d'exercice
        Analysis(doc, provider, cfg, opts, Path(args.sortie).expanduser(), show).run()
        return 0
    from .exercises import Exercise, root_dir

    ex = Exercise.create(root_dir(cfg), doc.path)
    ex.write_structure(doc)
    ex.write_contenu(doc)
    ex.save(titre=doc.title, derniere_activite="Analyse")
    print(f"{ex.name} : {ex.path}", flush=True)
    Analysis(doc, provider, cfg, opts, ex.path, show, out_dir=ex.dir("Analyse"), report_name="Analyse").run()
    return 0


def _cmd_test(cfg) -> int:
    from .providers import PROVIDERS

    for name, cls in PROVIDERS.items():
        st = cls(cfg["models"].get(name, ""), cfg).probe()
        print(f"{'✔' if st.ok else '✖'} {cls.label}", flush=True)
        for line in st.lines:
            print(f"    {line}")
        if st.models:
            print(f"    Modèles : {', '.join(st.models[:8])}{' …' if len(st.models) > 8 else ''}")
    return 0


def main() -> None:
    from .config import CONFIG_PATH, load_config, save_config
    from .providers import PROVIDERS

    for stream in (sys.stdout, sys.stderr):  # consoles Windows : évite UnicodeEncodeError sur ✔ ▶ é
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="aas", description="Analyse critique d'un article scientifique assistée par IA.",
                                 epilog=CREDIT)
    ap.add_argument("--version", action="version", version=f"{__version__} — {CREDIT}")
    ap.add_argument("-p", "--provider", choices=list(PROVIDERS), help="IA à utiliser")
    ap.add_argument("-m", "--model", help="modèle de l'IA (sinon celui de la configuration)")
    sub = ap.add_subparsers(dest="cmd")
    t = sub.add_parser("tui", help="interface texte (par défaut)")
    t.add_argument("dossier", nargs="?", default=".", help="dossier de départ du sélecteur de fichiers")
    a = sub.add_parser("analyse", help="analyse sans interface")
    a.add_argument("fichier", help="chemin de l'article, DOI ou identifiant arXiv (PDF en accès ouvert)")
    a.add_argument("-s", "--sources", default="ia,openalex",
                   help="ia,openalex,semantic_scholar,arxiv,crossref (défaut : ia,openalex)")
    a.add_argument("-n", "--max", type=int, default=15, help="nombre maximal d'articles comparés")
    a.add_argument("-e", "--etapes", help="étapes séparées par des virgules (défaut : toutes)")
    a.add_argument("-o", "--sortie", help="dossier de sortie (par défaut : nouvel exercice dans Exercices)")
    a.add_argument("--no-export", action="store_true", help="pas d'export DOCX/HTML")
    a.add_argument("--no-verif", action="store_true", help="pas de vérification des références par Crossref")
    a.add_argument("--confidentiel", action="store_true",
                   help="manuscrit confidentiel : pas de recherche web par l'IA, seuls des mots-clés sortent")
    a.add_argument("--reprendre", metavar="DOSSIER",
                   help="reprendre une analyse interrompue dans ce dossier (étapes déjà produites sautées)")
    sub.add_parser("test", help="tester la connexion à chaque IA")
    sub.add_parser("config", help="créer/afficher le fichier de configuration")
    args = ap.parse_args()
    cfg = load_config()

    if args.cmd == "analyse":
        from httpx import HTTPError

        from .providers import ProviderError

        try:
            sys.exit(_cmd_analyse(args, cfg))
        except (OSError, ValueError, ProviderError, HTTPError) as e:
            print(f"✖ {e}", file=sys.stderr)
            sys.exit(1)
    if args.cmd == "test":
        sys.exit(_cmd_test(cfg))
    if args.cmd == "config":
        if not CONFIG_PATH.exists():
            save_config(cfg)
        print(CONFIG_PATH, "\n")
        section = ""
        for line in CONFIG_PATH.read_text(encoding="utf-8").splitlines():
            if line.startswith("["):
                section = line
            elif section == "[keys]" and '= ""' not in line:
                line = line.split("=")[0] + '= "****"'  # clés d'API masquées à l'affichage
            print(line)
        return
    from .tui import run_tui

    run_tui(args.provider, Path(getattr(args, "dossier", ".")).expanduser().resolve())
