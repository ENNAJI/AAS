# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Captures d'écran de l'interface pour le tutoriel (IA simulées, comptes anonymisés).

Usage : AAS_CONFIG=/tmp/x/config.toml uv run python scripts/captures_tutoriel.py <dossier_images>
Le catalogue des revues est copié depuis ~/.config/aas/revues.json.gz s'il existe (données publiques OpenAlex).
"""

from __future__ import annotations

import asyncio
import shutil
import sys
import time
from pathlib import Path

from textual.widgets import Button, Input, OptionList, RadioSet, Select, Static, TabbedContent

import aas.exercises
import aas.journals
import aas.tui.analyse
from aas.config import CONFIG_PATH
from aas.providers import AnthropicAPI, ClaudeCLI, CodexCLI, Ollama, OpenAIAPI, Provider, Status
from aas.tui import AasApp, DocumentScreen, HistoryScreen, ResultsScreen, RunScreen

aas.tui.analyse.output_dir = lambda cfg: Path("~/Documents/AAS")  # chemin affiché tel que l'utilisateur le verra
aas.exercises.root_dir = lambda cfg: Path("Exercices")  # chemins relatifs : aucun chemin personnel affiché
aas.journals.update = lambda cfg, old, log: (log("mise à jour reportée : budget OpenAlex du jour insuffisant"), None)[1]

# Détection du domaine rejouée (résultat réel OpenAlex du 28/11/2026 pour l'article d'exemple) : captures
# reproductibles sans consommer le budget OpenAlex du jour.
DOMAINE = {"domaine": "Sciences physiques et ingénierie", "discipline": "Ingénierie",
           "sous_discipline": "Civil and Structural Engineering",
           "themes": [{"id": "T11606", "theme": "Infrastructure Maintenance and Monitoring", "score": 1.0,
                       "sous_discipline": "Civil and Structural Engineering", "discipline": "Ingénierie",
                       "domaine": "Sciences physiques et ingénierie"},
                      {"id": "T10534", "theme": "Structural Health Monitoring Techniques", "score": 0.0,
                       "sous_discipline": "Civil and Structural Engineering", "discipline": "Ingénierie",
                       "domaine": "Sciences physiques et ingénierie"},
                      {"id": "T10036", "theme": "Advanced Neural Network Applications", "score": 0.0,
                       "sous_discipline": "Computer Vision and Pattern Recognition", "discipline": "Informatique",
                       "domaine": "Sciences physiques et ingénierie"}],
           "mots_cles": ["crack detection", "concrete bridges", "UAV imagery", "lightweight convolutional neural network",
                         "structural health monitoring", "annotated images"]}
CIBLES = [("Sensors", 2024), ("IEEE Access", 1869), ("Applied Sciences", 1788), ("Scientific Reports", 1257),
          ("Remote Sensing", 1078), ("Automation in Construction", 1055), ("Measurement", 989),
          ("Electronics", 812), ("Engineering Applications of Artificial Intelligence", 787),
          ("IEEE Transactions on Instrumentation and Measurement", 693), ("Measurement Science and Technology", 580),
          ("Engineering Structures", 550), ("Mechanical Systems and Signal Processing", 506),
          ("Structural Health Monitoring", 489), ("Buildings", 470), ("Construction and Building Materials", 402),
          ("Journal of Civil Structural Health Monitoring", 371), ("Computer-Aided Civil and Infrastructure Engineering", 302),
          ("Journal of Bridge Engineering", 211), ("Structure and Infrastructure Engineering", 205)]


def _targets(cfg, cat, dom):
    by_name = {}
    for j in cat.journals:
        by_name.setdefault(j.nom.lower(), j)
    out = []
    for name, n in CIBLES:
        j = by_name.get(name.lower())
        if j:
            generic = (j.discipline in ("Multidisciplinaire", "") or j.discipline != dom["discipline"]
                       or j.nom.lower().startswith(aas.journals.MEGA) or (j.oa and j.articles > 30_000))
            out.append(aas.journals.Target(j, n, "généraliste" if generic else "spécialisée",
                                           j.sous_discipline == dom["sous_discipline"]))
    return out


aas.journals.detect_domain = lambda cfg, title, abstract: DOMAINE
aas.journals.target_journals = _targets

ROOT = Path(__file__).resolve().parent.parent
SIZE = (150, 46)

ClaudeCLI.probe = lambda self: Status(True, [
    "Compte : prenom.nom@exemple.com — abonnement Pro",
    "Fenêtre de 5 h : 31 % utilisé, 69 % restant, réinitialisation le 29/11 14:30",
    "Semaine (7 j) : 48 % utilisé, 52 % restant, réinitialisation le 05/12 09:00",
    "Crédits supplémentaires (au-delà de l'abonnement) : non activés"], ["opus", "sonnet", "haiku"])
CodexCLI.probe = lambda self: Status(False, ["Codex CLI non connecté : lancer « codex login »"])
AnthropicAPI.probe = lambda self: (
    Status(True, ["Clé valide", "4 modèles accessibles"],
           ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-1"])
    if self.key else Status(False, ["Clé d'API Anthropic à saisir (console.anthropic.com)"], needs_key=True))
OpenAIAPI.probe = lambda self: Status(False, ["Clé d'API OpenAI à saisir (platform.openai.com)"], needs_key=True)
Ollama.probe = lambda self: Status(True, ["Ollama détecté sur http://localhost:11434", "3 modèle(s) installé(s)"],
                                   ["qwen3:8b", "llama3.1:8b", "mistral-small:24b"])

FICHE = """## 1. Identité
Article de recherche originale (génie civil numérique), 4 sections, 2 figures et 1 tableau cités, 5 références.

