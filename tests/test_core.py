# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
import json
from pathlib import Path

from aas.documents import load_document, split_references, split_sections, strip_line_numbers
from aas.jsonutil import extract_json, strip_json
from aas.pipeline import STEP_IDS, Analysis, Options
from aas.providers import Provider
from aas.search import Article, OpenAlexSource, dedupe, mark_cited

EXEMPLE = Path(__file__).resolve().parent.parent / "exemples" / "article_exemple_drone_inspection.txt"


class FakeProvider(Provider):
    name, label = "fake", "IA factice"

    def __init__(self):
        super().__init__("")
        self.calls = []

    def complete(self, prompt, system="", web=False):
        self.calls.append(prompt)
        if "Étape 2" in prompt:
            return ('Contribution.\n```json\n{"resume_article": "fissures", "requetes": {"libre": ["crack drone"],'
                    ' "api": ["crack detection drone"]}, "contributions": [{"id": "C1", "texte": "réseau léger"}]}\n```')
        if "recherche bibliographique sur le web" in prompt or "pas accès au web" in prompt:
            return ('```json\n[{"titre": "Crack detection with UAV", "doi": "https://doi.org/10.1/ABC"},'
                    ' {"titre": "Crack Detection with UAV.", "annee": "2020"}]\n```')
        if "génération du prompt de review" in prompt:
            return ('Prompt.\n```json\n{"prompt": "PROMPT GÉNÉRÉ", "grille": [{"critere": "Originalité", "libelle": "Originalité",'
                    ' "poids": 60}, {"critere": "methodologie", "libelle": "Méthode", "poids": 40}],'
                    ' "focus": [{"reviewer": 2, "focus": "FOCUS R2"}], "seuils": {"acceptation": 4.5}}\n```')
        if "rapport du reviewer" in prompt:
            return ('Rapport.\n```json\n{"recommandation": "révisions majeures", "confiance": 4,'
                    ' "notes": {"originalite": 2, "methodologie": 4}, "majeures": [{"id": "M1", "constat": "fuite"}]}\n```')
        if "décision de l'éditeur" in prompt:
            return ('Lettre.\n```json\n{"decision": "révisions majeures", "probabilite_acceptation": 35, "desk_reject": 20,'
                    ' "modifications": [{"id": "E1", "priorite": "bloquante", "texte": "refaire le découpage"}]}\n```')
        if "Étape 4" in prompt:
            return 'Tableau.\n```json\n[{"identifiant": "10.1/abc", "categorie": "D", "score": 80, "a_citer": true}]\n```'
        return 'Texte.\n```json\n{"anomalies": [{"id": "S1", "gravite": "majeure", "constat": "x"}]}\n```'


def test_structure_exemple():
    d = load_document(EXEMPLE)
    s = d.stats()
    assert d.title.startswith("Détection de fissures") and d.title_inferred
    assert all(s["elements_principaux"][k] for k in ("resume", "introduction", "methodes", "resultats", "references"))
    assert s["elements_principaux"]["discussion"]  # via la conclusion
    assert "drone" in d.keywords and len(d.keywords) == 5
    assert s["nb_references"] == 5 and s["references_avec_doi"] == 4
    assert s["figures_citees"] == [2, 4] and s["tableaux_cites"] == [1]
    cit = s["appels_citations"]
    assert cit["appels_hors_liste"] == [9] and cit["references_jamais_citees"] == [5]


def test_sections_numerotees_et_inline():
    t = ("Titre court\nAbstract— We study cracks in concrete bridges with drones and CNNs.\n"
         "Index Terms— UAV, crack, CNN\nI. INTRODUCTION\nTexte.\nII. RELATED WORK\nTravaux.\n"
         "III. PROPOSED METHOD\nNous décrivons la méthode.\nIV. RESULTS AND DISCUSSION\nLes résultats sont bons.\nREFERENCES\n[1] A. B, 2020.\n")
    s = split_sections(t)
    assert s["resume"].startswith("We study") and s["mots_cles"].startswith("UAV")
    assert s["introduction"] == "Texte." and s["etat_de_l_art"] == "Travaux."
    assert s["methodes"] == "Nous décrivons la méthode." and s["resultats"] == "Les résultats sont bons."


def test_split_references_styles():
    assert len(split_references("[1] A, 2020.\nsuite\n[2] B, 2021.\n[7] bruit")) == 2
    assert len(split_references("1. A, 2020.\n2. B, 2021.")) == 2
    aa = "Dupont, J. (2020). Titre un.\nRevue.\nMartin, P. (2019). Titre deux.\n"
    assert len(split_references(aa)) == 2


