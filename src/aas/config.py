# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Configuration d'AAS : fichier TOML (~/.config/aas/config.toml) + variables d'environnement."""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

_DEFAULT_CFG = (Path(os.environ.get("APPDATA", "~")) / "aas" / "config.toml" if os.name == "nt"
                else Path("~/.config/aas/config.toml"))
CONFIG_PATH = Path(os.environ.get("AAS_CONFIG", _DEFAULT_CFG)).expanduser()

DEFAULTS: dict = {
    "provider": "claude-cli",
    "theme": "textual-dark",  # thème de l'interface (Ctrl+P › Change theme), mémorisé
    "output_dir": "~/Documents/AAS",
    "exercices_dir": "~/Documents/AAS/Exercices",  # un dossier par exercice, un sous-dossier par activité
    "export_dir": "~/Documents",  # destination proposée pour l'export des documents
    "max_chars": 120_000,
    "parallele": 2,
    "confidentiel": False,  # mode « manuscrit confidentiel » (case de l'onglet Analyse)  # appels simultanés à l'IA pour les reviewers (1 = l'un après l'autre)
    "models": {
        "claude-cli": "",
        "codex-cli": "",
        "anthropic": "claude-opus-5-5",
        "openai": "gpt-5",
        "ollama": "llama3.1",
    },
    "search": {
        "sources": ["ia", "openalex"],
        "max_results": 15,
    },
    "keys": {
        "anthropic": "",
        "openai": "",
        "semantic_scholar": "",
        "openalex": "",
        "elsevier": "",
    },
    "ollama_url": "http://localhost:11434",
    "review": {},  # derniers paramètres de l'onglet Review
    # Adresse facultative transmise à OpenAlex et Crossref (accès prioritaire « polite pool »)
    "contact_email": "",
}

# Variable d'environnement prioritaire sur la valeur du fichier, pour chaque clé.
ENV_KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "semantic_scholar": "S2_API_KEY",
    "openalex": "OPENALEX_API_KEY",
    "elsevier": "ELSEVIER_API_KEY",
}


def _merge(base: dict, extra: dict) -> dict:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load_config(path: Path | None = None) -> dict:
    path = path or CONFIG_PATH  # lu à l'appel : les tests peuvent rediriger CONFIG_PATH
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        with path.open("rb") as f:
            _merge(cfg, tomllib.load(f))
    # La clé saisie dans l'interface (fichier) prime ; à défaut, la variable d'environnement.
    for name, env in ENV_KEYS.items():
        if os.environ.get(env) and not cfg["keys"].get(name):
            cfg["keys"][name] = os.environ[env]
    return cfg


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def save_config(cfg: dict, path: Path | None = None) -> None:
    """Écrit la config (tables d'un seul niveau, suffisant pour AAS)."""
    path = path or CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    cfg = copy.deepcopy(cfg)
    for name, env in ENV_KEYS.items():  # une clé venue de l'environnement n'est pas recopiée sur disque
        if os.environ.get(env) and cfg["keys"].get(name) == os.environ[env]:
            cfg["keys"][name] = ""
    lines, tables = [], []
    for k, v in cfg.items():
        if isinstance(v, dict):
            tables.append((k, v))
        else:
            lines.append(f"{k} = {_toml_value(v)}")
    for name, table in tables:
        lines.append(f"\n[{name}]")
        lines.extend(f'"{k}" = {_toml_value(v)}' for k, v in table.items())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)  # peut contenir des clés d'API


def output_dir(cfg: dict) -> Path:
    return Path(cfg["output_dir"]).expanduser()