## 2. Question de recherche
Peut-on détecter les fissures des ponts en béton en temps réel, à bord d'un drone, avec un réseau léger ?

## 3. Contributions revendiquées
| Id | Contribution | Preuve |
|---|---|---|
| C1 | Réseau convolutif léger CrackLite (0,9 M paramètres) | § 1, § 2 |
| C2 | Précision de 97 % sur 1 200 images annotées | § 3, fig. 2 |
| C3 | Inférence embarquée en temps réel (18 ms) | § 3 |

## 6. Affirmations à vérifier
- « surpasse nettement toutes les méthodes existantes » (résumé) : aucune comparaison chiffrée ;
- « peut remplacer l'inspection visuelle humaine » (§ 4).
"""
PROMPT = """## 1. Prompt de review

Vous évaluez ce manuscrit pour une **revue de premier plan** en ingénierie civile (Q1). À ce niveau, un article
n'est accepté que si sa contribution est nette, comparée aux méthodes de référence et démontrée par une évaluation
statistiquement solide…

## 2. Grille d'évaluation
| Critère | Poids | Attentes à ce niveau |
|---|---|---|
| Originalité | 20 | Apport net face aux réseaux légers existants |
| Protocole expérimental | 25 | Découpage sans fuite de données, jeu de test indépendant |
| Comparaison aux méthodes de référence | 20 | U-Net, DeepCrack, modèles légers récents |
| Cohérence données / conclusions | 15 | Pas de généralisation au-delà des trois ponts |
| Clarté et structure | 10 | Structure IMRaD complète, limites discutées |
| Références | 10 | État de l'art récent, appels cohérents |
"""
GRILLE = ('[{"critere": "originalite", "libelle": "Originalité", "poids": 20},'
          '{"critere": "protocole", "libelle": "Protocole expérimental", "poids": 25},'
          '{"critere": "comparaison", "libelle": "Comparaison aux références", "poids": 20},'
          '{"critere": "coherence", "libelle": "Cohérence données / conclusions", "poids": 15},'
          '{"critere": "clarte", "libelle": "Clarté et structure", "poids": 10},'
          '{"critere": "references", "libelle": "Références", "poids": 10}]')
NOTES = ['{"originalite": 3, "protocole": 2, "comparaison": 1, "coherence": 2, "clarte": 3, "references": 2}',
         '{"originalite": 3, "protocole": 1, "comparaison": 2, "coherence": 2, "clarte": 3, "references": 3}',
         '{"originalite": 2, "protocole": 2, "comparaison": 1, "coherence": 3, "clarte": 4, "references": 2}']
RECO = """## 1. Diagnostic
Les critères les plus pénalisants sont la **comparaison aux méthodes de référence** (1,3/5) et le **protocole
expérimental** (1,7/5) : le découpage aléatoire effectué après l'augmentation des données fait fuiter des
imagettes du même cliché entre apprentissage et test, ce qui rend la précision de 97 % non probante.