def test_extract_json():
    assert extract_json('blabla\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json("rien") is None
    assert strip_json('A\n```json\n{}\n```\nB') == "A\n\nB"


def test_dedupe_et_cite():
    items = [Article("Deep crack detection", doi="10.1/x"), Article("Deep Crack Detection.", resume="r"),
             Article("Autre", doi="10.1/X".lower())]
    out = dedupe(items)
    assert len(out) == 1 and out[0].resume == "r"
    a = [Article("Road crack detection using deep convolutional neural network"), Article("Inconnu", doi="10.2/z")]
    mark_cited(a, ["[3] Zhang L. Road crack detection using deep convolutional neural network. ICIP"], [])
    assert a[0].cite and not a[1].cite


def test_openalex_abstract():
    assert OpenAlexSource._abstract({"crack": [1], "Deep": [0], "detection": [2]}) == "Deep crack detection"


def test_pipeline_end_to_end(tmp_path):
    prov = FakeProvider()
    events = []
    cfg = {"keys": {}, "max_chars": 1000}
    opts = Options(sources=["ia"], export=False, verify_refs=False)
    out = Analysis(load_document(EXEMPLE), prov, cfg, opts, tmp_path / "out", events.append).run()
    assert [e.step for e in events if e.kind == "done"] == STEP_IDS
    assert not [e for e in events if e.kind == "error"]
    assert len(list(out.glob("0*.md"))) == 9
    found = json.loads((out / "recherche.json").read_text())
    assert len(found) == 1 and found[0]["verifie"] is False and found[0]["doi"] == "10.1/abc"
    data = json.loads((out / "donnees.json").read_text())
    assert data["donnees"]["comparaison"][0]["categorie"] == "D"
    assert any("Crack detection with UAV" in c for c in prov.calls if "Étape 5" in c)  # non cité transmis


def test_quota_stops_pipeline(tmp_path):
    from aas.providers import QuotaError

    class Broke(FakeProvider):
        def complete(self, prompt, system="", web=False):
            raise QuotaError("claude : You've hit your 5-hour limit")

    events = []
    Analysis(load_document(EXEMPLE), Broke(), {"keys": {}}, Options(export=False), tmp_path / "o", events.append).run()
    assert [e.step for e in events if e.kind == "error"] == ["structure"]


def test_formats_html_odt(tmp_path):
    import zipfile

    h = tmp_path / "a.html"
    h.write_text("<html><body><h1>Titre</h1><p>Étude</p><script>x()</script><h2>Références</h2>"
                 "<p>[1] A. B. Titre, 2020.</p><p>[2] C. D. Autre, 2021.</p></body></html>", encoding="utf-8")
    assert len(load_document(h).references) == 2
    o = tmp_path / "a.odt"
    with zipfile.ZipFile(o, "w") as z:
        z.writestr("content.xml", '<office:document-content><text:h>Résumé</text:h>'
                                  '<text:p>Fissures &amp; drones.</text:p></office:document-content>')
    assert load_document(o).abstract == "Fissures & drones."


def test_difficulte_review():
    from aas.review import ReviewConfig, difficulty

    dur = ReviewConfig(niveau="elite", indexation="prestige", quartile="Q1", impact=50, profil="methodologiste",
                       evaluation="double", reviewers=4, delai=15)
    facile = ReviewConfig(niveau="validite", indexation="oa_diamant", quartile="Q4", profil="interdisciplinaire",
                          evaluation="ouverte", reviewers=1, delai=90)
    s1, lab1, *_ = difficulty(dur)
    s2, lab2, _, _, alerts = difficulty(facile)
    assert 90 <= s1 <= 100 and lab1 == "Très difficile"
    assert s2 < 30 and lab2 == "Accessible" and not alerts
    assert difficulty(ReviewConfig(niveau="elite", quartile="Q4"))[4]  # incohérence signalée
    c = ReviewConfig.from_dict(dur.to_dict())
    assert c == dur and ReviewConfig.from_dict(facile.to_dict()).impact is None


def test_review_simulee(tmp_path):
    from aas.pipeline import REVIEW_IDS, latest_review
    from aas.review import ReviewConfig

    prov = FakeProvider()
    doc = load_document(EXEMPLE)
    opts = Options(sources=[], steps=list(REVIEW_IDS), export=False, review=ReviewConfig(reviewers=3))
    out = Analysis(doc, prov, {"keys": {}}, opts, tmp_path, lambda e: None).run()
    assert len(prov.calls) == 6  # contexte + prompt + 3 reviewers + éditeur
    assert "PROMPT GÉNÉRÉ" in prov.calls[2] and "FOCUS R2" in prov.calls[3] and "double aveugle" in prov.calls[2]
    assert '"originalite": 0' in prov.calls[2]  # grille générée transmise au reviewer
    rv = json.loads((out / "review.json").read_text())
    b = rv["bilan"]
    assert b["decision"] == "révisions majeures" and b["probabilite_acceptation"] == 35
    assert b["note_globale"] == 2.8 and b["notes_criteres"][0]["note"] == 2  # 2×0,6 + 4×0,4
    assert sorted(f.name for f in out.glob("1*.md")) == ["10_contexte_article.md", "11_prompt_review.md",
                                                          "12_review_simulee.md"]
    assert latest_review(tmp_path, doc.name) == out
    # recommandations : nouvel appel, écrit dans le dossier de la review, données conservées
    prov2 = FakeProvider()
    Analysis(doc, prov2, {"keys": {}}, Options(sources=[], steps=["recommandations"], export=False),
             tmp_path, lambda e: None, out_dir=out).run()
    assert len(prov2.calls) == 1 and "refaire le découpage" in prov2.calls[0] and "fuite" in prov2.calls[0]
    assert (out / "13_recommandations.md").exists()
    data = json.loads((out / "donnees.json").read_text())["donnees"]
    assert "review" in data and "recommandations" in data


def test_catalogue_revues(tmp_path):
    from aas.journals import Catalogue, Journal, review_config

    js = [Journal(id=f"S{i}", nom=f"Journal {i}", issn=[f"0000-000{i}"], citations_2ans=float(i), h=10 * i,
                  domaine="Sciences physiques et ingénierie", discipline="Ingénierie") for i in range(1, 9)]
    js.append(Journal(id="S99", nom="IEEE Access", citations_2ans=3.5, h=200, oa=True, articles=90_000, apc=1995,
                      domaine="Sciences physiques et ingénierie", discipline="Ingénierie"))
    cat = Catalogue(js, "now")
    assert cat.find(text="journal 8")[0].quartile == "Q1" and cat.find(text="journal 1")[0].quartile == "Q4"
    assert cat.disciplines() == [("Sciences physiques et ingénierie › Ingénierie", 9)]
    assert len(cat.find(quartile="Q1")) == 3
    c, why = review_config(cat.find(text="ieee")[0])
    assert c.niveau == "validite" and c.indexation == "oa_apc" and c.impact == 3.5 and why
    csv = tmp_path / "scimagojr 2025.csv"
    csv.write_text('Rank;Sourceid;Title;Issn;SJR;SJR Best Quartile;Categories\n'
                   '1;1;"Journal 2";"00000002";"1,234";Q1;"Civil Engineering (Q1)"\n', encoding="utf-8")
    assert cat.merge_scimago(csv) == 1
    j2 = cat.find(text="journal 2")[0]
    assert j2.sjr == 1.234 and j2.q == "Q1" and review_config(j2)[0].indexation == "scopus"
    cat.save(tmp_path / "r.json.gz")
    assert len(Catalogue.load(tmp_path / "r.json.gz").journals) == 9


def test_revues_cibles(monkeypatch):
    import aas.journals as J

    class Resp:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    class Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get(self, url, params=None):
            if url.endswith("/text"):
                return Resp({"keywords": [{"display_name": "crack detection"}], "topics": [
                    {"id": "https://openalex.org/T1", "display_name": "Infrastructure", "score": 1.0,
                     "subfield": {"display_name": "Civil and Structural Engineering"},
                     "field": {"display_name": "Engineering"}, "domain": {"display_name": "Physical Sciences"}}]})
            return Resp({"group_by": [{"key": "https://openalex.org/S1", "count": 900},
                                      {"key": "https://openalex.org/S2", "count": 1500},
                                      {"key": "https://openalex.org/S9", "count": 3000}]})  # S9 hors catalogue

    monkeypatch.setattr(J.httpx, "Client", Client)
    dom = J.detect_domain({}, "Fissures", "Drone")
    assert dom["discipline"] == "Ingénierie" and dom["domaine"] == "Sciences physiques et ingénierie"
    cat = J.Catalogue([J.Journal("S1", "Engineering Structures", discipline="Ingénierie",
                                 sous_discipline="Civil and Structural Engineering", articles=20_000),
                       J.Journal("S2", "Sensors", discipline="Ingénierie", oa=True, articles=80_000)])
    ts = J.target_journals({}, cat, dom)
    assert [(t.journal.nom, t.type) for t in ts] == [("Sensors", "généraliste"), ("Engineering Structures", "spécialisée")]
    assert ts[1].meme_sous_discipline


def test_exercices_et_export(tmp_path):
    from aas.exercises import ACTIVITIES, Exercise, export, list_all, md_to_html

    root = tmp_path / "Exercices"
    doc = load_document(EXEMPLE)
    e1 = Exercise.create(root, EXEMPLE)
    e2 = Exercise.create(root, EXEMPLE)
    assert e1.name.startswith("Exercice1 (") and e2.number == 2
    assert all((e2.path / a).is_dir() for a in ACTIVITIES) and e2.article.exists()
    e2.write_structure(doc)
    e2.write_contenu(doc)
    e2.save(titre=doc.title)
    assert e2.done() == {"Structure": True, "Contenu": True, "Analyse": False, "Review": False,
                         "Recommandation": False}
    # analyse écrite dans le dossier de l'activité, document de synthèse « Analyse.md »
    opts = Options(sources=[], steps=["structure"], export=False)
    Analysis(doc, FakeProvider(), {"keys": {}}, opts, root, lambda e: None, out_dir=e2.dir("Analyse"),
             report_name="Analyse").run()
    assert e2.document("Analyse").exists() and (e2.path / "Analyse" / "01_analyse_structure.md").exists()
    e2.archive("Analyse")  # relance : l'ancienne version est gardée
    assert not e2.document("Analyse").exists()
    assert list((e2.path / "Analyse" / "historique").glob("*/Analyse.md"))
    assert [e.number for e in list_all(root)] == [2, 1] and "✔ Structure" in list_all(root)[0].summary()
    made, errors = export(e2, ["Structure", "Contenu", "Review"], ["md", "docx"], tmp_path / "export")
    assert len(made) == 4 and any("Review" in e for e in errors)
    html = md_to_html("# T\n\n| a | b |\n|---|---|\n| 1 | **2** |\n- x", "t")
    assert "<table>" in html and "<b>2</b>" in html and "<li>x</li>" in html


def test_page_de_garde_et_sous_sections():
    t = ("Applied Energy\nCoupling effects of markets on data centers\n--Manuscript Draft--\n"
         "Manuscript Number: APEN-D-00\nArticle Type: Research Paper\nKeywords: carbon; data centers\n"
         "Abstract: Short abstract of the paper.\nPowered by Editorial Manager\nFig. 1. Légende\n"
         "Highlights\n• point\nAbstract\nShort abstract of the paper.\n1 Introduction\nTexte intro.\n"
         "4 Model construction\nLe modèle.\n5 Results and discussion\nRésultats généraux.\n"
         "5.1 Data sources\nDonnées utilisées.\n6 Conclusions\nFin.\nReferences\n[1] A, 2020.\n[2] B, 2021.\n")
    from aas.documents import editorial_title
    s = split_sections(t)
    assert editorial_title(t) == "Coupling effects of markets on data centers"
    assert s["resume"] == "Short abstract of the paper."  # première occurrence, arrêtée au pied de page
    assert s["methodes"] == "Le modèle." and "Données utilisées." in s["resultats"]
    assert s["mots_cles"].startswith("carbon")


def test_pdf_deux_colonnes():
    d = load_document(Path(__file__).parent / "donnees" / "article_deux_colonnes.pdf")
    s = d.stats()
    assert d.title == "Lightweight Crack Detection for Drone Inspection"
    assert all(s["elements_principaux"].values())
    assert s["nb_references"] == 2
    assert d.keywords == ["crack detection", "UAV", "segmentation"]  # collés au résumé, avec césure
    assert "Keywords" not in d.abstract
    # ordre de lecture : la colonne de gauche se termine avant que « 2 Methods » commence
    assert d.text.index("Sentence number 39") < d.text.index("2 Methods")


def test_numeros_de_ligne_manuscrit(tmp_path):
    corps = ["Title of a submitted manuscript", "", "Abstract :", "We study cracks.", "1. Introduction",
             "Cracks matter since 2015", "2. Methods", "We used 30 drones.", "3. Results", "F1 is 0.87.",
             "4. Discussion", "Limits exist.", "References", "[1] A. Author, Title, 2015.", "[2] B. Author, Other, 2019."]
    corps = corps * 2  # au moins 20 lignes non vides
    fin = "\n".join(f"{ln} {i + 1}" for i, ln in enumerate(corps))  # marge Word : numéro en fin de ligne
    debut = "\n".join(f"{i + 1} {ln}" for i, ln in enumerate(corps))  # LaTeX lineno : numéro en début
    assert strip_line_numbers(fin).split("\n") == [ln.rstrip() for ln in corps]
    assert strip_line_numbers(debut).split("\n") == corps
    assert strip_line_numbers("\n".join(corps)) == "\n".join(corps)  # rien à retirer : « 2015 », « 2019 » restent
    f = tmp_path / "manuscrit.txt"
    f.write_text(fin, encoding="utf-8")
    s = load_document(f).stats()
    assert s["elements_principaux"]["introduction"] and s["nb_references"] == 2


# --- sources bibliographiques : réponses HTTP simulées (aucun accès réseau) ----------------------

def _mock_http(monkeypatch, handler):
    """Remplace le client HTTP des sources par un transport simulé ; supprime les pauses entre essais."""
    import httpx

    from aas import search
    monkeypatch.setattr(search, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(search.time, "sleep", lambda s: None)


def test_get_reessaie_puis_echoue(monkeypatch):
    import httpx
    import pytest

    from aas.search import CrossrefSource, OpenAlexSource
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("délai", request=req)  # coupure passagère : nouvel essai
        if len(calls) == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"results": [{"title": "Crack detection", "doi": "https://doi.org/10.1/X"}]})

    _mock_http(monkeypatch, handler)
    res = OpenAlexSource({}).search(["crack"], 5)
    assert len(calls) == 3 and res[0].doi == "10.1/x"

    _mock_http(monkeypatch, lambda req: httpx.Response(429))
    with pytest.raises(httpx.HTTPStatusError, match="limite de débit"):
        CrossrefSource({}).search(["crack"], 5)


