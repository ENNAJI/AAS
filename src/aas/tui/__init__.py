# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Interface texte (Textual) : connexion IA → choix de l'article → analyse → consultation des documents."""

from .analyse import RunScreen
from .app import AasApp, run_tui
from .article import ArticleTree, DocumentScreen
from .commun import ICONS, bilan_rich, doc_label, open_folder
from .connexion import ProviderScreen
from .historique import HistoryScreen
from .resultats import ResultsScreen

__all__ = ["ICONS", "AasApp", "ArticleTree", "DocumentScreen", "HistoryScreen", "ProviderScreen", "ResultsScreen",
           "RunScreen", "bilan_rich", "doc_label", "open_folder", "run_tui"]
