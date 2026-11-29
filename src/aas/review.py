# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Review simulée : paramètres de la revue cible, calcul de la difficulté et invites des reviewers et de l'éditeur."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

# Chaque option : clé -> (libellé, description transmise à l'IA, points de difficulté)
NIVEAUX = {
    "elite": ("Revue d'élite (rejet > 90 %)",
              "Revue multidisciplinaire majeure (ex. Nature, Science) ou leader mondial de la discipline. Plus de 70 % "
              "des articles sont rejetés dès la lecture par l'éditeur, sans être envoyés aux reviewers.", 40),
    "premier_plan": ("Revue de premier plan (rejet 70-90 %)",
                     "Revue très bien classée dans son domaine. Les reviewers exigent une forte originalité, des données "
                     "irréprochables et demandent fréquemment plusieurs tours de révisions majeures.", 30),
    "specialisee": ("Revue spécialisée établie (rejet 40-70 %)",
                    "Revue indexée sérieuse avec un public ciblé. L'évaluation porte surtout sur la solidité "
                    "méthodologique et la pertinence pour le domaine, plutôt que sur un impact révolutionnaire.", 18),
    "validite": ("Revue à critère de validité technique (rejet < 40 %)",
                 "Revue (souvent un mega-journal comme PLOS ONE ou Scientific Reports) qui juge uniquement la rigueur "
                 "scientifique et éthique, sans évaluer l'importance ou la nouveauté perçue des résultats.", 8),
}
INDEXATIONS = {
    "prestige": ("Revue de prestige / exceptionnelle (Nature, Science…)", "revue de prestige exceptionnel", 8),
    "wos": ("Web of Science / Scopus (revue du cœur international)", "revue indexée dans Web of Science, avec facteur d'impact JCR", 6),
    "scopus": ("Scopus (SJR, SNIP)", "revue indexée dans Scopus (indicateurs SJR, SNIP)", 4),
    "specialisee": ("Base spécialisée (Medline, INSPEC…)", "revue indexée dans une base spécialisée (Medline, INSPEC…)", 4),
    "oa_diamant": ("Libre accès « diamant » (sans frais)", "revue en libre accès diamant, sans frais pour les auteurs "
                   "ni les lecteurs, avec une vraie relecture par les pairs", 3),
    "oa_apc": ("Libre accès avec frais de publication (APC)", "revue en libre accès avec frais de publication (APC)", 2),
    "non_indexee": ("Non indexée / à vérifier", "revue non indexée dans les grandes bases", 0),
}
QUARTILES = {
    "": ("Non précisé", "", 0),
    "Q1": ("Q1 (top 25 %)", "exigence maximale ; processus long avec des reviewers très critiques sur la portée "
           "théorique et statistique", 15),
    "Q2": ("Q2 (25-50 %)", "bon compromis entre prestige et accessibilité ; review rigoureuse mais souvent plus "
           "constructive et rapide", 10),
    "Q3": ("Q3 (50-75 %)", "sélectivité modérée ; idéal pour des résultats solides mais plus incrémentaux ou locaux", 5),
    "Q4": ("Q4 (75-100 %)", "barrière à l'entrée plus faible, bien que toujours soumise à une validation par les pairs", 2),
}
PROFILS = {
    "specialiste": ("Spécialiste senior du domaine", "chercheur senior reconnu du domaine (nombreuses publications et "
                    "citations), attentif à la portée théorique, au positionnement et à la nouveauté", 4),
    "methodologiste": ("Méthodologiste / statisticien", "méthodologiste et statisticien, attentif au protocole, aux "
                       "analyses statistiques, aux biais et à la reproductibilité", 4),
    "pair": ("Pair direct du sous-domaine", "chercheur confirmé travaillant sur le même sujet (concurrent potentiel), "
             "qui connaît finement l'état de l'art et les travaux omis", 3),
    "jeune": ("Jeune chercheur / postdoc", "jeune chercheur (postdoc) volontaire, relecture très détaillée et minutieuse, "
              "attentif aux détails techniques, aux figures et aux références", 2),
    "interdisciplinaire": ("Reviewer généraliste / interdisciplinaire", "reviewer d'une discipline voisine, attentif à "
                           "la clarté, à l'accessibilité et à la pertinence pour un large public", 1),
}
EVALUATIONS = {
    "double": ("Double aveugle", "double aveugle : l'auteur et le reviewer ignorent leurs identités respectives, ce qui "
               "élimine le biais de réputation et rend l'évaluation plus stricte sur le fond", 5),
    "simple": ("Simple aveugle", "simple aveugle : le reviewer connaît les auteurs, pas l'inverse", 2),
    "ouverte": ("Évaluation ouverte", "évaluation ouverte : identités connues, rapports éventuellement publiés", 0),
}
DELAIS = {15: ("15 jours", 6), 30: ("30 jours", 4), 60: ("60 jours", 2), 90: ("90 jours ou plus", 0)}
REVIEWERS = {1: 0, 2: 3, 3: 6, 4: 9}
PALIERS = [(30, "Accessible", "green"), (55, "Modéré", "yellow"), (75, "Difficile", "dark_orange"),
           (101, "Très difficile", "red")]

