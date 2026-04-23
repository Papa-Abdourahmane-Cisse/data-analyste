"""
collecte.py — Module de collecte de données
Supporte : fichiers CSV/Excel uploadés et APIs externes (JSON/CSV).
"""
import io
import logging
import requests
import pandas as pd
from fastapi import UploadFile, HTTPException

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Collecte depuis un fichier uploadé (FastAPI UploadFile)
# ---------------------------------------------------------------------------

ENCODINGS = ["utf-8", "latin-1", "utf-8-sig"]
SEPARATEURS = [",", ";", "\t", "|"]
SUPPORTED_EXTENSIONS = {".csv", ".xls", ".xlsx", ".dta", ".sav", ".parquet", ".json"}


async def collecter_donnees_fichier(file: UploadFile) -> pd.DataFrame:
    """
    Lit un fichier CSV ou Excel uploadé et retourne un DataFrame.

    Args:
        file: Objet UploadFile provenant de FastAPI.

    Returns:
        pd.DataFrame contenant les données du fichier.

    Raises:
        HTTPException 400 si le format n'est pas supporté.
        HTTPException 500 si la lecture échoue.
    """
    filename = file.filename or ""
    ext = _get_extension(filename)

    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Format non supporté : '{ext}'. Formats acceptés : {', '.join(SUPPORTED_EXTENSIONS)}."
        )

    try:
        contents = await file.read()
        await file.seek(0)  # Réinitialise le curseur pour une éventuelle réutilisation

        if ext == ".csv":
            return _lire_csv(contents, filename)
        elif ext in (".xls", ".xlsx"):
            return pd.read_excel(io.BytesIO(contents))
        elif ext == ".dta":
            return _lire_dta(contents)
        elif ext == ".sav":
            return _lire_sav(contents)
        elif ext == ".parquet":
            return pd.read_parquet(io.BytesIO(contents))
        elif ext == ".json":
            import json as _json
            data = _json.loads(contents.decode("utf-8"))
            if isinstance(data, list):
                return pd.DataFrame(data)
            return pd.json_normalize(data)
        else:
            raise HTTPException(status_code=400, detail=f"Format non géré : {ext}")

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Erreur lecture fichier '%s' : %s", filename, exc)
        raise HTTPException(status_code=500, detail=f"Erreur lors de la lecture du fichier : {exc}")


def _lire_csv(contents: bytes, filename: str) -> pd.DataFrame:
    """Lit un CSV : corrige entete mal forme, detecte encodage et separateur."""
    for encoding in ENCODINGS:
        try:
            texte = contents.decode(encoding)
        except UnicodeDecodeError:
            continue

        texte = _corriger_entete(texte)
        separateur = _detecter_separateur(texte, SEPARATEURS)
        logger.info("Fichier %s - encodage: %s | sep: %r", filename, encoding, separateur)

        try:
            df = pd.read_csv(io.StringIO(texte), sep=separateur, engine="python")
            if df.shape[1] >= 2:
                return df
            for sep in SEPARATEURS:
                if sep == separateur:
                    continue
                try:
                    df2 = pd.read_csv(io.StringIO(texte), sep=sep, engine="python")
                    if df2.shape[1] >= 2:
                        return df2
                except Exception:
                    continue
            df3 = pd.read_csv(io.StringIO(texte), sep=None, engine="python")
            if df3.shape[1] >= 2:
                return df3
            return df
        except Exception as exc:
            logger.warning("Lecture CSV echouee avec sep=%r : %s", separateur, exc)
            continue

    raise HTTPException(
        status_code=500,
        detail="Impossible de lire {}. Encodages testes : {}.".format(filename, ENCODINGS)
    )



def _lire_dta(contents: bytes) -> pd.DataFrame:
    """
    Lit un fichier Stata .dta avec gestion des cas problématiques :
    - Labels de valeurs dupliqués (convert_categoricals=False)
    - Colonnes avec caractères spéciaux
    - Formats Stata anciens
    """
    buf = io.BytesIO(contents)

    # Tentative 1 : lecture standard
    try:
        df = pd.read_stata(buf)
        logger.info("Fichier .dta lu (standard) — %d x %d", df.shape[0], df.shape[1])
        return df
    except Exception as e1:
        logger.warning("Lecture .dta standard échouée : %s", e1)

    # Tentative 2 : sans conversion des catégories (labels dupliqués)
    try:
        buf.seek(0)
        df = pd.read_stata(buf, convert_categoricals=False)
        logger.info("Fichier .dta lu (sans catégories) — %d x %d", df.shape[0], df.shape[1])
        return df
    except Exception as e2:
        logger.warning("Lecture .dta sans catégories échouée : %s", e2)

    # Tentative 3 : via StataReader bas niveau (maximum compatibilité)
    try:
        buf.seek(0)
        reader = pd.io.stata.StataReader(buf, convert_categoricals=False)
        df = reader.read()
        logger.info("Fichier .dta lu (StataReader) — %d x %d", df.shape[0], df.shape[1])
        return df
    except Exception as e3:
        raise HTTPException(
            status_code=500,
            detail=f"Impossible de lire le fichier .dta après 3 tentatives. Dernière erreur : {e3}"
        )


