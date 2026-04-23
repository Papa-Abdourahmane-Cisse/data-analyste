# Guide Déploiement & Commercialisation
## Pipeline Data Analyste — API FastAPI

---

## PARTIE 1 — DÉPLOIEMENT

### Option 1 : Railway (recommandé — le plus simple)

**Coût :** Gratuit jusqu'à 500h/mois, puis ~5$/mois

**Étapes :**

1. Créer un compte sur https://railway.app
2. Pousser votre code sur GitHub :
   ```bash
   git init
   git add .
   git commit -m "Pipeline Data Analyste v2"
   git remote add origin https://github.com/VOTRE_USERNAME/data-analyste.git
   git push -u origin main
   ```
3. Sur Railway : New Project → Deploy from GitHub → Sélectionner votre repo
4. Railway détecte automatiquement le Dockerfile et déploie
5. Votre API est accessible sur : `https://data-analyste-xxx.railway.app`

---

### Option 2 : Render (gratuit avec limitations)

**Coût :** Gratuit (mise en veille après 15min d'inactivité), 7$/mois pour actif permanent

**Étapes :**

1. Compte sur https://render.com
2. New → Web Service → Connecter GitHub
3. Le fichier `render.yaml` est détecté automatiquement
4. Déploiement en ~5 minutes

---

### Option 3 : VPS OVH/DigitalOcean (production sérieuse)

**Coût :** ~6$/mois (DigitalOcean Droplet 1GB) ou ~3.5€/mois (OVH VPS)
**Avantage :** Contrôle total, pas de mise en veille, données privées

```bash
# Sur votre VPS Ubuntu
sudo apt update && sudo apt install docker.io docker-compose -y

# Cloner le projet
git clone https://github.com/VOTRE_USERNAME/data-analyste.git
cd data-analyste

# Lancer
docker build -t data-analyste .
docker run -d -p 8000:8000 --name api data-analyste

# Nginx en reverse proxy (accès via domaine)
sudo apt install nginx -y
# Configurer /etc/nginx/sites-available/data-analyste
```

---

### Option 4 : Hébergement local Sénégal (pour clients locaux)

Si vous ciblez des entreprises à Dakar sans accès cloud fiable :

1. **PC dédié** avec Windows Server ou Ubuntu
2. Exposer via **ngrok** pour des démos :
   ```bash
   ngrok http 8000
   # Donne une URL publique temporaire : https://xxx.ngrok.io
   ```
3. Pour une installation permanente chez un client : livrer avec Docker

---

### Mettre à jour l'URL de l'API dans dashboard.html

Remplacer la ligne :
```javascript
const API = 'http://localhost:8000';
```
Par :
```javascript
const API = 'https://VOTRE-URL.railway.app';
```

---

## PARTIE 2 — COMMERCIALISATION

### Positionnement

**Votre produit :** Un pipeline d'analyse de données clés en main pour les entreprises
et institutions qui travaillent avec des données sans avoir d'équipe data interne.

**Votre cible prioritaire en Afrique de l'Ouest :**

| Segment | Cas d'usage | Budget estimé |
|---|---|---|
| ONGs & projets humanitaires | Analyse enquêtes terrain (.dta SPSS/Stata) | 500–2 000$/projet |
| Banques & microfinance | Analyse portefeuille, risque, KPIs | 1 000–5 000$/projet |
| Instituts de statistiques (ANSD, BCEAO) | Traitement grandes enquêtes | 2 000–10 000$/projet |
| Cabinets de conseil | Outil interne ou revendu | 500–3 000$/licence |
| Universités & centres de recherche | Traitement données recherche | 200–1 000$/an |
| PMEs exportatrices | Analyse prix, marchés, logistique | 300–1 500$/projet |

---

### Modèles de revenus possibles

#### Modèle 1 : SaaS (Software as a Service) — abonnement mensuel

Créer des niveaux d'accès via une clé API :

```
Plan Gratuit   : 5 fichiers/mois, max 10 000 lignes, sans rapport PDF
Plan Pro       : 50 fichiers/mois, max 500 000 lignes, rapport PDF → 29$/mois
Plan Business  : Illimité, support prioritaire, intégration custom → 99$/mois
Plan Entreprise: Déploiement privé, formation, SLA → sur devis (500$+/mois)
```

**Comment ajouter des clés API à votre FastAPI :**
```python
# Dans api.py — ajouter ce middleware simple
from fastapi import Security, HTTPException
from fastapi.security.api_key import APIKeyHeader

API_KEY_HEADER = APIKeyHeader(name="X-API-Key")
VALID_KEYS = {"key_gratuit_xxx": "free", "key_pro_yyy": "pro"}

async def verifier_cle(api_key: str = Security(API_KEY_HEADER)):
    if api_key not in VALID_KEYS:
        raise HTTPException(status_code=403, detail="Clé API invalide")
    return VALID_KEYS[api_key]
```

---

#### Modèle 2 : Prestation de service — paiement par projet

Le plus adapté pour démarrer au Sénégal :

1. Client vous envoie ses données
2. Vous livrez : rapport PDF + fichier corrigé + visualisations
3. Prix selon volume et complexité : **50 000 à 500 000 FCFA par mission**

**Ce que vous vendez concrètement :**
- Nettoyage et correction de base de données
- Rapport d'analyse exploratoire complet (PDF)
- Tableaux de bord interactifs (HTML Plotly)
- Formation courte à l'outil (demi-journée)

---

#### Modèle 3 : Licence logicielle pour institutions

Pour les ONGs, instituts de stat, banques :

- Déploiement sur leur serveur interne
- Formation de 1–2 jours pour les équipes
- Maintenance annuelle
- **Prix : 500 000 à 3 000 000 FCFA selon taille**

---

### Plan d'action 90 jours

#### Mois 1 — Préparer et valider

- [ ] Déployer sur Railway (gratuit, 30 minutes)
- [ ] Créer une page de présentation simple (1 page HTML)
- [ ] Tester avec 3 clients "pilotes" gratuitement en échange de feedback
- [ ] Cibles pilotes : un laboratoire universitaire, une ONG locale, un cabinet

#### Mois 2 — Premiers revenus

- [ ] Proposer à l'ANSD (Agence Nationale Statistique et Démographie)
- [ ] Contacter les projets financés par la Banque Mondiale à Dakar
- [ ] Proposer une démonstration aux cabinets d'audit (Deloitte, KPMG Dakar)
- [ ] Prix d'entrée : 100 000 FCFA/rapport pour démarrer

#### Mois 3 — Structurer

- [ ] Créer une page web professionnelle avec tarifs
- [ ] Automatiser la facturation (Stripe ou Wave pour l'Afrique)
- [ ] Développer 2–3 cas clients concrets avec résultats chiffrés

---

### Différenciateurs à mettre en avant

1. **Support des formats africains** : Stata .dta (enquêtes MICS, DHS), SPSS .sav
2. **Interface en français** : rare dans les outils data
3. **Correction automatique avec justification** : pédagogique pour les équipes
4. **Déploiement local possible** : pour les institutions sensibles aux données

---

### Ressources pour aller plus loin

- **Paiements Afrique :** Wave, Orange Money API, CinetPay
- **Hébergement pas cher :** Railway, Render, OVH (datacenter France/Sénégal)
- **Fonds et accélérateurs Dakar :** CTIC Dakar, Jokkolabs, Dakar Impact Hub
- **Clients institutionnels :** ANSD, BCEAO, APIX, projets Banque Mondiale
- **Mise en relation :** LinkedIn Sales Navigator ciblé sur "data analyst Dakar"
