"""
api.py — Point d'entrée principal du Pipeline Data Analyste
"""
import sys
import os
import logging
from pathlib import Path
from typing import Optional

import math
import pandas as pd
import uvicorn
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# PYTHONPATH & imports locaux
# ---------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).parent.resolve()))

from collecte import collecter_donnees_api, collecter_donnees_fichier
from nettoyage import nettoyer_donnees, diagnostiquer, corriger_donnees
from analyse import explorer_donnees, modeliser_donnees
from visualisation import generer_graphique_interactif, generer_rapport_pdf

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s — %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("api")

# ---------------------------------------------------------------------------
# Dossier de sortie
# ---------------------------------------------------------------------------

OUTPUT_DIR = "outputs"
# Création du dossier outputs AVANT le montage StaticFiles
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Modèles Pydantic (corps de requête JSON)
# ---------------------------------------------------------------------------

class CollecteAPIRequest(BaseModel):
    url: str = Field(..., description="URL de l'API externe à interroger.")
    params: Optional[dict] = Field(None, description="Paramètres query string.")
    headers: Optional[dict] = Field(None, description="En-têtes HTTP additionnels.")


class NettoyageRequest(BaseModel):
    colonnes_a_supprimer: Optional[list[str]] = Field(None, description="Colonnes à supprimer.")
    valeurs_manquantes: Optional[dict] = Field(
        None,
        description="Remplacement des NaN : {colonne: valeur}. Par défaut : médiane/mode."
    )
    colonnes_a_conserver: Optional[list[str]] = Field(None, description="Colonnes à conserver (filtre final).")


class ModelisationRequest(BaseModel):
    colonne_cible: str = Field(..., description="Colonne à prédire.")
    colonnes_features: list[str] = Field(..., description="Colonnes explicatives.")
    test_size: float = Field(0.2, ge=0.05, le=0.5, description="Proportion du jeu de test (0.05–0.50).")
    normaliser: bool = Field(True, description="Applique StandardScaler si True.")


# ---------------------------------------------------------------------------
# Application FastAPI
# ---------------------------------------------------------------------------

app = FastAPI(
    title="API Data Analyste",
    description=(
        "Pipeline complet de Data Analyse : collecte (fichier / API), "
        "nettoyage, analyse exploratoire, modélisation et visualisation."
    ),
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=OUTPUT_DIR), name="static")



def _serialiser(obj):
    """
    Convertit un DataFrame en structure JSON-safe :
    - NaN / Inf / -Inf -> None
    - types numpy -> types Python natifs
    """
    import numpy as np
    if isinstance(obj, pd.DataFrame):
        return _serialiser(obj.to_dict(orient="records"))
    if isinstance(obj, list):
        return [_serialiser(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _serialiser(v) for k, v in obj.items()}
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return None if (math.isnan(float(obj)) or math.isinf(float(obj))) else float(obj)
    if isinstance(obj, np.ndarray):
        return _serialiser(obj.tolist())
    return obj


# ---------------------------------------------------------------------------
# Routes utilitaires
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse, tags=["Infos"])
async def root():
    """Page d'accueil avec liens vers la documentation."""
    return """
    <!DOCTYPE html>
    <html lang="fr">
    <head><meta charset="UTF-8"><title>API Data Analyste</title></head>
    <body style="font-family:sans-serif;max-width:600px;margin:40px auto">
        <h1>🔬 API Data Analyste v2</h1>
        <p>Pipeline complet : collecte → nettoyage → analyse → visualisation.</p>
        <ul>
            <li><a href="/docs">📖 Documentation Swagger</a></li>
            <li><a href="/redoc">📑 Documentation ReDoc</a></li>
            <li><a href="/health">💚 État de santé</a></li>
        </ul>
    </body>
    </html>
    """


@app.get("/health", tags=["Infos"])
async def health_check():
    """Vérifie que l'API est opérationnelle."""
    return {"status": "OK", "version": "2.0.0"}


# ---------------------------------------------------------------------------
# Collecte
# ---------------------------------------------------------------------------

