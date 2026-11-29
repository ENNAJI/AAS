# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Invites envoyées à l'IA pour chaque étape de l'analyse."""

SYSTEM = """Tu es relecteur scientifique confirmé (rapporteur pour des revues à comité de lecture et des conférences),
rompu à la méthodologie de la recherche, aux statistiques et à l'éthique de la publication (recommandations COPE,
ICMJE, principes FAIR, grilles CONSORT, PRISMA, STROBE, ARRIVE, CARE, STARD selon le type d'étude).
Tu cites précisément tes sources dans l'article (section, paragraphe, page, figure, tableau, équation, n° de référence).
Tu distingues les faits, les hypothèses et les recommandations. Tu restes constructif : chaque critique est
accompagnée d'une correction ou d'une piste concrète. Tu n'inventes jamais de référence, de DOI, de résultat ni de
citation. Tu réponds en français, en Markdown structuré (titres ##, tableaux, listes). Ton analyse aide les auteurs
et les relecteurs mais ne remplace pas l'évaluation par les pairs."""

ANOMALY_SCHEMA = """Termine ta réponse par un bloc ```json de la forme :
{{"anomalies": [{{"id": "PREFIX1", "gravite": "majeure|mineure|info", "localisation": "§ 2.3 / fig. 4 / tab. 2 / réf. [12]…",
"constat": "…", "correction": "correction concrète proposée (texte de remplacement si possible)"}}]}}"""

STRUCTURE = """# Étape 1 — Analyse de la structure de l'article

Pré-analyse automatique (heuristique, à confirmer) :
{stats}

Texte de l'article fourni :
<<<
{text}
>>>

Rédige le document « Analyse de la structure de l'article » :
0. **Éléments principaux** (en tête du document) : tableau Élément | Présent | Qualité | Observation pour le Titre,
   le Résumé, l'Introduction, les Méthodes, les Résultats, la Discussion / conclusion et les Références.
   Un élément absent sans justification (ex. article de synthèse sans section Méthodes) est un écart majeur.
1. **Fiche d'identité** : titre, auteurs et affiliations, revue ou conférence, année, DOI s'ils figurent ;
   type d'article (recherche originale, synthèse, méta-analyse, article court, étude de cas, préprint, thèse…),
   discipline, langue, nombre de pages, de figures, de tableaux et de références.
2. **Conformité de la structure** : tableau Rubrique | Présente | Conformité | Observation (titre, résumé,
   mots-clés, introduction, état de l'art, méthodes, résultats, discussion, limites, conclusion, déclarations :
   financement, conflits d'intérêts, disponibilité des données et du code, contributions des auteurs, éthique).
3. **Titre et résumé** : le titre reflète-t-il la contribution ? Le résumé est-il autonome, structuré (contexte,
   objectif, méthode, résultats chiffrés, conclusion), d'une longueur raisonnable (150-250 mots) et cohérent avec le corps ?
4. **Figures, tableaux, équations** : numérotation continue, appel de chacun dans le texte, légendes autonomes,
   unités, figures citées mais absentes (et inversement).
5. **Références** : nombre, style homogène, appels dans le texte cohérents avec la liste (appels hors liste,
   références jamais citées), récence.
6. **Qualité rédactionnelle** : clarté, fil logique, acronymes définis, terminologie constante, langue.
7. **Points forts et faiblesses de forme**.

""" + ANOMALY_SCHEMA.replace("PREFIX", "S")

CONTRIBUTION = """# Étape 2 — Contribution, question de recherche et mots-clés

Texte de l'article fourni :
<<<
{text}
>>>

Rédige le document « Contribution de l'article » :
1. **L'article en une phrase**, domaine, problème traité, question de recherche ou hypothèses, objectifs.
2. **Contributions revendiquées** numérotées (C1, C2, C3…) : pour chacune, l'énoncé, le type (théorique,
   méthodologique, expérimentale, logicielle, jeu de données, synthèse) et la preuve apportée (section, figure, tableau).
3. **Méthodes et matériel** en bref, **résultats principaux** chiffrés.
4. **Mots-clés** : tableau Concept | Termes FR | Termes EN | Synonymes / variantes.
5. **Classification** : domaines et sous-domaines (thésaurus pertinents : ACM CCS, MSC, PACS, MeSH, JEL, catégories
   arXiv) avec justification.
6. **Stratégie de recherche bibliographique** : requêtes combinant les concepts.

Termine par un bloc ```json :
{{"resume_article": "…", "question_recherche": "…",
"contributions": [{{"id": "C1", "texte": "…", "type": "méthodologique", "preuve": "§ 4, tab. 2"}}],
"mots_cles": {{"fr": ["…"], "en": ["…"]}},
"domaines": [{{"systeme": "ACM CCS", "code": "…", "libelle": "…"}}],
"requetes": {{
  "libre": ["3 à 6 requêtes en anglais pour une recherche web d'articles scientifiques"],
  "api": ["3 à 5 requêtes courtes en anglais (3 à 6 mots-clés, sans opérateurs) pour OpenAlex, Semantic Scholar, arXiv et Crossref"]}}}}
"""