MISSION = """Mission du reviewer :
- vérifier la rigueur méthodologique, la validité scientifique et la cohérence entre données et conclusions ;
- formuler une recommandation (acceptation, révisions mineures, révisions majeures, refus) dans le respect des
  consignes de la revue.
Le reviewer a été choisi pour son expertise, ses publications et ses citations ; l'éditeur l'évalue sur la qualité
de son rapport, le respect des délais et la régularité : son rapport doit donc être précis, argumenté et actionnable."""


@dataclass
class ReviewConfig:
    niveau: str = "specialisee"
    indexation: str = "wos"
    discipline: str = ""
    classement: str = ""  # classement disciplinaire ou institutionnel (ex. FNEGE rang 2)
    quartile: str = ""
    impact: float | None = None  # facteur d'impact cible
    profil: str = "specialiste"
    evaluation: str = "double"
    reviewers: int = 2
    delai: int = 30
    revue: str = ""  # revue cible choisie dans le catalogue (mode automatique) : nom et métriques

    @classmethod
    def from_dict(cls, d: dict) -> ReviewConfig:
        c = cls()
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        c.impact = float(c.impact) if c.impact not in (None, "", 0) else None
        c.reviewers, c.delai = int(c.reviewers), int(c.delai)
        return c

    def to_dict(self) -> dict:
        d = asdict(self)
        d["impact"] = d["impact"] or 0  # TOML n'a pas de valeur nulle
        return d


def parts(c: ReviewConfig) -> list[tuple[str, str, float, int]]:
    """Paramètres réglant la review : (nom, valeur, points de difficulté, maximum)."""
    return [("Sélectivité", NIVEAUX[c.niveau][0], NIVEAUX[c.niveau][2], 40),
            ("Indexation", INDEXATIONS[c.indexation][0], INDEXATIONS[c.indexation][2], 8),
            ("Quartile", QUARTILES[c.quartile][0], QUARTILES[c.quartile][2], 15),
            ("Facteur d'impact", f"{c.impact:g}" if c.impact else "non précisé",
             round(min(12.0, 3.5 * math.log1p(c.impact)), 1) if c.impact else 0, 12),
            ("Évaluation", EVALUATIONS[c.evaluation][0], EVALUATIONS[c.evaluation][2], 5),
            ("Reviewers", str(c.reviewers), REVIEWERS[c.reviewers], 9),
            ("Délai", DELAIS[c.delai][0], DELAIS[c.delai][1], 6),
            ("Profil", PROFILS[c.profil][0], PROFILS[c.profil][2], 4)]


def difficulty(c: ReviewConfig) -> tuple[int, str, str, list[str], list[str]]:
    """Score 0-100, palier, couleur, détail des points, alertes de cohérence."""
    parts_ = [(f"{n} ({v})", p) for n, v, p, _ in parts(c)]
    score = int(min(100, round(sum(p for _, p in parts_))))
    label, color = next((lab, col) for lim, lab, col in PALIERS if score < lim)
    alerts = []
    if c.niveau in ("elite", "premier_plan") and c.quartile in ("Q3", "Q4"):
        alerts.append(f"Incohérence : une revue « {NIVEAUX[c.niveau][0]} » est rarement en {c.quartile}.")
    if c.niveau == "validite" and c.quartile == "Q1" and (c.impact or 0) > 10:
        alerts.append("Incohérence : facteur d'impact très élevé pour une revue de validité technique.")
    if c.indexation in ("oa_apc", "non_indexee"):
        alerts.append("Vérifier que la revue n'est pas prédatrice (frais sans vraie relecture, promesses de délais "
                      "très courts, absence d'indexation réelle) : DOAJ, Think. Check. Submit.")
    if c.niveau == "elite":
        alerts.append("Plus de 70 % des articles sont rejetés par l'éditeur avant envoi aux reviewers (desk reject).")
    return score, label, color, [f"{n} : +{p:g}" for n, p in parts_ if p], alerts


