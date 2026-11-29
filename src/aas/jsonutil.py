# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Extraction du bloc JSON placé par l'IA dans sa réponse."""

from __future__ import annotations

import json
import re


def extract_json(text: str):
    """Renvoie le dernier bloc ```json valide, sinon le premier objet/liste JSON trouvé, sinon None."""
    for block in reversed(re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)):
        try:
            return json.loads(block)
        except json.JSONDecodeError:
            continue
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "[{":
            try:
                return dec.raw_decode(text, i)[0]
            except json.JSONDecodeError:
                continue
    return None


def strip_json(text: str) -> str:
    """Retire les blocs ```json du texte destiné au rapport Markdown."""
    return re.sub(r"```json\s*\n.*?```", "", text, flags=re.S).strip()