## 2. Actions prioritaires
| Priorité | Section | Action | Répond à | Effort |
|---|---|---|---|---|
| Bloquante | § 2 | Découper par pont (ou par cliché) avant augmentation ; refaire l'évaluation | E1, M1 (R1, R2) | Moyen |
| Bloquante | § 3 | Comparer à U-Net, DeepCrack et deux réseaux légers récents, mêmes données | E2, M2 (R1, R3) | Élevé |
| Importante | § 3 | Remplacer la précision par F1, IoU et intervalle de confiance (validation croisée) | M3 (R2) | Faible |
| Importante | Résumé, § 4 | Retirer « surpasse toutes les méthodes » et « remplacer l'inspection humaine » | E3 | Faible |

## 3. Réécritures proposées
**Titre** : « CrackLite : détection embarquée de fissures sur ponts en béton par réseau convolutif léger »
"""


class SlowFake(Provider):
    name, label, web_search = "claude-cli", "Claude (Claude Code CLI, abonnement)", True

    def __init__(self):
        super().__init__("")
        self.n = 0

    def complete(self, prompt, system="", web=False):
        time.sleep(0.6)
        if "chargement du contexte" in prompt:
            return FICHE + '\n```json\n{"titre": "CrackLite"}\n```'
        if "génération du prompt de review" in prompt:
            return (PROMPT + '\n```json\n{"prompt": "Vous évaluez ce manuscrit…", "grille": ' + GRILLE
                    + ', "seuils": {"acceptation": 4.3, "revisions_mineures": 3.6, "revisions_majeures": 2.6}}\n```')
        if "rapport du reviewer" in prompt:
            time.sleep(1.5)
            i = self.n % 3
            self.n += 1
            reco = ["révisions majeures", "refus", "révisions majeures"][i]
            return (f"## Résumé du manuscrit\nLes auteurs proposent CrackLite…\n\n## Préoccupations majeures\n"
                    f"**M1** — Fuite de données entre apprentissage et test (§ 2)…\n"
                    f'```json\n{{"recommandation": "{reco}", "confiance": 4, "notes": {NOTES[i]}, '
                    '"majeures": [{"id": "M1", "section": "§ 2", "constat": "fuite de données"}, '
                    '{"id": "M2", "section": "§ 3", "constat": "aucune comparaison chiffrée"}], '
                    '"mineures": [{"id": "m1"}, {"id": "m2"}, {"id": "m3"}]}\n```')
        if "décision de l'éditeur" in prompt:
            return ("## Décision\nRévisions majeures, avec nouvelle évaluation par les mêmes reviewers…\n"
                    '```json\n{"decision": "révisions majeures", "desk_reject": 35, "probabilite_acceptation": 30, '
                    '"consensus": "partiel", "modifications": ['
                    '{"id": "E1", "priorite": "bloquante", "texte": "Refaire le découpage des données par pont, avant augmentation"},'
                    '{"id": "E2", "priorite": "bloquante", "texte": "Comparer CrackLite aux méthodes de référence sur les mêmes données"},'
                    '{"id": "E3", "priorite": "importante", "texte": "Retirer les affirmations non démontrées du résumé et de la conclusion"},'
                    '{"id": "E4", "priorite": "souhaitable", "texte": "Corriger les appels de références [2], [3] et [9]"}],'
                    '"contradictions": ["R2 recommande le refus, R1 et R3 des révisions majeures"]}\n```')
        if "Recommandations pour améliorer" in prompt:
            return RECO + '\n```json\n{"actions": [], "strategie": "resoumettre"}\n```'
        if "Effectue une recherche" in prompt or "recherche bibliographique sur le web" in prompt:
            return ('```json\n[{"titre": "Road crack detection using deep convolutional neural network", "annee": "2016",'
                    ' "doi": "10.1109/icip.2016.7533052", "revue": "ICIP"},'
                    ' {"titre": "Automated crack detection and mapping of bridge decks using deep learning",'
                    ' "annee": "2023", "revue": "Journal of Civil Structural Health Monitoring"}]\n```')
        if "Étape 4" in prompt:
            time.sleep(1.5)
            return 'Tableaux.\n```json\n[{"identifiant": "10.1109/icip.2016.7533052", "categorie": "P", "score": 72}]\n```'
        return "Texte de l'étape.\n```json\n{\"anomalies\": []}\n```"


async def wait_for(pilot, cond, tries=150):
    for _ in range(tries):
        await pilot.pause(0.1)
        try:
            if cond():
                return True
        except Exception:
            pass
    return False


def text(scr, sel: str) -> str:
    return str(scr.query_one(sel, Static).render())


async def main(out: Path) -> None:
    # Chemins relatifs au dossier temporaire courant : aucun chemin personnel sur les captures
    articles = Path("Articles")
    articles.mkdir()
    shutil.copy2(ROOT / "exemples" / "article_exemple_drone_inspection.txt", articles)
    exemple = articles / "article_exemple_drone_inspection.txt"
    # deux exercices antérieurs pour illustrer l'historique
    for titre, art in (("Effet de la température sur la résistance du béton fibré", "beton_fibre.pdf"),
                       ("Segmentation d'images satellitaires par apprentissage auto-supervisé", "segmentation.docx")):
        src = articles / art
        src.write_text("…", encoding="utf-8")
        ex = aas.exercises.Exercise.create(Path("Exercices"), src)
        (ex.path / "Structure" / "Structure.md").write_text("# Structure", encoding="utf-8")
        (ex.path / "Contenu" / "Contenu.md").write_text("# Contenu", encoding="utf-8")
        (ex.path / "Analyse" / "Analyse.md").write_text("# Analyse", encoding="utf-8")
        ex.save(titre=titre, derniere_activite="Analyse")
        src.unlink()
    app = AasApp("claude-cli", articles)
    app.cfg["output_dir"] = "~/Documents/AAS"
    app.cfg["export_dir"] = "Export"
    app.cfg["review"] = {"mode": "manuel"}
    async with app.run_test(size=SIZE) as pilot:
        await pilot.pause(0.5)
        hist = app.screen
        assert isinstance(hist, HistoryScreen)
        hol = hist.query_one("#hist-list", OptionList)
        hol.focus()
        hol.highlighted = 0
        await pilot.pause(0.3)
        app.save_screenshot(str(out / "01_historique.svg"))
        hist.query_one("#hist-new", Button).press()
        await pilot.pause(0.5)
        scr = app.screen
        await wait_for(pilot, lambda: "Disponible" in text(scr, "#info"))
        app.save_screenshot(str(out / "02_connexion_claude.svg"))
        radios = scr.query_one(RadioSet)
        radios._nodes[2].value = True
        await wait_for(pilot, lambda: scr.query_one("#keybox").display)
        scr.query_one("#key", Input).value = "sk-ant-api03-exemple-de-cle"
        scr.query_one("#key", Input).focus()
        await pilot.pause(0.2)
        app.save_screenshot(str(out / "03_cle_api.svg"))
        radios._nodes[4].value = True
        await wait_for(pilot, lambda: "Ollama détecté" in text(scr, "#info"))
        await pilot.pause(0.2)
        app.save_screenshot(str(out / "04_ollama.svg"))

        # Écran de l'article
        app.provider = SlowFake()
        app.push_screen(DocumentScreen())
        await pilot.pause(0.5)
        doc = app.screen
        inp = doc.query_one("#path", Input)
        inp.value = str(exemple)
        inp.focus()
        await pilot.press("enter")
        await wait_for(pilot, lambda: "IMRaD" in text(doc, "#preview"))
        app.save_screenshot(str(out / "05_article_structure.svg"))
        tabs = doc.query_one("#tabs", TabbedContent)
        tabs.active = "tab-content"
        await pilot.pause(0.3)
        app.save_screenshot(str(out / "06_article_contenu.svg"))
        tabs.active = "tab-run"
        await pilot.pause(0.3)
        app.save_screenshot(str(out / "07_analyse_options.svg"))

        # Analyse complète simulée
        doc.query_one("#export").value = False
        doc.query_one("#verify").value = False
        doc.query_one("#sources").deselect("openalex")
        doc.query_one("#run", Button).press()
        await pilot.pause(0.3)
        run = app.screen
        assert isinstance(run, RunScreen)
        await wait_for(pilot, lambda: "⏳" in text(run, "#s-comparaison"), 300)
        await pilot.pause(1.2)
        app.save_screenshot(str(out / "08_analyse_en_cours.svg"))
        await wait_for(pilot, lambda: not run.query_one("#results", Button).disabled, 400)
        app.save_screenshot(str(out / "09_analyse_terminee.svg"))
        run.query_one("#results", Button).press()
        await pilot.pause(0.4)
        res = app.screen
        files = res.query_one("#files")
        files.focus()
        names = [files.get_option_at_index(i).id for i in range(files.option_count)]
        files.highlighted = next(i for i, n in enumerate(names) if "02_" in n)
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "10_resultats.svg"))
        await pilot.press("escape")
        await pilot.pause(0.2)
        await pilot.press("escape")
        await pilot.pause(0.4)

        # Review : mode manuel
        doc = app.screen
        doc.query_one("#tabs", TabbedContent).active = "tab-review"
        await pilot.pause(0.3)
        doc.query_one("#rv-niveau", Select).value = "premier_plan"
        doc.query_one("#rv-quartile", Select).value = "Q1"
        doc.query_one("#rv-reviewers", Select).value = 3
        doc.query_one("#rv-impact", Input).value = "6.5"
        await pilot.pause(0.4)
        app.save_screenshot(str(out / "11_review_manuel.svg"))

        # Review : mode automatique, domaine détecté et revues cibles (résultat OpenAlex rejoué)
        doc.query_one("#rv-mode", RadioSet)._nodes[0].value = True
        await pilot.pause(0.3)
        if app.catalogue.journals:
            doc.query_one("#rv-detect", Button).press()
            await wait_for(pilot, lambda: "Domaine détecté" in text(doc, "#rv-domain"), 300)
            await pilot.pause(0.4)
            doc.query_one("#review").scroll_to_widget(doc.query_one("#rv-cat"), top=True, animate=False)
            await pilot.pause(0.3)
            app.save_screenshot(str(out / "12_domaine_revues_cibles.svg"))
            doc.query_one("#rv-cible", Select).value = "spécialisée"
            await pilot.pause(0.4)
            ol = doc.query_one("#rv-journals", OptionList)
            ol.focus()
            ol.highlighted = next((k for k in range(ol.option_count)
                                   if "Engineering Structures" in str(ol.get_option_at_index(k).prompt)), 0)
            await pilot.pause(0.6)
            doc.query_one("#review").scroll_to_widget(doc.query_one("#rv-search"), top=True, animate=False)
            await pilot.pause(0.3)
            app.save_screenshot(str(out / "13_revue_cible_fiche.svg"))
            doc.query_one("#review").scroll_home(animate=False)
            await pilot.pause(0.3)
            app.save_screenshot(str(out / "14_review_auto_parametres.svg"))

        # Lancement de la review
        doc.query_one("#export").value = False
        doc.query_one("#review-run", Button).press()
        await pilot.pause(0.3)
        run = app.screen
        await wait_for(pilot, lambda: "Reviewer 2" in text(run, "#s-review"), 300)
        await pilot.pause(1.2)
        app.save_screenshot(str(out / "15_review_en_cours.svg"))
        await wait_for(pilot, lambda: not run.query_one("#results", Button).disabled, 400)
        await pilot.pause(0.3)
        app.save_screenshot(str(out / "16_review_terminee.svg"))
        await pilot.press("escape")
        await pilot.pause(0.5)

        # Recommandations
        doc = app.screen
        app.set_focus(None)  # sinon l'onglet du widget focalisé (liste des revues) reprend la main
        doc.query_one("#tabs", TabbedContent).active = "tab-reco"
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "17_recommandations_bilan.svg"))
        doc.query_one("#rec-run", Button).press()
        await pilot.pause(0.3)
        run = app.screen
        await wait_for(pilot, lambda: not run.query_one("#results", Button).disabled, 200)
        await pilot.press("escape")
        await pilot.pause(0.5)
        doc = app.screen
        app.set_focus(None)
        doc.query_one("#tabs", TabbedContent).active = "tab-reco"
        await pilot.pause(0.3)
        doc.query_one("#reco").scroll_to_widget(doc.query_one("#rc-md"), top=True, animate=False)
        await pilot.pause(0.4)
        app.save_screenshot(str(out / "18_recommandations_texte.svg"))

        # Onglet Exercice : export des documents par activité
        app.set_focus(None)
        doc.query_one("#tabs", TabbedContent).active = "tab-ex"
        await pilot.pause(0.3)
        doc.query_one("#ex-formats").select("docx")
        doc.query_one("#ex-export", Button).press()
        await wait_for(pilot, lambda: "exporté" in text(doc, "#ex-result"), 300)
        await pilot.pause(0.3)
        app.save_screenshot(str(out / "19_exercice_export.svg"))

        # Documents de l'exercice
        app.push_screen(ResultsScreen(app.exercise.path))
        await pilot.pause(0.4)
        res = app.screen
        files = res.query_one("#files")
        files.focus()
        names = [files.get_option_at_index(i).id for i in range(files.option_count)]
        files.highlighted = next(i for i, n in enumerate(names) if "11_" in n)
        await pilot.pause(0.5)
        app.save_screenshot(str(out / "20_prompt_review.svg"))
        await pilot.press("escape")
        await pilot.pause(0.3)

        # Retour à l'historique : l'exercice apparaît et peut être repris
        app.set_focus(None)
        app.screen.action_history()
        await pilot.pause(0.5)
        hist = app.screen
        hol = hist.query_one("#hist-list", OptionList)
        hol.focus()
        hol.highlighted = 0
        await pilot.pause(0.4)
        app.save_screenshot(str(out / "21_historique_reprise.svg"))
    print(f"Captures dans {out}")


if __name__ == "__main__":
    import os
    import tempfile

    dest = Path(sys.argv[1]).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    real = Path("~/.config/aas/revues.json.gz").expanduser()
    if real.exists() and real != aas.journals.CACHE:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(real, aas.journals.CACHE)
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        asyncio.run(main(dest))
        os.chdir(ROOT)
    os._exit(0)  # un fil d'analyse simulée peut retenir l'interpréteur après la fermeture de l'application