def bar(score: float, color: str, width: int = 40, total: float = 100, text: str | None = None) -> str:
    """Jauge en balisage Rich : partie pleine colorée, reste grisé."""
    n = max(0, min(width, round(score * width / total))) if total else 0
    label = f"{score:g}/{total:g}" if text is None else text
    return f"[{color}]{'█' * n}[/][dim]{'░' * (width - n)}[/] [b {color}]{label}[/]"


def color_for(ratio: float) -> str:
    return "green" if ratio < 0.3 else "yellow" if ratio < 0.55 else "dark_orange" if ratio < 0.75 else "red"


def profiles_for(c: ReviewConfig) -> list[str]:
    """Reviewer 1 : profil choisi ; les suivants varient pour simuler des avis complémentaires ou contradictoires."""
    order = [c.profil] + [p for p in ("methodologiste", "pair", "specialiste", "jeune", "interdisciplinaire")
                          if p != c.profil]
    return order[:c.reviewers]


def context(c: ReviewConfig) -> str:
    score, label, *_ = difficulty(c)
    lines = [f"- Revue cible : {c.revue}"] if c.revue else []
    lines += [f"- Niveau : {NIVEAUX[c.niveau][0]} — {NIVEAUX[c.niveau][1]}",
             f"- Indexation : {INDEXATIONS[c.indexation][1]}",
             f"- Discipline : {c.discipline or 'déduite de l’article'}"]
    if c.classement:
        lines.append(f"- Classement disciplinaire / institutionnel : {c.classement}")
    if c.quartile:
        lines.append(f"- Quartile : {QUARTILES[c.quartile][0]} — {QUARTILES[c.quartile][1]}")
    if c.impact:
        lines.append(f"- Facteur d'impact cible : {c.impact:g}")
    lines += [f"- Forme d'évaluation : {EVALUATIONS[c.evaluation][1]}",
              f"- Nombre de reviewers : {c.reviewers}",
              f"- Délai de révision accordé aux auteurs : {DELAIS[c.delai][0]}",
              f"- Difficulté globale estimée : {score}/100 ({label})"]
    return "\n".join(lines)


def severity(c: ReviewConfig) -> str:
    score = difficulty(c)[0]
    if score >= 75:
        return ("Sévérité maximale : n'accepte qu'une contribution majeure, d'intérêt large, aux preuves irréprochables. "
                "Toute faiblesse de nouveauté, de portée ou de statistique justifie un refus ou une révision majeure. "
                "Une acceptation directe est exceptionnelle.")
    if score >= 55:
        return ("Sévérité élevée : exige une originalité nette, des données solides et une analyse statistique complète ; "
                "les révisions majeures sont la norme, le refus fréquent.")
    if score >= 30:
        return ("Sévérité modérée : priorité à la solidité méthodologique et à la pertinence pour le domaine ; un "
                "apport incrémental est acceptable s'il est rigoureux.")
    return ("Sévérité centrée sur la validité : juge uniquement la rigueur scientifique et éthique, sans pénaliser une "
            "nouveauté ou une importance limitées.")


# --- 1. contexte de l'article ---------------------------------------------------------------------

CONTEXTE = """# Review — chargement du contexte de l'article

Lis attentivement le manuscrit ci-dessous. Tu prépares la **fiche de contexte** que recevront ensuite le concepteur
de la grille de review, chaque reviewer et l'éditeur : elle doit être fidèle, précise et localisée (sections, figures,
tableaux, équations, numéros de références), sans jugement de valeur à ce stade.

Texte du manuscrit :
<<<
{text}
>>>

Rédige la fiche :
1. **Identité** : titre, type d'article, discipline et sous-discipline, public visé.
2. **Question de recherche, hypothèses, objectifs**.
3. **Contributions revendiquées** (C1, C2…) avec l'endroit où chacune est démontrée.
4. **Méthodes, matériel, données** : protocole, échantillon, outils, analyses statistiques (avec localisation).
5. **Résultats clés** chiffrés (avec figure / tableau).
6. **Affirmations des auteurs** à vérifier (nouveauté, généralité, performance, conclusions).
7. **Limites déclarées** par les auteurs, et ce qui n'est pas abordé.
8. **Éléments matériels** : figures, tableaux, annexes, données et code disponibles, déclarations (éthique,
   financement, conflits d'intérêts).

Termine par un bloc ```json :
{{"titre": "…", "type_article": "…", "discipline": "…", "question": "…",
"contributions": [{{"id": "C1", "texte": "…", "preuve": "§ 4, fig. 2"}}],
"methodes": "…", "donnees": "…", "resultats_cles": ["…"], "affirmations": ["…"],
"limites_declarees": ["…"], "points_a_verifier": ["…"]}}
"""

