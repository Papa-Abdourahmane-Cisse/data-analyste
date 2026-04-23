"""
nettoyage.py — Nettoyage avance : valeurs manquantes, aberrantes, doublons
Chaque correction est tracee et retournee avec sa justification statistique.
"""
import logging
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def diagnostiquer(df: pd.DataFrame) -> dict:
    """
    Analyse le DataFrame et retourne un rapport des problemes detectes
    avec les techniques statistiques recommandees. Ne modifie pas les donnees.
    """
    try:
        from scipy import stats as scipy_stats
        HAS_SCIPY = True
    except ImportError:
        HAS_SCIPY = False

    rapport = {
        "forme": {"lignes": int(df.shape[0]), "colonnes": int(df.shape[1])},
        "doublons": int(df.duplicated().sum()),
        "manquantes": {},
        "aberrantes": {},
        "types": {c: str(t) for c, t in df.dtypes.items()},
    }

    num_cols = df.select_dtypes(include="number").columns

    for col in df.columns:
        n_miss = int(df[col].isna().sum())
        if n_miss == 0:
            continue
        taux = round(n_miss / len(df) * 100, 2)
        is_num = pd.api.types.is_numeric_dtype(df[col])

        if taux < 5:
            technique = "mediane" if is_num else "mode"
            justification = ("Taux faible ({}%) : remplacement par la mediane (robuste aux outliers)".format(taux) if is_num
                             else "Taux faible ({}%) : remplacement par le mode (valeur la plus frequente)".format(taux))
        elif taux < 30:
            technique = "interpolation lineaire" if is_num else "mode"
            justification = ("Taux modere ({}%) : interpolation lineaire — preserve la tendance ordinale".format(taux) if is_num
                             else "Taux modere ({}%) : remplacement par le mode".format(taux))
        elif taux < 60:
            technique = "mediane" if is_num else "mode"
            justification = ("Taux eleve ({}%) : mediane globale — envisagez la suppression si > 50%".format(taux) if is_num
                             else "Taux eleve ({}%) : mode — verifiez l'utilite de la colonne".format(taux))
        else:
            technique = "suppression de colonne recommandee"
            justification = "Taux critique ({}%) : plus de 60% de valeurs manquantes — colonne non fiable".format(taux)

        rapport["manquantes"][col] = {
            "n_manquantes": n_miss,
            "taux_pct": taux,
            "technique": technique,
            "justification": justification,
            "type": "numerique" if is_num else "categorielle",
        }

    for col in num_cols:
        serie = df[col].dropna()
        if len(serie) < 4:
            continue

        q1, q3 = float(serie.quantile(0.25)), float(serie.quantile(0.75))
        iqr = q3 - q1
        borne_bas = q1 - 1.5 * iqr
        borne_haut = q3 + 1.5 * iqr
        n_iqr = int(((df[col] < borne_bas) | (df[col] > borne_haut)).sum())

        n_z = 0
        if HAS_SCIPY:
            z_scores = np.abs((serie - serie.mean()) / serie.std())
            n_z = int((z_scores > 3).sum())
        else:
            z_scores = np.abs((serie - serie.mean()) / (serie.std() + 1e-9))
            n_z = int((z_scores > 3).sum())

        if n_iqr == 0 and n_z == 0:
            continue

        taux_ab = round(n_iqr / len(df) * 100, 2)
        skewness = round(float(serie.skew()), 3)

        if abs(skewness) > 1 or taux_ab >= 5:
            technique = "winsorisation (percentile 5-95)"
            justification = ("Distribution asymetrique (skewness={}) : {} outliers IQR ({}%). "
                             "Winsorisation : ecreter les extremes sans supprimer de lignes.".format(skewness, n_iqr, taux_ab))
        else:
            technique = "remplacement par mediane"
            justification = ("Distribution quasi-normale, peu d'outliers ({}, {}%). "
                             "Remplacement par mediane : robuste et conserve toutes les lignes.".format(n_iqr, taux_ab))

        rapport["aberrantes"][col] = {
            "n_outliers_iqr": n_iqr,
            "n_outliers_zscore": n_z,
            "taux_pct": taux_ab,
            "borne_basse": round(borne_bas, 4),
            "borne_haute": round(borne_haut, 4),
            "skewness": skewness,
            "technique": technique,
            "justification": justification,
        }

    return rapport


