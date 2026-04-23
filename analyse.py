"""
analyse.py — Module d'analyse exploratoire et de modélisation
"""
import logging
import os
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # Pas d'affichage GUI côté serveur
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)
OUTPUT_DIR = "outputs"


# ---------------------------------------------------------------------------
# Analyse exploratoire
# ---------------------------------------------------------------------------

def explorer_donnees(df: pd.DataFrame, colonne_cible: str | None = None) -> dict:
    """
    Effectue une analyse exploratoire et génère des graphiques.

    Args:
        df:             DataFrame à analyser.
        colonne_cible:  Colonne cible pour les graphiques spécifiques (optionnel).

    Returns:
        Dict contenant :
          - "statistiques"    : describe() sérialisé
          - "valeurs_manquantes" : nb de NaN par colonne
          - "types_colonnes"  : dtype par colonne
          - "nb_lignes"       : nombre de lignes
          - "nb_colonnes"     : nombre de colonnes
          - "graphiques"      : liste des chemins de fichiers générés
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    graphiques = []

    # Statistiques descriptives — conversion en types JSON-sérialisables
    stats = df.describe(include="all").fillna("").astype(str).to_dict()
    valeurs_manquantes = df.isna().sum().to_dict()
    types_colonnes = {col: str(dtype) for col, dtype in df.dtypes.items()}

    if colonne_cible and colonne_cible in df.columns:
        # Histogramme de la distribution
        hist_path = os.path.join(OUTPUT_DIR, f"hist_{colonne_cible}.png")
        _sauver_figure(
            lambda: df[colonne_cible].hist(bins=30, edgecolor="white", color="#4C72B0"),
            titre=f"Distribution de '{colonne_cible}'",
            xlabel=colonne_cible,
            ylabel="Fréquence",
            path=hist_path,
        )
        graphiques.append(hist_path)

        # Série temporelle si une colonne date existe
        col_date = _detecter_colonne_date(df)
        if col_date:
            ts_path = os.path.join(OUTPUT_DIR, f"courbe_{colonne_cible}.png")
            _sauver_figure(
                lambda: df.set_index(col_date)[colonne_cible].plot(color="#DD8452"),
                titre=f"Évolution de '{colonne_cible}' dans le temps",
                xlabel="Date",
                ylabel=colonne_cible,
                path=ts_path,
            )
            graphiques.append(ts_path)

    return {
        "nb_lignes": int(df.shape[0]),
        "nb_colonnes": int(df.shape[1]),
        "types_colonnes": types_colonnes,
        "valeurs_manquantes": {k: int(v) for k, v in valeurs_manquantes.items()},
        "statistiques": stats,
        "graphiques": graphiques,
    }


# ---------------------------------------------------------------------------
# Modélisation
# ---------------------------------------------------------------------------

def modeliser_donnees(
    df: pd.DataFrame,
    colonne_cible: str,
    colonnes_features: list[str],
    test_size: float = 0.2,
    normaliser: bool = True,
) -> dict:
    """
    Entraîne un modèle de régression linéaire et retourne les métriques.

    Args:
        df:               DataFrame source.
        colonne_cible:    Nom de la colonne à prédire (Y).
        colonnes_features: Liste des colonnes explicatives (X).
        test_size:        Proportion du jeu de test (défaut 20 %).
        normaliser:       Applique StandardScaler si True.

    Returns:
        Dict contenant coefficients, intercept, R², MAE et RMSE.

    Raises:
        ValueError si des colonnes sont manquantes ou si les données sont insuffisantes.
    """
    # Validation des colonnes
    manquantes = [c for c in [colonne_cible] + colonnes_features if c not in df.columns]
    if manquantes:
        raise ValueError(f"Colonnes introuvables dans le DataFrame : {manquantes}")

    df_model = df[[colonne_cible] + colonnes_features].dropna()

    if len(df_model) < 10:
        raise ValueError(
            f"Données insuffisantes après suppression des NaN : {len(df_model)} ligne(s). Minimum requis : 10."
        )

    X = df_model[colonnes_features].values
    y = df_model[colonne_cible].values

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=test_size, random_state=42)

    scaler = None
    if normaliser:
        scaler = StandardScaler()
        X_train = scaler.fit_transform(X_train)
        X_test = scaler.transform(X_test)

    model = LinearRegression()
    model.fit(X_train, y_train)
    y_pred = model.predict(X_test)

    r2 = float(model.score(X_test, y_test))
    mae = float(mean_absolute_error(y_test, y_pred))
    rmse = float(mean_squared_error(y_test, y_pred) ** 0.5)

    logger.info("Modèle entraîné | R²=%.4f | MAE=%.4f | RMSE=%.4f", r2, mae, rmse)

    return {
        "colonne_cible": colonne_cible,
        "features": colonnes_features,
        "nb_observations": int(len(df_model)),
        "coefficients": dict(zip(colonnes_features, model.coef_.tolist())),
        "intercept": float(model.intercept_),
        "r2_score": r2,
        "mae": mae,
        "rmse": rmse,
        "normalisation": normaliser,
    }


# ---------------------------------------------------------------------------
# Utilitaires privés
# ---------------------------------------------------------------------------

def _sauver_figure(plot_fn, titre: str, xlabel: str, ylabel: str, path: str) -> None:
    """Exécute plot_fn, ajoute les labels et sauvegarde le fichier PNG."""
    try:
        plt.figure(figsize=(10, 5))
        plot_fn()
        plt.title(titre, fontsize=14)
        plt.xlabel(xlabel)
        plt.ylabel(ylabel)
        plt.tight_layout()
        plt.savefig(path, dpi=150)
    finally:
        plt.close()
    logger.info("Graphique sauvegardé : %s", path)


def _detecter_colonne_date(df: pd.DataFrame) -> str | None:
    """Retourne le nom de la première colonne datetime ou contenant 'date' dans son nom."""
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            return col
        if "date" in col.lower():
            return col
    return None