def test_verification_retractation_et_panne(monkeypatch):
    import httpx

    from aas.search import CrossrefSource
    retracted = {"title": ["RETRACTED: Ileal-lymphoid-nodular hyperplasia in children"], "DOI": "10.1016/abc",
                 "updated-by": [{"type": "correction", "DOI": "10.1/corr"},
                                {"type": "retraction", "DOI": "10.1016/notice", "updated": {"date-parts": [[2010, 2, 6]]}}]}

    def handler(req):
        if req.url.path.endswith("/10.1016/abc"):
            return httpx.Response(200, json={"message": retracted})
        if req.url.path.endswith("/10.9999/absent"):
            return httpx.Response(404)
        return httpx.Response(200, json={"message": {"items": []}})

    _mock_http(monkeypatch, handler)
    refs = ["[1] A. Wakefield, Ileal-lymphoid-nodular hyperplasia in children, Lancet, 1998. doi:10.1016/abc",
            "[2] B. Author, Absent work, 2020. doi:10.9999/absent", "[3] C. Author, Unknown book, 1990."]
    rows = CrossrefSource({}).verify(refs)
    assert rows[0]["statut"] == "vérifiée" and rows[0]["alerte"] == "rétractée (2010, notice 10.1016/notice)"
    assert rows[1]["statut"] == "DOI introuvable" and not rows[1]["alerte"]
    assert rows[2]["statut"] == "non trouvée"

    # Crossref en panne : on s'arrête après MAX_ERREURS échecs au lieu d'insister sur chaque référence
    calls = []

    def down(req):
        calls.append(1)
        raise httpx.ConnectError("refusé", request=req)

    _mock_http(monkeypatch, down)
    rows = CrossrefSource({}).verify([f"[{i}] Ref {i}, 2020." for i in range(1, 11)])
    assert len(rows) == 10 and len(calls) == 3 * CrossrefSource.MAX_ERREURS
    assert rows[-1]["statut"] == "non vérifiée (Crossref indisponible)"