# --- 2. génération du prompt de review ----------------------------------------------------------------

GENERATEUR = """# Review — génération du prompt de review

Tu es éditeur scientifique expérimenté. À partir des réglages de la revue cible et du contexte de l'article,
conçois le **prompt de review** qui sera donné aux reviewers simulés. Il doit traduire concrètement le niveau
d'exigence de la revue (sélectivité, indexation, quartile, impact, forme d'évaluation, délai) en consignes et en
critères adaptés à CET article et à sa discipline.

Réglages de la review :
{contexte}

{mission}

Consigne générale de sévérité : {severite}

Profils des reviewers prévus :
{profils}

Fiche de contexte de l'article :
{fiche}

Rédige :
1. **Prompt de review** (texte adressé aux reviewers, à la 2e personne) : rôle, attentes de la revue, ce qui fait
   accepter ou refuser un article à ce niveau, points de vigilance propres à l'article, normes et grilles de la
   discipline à appliquer (CONSORT, PRISMA, critères d'apprentissage automatique, etc.), consignes liées au
   double aveugle et au délai.
2. **Grille d'évaluation** : 6 à 9 critères pondérés (somme des poids = 100) avec, pour chacun, ce qui est attendu
   au niveau de cette revue.
3. **Focus de chaque reviewer** selon son profil.
4. **Seuils de décision** : note moyenne pondérée (sur 5) attendue pour acceptation, révisions mineures,
   révisions majeures, refus, au niveau de cette revue.

Termine par un bloc ```json :
{{"prompt": "texte complet du prompt de review",
"grille": [{{"critere": "originalite", "libelle": "Originalité", "poids": 20, "attentes": "…"}}],
"focus": [{{"reviewer": 1, "profil": "…", "focus": "…"}}],
"seuils": {{"acceptation": 4.5, "revisions_mineures": 3.8, "revisions_majeures": 2.8}},
"points_de_vigilance": ["…"]}}
"""

GRILLE_DEFAUT = [
    {"critere": "originalite", "libelle": "Originalité", "poids": 15, "attentes": ""},
    {"critere": "portee", "libelle": "Importance / portée", "poids": 15, "attentes": ""},
    {"critere": "methodologie", "libelle": "Rigueur méthodologique", "poids": 20, "attentes": ""},
    {"critere": "statistique", "libelle": "Statistique", "poids": 10, "attentes": ""},
    {"critere": "coherence", "libelle": "Cohérence données / conclusions", "poids": 15, "attentes": ""},
    {"critere": "clarte", "libelle": "Clarté", "poids": 10, "attentes": ""},
    {"critere": "references", "libelle": "Références", "poids": 10, "attentes": ""},
    {"critere": "ethique", "libelle": "Éthique", "poids": 5, "attentes": ""},
]

# --- 3. reviewers et éditeur -----------------------------------------------------------------------

REVIEWER = """# Review — rapport du reviewer {n}/{total}

{prompt}

Tu es le reviewer {n}. Profil : {profil}.
Ton focus : {focus}
{aveugle}
Réglages de la revue :
{contexte}

Grille d'évaluation à appliquer (critère : attentes) :
{grille}

Fiche de contexte de l'article (préparée en amont) :
{fiche}

Texte complet du manuscrit :
<<<
{text}
>>>

Rédige ton rapport comme dans le système de soumission d'une revue :
1. **Résumé du manuscrit** (5 lignes, avec tes propres mots).
2. **Évaluation générale** au regard du niveau de la revue.
3. **Points forts**.
4. **Préoccupations majeures** numérotées (M1, M2…) : constat, localisation, pourquoi c'est bloquant, ce qui est attendu.
5. **Points mineurs** numérotés (m1, m2…).
6. **Questions aux auteurs**.
7. **Notation selon la grille** : tableau Critère | Note /5 | Justification.
8. **Recommandation** : acceptation, révisions mineures, révisions majeures ou refus.
9. **Commentaires confidentiels à l'éditeur**.

Termine par un bloc ```json :
{{"recommandation": "acceptation|révisions mineures|révisions majeures|refus", "confiance": 1,
"notes": {{{notes}}},
"majeures": [{{"id": "M1", "section": "…", "constat": "…", "attendu": "…"}}],
"mineures": [{{"id": "m1", "constat": "…"}}], "questions": ["…"]}}
"""

