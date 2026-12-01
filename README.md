<p align="right"><i>AAS (à la mémoire de ABI PApi Pappou) - développé par ENNAJI Moh </i></p>

# AAS — Analyse d'Article Scientifique

Outil en ligne de commande avec interface texte (TUI) qui fait la relecture critique d'un article scientifique avec
une IA. Il mène une recherche bibliographique, compare l'article aux travaux trouvés, vérifie les références citées
et produit un jeu de rapports. AAS est construit sur le modèle d'ABI (Analyse de Brevet d'Invention).

## Exercices et historique

Au démarrage, l'**historique des exercices** permet de reprendre un exercice ou d'en ouvrir un nouveau. Tout est
enregistré automatiquement dans `~/Documents/AAS/Exercices` (réglage `exercices_dir`) :

```
Exercices/Exercice3 (2026-11-28)/
  exercice.json      état de l'exercice (réglages de review, revue cible, domaine, revues cibles)
  Structure/         Structure.md, structure.json
  Contenu/           copie de l'article, Contenu.md, texte_extrait.txt
  Analyse/           01 à 09, Analyse.md
  Review/            10 à 12, Review.md, review.json
  Recommandation/    13_recommandations.md, Recommandation.md
```

Une activité relancée archive d'abord ses documents dans `<Activité>/historique/<date>`. L'onglet **Exercice**
exporte le document de chaque activité en Markdown, Word ou PDF vers le dossier choisi (Word : pandoc ou
conversion intégrée ; PDF : Chrome, Chromium ou Edge). Touche `h` : retour à l'historique.

## Déroulement

1. **Connexion à l'IA** : Claude Code CLI, Codex CLI, API Anthropic, API OpenAI (ChatGPT) ou Ollama.
   La connexion est testée avant de continuer.
2. **Choix de l'article** : PDF (texte), DOCX, DOC, ODT, RTF, TXT, MD ou HTML, ou un **DOI** / **identifiant arXiv**
   saisi dans le champ du chemin (PDF en accès ouvert téléchargé via OpenAlex ou arXiv dans
   `~/Documents/AAS/Téléchargements`). Les numéros de ligne des manuscrits soumis sont retirés à la lecture.
   - Onglet **Structure** : présence du titre, du résumé, de l'introduction, des méthodes, des résultats, de la
     discussion ou conclusion et des références, avec des extraits. Il signale aussi les appels de citation vers une
     référence absente de la liste et les références jamais appelées.
   - Onglet **Contenu** : le texte de l'article.
   - Onglet **Analyse** : analyse complète, ou **diagnostic rapide** (structure, méthodologie et améliorations, sans
     recherche).
3. **Analyse** : neuf documents Markdown, puis un rapport complet en DOCX et HTML (pandoc).

