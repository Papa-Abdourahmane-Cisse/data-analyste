"""
visualisation.py — Module de génération de graphiques interactifs et rapports PDF
"""
import logging
import os
import io
import base64
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

logger = logging.getLogger(__name__)
OUTPUT_DIR = "outputs"

# Types de graphiques supportés
GRAPH_TYPES = {"line", "bar", "scatter", "histogram", "box", "heatmap"}


# ---------------------------------------------------------------------------
# Graphiques interactifs (Plotly → HTML)
# ---------------------------------------------------------------------------

def generer_graphique_interactif(
    df: pd.DataFrame,
    graph_type: str = "histogram",
    x: str | None = None,
    y: str | None = None,
    titre: str | None = None,
) -> str:
    """
    Génère un graphique interactif Plotly et le sauvegarde en HTML.

    Args:
        df:         DataFrame source.
        graph_type: Type parmi : 'line', 'bar', 'scatter', 'histogram', 'box', 'heatmap'.
        x:          Colonne à utiliser pour l'axe X (optionnel selon le type).
        y:          Colonne à utiliser pour l'axe Y (optionnel selon le type).
        titre:      Titre du graphique.

    Returns:
        Chemin vers le fichier HTML généré.

    Raises:
        ValueError si le type de graphique n'est pas supporté.
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    if graph_type not in GRAPH_TYPES:
        raise ValueError(
            f"Type de graphique '{graph_type}' non supporté. Choisissez parmi : {sorted(GRAPH_TYPES)}."
        )

    # Sélection automatique des colonnes si non fournies
    num_cols = df.select_dtypes(include="number").columns.tolist()
    x = x or (df.columns[0] if len(df.columns) > 0 else None)
    y = y or (num_cols[0] if num_cols else None)
    titre = titre or f"{graph_type.capitalize()} — {y or 'données'}"

    fig = _creer_figure(df, graph_type, x, y, titre, num_cols)
    fig.update_layout(template="plotly_white", font=dict(family="Inter, sans-serif"))

    nom_fichier = f"graphique_{graph_type}_{y or 'data'}.html"
    chemin = os.path.join(OUTPUT_DIR, nom_fichier)
    fig.write_html(chemin, include_plotlyjs="cdn")

    logger.info("Graphique interactif sauvegardé : %s", chemin)
    return chemin


def _creer_figure(df, graph_type, x, y, titre, num_cols):
    """Fabrique la figure Plotly selon le type demandé."""
    match graph_type:
        case "line":
            return px.line(df, x=x, y=y, title=titre, markers=True)
        case "bar":
            return px.bar(df, x=x, y=y, title=titre, text_auto=True)
        case "scatter":
            color = num_cols[2] if len(num_cols) > 2 else None
            return px.scatter(df, x=x, y=y, title=titre, color=color, opacity=0.7)
        case "histogram":
            return px.histogram(df, x=y or x, title=titre, nbins=30)
        case "box":
            return px.box(df, y=y, title=titre, points="outliers")
        case "heatmap":
            corr = df[num_cols].corr().round(2)
            return px.imshow(corr, title=titre, text_auto=True, color_continuous_scale="RdBu_r")
        case _:
            return px.histogram(df, x=y or x, title=titre)


# ---------------------------------------------------------------------------
# Rapport PDF (Matplotlib → PDF multi-pages)
# ---------------------------------------------------------------------------

def generer_rapport_pdf(df, titre_rapport="Rapport d'Analyse"):
    """
    Rapport PDF multi-pages avec limites memoire.
    Histogrammes : max 30 cols | Correlation : max 20 cols | Manquants : max 40 cols
    """
    MAX_HIST = 30
    MAX_CORR = 20
    MAX_MISS = 40
    MAX_STATS = 50

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    chemin = os.path.join(OUTPUT_DIR, "rapport_analyse.pdf")
    all_num = df.select_dtypes(include="number").columns.tolist()

    # Colonnes correlation : top N par variance (evite allocation memoire excessive)
    if len(all_num) > MAX_CORR:
        corr_cols = df[all_num].var().sort_values(ascending=False).head(MAX_CORR).index.tolist()
        logger.info("Correlation : %d colonnes selectionnees sur %d", MAX_CORR, len(all_num))
    else:
        corr_cols = all_num

    hist_cols = all_num[:MAX_HIST]

    with PdfPages(chemin) as pdf:

        # Page 1 : Statistiques
        df_stats = df[all_num[:MAX_STATS]]
        stats = df_stats.describe().T.reset_index()
        stats.columns = [str(c) for c in stats.columns]
        note = "" if len(all_num) <= MAX_STATS else " (top {})".format(MAX_STATS)
        titre_p1 = titre_rapport + "\n-- Statistiques Descriptives" + note + " --"
        _page_tableau(pdf, stats, titre=titre_p1)

        # Page 2 : Histogrammes
        if hist_cols:
            n = len(hist_cols)
            nc = min(3, n)
            nr = (n + nc - 1) // nc
            fig, axes = plt.subplots(nr, nc, figsize=(14, 4 * nr))
            axes = axes.flatten() if n > 1 else [axes]
            for i, col in enumerate(hist_cols):
                data_c = df[col].dropna()
                if len(data_c) > 50000:
                    data_c = data_c.sample(50000, random_state=42)
                axes[i].hist(data_c, bins=25, color="#4C72B0", edgecolor="white")
                axes[i].set_title(col[:25], fontsize=9)
                axes[i].set_xlabel("Valeur", fontsize=8)
                axes[i].set_ylabel("Frequence", fontsize=8)
                axes[i].tick_params(labelsize=7)
            for j in range(i + 1, len(axes)):
                axes[j].set_visible(False)
            note_h = "" if len(all_num) <= MAX_HIST else " (top {}/{})".format(MAX_HIST, len(all_num))
            fig.suptitle("Distributions Numeriques" + note_h, fontsize=13, y=1.01)
            plt.tight_layout()
            pdf.savefig(fig, bbox_inches="tight")
            plt.close(fig)

        # Page 3 : Correlation (max 20 colonnes)
        if len(corr_cols) >= 2:
            df_corr = df[corr_cols].copy()
            if len(df_corr) > 10000:
                df_corr = df_corr.sample(10000, random_state=42)
            corr = df_corr.corr()
            n_c = len(corr_cols)
            fsz = min(16, max(6, n_c * 0.8))
            fig, ax = plt.subplots(figsize=(fsz, fsz * 0.85))
            im = ax.imshow(corr.values, cmap="RdBu_r", vmin=-1, vmax=1, aspect="auto")
            labels = [c[:15] for c in corr_cols]
            tfs = max(6, 10 - n_c // 4)
            ax.set_xticks(range(n_c))
            ax.set_yticks(range(n_c))
            ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=tfs)
            ax.set_yticklabels(labels, fontsize=tfs)
            if n_c <= 15:
                for i in range(n_c):
                    for j in range(n_c):
                        ax.text(j, i, "{:.2f}".format(corr.values[i, j]),
                                ha="center", va="center", fontsize=max(6, 9 - n_c // 4))
            plt.colorbar(im, ax=ax, label="Correlation de Pearson")
            note_c = "" if len(all_num) <= MAX_CORR else " (top {} par variance)".format(MAX_CORR)
            ax.set_title("Matrice de Correlation" + note_c, fontsize=12)
            plt.tight_layout()
            pdf.savefig(fig, bbox_inches="tight")
            plt.close(fig)

        # Page 4 : Valeurs manquantes
        missing = df.isna().sum()
        missing = missing[missing > 0].sort_values(ascending=False)
        if not missing.empty:
            miss_plot = missing.head(MAX_MISS)
            note_m = "" if len(missing) <= MAX_MISS else " (top {}/{})".format(MAX_MISS, len(missing))
            fig, ax = plt.subplots(figsize=(10, max(4, len(miss_plot) * 0.45)))
            miss_plot.plot.barh(ax=ax, color="#DD8452", edgecolor="white")
            ax.set_xlabel("Valeurs manquantes")
            ax.set_title("Valeurs Manquantes par Colonne" + note_m, fontsize=12)
            ax.tick_params(labelsize=8)
            plt.tight_layout()
            pdf.savefig(fig, bbox_inches="tight")
            plt.close(fig)

        meta = pdf.infodict()
        meta["Title"] = titre_rapport
        meta["Author"] = "Pipeline Data Analyste"
        meta["Subject"] = "Rapport d'analyse automatique"

    logger.info("Rapport PDF genere : %s", chemin)
    return chemin


def _page_tableau(pdf: PdfPages, df_table: pd.DataFrame, titre: str) -> None:
    """Sauvegarde un DataFrame sous forme de tableau dans une page PDF."""
    n_cols = len(df_table.columns)
    n_rows = len(df_table)
    fig_height = max(4, min(n_rows * 0.35 + 2, 20))

    fig, ax = plt.subplots(figsize=(min(n_cols * 1.8, 18), fig_height))
    ax.axis("off")

    table = ax.table(
        cellText=df_table.values,
        colLabels=df_table.columns.tolist(),
        cellLoc="center",
        loc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(8)
    table.auto_set_column_width(col=list(range(n_cols)))

    # Style de l'en-tête
    for (row, col), cell in table.get_celld().items():
        if row == 0:
            cell.set_facecolor("#2C3E50")
            cell.set_text_props(color="white", fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor("#EBF5FB")

    ax.set_title(titre, fontsize=12, pad=12, fontweight="bold")
    plt.tight_layout()
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)