def test_import_par_identifiant(monkeypatch, tmp_path):
    import httpx
    import pytest

    from aas.search import fetch_open_access, parse_identifier
    assert parse_identifier("arXiv:2401.12345v2") == ("arxiv", "2401.12345v2")
    assert parse_identifier("https://doi.org/10.48550/arXiv.1505.04597") == ("arxiv", "1505.04597")
    assert parse_identifier("doi:10.1016/S0140-6736(97)11096-0") == ("doi", "10.1016/s0140-6736(97)11096-0")
    assert parse_identifier("~/articles/a.pdf") is None and parse_identifier("article 2020") is None

    pdf = (Path(__file__).parent / "donnees" / "article_deux_colonnes.pdf").read_bytes()

    def handler(req):
        if req.url.host == "api.openalex.org":
            if "10.1111/payant" in req.url.path:
                return httpx.Response(200, json={"open_access": {"is_oa": False}, "best_oa_location": None})
            return httpx.Response(200, json={"open_access": {"is_oa": True, "oa_url": "https://ex.org/a"},
                                             "best_oa_location": {"pdf_url": "https://ex.org/a.pdf"}})
        if req.url.path == "/a.pdf" or req.url.host == "arxiv.org":
            return httpx.Response(200, content=pdf)
        return httpx.Response(404)

    _mock_http(monkeypatch, handler)
    out = fetch_open_access("10.1234/libre", {}, tmp_path)
    assert out.name == "doi_10.1234_libre.pdf" and load_document(out).stats()["nb_references"] == 2
    assert fetch_open_access("2401.12345", {}, tmp_path).name == "arXiv_2401.12345.pdf"
    with pytest.raises(ValueError, match="article payant"):
        fetch_open_access("10.1111/payant", {}, tmp_path)


