<p align="right"><i>AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)</i></p>

# AAS — Analyse d'Article Scientifique (version portable {version})

Ce dossier fonctionne tel quel sous Windows, Linux et macOS.

## Premier lancement

Au premier lancement, AAS télécharge Python 3.12 et ses dépendances (environ 60 Mo) dans le
sous-dossier `.runtime`, grâce à l'outil `uv`. Si `uv` n'est pas installé, le lanceur propose
de l'installer. Il faut une connexion Internet pour ce premier lancement. Les lancements suivants
sont immédiats.

Lancé depuis un support en lecture seule (image ISO, CD, partage réseau), AAS installe cet
environnement dans `%LOCALAPPDATA%\AAS\runtime` (Windows) ou `~/.local/share/aas/runtime` (Linux, macOS).

| Système | Lancer l'interface | Analyse sans interface |
|---|---|---|
| Windows | double-clic sur `aas.cmd`, ou `.\aas.cmd` dans PowerShell | `.\aas.cmd analyse article.pdf` |
| Windows (PowerShell) | `.\aas.ps1` (si la stratégie d'exécution l'autorise) | `.\aas.ps1 analyse article.pdf` |
| Linux | `./aas.sh` | `./aas.sh analyse article.pdf` |
| macOS | double-clic sur `AAS.command`, ou `./aas.sh` dans le Terminal | `./aas.sh analyse article.pdf` |
| PowerShell 7 sous Linux / macOS | `pwsh ./aas.ps1` | `pwsh ./aas.ps1 analyse article.pdf` |

macOS : si le dossier vient d'un téléchargement, le système peut bloquer les scripts. Lever le blocage une fois :

```
xattr -dr com.apple.quarantine /chemin/vers/AAS
```

## Une IA est nécessaire

Au moins une des IA suivantes. Procédure détaillée de connexion : `README-CONNEXION-IA.md`.

- **Claude Code CLI** (`claude`, abonnement Claude) : https://claude.com/claude-code
- **Codex CLI** (`codex`, compte ChatGPT) : https://github.com/openai/codex
- **API Anthropic** : variable `ANTHROPIC_API_KEY`
- **API OpenAI (ChatGPT)** : variable `OPENAI_API_KEY`
- **Ollama** (modèle local) : https://ollama.com

Optionnel : `pandoc` pour obtenir le rapport complet en DOCX et HTML ; clé gratuite Semantic Scholar
(`S2_API_KEY`) pour lever la limite de débit. OpenAlex, arXiv et Crossref ne demandent aucune clé.

## Commandes utiles

```
aas test          teste la connexion à chaque IA
aas config        crée et affiche le fichier de configuration
aas --help        toutes les options
```

Les rapports sont enregistrés dans `Documents/AAS`. L'analyse aide les auteurs et les relecteurs mais ne remplace pas
l'évaluation par les pairs.
