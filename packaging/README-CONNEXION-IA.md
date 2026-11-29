<p align="right"><i>AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)</i></p>

# Connecter Claude et OpenAI à AAS

AAS ne contient aucune IA : il se connecte à une IA déjà installée ou accessible sur la machine.
Ce document explique les quatre façons de le faire avec Claude (Anthropic) et OpenAI (ChatGPT / Codex).

| Mode dans AAS | IA | Ce qu'il faut | Facturation | Recherche web des articles |
|---|---|---|---|---|
| `claude-cli` | Claude | Claude Code CLI installé et connecté | Abonnement Claude Pro ou Max | Oui (articles vérifiés) |
| `anthropic` | Claude | Clé d'API Anthropic | Paiement à l'usage | Non (références « non vérifiées ») |
| `codex-cli` | OpenAI | Codex CLI installé et connecté | Abonnement ChatGPT (Plus, Pro, Business…) | Oui (articles vérifiés) |
| `openai` | OpenAI | Clé d'API OpenAI | Paiement à l'usage | Non (références « non vérifiées ») |

**Claude Desktop et l'application ChatGPT ne suffisent pas.** AAS appelle les commandes `claude` ou `codex`
en ligne de commande, ou les API directement. Les applications de bureau n'installent pas ces commandes.

Une seule IA suffit. Les modes CLI sont recommandés : ils utilisent votre abonnement et cherchent eux-mêmes
les articles sur le web.

---

## 1. Claude par Claude Code CLI (mode `claude-cli`)

Prérequis : un abonnement Claude **Pro ou Max**. Le plan gratuit ne donne pas accès à Claude Code.

### Installer

Windows (PowerShell) :

```powershell
irm https://claude.ai/install.ps1 | iex
```

macOS et Linux :

```bash
curl -fsSL https://claude.ai/install.sh | bash
```

### Se connecter (une seule fois)

1. Ouvrir un **nouveau** terminal (pour que la commande `claude` soit trouvée).
2. Taper `claude`.
3. Choisir la connexion avec un compte Claude : le navigateur s'ouvre, valider la connexion.
4. Quitter Claude Code avec `/exit`.

### Vérifier

Depuis le dossier AAS :

```
aas test
```

La ligne `✔ claude-cli  OK` doit apparaître.

Le quota est partagé avec votre usage de claude.ai. En cas de dépassement, AAS s'arrête avec le message
« Limite d'usage de l'IA atteinte » : relancer après l'heure de réinitialisation indiquée.

---

## 2. Claude par l'API Anthropic (mode `anthropic`)

Aucune installation : AAS appelle directement l'API.

1. Créer un compte sur https://console.anthropic.com, ajouter un moyen de paiement.
2. Menu **API Keys** → **Create Key**, copier la clé (`sk-ant-…`). Elle ne sera plus affichée ensuite.
3. Dans AAS, choisir **Claude (API Anthropic)** : un champ « Clé d'API » apparaît. Coller la clé puis Entrée.
   Si la connexion réussit, la clé est enregistrée et ne sera plus demandée. Si elle est refusée plus tard
   (révoquée, expirée), le champ réapparaît automatiquement. Touche `k` : changer la clé à tout moment.

   Variante : déclarer la clé dans la variable d'environnement `ANTHROPIC_API_KEY`.

Windows (PowerShell), puis ouvrir un nouveau terminal :

```powershell
setx ANTHROPIC_API_KEY "sk-ant-votre-cle"
```

macOS / Linux : ajouter cette ligne à `~/.zshrc` (macOS) ou `~/.bashrc` (Linux), puis ouvrir un nouveau terminal :

```bash
export ANTHROPIC_API_KEY="sk-ant-votre-cle"
```

4. Le modèle se choisit dans la liste des modèles accessibles avec la clé (défaut : `claude-opus-5-5`).

---

## 3. OpenAI par Codex CLI (mode `codex-cli`)

Prérequis : un abonnement ChatGPT incluant Codex (Plus, Pro, Business, Edu ou Enterprise).
Le plan gratuit est très limité : le message « You've hit your usage limit. Upgrade to Plus » signifie
que le quota gratuit est épuisé.

### Installer