def test_bandeau_titre_et_bibliographie_plos():
    from aas.documents import first_line_title
    assert first_line_title("RESEARCH ARTICLE\nMore than 75 percent decline over 27 years in\n"
                            "total flying insect biomass in protected areas\nCaspar A. Hallmann1*, Martin Sorg2") == \
        "More than 75 percent decline over 27 years in total flying insect biomass in protected areas"
    assert first_line_title("U-Net: Convolutional Networks for Biomedical\nImage Segmentation\n"
                            "Olaf Ronneberger, Philipp Fischer, and Thomas Brox") == \
        "U-Net: Convolutional Networks for Biomedical Image Segmentation"
    # « 12256 PMID: … » (fin d'un DOI coupé) ne doit pas fermer la bibliographie comme un titre de section
    refs = "\n".join(["References", "1. Fox R. Moths. J Appl Ecol. 2014. https://doi.org/10.1111/1365-2664.",
                      "12256 PMID: 25954052", "2. Brandle M. Plant diversity. 2001.", "3. Benton TG. Birds. 2003."])
    sections = split_sections("Title of the paper\n\n1. Introduction\nText [1-3].\n\n" + refs)
    assert len(split_references(sections["references"])) == 3


def test_texte_analyse_par_rubriques(tmp_path):
    corps = "\n\n".join(f"{t}\n" + (mot * 3000) for t, mot in (
        ("1. Introduction", "intro "), ("2. Methods", "method "), ("3. Results", "result "),
        ("4. Discussion", "discuss "), ("5. Conclusion", "FINALE ")))
    f = tmp_path / "long.txt"
    f.write_text("Long article title for testing\n\nAbstract\nShort abstract.\n\n" + corps
                 + "\n\nReferences\n[1] A. Author, Title, 2020.\n[2] B. Author, Other, 2021.\n", encoding="utf-8")
    d = load_document(f)
    t = d.analysis_text(40_000)
    assert len(t) < 42_000 and "FINALE" in t and "rubrique …]" in t  # la conclusion n'est plus coupée
    assert "[1] A. Author" not in t and "[1] A. Author" in d.analysis_text(40_000, refs=True)
    cible = d.analysis_text(200_000, {"methodes"})
    assert "method" in cible and "discuss" not in cible and "Short abstract" in cible


