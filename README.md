# EMSI ChatBot

EMSI ChatBot est un assistant conversationnel pour découvrir les formations et
les informations de l’EMSI. L’application Flutter s’appuie sur une API FastAPI,
une recherche documentaire dans la brochure de l’école et Supabase pour
l’authentification et les données de conversation.

## Fonctionnalités

- Création de compte et connexion avec Supabase.
- Questions-réponses sur les formations et la brochure EMSI, avec réponses
  diffusées progressivement et références aux pages pertinentes.
- Conversations enregistrées, consultables et supprimables.
- Ajout d’une image à une question pour l’analyser par rapport à la brochure.
- Enregistrement d’une question vocale et transcription côté serveur.
- Tableau de bord personnel : consommation de jetons, latences, premier jeton,
  requêtes et taux d’erreur sur les 30 derniers jours.
- Benchmark du moteur de recherche documentaire : hit-rate, MRR, précision,
  rappel, couverture des mots-clés et latence.
- Bot Telegram en option, capable de répondre aux questions, photos et messages
  vocaux.

## Aperçu de l’application

Les captures sont conservées dans [`screenshots/`](screenshots/).

### Accueil et connexion

L’écran d’accueil présente l’assistant et des suggestions de questions. L’écran
d’authentification permet de se connecter et de rejoindre l’application.

| Accueil | Connexion |
| --- | --- |
| ![Accueil EMSI ChatBot : assistant et suggestions de questions](screenshots/accueil.png) | ![Connexion EMSI ChatBot avec e-mail et mot de passe](screenshots/authentification.png) |

### Conversations et analyse d’image

L’interface de discussion affiche les échanges et les conversations récentes.
L’image jointe illustre une question sur une photo et une réponse qui la relie à
la brochure EMSI.

| Discussion sur les filières | Question avec image |
| --- | --- |
| ![Discussion sur les filières EMSI avec les conversations récentes](screenshots/discussion_chatbot_1.png) | ![Analyse d’une image jointe par rapport à la brochure EMSI](screenshots/discussion_insertion_image.png) |

### Suivi et évaluation

Le tableau de bord suit l’usage et les performances de l’assistant. Le benchmark
mesure la qualité de récupération des documents sur un jeu de questions de test ;
ses résultats ne constituent pas une mesure de la qualité de chaque réponse
générée.

| Métriques d’utilisation | Benchmark documentaire |
| --- | --- |
| ![Tableau de bord : consommation de jetons, latences et taux d’erreur](screenshots/dashboard.png) | ![Benchmark : hit-rate, MRR, précision, rappel et couverture](screenshots/bensmark.png) |

### Intégration Telegram

Le dépôt comprend également un bot Telegram séparé du client Flutter. La capture
montre des échanges textuels et vocaux avec le bot.

![Bot Telegram EMSI : questions, réponses et messages vocaux](screenshots/telegram_bot.png)

## Architecture

- **Client** : Flutter (`smart_app_william/`).
- **API** : FastAPI (`backend/`), pour le chat en streaming, la recherche
  documentaire, les conversations et les métriques.
- **Authentification et conversations** : Supabase.
- **Recherche documentaire** : Qdrant et modèles d’embeddings configurés côté
  serveur.
- **Modèle de langage et transcription audio** : services compatibles OpenAI,
  configurés côté backend.
- **Bot Telegram** : processus Python indépendant, facultatif.

## Configuration et lancement

### 1. Configurer les services

Le backend a besoin d’une instance Qdrant contenant les index documentaires de
l’EMSI, ainsi que des identifiants Supabase et du fournisseur de modèle. Utilisez
[`backend/.env.example`](backend/.env.example) comme référence et créez
`backend/.env` avec les valeurs de votre environnement. Ne placez jamais de clé
secrète du backend dans l’application Flutter ou dans le dépôt.

L’application Flutter a besoin de `SUPABASE_URL` et `SUPABASE_ANON_KEY`. Vous
pouvez les fournir dans `smart_app_william/.env` :

```dotenv
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your-supabase-publishable-or-anon-key
```

Ce fichier est référencé comme asset Flutter et doit exister au moment du build.
Il est ignoré par Git : créez-le localement et ne commitez pas vos identifiants.
Pour les builds, les mêmes valeurs peuvent aussi être injectées avec
`--dart-define=SUPABASE_URL=...` et `--dart-define=SUPABASE_ANON_KEY=...`.

### 2. Lancer l’API

Depuis la racine du dépôt, installez les dépendances Python si nécessaire, puis
démarrez l’API :

```powershell
Set-Location D:\Mobile\lab_flutter\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

### 3. Lancer l’application Flutter

Dans un autre terminal :

```powershell
Set-Location D:\Mobile\lab_flutter\smart_app_william
flutter pub get
flutter run -d chrome
```

Pour un appareil Android ou un appareil physique, indiquez une adresse API
accessible depuis cet appareil :

```powershell
flutter run --dart-define=API_BASE_URL=http://<adresse-accessible>:8000
```

Par défaut, le client web utilise `http://127.0.0.1:8000` et l’émulateur Android
utilise `http://10.0.2.2:8000`.