@app.post("/collecte/fichier", tags=["Collecte"])
async def collecte_fichier(file: UploadFile = File(..., description="Fichier CSV ou Excel.")):
    """
    Charge un fichier CSV ou Excel et retourne un aperçu des données.
    """
    try:
        df = await collecter_donnees_fichier(file)
        return JSONResponse(content={
            "status": "success",
            "nb_lignes": df.shape[0],
            "nb_colonnes": df.shape[1],
            "colonnes": df.columns.tolist(),
            "apercu": _serialiser(df.head(10)),
        })
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("collecte/fichier : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/collecte/api", tags=["Collecte"])
async def collecte_api(request: CollecteAPIRequest):
    """
    Collecte des données depuis une API externe (JSON ou CSV).
    """
    try:
        df = collecter_donnees_api(request.url, request.params, request.headers)
        return JSONResponse(content={
            "status": "success",
            "nb_lignes": df.shape[0],
            "nb_colonnes": df.shape[1],
            "colonnes": df.columns.tolist(),
            "apercu": _serialiser(df.head(10)),
        })
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("collecte/api : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# Nettoyage
# ---------------------------------------------------------------------------

@app.post("/nettoyage", tags=["Nettoyage"])
async def nettoyage(
    colonnes_a_supprimer: Optional[str] = Query(None, description="Colonnes à supprimer, séparées par des virgules."),
    colonnes_a_conserver: Optional[str] = Query(None, description="Colonnes à conserver, séparées par des virgules."),
    file: UploadFile = File(...),
):
    """
    Nettoie un fichier CSV/Excel uploadé et retourne le fichier nettoyé.

    Les colonnes sont passées en query string (ex: `?colonnes_a_supprimer=col1,col2`).
    """
    try:
        df = await _lire_upload(file)

        sup_list = [c.strip() for c in colonnes_a_supprimer.split(",")] if colonnes_a_supprimer else None
        cons_list = [c.strip() for c in colonnes_a_conserver.split(",")] if colonnes_a_conserver else None

        df_nettoye = nettoyer_donnees(df, sup_list, None, cons_list)

        base_name = Path(file.filename).stem
        output_path = os.path.join(OUTPUT_DIR, f"{base_name}_nettoye.csv")
        df_nettoye.to_csv(output_path, index=False)

        return FileResponse(
            output_path,
            media_type="text/csv",
            filename=os.path.basename(output_path),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("nettoyage : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# Analyse
# ---------------------------------------------------------------------------

@app.post("/analyse/exploratoire", tags=["Analyse"])
async def analyse_exploratoire(
    colonne_cible: Optional[str] = Query(None, description="Colonne cible pour les graphiques."),
    file: UploadFile = File(...),
):
    """
    Effectue une analyse exploratoire : statistiques, types, valeurs manquantes et graphiques.
    """
    try:
        df = await _lire_upload(file)
        result = explorer_donnees(df, colonne_cible)
        return JSONResponse(content=_serialiser({"status": "success", "result": result}))
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("analyse/exploratoire : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/analyse/modelisation", tags=["Analyse"])
async def analyse_modelisation(
    colonne_cible: str = Query(..., description="Colonne à prédire."),
    colonnes_features: str = Query(..., description="Colonnes explicatives séparées par des virgules."),
    test_size: float = Query(0.2, ge=0.05, le=0.5),
    normaliser: bool = Query(True),
    file: UploadFile = File(...),
):
    """
    Entraîne un modèle de régression linéaire et retourne les métriques (R², MAE, RMSE).
    """
    try:
        df = await _lire_upload(file)
        features = [c.strip() for c in colonnes_features.split(",")]
        result = modeliser_donnees(df, colonne_cible, features, test_size, normaliser)
        return JSONResponse(content=_serialiser({"status": "success", "result": result}))
    except (ValueError, HTTPException) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("analyse/modelisation : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# Visualisation
# ---------------------------------------------------------------------------

@app.post("/visualisation/graphique", tags=["Visualisation"])
async def visualisation_graphique(
    graph_type: str = Query("histogram", description="Type : 'line','bar','scatter','histogram','box','heatmap'."),
    x: Optional[str] = Query(None, description="Colonne pour l'axe X."),
    y: Optional[str] = Query(None, description="Colonne pour l'axe Y."),
    titre: Optional[str] = Query(None, description="Titre du graphique."),
    file: UploadFile = File(...),
):
    """
    Génère un graphique interactif (HTML Plotly) téléchargeable.
    """
    try:
        df = await _lire_upload(file)
        graph_path = generer_graphique_interactif(df, graph_type, x, y, titre)
        return FileResponse(
            graph_path,
            media_type="text/html",
            filename=os.path.basename(graph_path),
        )
    except (ValueError, HTTPException) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("visualisation/graphique : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/visualisation/rapport", tags=["Visualisation"])
async def visualisation_rapport(
    titre_rapport: str = Query("Rapport d'Analyse", description="Titre du rapport PDF."),
    file: UploadFile = File(...),
):
    """
    Génère un rapport PDF multi-pages (statistiques, histogrammes, corrélations, valeurs manquantes).
    """
    try:
        df = await _lire_upload(file)
        rapport_path = generer_rapport_pdf(df, titre_rapport)
        return FileResponse(
            rapport_path,
            media_type="application/pdf",
            filename=os.path.basename(rapport_path),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("visualisation/rapport : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# Diagnostic et Correction avancée
# ---------------------------------------------------------------------------

@app.post("/nettoyage/diagnostic", tags=["Nettoyage"])
async def nettoyage_diagnostic(file: UploadFile = File(...)):
    """
    Analyse le fichier et retourne un rapport des problèmes détectés
    (valeurs manquantes, aberrantes, doublons) avec les techniques
    statistiques recommandées pour chaque colonne.
    """
    try:
        df = await _lire_upload(file)
        rapport = diagnostiquer(df)
        return JSONResponse(content=_serialiser({"status": "success", "diagnostic": rapport}))
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("nettoyage/diagnostic : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/nettoyage/corriger", tags=["Nettoyage"])
async def nettoyage_corriger(file: UploadFile = File(...)):
    """
    Applique automatiquement les corrections statistiques recommandées :
    - Suppression des doublons
    - Valeurs manquantes : médiane / interpolation / mode selon le taux
    - Valeurs aberrantes : winsorisation ou remplacement par médiane selon l'asymétrie
    Retourne le CSV corrigé + le journal des actions.
    """
    try:
        df = await _lire_upload(file)
        result = corriger_donnees(df)
        df_corrige = result["df_corrige"]
        journal = result["journal"]
        resume = result["resume"]

        base = Path(file.filename).stem
        output_path = os.path.join(OUTPUT_DIR, f"{base}_corrige.csv")
        df_corrige.to_csv(output_path, index=False)

        return JSONResponse(content=_serialiser({
            "status": "success",
            "resume": resume,
            "journal": journal,
            "apercu_corrige": df_corrige.head(10).to_dict(orient="records"),
            "fichier": output_path,
        }))
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("nettoyage/corriger : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/nettoyage/telecharger", tags=["Nettoyage"])
async def nettoyage_telecharger(file: UploadFile = File(...)):
    """
    Corrige le fichier et retourne directement le CSV corrigé en téléchargement.
    """
    try:
        df = await _lire_upload(file)
        result = corriger_donnees(df)
        df_corrige = result["df_corrige"]

        base = Path(file.filename).stem
        output_path = os.path.join(OUTPUT_DIR, f"{base}_corrige.csv")
        df_corrige.to_csv(output_path, index=False)

        return FileResponse(output_path, media_type="text/csv", filename=f"{base}_corrige.csv")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("nettoyage/telecharger : erreur inattendue")
        raise HTTPException(status_code=500, detail=str(exc))



# ---------------------------------------------------------------------------
# Utilitaire interne
# ---------------------------------------------------------------------------

async def _lire_upload(file: UploadFile) -> pd.DataFrame:
    """Lis un UploadFile CSV/Excel et retourne un DataFrame. Centralise la lecture."""
    return await collecter_donnees_fichier(file)


# ---------------------------------------------------------------------------
# Lancement
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True, reload_excludes=["outputs/*", "*.csv", "*.xlsx", "*.html", "*.pdf", "*.png"], log_level="info")