def test_article_en_tete_et_cache(tmp_path, monkeypatch):
    import httpx

    from aas.providers import CACHE_BREAK, AnthropicAPI
    from aas.review import ReviewConfig
    fake = FakeProvider()
    opts = Options(sources=[], steps=["structure", "contexte", "prompt_review", "review"],
                   review=ReviewConfig(reviewers=2), export=False)
    Analysis(load_document(EXEMPLE), fake, {"max_chars": 120_000}, opts, tmp_path).run()
    avec_texte = [p for p in fake.calls if p.startswith("Texte de l'article :")]
    assert len(avec_texte) == 4 and all(CACHE_BREAK not in p for p in fake.calls)  # structure, contexte, 2 reviewers
    prefixe = avec_texte[1].split(">>>")[0]
    assert all(p.startswith(prefixe) for p in avec_texte[1:])  # contexte et reviewers : même préfixe (cache)

    sent = {}

    def post(url, json, headers, timeout):
        sent.update(json)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    api = AnthropicAPI("claude-opus-5-5", {"keys": {"anthropic": "sk-test"}})
    assert api.complete(Analysis.with_article("ARTICLE", "CONSIGNES")) == "ok"
    bloc = sent["messages"][0]["content"]
    assert bloc[0]["cache_control"] == {"type": "ephemeral"} and "ARTICLE" in bloc[0]["text"] and bloc[1]["text"] == "CONSIGNES"


def test_reviewers_en_parallele(tmp_path):
    import threading
    import time

    from aas.review import ReviewConfig

    class Lent(FakeProvider):
        def __init__(self):
            super().__init__()
            self.actifs = self.max_actifs = 0
            self.verrou = threading.Lock()

        def complete(self, prompt, system="", web=False):
            if "rapport du reviewer" not in prompt:
                return super().complete(prompt, system, web)
            with self.verrou:
                self.actifs += 1
                self.max_actifs = max(self.max_actifs, self.actifs)
            time.sleep(0.2)
            with self.verrou:
                self.actifs -= 1
            return super().complete(prompt, system, web)

    ia = Lent()
    opts = Options(sources=[], steps=["review"], review=ReviewConfig(reviewers=4), export=False)
    out = Analysis(load_document(EXEMPLE), ia, {"parallele": 2}, opts, tmp_path).run()
    assert ia.max_actifs == 2  # deux reviewers à la fois, pas plus
    md = (out / "12_review_simulee.md").read_text(encoding="utf-8")
    assert [md.index(f"## Reviewer {n}") for n in (1, 2, 3, 4)] == sorted(md.index(f"## Reviewer {n}") for n in (1, 2, 3, 4))