| Fichier | Contenu |
|---|---|
| `01_analyse_structure.md` | Éléments IMRaD, fiche d'identité, titre et résumé, figures et tableaux, qualité rédactionnelle, anomalies S* |
| `02_contribution.md` | Question de recherche, contributions C1, C2…, mots-clés FR/EN, classification, requêtes |
| `03_recherche_bibliographique.md` | Requêtes, articles trouvés (cité ou non par l'article) (+ `recherche.json`) |
| `04_comparaison_articles.md` | Comparaison problème / méthode / données / résultats avec chaque article, couverture des contributions, catégories D/P/C |
| `05_originalite_positionnement.md` | Originalité de chaque contribution, état de l'art omis, affirmations excessives, anomalies O* |
| `06_methodologie_reproductibilite.md` | Grille applicable (CONSORT, PRISMA…), échantillon, statistiques, validité, reproductibilité, éthique, anomalies M* |
| `07_verification_references.md` | Contrôle Crossref de chaque référence (DOI, titre, **rétractation** signalée par Retraction Watch), références suspectes, autocitations, références manquantes, anomalies R* |
| `08_faiblesses_ameliorations.md` | Rapport de relecteur : points bloquants, anomalies consolidées, réécritures proposées, expériences complémentaires, questions aux auteurs |
| `09_rapport_synthese.md` | Synthèse, tableau de bord, recommandation éditoriale (accepter / révision mineure / majeure / rejeter), limites |
| `rapport_complet.{md,docx,html}`, `donnees.json`, `index.md` | Rapport global et données brutes |

### Onglet Review : review simulée

Réglages (manuels ou déduits de la revue de destination, voir le mode automatique ci-dessous) : sélectivité,
indexation, quartile, facteur d'impact, discipline, classement, profil du reviewer principal, forme d'évaluation,
nombre de reviewers (1 à 4), délai de révision. Une jauge de difficulté (0-100) et une barre par paramètre se
mettent à jour à chaque choix.

La review s'exécute en quatre temps :

| Fichier | Étape |
|---|---|
| `10_contexte_article.md` | L'IA lit l'article et produit la fiche de contexte, transmise à tous les appels suivants |
| `11_prompt_review.md` | L'IA génère, à partir des réglages, le prompt de review : consignes, grille pondérée propre à la revue et à l'article, focus de chaque reviewer, seuils de décision |
| `12_review_simulee.md` + `review.json` | Chaque reviewer applique ce prompt ; l'éditeur décide ; AAS extrait le bilan (notes pondérées par critère, recommandations, consensus, probabilités, modifications exigées) |
| `13_recommandations.md` | Onglet **Recommandations** : bilan en barres, puis génération des améliorations à partir des résultats de la review (actions priorisées, réécritures, analyses complémentaires, lettre de réponse, stratégie de soumission) |

Coût : reviewers + 3 appels à l'IA pour la review, 1 appel pour les recommandations.

**Détection du domaine** : le bouton « Détecter le domaine de l'article » classe l'article (OpenAlex, sans IA ;
seuls le titre et le résumé sont envoyés) et liste les revues qui publient sur ses thèmes depuis 5 ans, classées
spécialisées (S, ★ = même sous-discipline) ou généralistes / multidisciplinaires (G).

**Mode automatique** : choisir la revue de destination dans le catalogue (environ 75 000 revues OpenAlex,
classées par domaine › discipline, filtrables par quartile, recherche par nom ou ISSN, triées par SJR puis
impact). La fiche de la revue affiche ses métriques en barres : citations moyennes à 2 ans (équivalent ouvert du
facteur d'impact) et son centile dans la discipline, indice h, quartile, SJR, SNIP et CiteScore si disponibles,
libre accès, DOAJ, APC, listes institutionnelles (MEDLINE, ERIH PLUS, JUFO, ANVUR, Norvège…). Les paramètres de
la review et la difficulté en sont déduits (règles affichées), puis restent modifiables. Des barres montrent le
poids de chaque paramètre dans la difficulté.

Catalogue : `~/.config/aas/revues.json.gz`, mis à jour depuis OpenAlex à chaque lancement, en arrière-plan.
Sans clé, OpenAlex accorde 1 000 requêtes par jour par adresse IP ; une mise à jour en demande environ 400 :
elle est reportée si le budget du jour ne suffit pas. Une clé OpenAlex gratuite (`OPENALEX_API_KEY`,
https://openalex.org/settings/api) donne 10 000 requêtes par jour. Le facteur d'impact JCR (Clarivate) n'est pas
diffusé librement. Pour le SJR officiel et ses quartiles, télécharger le fichier CSV de
https://www.scimagojr.com/journalrank.php (bouton « Download data ») dans `~/Téléchargements` : il est fusionné
au lancement. Clé Elsevier facultative (`ELSEVIER_API_KEY`, dev.elsevier.com) : SJR, SNIP et CiteScore de la revue
choisie.

Connexion de Claude et d'OpenAI : voir [packaging/README-CONNEXION-IA.md](packaging/README-CONNEXION-IA.md).

## Sources de recherche bibliographique

| Source | Prérequis |
|---|---|
| `ia` | Aucun. Claude Code CLI et Codex CLI cherchent sur le web. Les autres IA proposent des références marquées « non vérifiées ». |
| `openalex` | Aucun (gratuit). Option : `contact_email` dans la configuration pour un accès prioritaire. |
| `semantic_scholar` | Aucun, mais le débit est limité sans clé. Clé gratuite sur demande : `S2_API_KEY`. |
| `arxiv` | Aucun (préprints). |
| `crossref` | Aucun. Sert aussi à vérifier les références citées (étape 7). |

## Installation et utilisation

```bash
uv tool install --editable .     # installe la commande « aas »
aas                              # interface texte (sélecteur ouvert sur le dossier courant)
aas tui ~/Documents/Articles     # sélecteur ouvert sur un autre dossier
aas test                         # teste chaque IA
aas -p claude-cli analyse article.pdf -s ia,openalex,arxiv -n 10   # sans interface
aas analyse article.pdf -e structure,methodologie                  # seulement certaines étapes
aas analyse 10.1371/journal.pone.0185809                           # article en accès ouvert par DOI (ou arXiv:1505.04597)
aas analyse manuscrit.pdf --confidentiel                           # pas de recherche web par l'IA, mots-clés seulement
aas analyse manuscrit.pdf --reprendre ~/Documents/AAS/Exercices/Exercice3*/Analyse   # reprise après interruption
aas config                       # crée/affiche ~/.config/aas/config.toml
```

Raccourcis TUI : `Échap` retour/interruption, `Ctrl+O` rouvrir le sélecteur d'article, `o` ouvrir le dossier des rapports,
`n` nouvelle analyse, `Ctrl+P` palette (dont le choix du thème, mémorisé), `Ctrl+Q` quitter.

Clés d'API : variables d'environnement (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `S2_API_KEY`) ou section `[keys]`
du fichier de configuration (créé en mode 600). Une clé venue de l'environnement n'est jamais écrite sur disque.

## Coût, confidentialité et reprise

- **Texte envoyé à l'IA** : rubrique par rubrique, sans la bibliographie (traitée à part) ni les métadonnées de
  soumission ; au-delà de `max_chars` (120 000 caractères), chaque rubrique est raccourcie en proportion. Les étapes
  Contribution et Méthodologie ne reçoivent que les rubriques utiles.
- **Cache** : le texte de l'article est placé en tête de chaque invite ; avec l'API Anthropic il est mis en cache
  (`cache_control`) et relu à environ 10 % du prix par le contexte et les reviewers.
- **Reviewers en parallèle** : réglage `parallele` (2 par défaut, 1 = l'un après l'autre).
- **Reprise** : après une interruption (quota, coupure), la case « Reprendre l'analyse interrompue » (ou
  `--reprendre DOSSIER`) garde les documents déjà produits, sans nouvel appel à l'IA.
- **Manuscrit confidentiel** (case de l'onglet Analyse ou `--confidentiel`) : pas de recherche web par l'IA ni de
  détection du domaine ; seuls des mots-clés vont aux bases bibliographiques. Le texte part chez l'IA choisie, sauf
  avec Ollama (locale).

## Limites

- PDF scannés : passer d'abord un OCR (`ocrmypdf`). Les PDF en deux colonnes d'éditeurs peuvent mélanger l'ordre du
  texte (un PDF LaTeX en deux colonnes est lu correctement).
- Import par DOI : seulement si un PDF en accès ouvert existe ; sinon le lien vers la page de l'article est indiqué.
- Une référence non trouvée par Crossref n'est pas forcément fausse (livres, rapports, actes non indexés).
- L'analyse aide les auteurs et les relecteurs mais ne remplace pas l'évaluation par les pairs.

## Tutoriel PDF

`docs/tutoriel/Tutoriel_AAS.pdf` (21 pages, 21 captures, inclus dans l'archive portable). Pour le régénérer
(4 requêtes OpenAlex pour la détection du domaine) :

```bash
AAS_CONFIG=/tmp/aas-tuto/config.toml uv run python scripts/captures_tutoriel.py docs/tutoriel/images
chromium --headless=new --no-pdf-header-footer --print-to-pdf=docs/tutoriel/Tutoriel_AAS.pdf docs/tutoriel/tutoriel.html
```

## Tests

```bash
uv run pytest                     # sans réseau ni IA : sources, CLI et TUI simulées
uv run ruff check src tests scripts
uv run python scripts/banc_essai.py --dossier <analyse de l'exemple>   # rappel des 8 anomalies volontaires
```

GitHub Actions lance les tests sur Linux, Windows et macOS à chaque envoi, et publie le zip de la version portable
quand une étiquette `vX.Y.Z` est poussée (la version vient de `__version__` dans `src/aas/__init__.py`).

## Version portable (Windows, Linux, macOS)

```bash
uv run python scripts/build_dist.py dist/partage    # dossier AAS + AAS-<version>.zip (+ .iso si xorriso)
```

Le dossier contient les lanceurs `aas.cmd`, `aas.ps1`, `aas.sh` et `AAS.command`. Voir `packaging/LISEZMOI.md`.