Avec Node.js 22 ou plus récent (https://nodejs.org), sur tous les systèmes :

```
npm install -g @openai/codex
```

macOS, avec Homebrew :

```bash
brew install codex
```

Sous Windows, Codex fonctionne dans PowerShell ; en cas de difficulté, l'utiliser depuis WSL.

### Se connecter (une seule fois)

1. Ouvrir un nouveau terminal.
2. Taper :

   ```
   codex login
   ```

3. Choisir **Sign in with ChatGPT** : le navigateur s'ouvre, valider la connexion.

### Vérifier

```
aas test
```

La ligne `✔ codex-cli  OK` doit apparaître.

---

## 4. OpenAI par l'API (mode `openai`)

1. Créer un compte sur https://platform.openai.com, ajouter un moyen de paiement (menu **Billing**).
   L'abonnement ChatGPT Plus ne donne pas de crédit API : la facturation est séparée.
2. Menu **API keys** → **Create new secret key**, copier la clé (`sk-…`).
3. Dans AAS, choisir **ChatGPT (API OpenAI)** et coller la clé dans le champ « Clé d'API », puis Entrée.
   Comme pour Anthropic : clé enregistrée après connexion réussie, redemandée si elle ne fonctionne plus.

   Variante : déclarer la clé dans la variable `OPENAI_API_KEY`.

Windows (PowerShell), puis ouvrir un nouveau terminal :

```powershell
setx OPENAI_API_KEY "sk-votre-cle"
```

macOS / Linux (dans `~/.zshrc` ou `~/.bashrc`) :

```bash
export OPENAI_API_KEY="sk-votre-cle"
```

4. Le modèle se choisit dans la liste des modèles de conversation accessibles (défaut : `gpt-5`).

---

## Variante locale : Ollama (mode `ollama`)

Aucun compte ni clé : le modèle tourne sur la machine (prévoir 8 Go de RAM ou plus).

1. Installer Ollama : https://ollama.com/download
2. Télécharger un modèle, par exemple : `ollama pull qwen3:8b`
3. Dans AAS, choisir **Ollama** : le serveur local est détecté automatiquement et les modèles installés
   sont proposés dans la liste. Si Ollama n'est pas détecté, lancer `ollama serve`.

---

## 5. Choisir l'IA et le modèle

- **Dans l'interface** : l'IA choisie est vérifiée automatiquement à la sélection. Le cadre d'état affiche :
  - Claude Code : compte, abonnement (Pro, Max…), quotas restants sur 5 h et sur 7 jours avec leur date de
    réinitialisation, état des crédits supplémentaires ;
  - Codex : compte ChatGPT, abonnement (Gratuit, Plus, Pro…), quota épuisé et date de reprise le cas échéant ;
  - API Anthropic / OpenAI : validité de la clé et liste des modèles accessibles (le solde n'est pas exposé
    par les API : le consulter dans la console) ;
  - Ollama : détection automatique du serveur local et liste des modèles installés.

  Choisir le modèle puis **Continuer** (touche `r` : revérifier). Le choix est mémorisé.
- **En ligne de commande** :

  ```
  aas -p claude-cli analyse article.pdf
  aas -p openai -m gpt-5 analyse article.pdf
  ```

- **Dans le fichier de configuration** (`aas config` affiche son emplacement :
  `%APPDATA%\aas\config.toml` sous Windows, `~/.config/aas/config.toml` sous Linux et macOS) :

  ```toml
  provider = "claude-cli"

  [models]
  "claude-cli" = ""          # vide = modèle par défaut de Claude Code
  "codex-cli" = ""           # vide = modèle par défaut de Codex
  "anthropic" = "claude-opus-5-5"
  "openai" = "gpt-5"

  [keys]
  "anthropic" = ""           # préférer la variable ANTHROPIC_API_KEY
  "openai" = ""              # préférer la variable OPENAI_API_KEY
  ```

---

## 6. Sécurité des clés

- Une clé saisie dans l'interface est enregistrée dans le fichier de configuration (lisible par votre seul
  compte sous Linux et macOS). Elle prime sur la variable d'environnement. Une clé venue de l'environnement
  n'est jamais écrite sur disque par AAS.
- Ne jamais placer une clé dans le dossier AAS s'il est partagé, copié sur une clé USB ou envoyé à quelqu'un.
- Une clé exposée doit être révoquée immédiatement dans la console Anthropic ou OpenAI.
- Les modes CLI ne demandent aucune clé : la connexion est gérée par Claude Code ou Codex.

---

## 7. Dépannage

| Message affiché par AAS | Cause | Solution |
|---|---|---|
| commande `claude` introuvable | Claude Code non installé, ou terminal ouvert avant l'installation | Installer (§ 1), ouvrir un nouveau terminal |
| commande `codex` introuvable | Codex CLI non installé, ou Node.js absent du PATH | Installer (§ 3), ouvrir un nouveau terminal |
| `clé ANTHROPIC_API_KEY absente` / `clé OPENAI_API_KEY absente` | Variable non définie dans ce terminal | Définir la variable (§ 2 ou § 4), ouvrir un nouveau terminal |
| `You've hit your 5-hour limit` | Quota de l'abonnement Claude atteint | Attendre l'heure de réinitialisation indiquée |
| `You've hit your usage limit. Upgrade to Plus` | Quota Codex épuisé | Attendre la date indiquée ou passer à un abonnement payant |
| `401` ou `invalid x-api-key` / `Incorrect API key` | Clé erronée ou révoquée | Recréer une clé et redéfinir la variable |
| `429` / `insufficient_quota` | Crédit API épuisé | Ajouter du crédit dans la console de facturation |
| `Can't reach the API server` | Coupure réseau | AAS réessaie seul 2 fois ; sinon vérifier la connexion Internet |