def test_reprise_analyse_interrompue(tmp_path):
    from aas.providers import QuotaError

    class Quota(FakeProvider):
        def complete(self, prompt, system="", web=False):
            if "Étape 6" in prompt:
                raise QuotaError("usage limit reached")
            return super().complete(prompt, system, web)

    doc = load_document(EXEMPLE)
    steps = ["structure", "contribution", "recherche", "methodologie", "references", "rapport"]
    out = Analysis(doc, Quota(), {}, Options(sources=["ia"], steps=steps, export=False, verify_refs=False),
                   tmp_path, out_dir=tmp_path / "Analyse").run()
    assert not (out / "06_methodologie_reproductibilite.md").exists()  # arrêt sur quota

    ia, events = FakeProvider(), []
    Analysis(doc, ia, {}, Options(sources=["ia"], steps=steps, export=False, verify_refs=False, reprendre=True),
             tmp_path, on_event=events.append, out_dir=out).run()
    repris = [e.step for e in events if e.kind == "done" and e.message.endswith("(repris, sans appel à l'IA)")]
    assert repris == ["structure", "contribution", "recherche"]
    assert not any("Étape 1 " in p or "Étape 2 " in p for p in ia.calls)  # pas de nouvel appel pour les étapes faites
    assert (out / "06_methodologie_reproductibilite.md").exists() and (out / "09_rapport_synthese.md").exists()
    data = json.loads((out / "donnees.json").read_text(encoding="utf-8"))
    assert data["donnees"]["contribution"] and data["articles_trouves"]  # données de la 1re exécution gardées