AVEUGLE = """Évaluation en double aveugle : n'essaie pas d'identifier les auteurs ; signale en revanche tout élément du
manuscrit qui lèverait l'anonymat (noms, affiliations, remerciements, autocitations formulées « nos travaux [n] »)."""

EDITEUR = """# Review — décision de l'éditeur

Tu es l'éditeur en chef (ou éditeur associé) de la revue décrite ci-dessous.

Réglages de la revue :
{contexte}

Consigne de sévérité : {severite}
Seuils de décision fixés pour cette revue (note pondérée /5) : {seuils}
Notes pondérées calculées pour chaque reviewer : {scores}

Fiche de contexte de l'article :
{fiche}

Rapports des reviewers :
{rapports}

Rédige la **lettre de décision** et son analyse :
1. **Pré-évaluation éditoriale (desk review)** : le manuscrit aurait-il été envoyé en relecture ? Probabilité de
   rejet direct.
2. **Synthèse des rapports** : convergences, **contradictions entre reviewers** et position retenue.
3. **Décision** argumentée (acceptation, révisions mineures, révisions majeures, refus avec ou sans resoumission).
4. **Liste consolidée des modifications exigées**, numérotées et priorisées, avec le délai de réponse ({delai}).
5. **Faisabilité dans le délai**.
6. **Chances de succès** après révision et revues mieux adaptées si elles sont faibles.

Termine par un bloc ```json :
{{"decision": "acceptation|révisions mineures|révisions majeures|refus", "desk_reject": 0,
"probabilite_acceptation": 0, "consensus": "fort|partiel|faible",
"modifications": [{{"id": "E1", "priorite": "bloquante|importante|souhaitable", "texte": "…", "reviewers": [1, 2]}}],
"contradictions": ["…"], "revues_alternatives": ["…"]}}
"""

# --- 4. recommandations -------------------------------------------------------------------------------

RECOMMANDATIONS = """# Recommandations pour améliorer l'article après la review

Réglages de la revue visée :
{contexte}

Fiche de contexte de l'article :
{fiche}

Bilan de l'exercice de review (extrait automatiquement) :
{bilan}

Décision et modifications exigées par l'éditeur :
{decision}

Principales préoccupations des reviewers :
{preoccupations}

Titre et résumé actuels :
{titre}
{resume}

Rédige les **recommandations d'amélioration**, en tenant compte des résultats de la review et du niveau de la revue :
1. **Diagnostic** : ce qui a coûté le plus de points (critères les plus faibles) et pourquoi.
2. **Actions prioritaires** : tableau Priorité (bloquante / importante / souhaitable) | Section | Action concrète |
   Répond à (M1 du reviewer 2, E3…) | Effort (faible / moyen / élevé) | Gain attendu sur la note.
3. **Réécritures proposées** : titre (2-3 propositions), résumé complet réécrit, paragraphe de contributions
   de l'introduction, paragraphe de limites de la discussion, conclusion — texte prêt à l'emploi.
4. **Analyses, expériences ou données complémentaires** à produire, avec leur protocole succinct.
5. **Lettre de réponse aux reviewers** (brouillon point par point, à compléter par les auteurs).
6. **Stratégie de soumission** : resoumettre à cette revue après révision, ou viser une revue mieux adaptée
   (niveau, quartile, indexation), avec la justification.
7. **Plan de révision** compatible avec le délai ({delai}).

Termine par un bloc ```json :
{{"actions": [{{"priorite": "bloquante|importante|souhaitable", "section": "…", "action": "…", "effort": "faible|moyen|élevé"}}],
"strategie": "resoumettre|autre revue", "note_estimee_apres_revision": 0}}
"""

DECISIONS = ["acceptation", "révisions mineures", "révisions majeures", "refus"]


