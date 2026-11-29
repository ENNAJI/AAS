#!/bin/sh
# ABI (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
# AAS — lanceur Linux / macOS.
# Au premier lancement : installe Python 3.12 et les dépendances dans le dossier « .runtime » (via uv).
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
RUNTIME="$DIR/.runtime"
if [ ! -d "$RUNTIME" ] && ! ( : > "$DIR/.aas-test" ) 2>/dev/null; then
    # Dossier en lecture seule (ISO, CD, partage réseau) : environnement installé dans le profil utilisateur
    RUNTIME="${XDG_DATA_HOME:-$HOME/.local/share}/aas/runtime"
    mkdir -p "$(dirname "$RUNTIME")"
else
    rm -f "$DIR/.aas-test"
fi
STAMP="$RUNTIME/.installe"

WHEEL=""
for f in "$DIR"/app/aas-*.whl; do WHEEL="$f"; done
[ -f "$WHEEL" ] || { echo "Paquet introuvable dans $DIR/app" >&2; exit 1; }

UV=$(command -v uv || true)
[ -z "$UV" ] && [ -x "$HOME/.local/bin/uv" ] && UV="$HOME/.local/bin/uv"
[ -z "$UV" ] && [ -x "$HOME/.cargo/bin/uv" ] && UV="$HOME/.cargo/bin/uv"
if [ -z "$UV" ]; then
    echo "AAS a besoin de « uv » (gestionnaire Python d'Astral, https://docs.astral.sh/uv)."
    printf "L'installer maintenant dans ~/.local/bin ? [o/N] "
    read -r rep
    case "$rep" in
        o|O|y|Y) curl -LsSf https://astral.sh/uv/install.sh | sh ;;
        *) echo "Installation annulée."; exit 1 ;;
    esac
    UV="$HOME/.local/bin/uv"
fi

if [ ! -x "$RUNTIME/bin/aas" ] || [ ! -f "$STAMP" ] || [ "$WHEEL" -nt "$STAMP" ]; then
    echo "Préparation d'AAS (premier lancement ou mise à jour)…"
    [ -x "$RUNTIME/bin/python" ] || "$UV" venv --quiet --python 3.12 "$RUNTIME"
    "$UV" pip install --quiet --python "$RUNTIME/bin/python" --reinstall-package aas "$WHEEL"
    touch "$STAMP"
fi

exec "$RUNTIME/bin/aas" "$@"