def test_banc_essai_notation(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("banc", Path(__file__).parent.parent / "scripts" / "banc_essai.py")
    banc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(banc)
    (tmp_path / "01_analyse_structure.md").write_text(
        "L'appel [9] renvoie à une référence absente de la liste. La référence [5] n'est jamais citée.\n"
        "Le découpage aléatoire après augmentation crée une fuite de données.\n"
        "Aucune discussion des limites.", encoding="utf-8")
    res = banc.noter(tmp_path)
    trouvees = {d["anomalie"] for d in res["detail"] if d["retrouvee"]}
    assert trouvees == {"hors_liste", "jamais_citee", "fuite", "limites"} and res["total"] == 8


# --- fournisseurs CLI : sorties simulées (aucun appel réel à Claude ou Codex) --------------------

def _fake_exec(monkeypatch, stdout="", returncode=0, stderr="", ecrire=None):
    """Remplace l'exécution des CLI ; mémorise la commande, l'entrée et les fichiers passés."""
    import subprocess

    from aas import providers
    vu = {}

    def exec_(cmd, stdin, files=None, timeout=0):
        vu.update(cmd=cmd, stdin=stdin, files=files or {})
        if ecrire:  # Codex écrit sa réponse dans le fichier donné par -o
            Path(cmd[cmd.index("-o") + 1]).write_text(ecrire, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    monkeypatch.setattr(providers, "_exec", exec_)
    return vu


def test_claude_cli_sorties(monkeypatch):
    import pytest

    from aas.providers import ClaudeCLI, ProviderError, QuotaError
    vu = _fake_exec(monkeypatch, json.dumps({"is_error": False, "result": "Réponse"}))
    ia = ClaudeCLI("", {})
    assert ia.complete("Invite", "Système") == "Réponse"
    cmd = vu["cmd"]
    assert cmd[cmd.index("--tools") + 1] == "" and vu["files"] == {"system.md": "Système"} and vu["stdin"] == "Invite"
    ia.complete("Invite", web=True)
    assert vu["cmd"][vu["cmd"].index("--tools") + 1] == "WebSearch,WebFetch"  # web : recherche seulement, aucun outil local

    _fake_exec(monkeypatch, json.dumps({"is_error": True, "result": "Claude AI usage limit reached|1764000000"}))
    with pytest.raises(QuotaError):
        ia.complete("x")
    _fake_exec(monkeypatch, json.dumps({"type": "result", "result": "API Error: 529 overloaded"}), returncode=1)
    with pytest.raises(ProviderError, match="overloaded") as err:
        ia.complete("x")
    assert not isinstance(err.value, QuotaError)
    _fake_exec(monkeypatch, "pas du JSON")
    with pytest.raises(ProviderError, match="illisible"):
        ia.complete("x")


def test_codex_cli_sorties(monkeypatch):
    import pytest

    from aas.providers import CodexCLI, QuotaError
    vu = _fake_exec(monkeypatch, ecrire="Réponse Codex")
    ia = CodexCLI("", {})
    assert ia.complete("Invite", "Système") == "Réponse Codex"
    assert "--sandbox" in vu["cmd"] and vu["cmd"][vu["cmd"].index("--sandbox") + 1] == "read-only"
    assert vu["stdin"].startswith("Système") and "--search" not in vu["cmd"]
    ia.complete("Invite", web=True)
    assert "--search" in vu["cmd"]
    _fake_exec(monkeypatch, returncode=1, stderr="ERROR: You've hit your usage limit. Try again in 3 days.")
    with pytest.raises(QuotaError):
        ia.complete("x")


# --- interface texte : pilote Textual (configuration temporaire, sans catalogue ni IA réelle) ----

def _app_tui(monkeypatch, tmp_path):
    from aas import config, tui
    cfg_path = tmp_path / "config.toml"
    monkeypatch.setattr(tui, "load_config", lambda: config.load_config(cfg_path))
    monkeypatch.setattr(tui, "save_config", lambda cfg: config.save_config(cfg, cfg_path))
    monkeypatch.setattr(tui.AasApp, "load_catalogue", lambda self: None)  # pas de téléchargement OpenAlex
    app = tui.AasApp("claude-cli", tmp_path)
    app.cfg["exercices_dir"] = str(tmp_path / "Exercices")
    return app


async def _attendre(pilot, condition, secondes=10.0):
    for _ in range(int(secondes / 0.1)):
        if condition():
            return
        await pilot.pause(0.1)
    raise AssertionError("délai dépassé dans la TUI")


def test_tui_article_et_diagnostic(monkeypatch, tmp_path):
    import asyncio

    from textual.widgets import Button, Input, Markdown

    from aas.tui import DocumentScreen, HistoryScreen, ResultsScreen, RunScreen
    app = _app_tui(monkeypatch, tmp_path)

    async def scenario():
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause(0.3)
            assert isinstance(app.screen, HistoryScreen)
            app.provider = FakeProvider()
            app.push_screen(DocumentScreen())
            await pilot.pause(0.3)
            doc = app.screen
            inp = doc.query_one("#path", Input)
            inp.value = str(EXEMPLE)
            inp.focus()
            await pilot.press("enter")
            await _attendre(pilot, lambda: "Rubriques reconnues" in getattr(doc, "structure_text", ""))
            assert "État de l'art" in doc.structure_text and "[9]" in doc.structure_text  # libellés, appel hors liste
            assert not doc.query_one("#left").display  # sélecteur replié une fois l'article chargé
            await pilot.press("ctrl+o")
            assert doc.query_one("#left").display
            assert app.exercise and (app.exercise.path / "Structure" / "Structure.md").exists()

            doc.query_one("#quick", Button).press()  # diagnostic rapide : structure, méthodologie, améliorations
            await _attendre(pilot, lambda: isinstance(app.screen, RunScreen))
            run = app.screen
            await _attendre(pilot, lambda: not run.query_one("#results", Button).disabled)
            assert "Faiblesses" in run.query_one("#live", Markdown)._markdown  # aperçu du dernier document
            run.query_one("#results", Button).press()
            await _attendre(pilot, lambda: isinstance(app.screen, ResultsScreen))
            return sorted(p.name for p in app.exercise.dir("Analyse").glob("0*.md"))

    docs = asyncio.run(scenario())
    assert docs == ["01_analyse_structure.md", "06_methodologie_reproductibilite.md", "08_faiblesses_ameliorations.md"]


def test_mode_confidentiel(tmp_path, monkeypatch):
    from aas import pipeline

    class Espion(FakeProvider):
        def complete(self, prompt, system="", web=False):
            self.web = getattr(self, "web", False) or web
            return super().complete(prompt, system, web)

    requetes = []

    class Base:
        def __init__(self, cfg):
            pass

        def search(self, queries, limit):
            requetes.extend(queries)
            return []

    monkeypatch.setitem(pipeline.API_SOURCES, "openalex", Base)
    doc = load_document(EXEMPLE)
    ia, events = Espion(), []
    opts = Options(sources=["ia", "openalex"], steps=["recherche"], export=False, confidentiel=True)
    Analysis(doc, ia, {}, opts, tmp_path, on_event=events.append).run()
    assert not ia.calls and not getattr(ia, "web", False)  # pas de recherche par l'IA
    assert requetes and all(doc.title not in q for q in requetes)  # mots-clés seulement, jamais le titre
    assert any("Mode confidentiel" in e.message and "envoyé" in e.message for e in events)