def weighted(notes: dict, grille: list[dict]) -> float | None:
    """Note pondérée /5 d'un reviewer selon la grille (critères absents ignorés)."""
    tot = sum(g["poids"] for g in grille if isinstance(notes.get(g["critere"]), (int, float)))
    if not tot:
        return None
    return round(sum(notes[g["critere"]] * g["poids"] for g in grille
                     if isinstance(notes.get(g["critere"]), (int, float))) / tot, 2)


def bilan(reviewers: list[dict], editeur: dict, grille: list[dict], seuils: dict) -> dict:
    """Extraction de l'exercice de review : notes moyennes, recommandations, consensus, décision, modifications."""
    moy = {}
    for g in grille:
        vals = [r["notes"][g["critere"]] for r in reviewers
                if isinstance((r.get("notes") or {}).get(g["critere"]), (int, float))]
        if vals:
            moy[g["critere"]] = round(sum(vals) / len(vals), 2)
    scores = [r.get("note_ponderee") for r in reviewers if r.get("note_ponderee") is not None]
    recos = [str(r.get("recommandation", "")).lower() for r in reviewers]
    ranks = [DECISIONS.index(x) for x in recos if x in DECISIONS]
    return {
        "decision": editeur.get("decision", ""),
        "probabilite_acceptation": editeur.get("probabilite_acceptation"),
        "desk_reject": editeur.get("desk_reject"),
        "consensus": editeur.get("consensus") or ("fort" if ranks and max(ranks) - min(ranks) <= 1 else "faible"),
        "note_globale": round(sum(scores) / len(scores), 2) if scores else None,
        "seuils": seuils,
        "notes_criteres": [{"critere": g["critere"], "libelle": g["libelle"], "poids": g["poids"],
                            "note": moy.get(g["critere"])} for g in grille],
        "reviewers": [{"reviewer": r.get("reviewer"), "profil": r.get("profil_libelle", ""),
                       "recommandation": r.get("recommandation", ""), "note": r.get("note_ponderee"),
                       "majeures": len(r.get("majeures") or []), "mineures": len(r.get("mineures") or []),
                       "confiance": r.get("confiance")} for r in reviewers],
        "modifications": editeur.get("modifications") or [],
        "contradictions": editeur.get("contradictions") or [],
        "revues_alternatives": editeur.get("revues_alternatives") or [],
    }


def text_bar(v: float | None, total: float, width: int = 20) -> str:
    if v is None:
        return "░" * width + " —"
    n = max(0, min(width, round(v * width / total)))
    return "█" * n + "░" * (width - n) + f" {v:g}/{total:g}"


def bilan_md(b: dict) -> str:
    lines = ["## Bilan de l'exercice de review", "",
             f"- **Décision de l'éditeur** : {b['decision'] or '—'}",
             f"- **Note globale pondérée** : `{text_bar(b['note_globale'], 5)}`",
             f"- **Probabilité d'acceptation après révision** : `{text_bar(b['probabilite_acceptation'], 100)}`",
             f"- **Probabilité de rejet direct (desk reject)** : `{text_bar(b['desk_reject'], 100)}`",
             f"- **Consensus des reviewers** : {b['consensus']}",
             f"- **Seuils de la revue** : {', '.join(f'{k} ≥ {v}' for k, v in (b['seuils'] or {}).items()) or '—'}",
             "", "| Critère | Poids | Note moyenne |", "|---|---|---|"]
    lines += [f"| {c['libelle']} | {c['poids']} | `{text_bar(c['note'], 5)}` |" for c in b["notes_criteres"]]
    lines += ["", "| Reviewer | Profil | Recommandation | Note | Majeures | Mineures | Confiance |",
              "|---|---|---|---|---|---|---|"]
    lines += [f"| {r['reviewer']} | {r['profil']} | {r['recommandation'] or '—'} | {r['note'] or '—'} | "
              f"{r['majeures']} | {r['mineures']} | {r['confiance'] or '—'} |" for r in b["reviewers"]]
    if b["modifications"]:
        lines += ["", "**Modifications exigées par l'éditeur**", ""]
        lines += [f"- {m.get('id', '')} [{m.get('priorite', '')}] {m.get('texte', '')}"
                  for m in b["modifications"] if isinstance(m, dict)]
    if b["contradictions"]:
        lines += ["", "**Contradictions entre reviewers** : " + " ; ".join(map(str, b["contradictions"]))]
    return "\n".join(lines)
