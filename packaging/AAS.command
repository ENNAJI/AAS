#!/bin/sh
# ABI (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
# AAS — double-clic depuis le Finder (macOS) : ouvre un Terminal et lance l'interface.
cd "$(dirname "$0")" || exit 1
./aas.sh tui "$HOME"
printf "\nAAS fermé. Appuyer sur Entrée pour fermer cette fenêtre."
read -r _