COMPARAISON = """# Étape 4 — Comparaison avec les articles trouvés (lot {lot})

Contributions de l'article analysé :
{contributions}

Éléments de l'article analysé :
- Titre : {titre}
- Résumé : {resume}
- Méthodes (extrait) : {methodes}
- Résultats (extrait) : {resultats}

Articles à comparer (« DÉJÀ CITÉ » : l'article analysé le cite dans sa bibliographie) :
{documents}

Pour CHAQUE article, rédige une section « ### <identifiant> — <titre> » contenant :
- une comparaison aspect par aspect : tableau Aspect (Problème / objectif, Méthode, Données / matériel, Résultats)
  | Similarité (0-100) | Points communs | Différences ;
- un tableau des contributions : Contribution (C1, C2…) | Déjà présente dans l'article comparé (oui / partiellement /
  non) | Justification ;
- la catégorie de recouvrement : D (recouvrement direct : publie déjà l'essentiel d'une contribution),
  P (recouvrement partiel : méthode, problème ou résultat voisins), C (contexte : travail de fond ou périphérique) ;
- un score de proximité de 0 à 100 et l'apport propre de l'article analysé par rapport à cet article ;
- si l'article n'est pas « DÉJÀ CITÉ » : faut-il le citer, et où ?

Termine par un bloc ```json : une liste d'objets
{{"identifiant": "…", "categorie": "D|P|C", "score": 0,
"similarite": {{"probleme": 0, "methode": 0, "donnees": 0, "resultats": 0}},
"contributions_couvertes": ["C1"], "contributions_non_couvertes": ["C2"], "a_citer": true, "commentaire": "…"}}
"""

ORIGINALITE = """# Étape 5 — Originalité et positionnement dans l'état de l'art

Article analysé :
{article}

Résultats de la comparaison (articles classés) :
{comparaison}

Articles pertinents que l'article ne cite pas :
{non_cites}

Rédige le document « Originalité et positionnement » :
1. **Articles les plus proches** : tableau Article | Catégorie | Score | Contributions couvertes | Cité par l'article (oui / non).
2. **Originalité de chaque contribution** (C1, C2…) : nouvelle, incrémentale ou déjà publiée, argumentée
   avec les articles comparés.
3. **Positionnement** : l'état de l'art présenté par les auteurs est-il complet, à jour et équitable ?
   Travaux importants omis, comparaisons expérimentales manquantes avec les méthodes de référence (baselines).
4. **Affirmations excessives** : nouveauté, généralité ou performance revendiquées au-delà de ce qui est démontré.
5. **Conclusion** : niveau d'originalité (fort / moyen / faible), recommandations (repositionnement, citations à
   ajouter, comparaisons à mener, reformulation des contributions).

""" + ANOMALY_SCHEMA.replace("PREFIX", "O")

METHODOLOGIE = """# Étape 6 — Méthodologie, validité et reproductibilité

Contributions de l'article :
{article}

Texte de l'article fourni :
<<<
{text}
>>>

Rédige le document « Méthodologie, validité et reproductibilité » :
1. **Type d'étude et grille applicable** (CONSORT, PRISMA, STROBE, ARRIVE, STARD, CARE, ou critères usuels du domaine :
   protocole expérimental, banc d'essai, simulation, apprentissage automatique…) : points de la grille respectés / manquants.
2. **Adéquation méthode / question** : le protocole permet-il de répondre à la question posée ?
3. **Données et échantillon** : taille, représentativité, critères d'inclusion / exclusion, biais de sélection,
   groupes témoins, randomisation, aveugle, fuites de données (jeux d'apprentissage / test).
4. **Analyse statistique** : tests utilisés et conditions d'application, puissance, valeurs p, intervalles de confiance,
   tailles d'effet, corrections pour comparaisons multiples, répétitions, incertitudes de mesure, barres d'erreur.
5. **Validité** : interne (variables de confusion, contrôles), externe (généralisation), de construit.
6. **Cohérence résultats / conclusions** : chaque conclusion est-elle étayée par un résultat ? Corrélation présentée
   comme causalité ? Résultats négatifs ou contradictoires passés sous silence ?
7. **Reproductibilité** : paramètres, matériel, versions logicielles, données et code disponibles (principes FAIR),
   suffisance de la description pour refaire l'étude.
8. **Éthique et intégrité** : comité d'éthique, consentement, bien-être animal, conflits d'intérêts, financement,
   signes de manipulation d'images ou de données, plagiat apparent.
9. **Figures et tableaux** : lisibilité, axes, unités, échelles trompeuses, redondance avec le texte.

""" + ANOMALY_SCHEMA.replace("PREFIX", "M")