def corriger_donnees(df: pd.DataFrame, diagnostic: dict = None) -> dict:
    """
    Applique les corrections recommandees par diagnostiquer().
    Retourne : df_corrige, journal des actions, resume global.
    """
    if diagnostic is None:
        diagnostic = diagnostiquer(df)

    df = df.copy()
    journal = []

    nb_doublons = diagnostic["doublons"]
    if nb_doublons > 0:
        df = df.drop_duplicates()
        journal.append({
            "colonne": "— (toutes)",
            "probleme": "Doublons",
            "technique": "Suppression",
            "detail": "{} ligne(s) dupliquee(s) supprimee(s).".format(nb_doublons),
            "impact": "-{} lignes".format(nb_doublons),
        })

    for col, info in diagnostic["manquantes"].items():
        if col not in df.columns:
            continue
        technique = info["technique"]
        n = info["n_manquantes"]

        if "suppression" in technique:
            df = df.drop(columns=[col])
            journal.append({"colonne": col, "probleme": "Manquantes ({}%)".format(info["taux_pct"]),
                             "technique": "Suppression de colonne", "detail": info["justification"], "impact": "Colonne supprimee"})
            continue

        if "interpolation" in technique and pd.api.types.is_numeric_dtype(df[col]):
            df[col] = df[col].interpolate(method="linear", limit_direction="both")
            df[col] = df[col].fillna(df[col].median())
            journal.append({"colonne": col, "probleme": "Manquantes ({}%)".format(info["taux_pct"]),
                             "technique": "Interpolation lineaire", "detail": info["justification"], "impact": "{} valeur(s) interpolee(s)".format(n)})

        elif "mediane" in technique and pd.api.types.is_numeric_dtype(df[col]):
            med = round(float(df[col].median()), 4)
            df[col] = df[col].fillna(med)
            journal.append({"colonne": col, "probleme": "Manquantes ({}%)".format(info["taux_pct"]),
                             "technique": "Mediane ({})".format(med), "detail": info["justification"], "impact": "{} valeur(s) remplacee(s)".format(n)})
        else:
            mode_val = df[col].mode()
            if not mode_val.empty:
                df[col] = df[col].fillna(mode_val[0])
                journal.append({"colonne": col, "probleme": "Manquantes ({}%)".format(info["taux_pct"]),
                                 "technique": "Mode ('{}')".format(mode_val[0]), "detail": info["justification"], "impact": "{} valeur(s) remplacee(s)".format(n)})

    for col, info in diagnostic["aberrantes"].items():
        if col not in df.columns:
            continue
        technique = info["technique"]

        if "winsorisation" in technique:
            p05 = float(df[col].quantile(0.05))
            p95 = float(df[col].quantile(0.95))
            avant = int(((df[col] < p05) | (df[col] > p95)).sum())
            df[col] = df[col].clip(lower=p05, upper=p95)
            journal.append({"colonne": col, "probleme": "Aberrantes ({} IQR, {} Z-score)".format(info["n_outliers_iqr"], info["n_outliers_zscore"]),
                             "technique": "Winsorisation [P5={:.2f}, P95={:.2f}]".format(p05, p95),
                             "detail": info["justification"], "impact": "{} valeur(s) ecretee(s)".format(avant)})
        else:
            med = round(float(df[col].median()), 4)
            q1 = df[col].quantile(0.25)
            q3 = df[col].quantile(0.75)
            iqr = q3 - q1
            mask = (df[col] < q1 - 1.5 * iqr) | (df[col] > q3 + 1.5 * iqr)
            avant = int(mask.sum())
            df.loc[mask, col] = med
            journal.append({"colonne": col, "probleme": "Aberrantes ({} IQR)".format(info["n_outliers_iqr"]),
                             "technique": "Mediane ({})".format(med), "detail": info["justification"], "impact": "{} valeur(s) corrigee(s)".format(avant)})

    for col in df.select_dtypes(include=["object"]).columns:
        if "date" in col.lower():
            try:
                df[col] = pd.to_datetime(df[col], infer_datetime_format=True)
                journal.append({"colonne": col, "probleme": "Date en texte", "technique": "Conversion datetime",
                                 "detail": "Colonne contenant 'date' convertie automatiquement.", "impact": "Type datetime64"})
            except Exception:
                pass

    resume = {
        "nb_actions": len(journal),
        "doublons_supprimes": nb_doublons,
        "manquantes_corrigees": sum(1 for j in journal if "Manquante" in j["probleme"]),
        "aberrantes_corrigees": sum(1 for j in journal if "Aberrante" in j["probleme"]),
        "lignes_finales": int(df.shape[0]),
        "colonnes_finales": int(df.shape[1]),
    }

    logger.info("Correction terminee — %d actions appliquees", len(journal))
    return {"df_corrige": df, "journal": journal, "resume": resume}


def nettoyer_donnees(df, colonnes_a_supprimer=None, valeurs_manquantes=None, colonnes_a_conserver=None):
    df = df.copy()
    colonnes_a_supprimer = colonnes_a_supprimer or []
    valeurs_manquantes = valeurs_manquantes or {}
    df = df.drop_duplicates()
    cols_ok = [c for c in colonnes_a_supprimer if c in df.columns]
    if cols_ok:
        df = df.drop(columns=cols_ok)
    for col in df.columns:
        if df[col].isna().any():
            if col in valeurs_manquantes:
                df[col] = df[col].fillna(valeurs_manquantes[col])
            elif pd.api.types.is_numeric_dtype(df[col]):
                df[col] = df[col].fillna(df[col].median())
            else:
                mode = df[col].mode()
                if not mode.empty:
                    df[col] = df[col].fillna(mode[0])
    if colonnes_a_conserver:
        cols_valides = [c for c in colonnes_a_conserver if c in df.columns]
        df = df[cols_valides]
    return df