def _lire_sav(contents: bytes) -> pd.DataFrame:
    """
    Lit un fichier SPSS .sav.
    Essaie pyreadstat en priorité, puis savReaderWriter en fallback.
    """
    # Méthode 1 : pyreadstat (recommandé)
    try:
        import pyreadstat
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".sav", delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
        try:
            df, meta = pyreadstat.read_sav(tmp_path)
            logger.info("Fichier .sav lu via pyreadstat — %d lignes x %d colonnes", df.shape[0], df.shape[1])
            return df
        finally:
            os.unlink(tmp_path)
    except ImportError:
        logger.warning("pyreadstat non installé — tentative avec savReaderWriter")

    # Méthode 2 : savReaderWriter
    try:
        import savReaderWriter
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".sav", delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
        try:
            with savReaderWriter.SavReader(tmp_path) as reader:
                data = list(reader)
                cols = [c.decode() if isinstance(c, bytes) else c for c in reader.header]
                df = pd.DataFrame(data, columns=cols)
            logger.info("Fichier .sav lu via savReaderWriter — %d lignes x %d colonnes", df.shape[0], df.shape[1])
            return df
        finally:
            os.unlink(tmp_path)
    except ImportError:
        pass

    raise HTTPException(
        status_code=500,
        detail=(
            "Impossible de lire le fichier .sav. "
            "Installez pyreadstat : pip install pyreadstat"
        )
    )


def _corriger_entete(texte: str) -> str:
    """Corrige entete CSV globalement mis entre guillemets doubles.
    Entree : annee,\"pib_milliards\",\"pop\"
    Sortie : annee,pib_milliards,pop
    """
    lignes = texte.splitlines()
    if not lignes:
        return texte
    premiere = lignes[0].strip()
    if premiere.startswith('"') and premiere.endswith('"') and '""'  in premiere:
        entete_corrige = premiere[1:-1].replace('""', '')
        logger.info("En-tete corrige : %r", entete_corrige[:80])
        lignes[0] = entete_corrige
        return "\n".join(lignes)
    return texte


def _detecter_separateur(texte: str, separateurs: list[str]) -> str:
    """
    Détecte le séparateur dominant en comptant les occurrences
    sur les premières lignes du fichier.
    """
    import csv
    try:
        dialect = csv.Sniffer().sniff(texte[:2048], delimiters="".join(separateurs))
        return dialect.delimiter
    except csv.Error:
        # Fallback : compter manuellement sur la première ligne
        premiere_ligne = texte.split("\n")[0]
        comptages = {sep: premiere_ligne.count(sep) for sep in separateurs}
        return max(comptages, key=comptages.get)


# ---------------------------------------------------------------------------
# Collecte depuis une API externe
# ---------------------------------------------------------------------------

def collecter_donnees_api(url: str, params: dict | None = None, headers: dict | None = None) -> pd.DataFrame:
    """
    Récupère des données depuis une API externe (JSON ou CSV) et retourne un DataFrame.

    Args:
        url:     URL de l'API cible.
        params:  Paramètres de requête (query string).
        headers: En-têtes HTTP additionnels (ex : Authorization).

    Returns:
        pd.DataFrame contenant les données reçues.

    Raises:
        HTTPException 400 si le format de réponse n'est pas supportable.
        HTTPException 502 si l'API externe est injoignable ou retourne une erreur.
    """
    try:
        response = requests.get(url, params=params or {}, headers=headers or {}, timeout=30)
        response.raise_for_status()
    except requests.exceptions.Timeout:
        raise HTTPException(status_code=502, detail=f"Timeout lors de la requête vers : {url}")
    except requests.exceptions.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Erreur réseau : {exc}")

    content_type = response.headers.get("Content-Type", "")

    try:
        if "json" in content_type:
            data = response.json()
            # Supporte une liste de dicts, un dict avec clé "data"/"results", etc.
            if isinstance(data, list):
                return pd.DataFrame(data)
            if isinstance(data, dict):
                for key in ("data", "results", "items", "records"):
                    if key in data and isinstance(data[key], list):
                        return pd.DataFrame(data[key])
                return pd.DataFrame([data])
        elif "csv" in content_type or url.lower().endswith(".csv"):
            return pd.read_csv(io.StringIO(response.text))
    except Exception as exc:
        logger.error("Parsing API response failed : %s", exc)
        raise HTTPException(status_code=500, detail=f"Impossible de parser la réponse de l'API : {exc}")

    raise HTTPException(
        status_code=400,
        detail=f"Format de réponse non supporté (Content-Type : '{content_type}'). Attendu : JSON ou CSV."
    )


# ---------------------------------------------------------------------------
# Utilitaire
# ---------------------------------------------------------------------------

def _get_extension(filename: str) -> str:
    """Retourne l'extension en minuscule, point inclus. Ex : '.csv'"""
    dot_index = filename.rfind(".")
    return filename[dot_index:].lower() if dot_index != -1 else ""