REFERENCES = """# Étape 7 — Vérification des références

Statistiques locales de la bibliographie :
{stats}

Contrôle automatique des références (Crossref) :
{verification}

Articles pertinents trouvés par la recherche et non cités :
{non_cites}

Bibliographie de l'article (extrait) :
{references}

Rédige le document « Vérification des références » :
1. **Bilan** : nombre de références, part vérifiée, part avec DOI, répartition par année (récence), types de sources
   (revues, conférences, préprints, sites web, littérature grise).
2. **Références problématiques** : tableau N° | Référence | Problème (DOI introuvable, DOI ne correspondant pas au titre,
   introuvable dans Crossref, incomplète, rétractée ou retirée (ALERTE du contrôle Crossref : à signaler en premier,
   citer un article rétracté sans le dire est un manquement grave), possiblement inventée) | Action. Une référence introuvable
   n'est pas forcément fausse (livres, rapports, actes non indexés) : le préciser.
3. **Appels dans le texte** : appels vers des numéros absents de la liste, références jamais citées.
4. **Autocitations** apparentes (noms des auteurs de l'article dans la bibliographie) et leur proportion.
5. **Références manquantes** : travaux importants à ajouter (parmi les articles trouvés non cités), avec l'endroit où les citer.
6. **Homogénéité du style** bibliographique et éléments manquants (volume, pages, DOI).

""" + ANOMALY_SCHEMA.replace("PREFIX", "R")

AMELIORATIONS = """# Étape 8 — Rapport de relecture : faiblesses et propositions d'amélioration

Éléments principaux détectés dans l'article :
{elements}

Anomalies relevées aux étapes précédentes (JSON) :
{anomalies}

Conclusions sur l'originalité :
{originalite}

Titre et résumé actuels :
{titre}
{resume}

Rédige le document « Faiblesses et propositions d'amélioration », sous la forme d'un rapport de relecteur :
1. **Points bloquants pour la publication** (en tête) : tableau Problème | Nature (structure, originalité, méthodologie,
   statistique, reproductibilité, éthique, références, rédaction) | Section concernée | Comment le lever.
2. **Tableau priorisé des anomalies** : Id | Gravité | Localisation | Constat | Correction proposée (doublons fusionnés,
   majeures d'abord).
3. **Propositions d'amélioration par section**, avec le texte proposé quand c'est possible : titre (2-3 propositions),
   résumé réécrit (≤ 250 mots, structuré), introduction (positionnement, contributions explicites), méthodes,
   résultats, discussion (limites), conclusion.
4. **Analyses ou expériences complémentaires** à mener, par ordre de priorité.
5. **Questions aux auteurs** (comme dans un rapport de relecture).
6. **Plan d'action** pour la révision.

""" + ANOMALY_SCHEMA.replace("PREFIX", "C")

RAPPORT = """# Étape 9 — Rapport de synthèse

Documents produits par l'analyse :
{sommaires}

Rédige le « Rapport de synthèse » destiné aux auteurs (ou à l'éditeur) :
1. **Fiche d'identité** de l'article analysé et périmètre de l'exercice (IA utilisée : {provider}, sources de recherche :
   {sources}, date : {date}).
2. **Synthèse exécutive** (10 lignes max) : apport, solidité, principales faiblesses.
3. **Tableau de bord** : Critère | Évaluation (bonne / à améliorer / critique) | Commentaire, pour structure, clarté,
   originalité, méthodologie, statistique, reproductibilité, références, éthique.
4. **Articles les plus proches** (catégories D et P).
5. **Principales faiblesses et corrections** (les 10 plus importantes).
6. **Recommandation éditoriale** : accepter / révision mineure / révision majeure / rejeter, justifiée ; type de
   revues ou de conférences adaptées au niveau actuel de l'article.
7. **Limites de l'exercice** (couverture de la recherche, références non vérifiées, texte extrait du PDF, IA).
"""
