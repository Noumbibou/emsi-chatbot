# Feuille de route — EMSI ChatBot

> **Document de pilotage unique** : analyse, décisions, phases et suivi du projet.
> On avance **étape par étape** : à chaque phase, je te propose les modifications, tu valides, on coche les cases ici.
>
> Dernière mise à jour : **19 décembre 2026** — **Phases 1 à 5 terminées ; phase 6 en cours** (bot Telegram et messages vocaux).

---

## 1. Analyse de l'existant

### 1.1 Architecture actuelle

```
lab_flutter/
├── backend/              API FastAPI : RAG texte + images + streaming NDJSON
│   ├── main.py           Endpoints /health, /chat, /chat/stream, transcription et route interne Telegram
│   ├── agent/            Agent LangGraph, outils, prompts et mémoire
│   ├── telegram_bot.py   Bot Telegram (polling), messages texte, photos et voix
│   ├── telegram_history.py Historique Telegram isolé par utilisateur (SQLite)
│   ├── config.py         Variables d'environnement
│   ├── ingest_text.py    PDF → chunks → Qdrant (BGE-M3)
│   ├── extract_images.py PDF → images + manifest.json
│   ├── ingest_images.py  images → CLIP + légendes BGE-M3 → Qdrant
│   ├── search_*.py       Outils de debug/calibrage du retrieval
│   └── data/             Brochure-EMSI.pdf, images/, manifest.json
├── smart_app_william/    App Flutter (Material 3, thème vert EMSI)
│   ├── lib/screens/      login, register, home, chat-intro, chat
│   ├── lib/services/     chat_api.dart (streaming), http_client_factory
│   ├── lib/config/       api_config.dart, supabase_config.dart
│   └── lib/models/       chat_models.dart (Source, ImageResult, ChatMessage, ChatChunk)
└── infra/                docker-compose.yml (Qdrant uniquement)
```

### 1.2 Ce qui est déjà fait et fonctionnel

| Brique | État | Détail |
|---|---|---|
| **RAG texte** | ✅ | `BAAI/bge-m3` local (1024 dims, COSINE) → collection Qdrant `emsi_text`. Chunks 800 caractères / overlap 150, `TOP_K=5`. |
| **RAG images** | ✅ | 3 collections : `emsi_images` (CLIP ViT-B-32), `emsi_image_captions` (BGE-M3 sur le texte voisin). Fusion **RRF** (`k=60`), réécriture de requête, seuils calibrés. ≈120 images extraites de la brochure. |
| **Recherche image → image** | ✅ | L'utilisateur envoie une photo : comparaison CLIP, réponse VLM avec garde-fou explicite (« correspondance avec la brochure, pas reconnaissance faciale »). |
| **Streaming** | ✅ | `/chat/stream` en NDJSON : `step`, `sources`, `images`, `token`, `done`, `error`. Consommé par Flutter. |
| **Interface Flutter** | ✅ | Auth Supabase, historique multi-discussions, sources/images, progression agent et enregistrement vocal. |
| **Sécurité de base** | ✅ | Clés dans `.env`, déjà ignorées par Git (`.env`, `.env.*`, `!.env.example`). |

### 1.3 Limites et dette technique identifiées

- **LLM** : génération via Groq/xAI compatible OpenAI ; la transcription audio utilise Groq Whisper par défaut.
- **Mémoire** : Flutter persiste dans Supabase ; Telegram garde un historique SQLite distinct par utilisateur/chat. Les fichiers audio ne sont pas conservés.
- **Prompting dispersé** : `SYSTEM_PROMPT`, `REWRITE_SYSTEM` et les prompts vision sont codés en dur dans `main.py` (≈690 lignes) ; difficile à faire évoluer.
- **API** : authentification, stockage, limites de débit et endpoint interne Telegram authentifié implémentés.
- **Qualité** : l'évaluation RAG est disponible ; suivre les métriques du bot et de la transcription fait partie de la phase 7.
- **Déploiement** : seul Qdrant est dockerisé ; le backend et le bot ne le sont pas.
- **Petits bugs** : doublon `import uuid` dans `ingest_text.py` (lignes 1 et 3), scripts de test qui chargeront les modèles à chaque exécution (normal).
- **Pas de contrat de sortiestable** : si on remplace le générateur, il faut préserver le format NDJSON pour ne pas casser Flutter.

### 1.4 Décision stratégique

1. **On garde les embeddings en local** (`bge-m3` + CLIP) : c'est le cœur du RAG, déjà ingéré dans Qdrant. **Aucune réingestion n'est nécessaire** pour changer de LLM.
2. **Le backend utilise une API compatible OpenAI** (Groq ou xAI selon la configuration) pour génération, réécriture et vision ; Groq Whisper traite les audios.
3. **On finalise le RAG avant de construire l'agent**, puis LangGraph orchestre les outils et la mémoire serveur.
4. **Telegram devient un second client** du même backend, avec sa propre session de conversation.

---

## 2. Architecture cible

```mermaid
flowchart LR
    F[Flutter<br/>Supabase Auth<br/>voix → texte] -->|JSON / NDJSON| API
    T[Telegram Bot<br/>texte · photos · voix] -->|route interne authentifiée| API
    T --> TH[(SQLite<br/>historique Telegram)]
    API[FastAPI<br/>Agent LangGraph<br/>conversations Flutter] -->|chat/completions<br/>streaming| G[API LLM · Groq / xAI]
    API -->|audio/transcriptions| STT[Groq Whisper]
    API -->|recherche vectorielle| Q[(Qdrant<br/>texte · images · légendes)]
    I[Ingestion locale<br/>BGE-M3 + CLIP] --> Q
    F --> S[(Supabase<br/>auth + JWT)]
    API -. vérification JWT .-> S
```

**Principe clé** : un seul agent, deux clients. Les clés LLM, transcription, Supabase service-role et Telegram restent côté backend. Les audios sont transcrits mais ne sont pas archivés.

---

## 3. Configuration et secrets

### 3.1 Backend `backend/.env` (à mettre à jour via `.env.example`)

```dotenv
# Inchangé — vector store et embeddings locaux
QDRANT_URL=http://<ip-ou-localhost>:6333
QDRANT_COLLECTION=emsi_text
IMAGE_COLLECTION=emsi_images
IMAGE_CAPTION_COLLECTION=emsi_image_captions
EMBEDDING_MODEL=BAAI/bge-m3
IMAGE_MODEL=clip-ViT-B-32
TEXT_IMAGE_MODEL=sentence-transformers/clip-ViT-B-32-multilingual-v1
TOP_K=5

# Génération — Groq ou xAI, selon le compte configuré
XAI_API_KEY=...              # clé fournisseur, uniquement backend
GROK_BASE_URL=https://api.groq.com/openai/v1
GROK_MODEL=openai/gpt-oss-120b
GROK_VISION_MODEL=qwen/qwen3.8-27b
GROK_TEMPERATURE=0.2
GROK_MAX_TOKENS=2000

# Auth et persistance Flutter
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
SUPABASE_SERVICE_ROLE_KEY=... # secret backend uniquement

# Transcription audio ; peut réutiliser la clé Groq ou avoir une clé distincte
AUDIO_TRANSCRIPTION_BASE_URL=https://api.groq.com/openai/v1
AUDIO_TRANSCRIPTION_API_KEY=...
AUDIO_TRANSCRIPTION_MODEL=whisper-large-v3-turbo

# Bot Telegram et accès privé bot → backend
TELEGRAM_BOT_TOKEN=...       # secret Telegram
TELEGRAM_INTERNAL_TOKEN=...  # secret aléatoire, 32 caractères minimum
TELEGRAM_BACKEND_URL=http://127.0.0.1:8000
```

> Les valeurs de `.env.example` sont des placeholders. Ne collez jamais de secrets dans Flutter, Git ou la conversation.

### 3.2 Flutter `smart_app_william/.env` + `--dart-define`

```dotenv
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
```
```bash
flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000
```

### 3.3 Règles absolues

- ❌ Jamais de clé LLM, transcription, service-role ou bot dans Flutter ou un fichier versionné.
- ❌ Ne jamais embarquer `TELEGRAM_INTERNAL_TOKEN` dans le client Flutter.
- ✅ `.env.example` ne contient que des **placeholders**.
- ✅ Appliquer un **plafond de dépense** sur le compte xAI et logger les tokens consommés par requête.

---

## 4. Phases de travail

Légende : ⬜ à faire · 🔄 en cours · ✅ terminé

### ✅ Phase 1 — Finaliser et figer le RAG actuel

*Objectif : rendre le RAG mesurable avant de toucher au générateur.*

- [x] Documentation du pipeline et des seuils figés (table ci-dessous).
- [x] Création de `backend/eval/questions.json` : **5 questions** ancrées dans la brochure (pages + mots-clés attendus).
- [x] Création de `backend/eval/run_eval.py` : *hit-rate*, MRR, précision/rappel des pages, couverture des mots-clés, latence. **100 % local, aucune clé requise.**
- [x] Correction du doublon `import uuid` dans `backend/ingest_text.py`.
- [x] CORS configurable (`CORS_ORIGINS`) et timeout explicite Qdrant (`QDRANT_TIMEOUT`) dans `config.py` / `main.py` / `.env.example`.
- [x] Script `backend/eval/snapshot_qdrant.py` exécuté : 3 snapshots créés (manifest `backend/eval/snapshots/20261214-194258.json`).
- [x] **Diagnostic de la question q1** : la page 9 ne contient jamais le mot « filière » (elle parle de « Diplôme d'ingénieur d'État / Génie Civil / Génie Financier… »). Ni BGE-M3 ni BM25 ne la trouvaient (rang 53 en dense).
- [x] Correctif retenu : `backend/synonyms.json` + `backend/synonyms.py` — expansion métier **configurable** de la requête (« filières » → noms réels des 6 filières), appliquée dans `main.py::run_retrieval` et dans l'éval. Sans LLM, sans réingestion.
- [x] **Critère de sortie atteint** : **5/5 questions**, `hit_rate=1.0`, `mrr=0.767`, couverture mots-clés 1.0, latence moyenne 605 ms. Collections snapshotées avant migration.

> Note : Qdrant (Docker dans WSL) est en réalité joignable depuis Windows via `localhost:6333` ; le premier test avait échoué avec le Python global (sans dépendances). Les commandes s'exécutent avec `backend\.venv\Scripts\python.exe` (venv Windows complet).

**Seuils à figer (état actuel, `main.py`)** :

| Constante | Valeur | Rôle |
|---|---|---|
| `TOP_K` | 5 | chunks texte remontés |
| `IMAGE_TOP_K` | 4 | images max (demande au pluriel) |
| `IMAGE_MIN_SCORE` | 0.22 | seuil texte → image (CLIP) |
| `CLIP_ONLY_MIN_SCORE` | 0.27 | image sans appui de légende |
| `CAPTION_MIN_SCORE` | 0.45 | seuil texte → légende (BGE-M3) |
| `CAPTION_STRONG` / `CAPTION_MARGIN` | 0.55 / 0.02 | légende nette, gardée seule |
| `IMAGE_MATCH_STRONG` | 0.90 | correspondance image → image (upload) |
| `RRF_K` | 60 | fusion CLIP + légendes |
| `MAX_HISTORY_MESSAGES` / `MAX_HISTORY_CHARS` | 4 / 400 | historique envoyé au modèle |
| `QUERY_REWRITE` | True | réécriture des questions de suivi |

**Résultat de l'éval (14/12/2026)** : 5/5 — q1 page 9 ✅, q2 page 10 ✅, q3 page 4 ✅, q4 page 22 ✅, q5 page 35 ✅. Commande de reproduction : `backend\.venv\Scripts\python.exe backend\eval\run_eval.py --strict` (comparaison sans expansion : `--no-expand` → 4/5).

---

### ✅ Phase 2 — Migration Ollama → LLM cloud (Groq / xAI)

*Objectif : même contrat HTTP, même NDJSON, génération cloud. Le fournisseur est détecté automatiquement depuis la clé (`gsk_` = Groq, sinon xAI). Clé uniquement côté backend.*

- [x] `requirements.txt` : `openai` + `httpx` ajoutés, `ollama` retiré.
- [x] `config.py` : `XAI_API_KEY`, `LLM_PROVIDER` (auto-détecté), `GROK_BASE_URL`, `GROK_MODEL`, `GROK_VISION_MODEL`, `GROK_TEMPERATURE`, `GROK_MAX_TOKENS` (2000 pour laisser place au reasoning des modèles gpt-oss), `GROK_REWRITE`.
- [x] Nouveau `backend/llm.py` : client OpenAI-compatible, `chat_once` / `chat_stream` / `vision_once`, logging des tokens.
- [x] `main.py` : plus aucune référence à Ollama. `chat()` / `chat_stream()` utilisent `llm.py` et émettent les **mêmes** événements NDJSON. Vision via `image_url` (data URI).
- [x] `synonyms.json` + `synonyms.py` : expansion métier de la requête (comble le manque de mot « filière » p.9).
- [x] **Test `/chat` (non-stream)** : OK — réponse correcte avec sources (5 filières + page 9 trouvée).
- [x] **Bug streaming identifié et corrigé** : l'endpoint FastAPI `chat_stream` écrasait l'import `llm.chat_stream` (même nom). L'import est renommé en `llm_chat_stream` / `llm_chat_once` / `llm_vision_once`.
- [x] **Test `/chat/stream` (streaming)** : validé sur le serveur.
- [x] **Test suivi** (« et lui ? ») et upload photo.
- [x] **Critère de sortie** : aucune régression fonctionnelle, latence et coût par requête mesurés.

> Clé détectée : `gsk_...` → fournisseur **Groq** (`https://api.groq.com/openai/v1`). Modèles disponibles pour ce compte : `openai/gpt-oss-120b` (texte, reasoning), `qwen/qwen3.8-27b` (texte+vision). Les modèles xAI (`grok-4-fast`…) resteraient disponibles si la clé changeait.

---

### ✅ Phase 3 — Agent LangGraph

*Objectif : passer d'un pipeline figé à un agent qui choisit ses outils et mémorise la conversation.*

- [x] Décision : utiliser **LangGraph** pour l'orchestration, avec `langchain-core` et `langchain-openai` pour les outils et le modèle compatible OpenAI. Ne pas utiliser `AgentExecutor` ni `ConversationBufferWindowMemory`.
- [x] `requirements.txt` : `langgraph`, `langchain-openai`, `langchain-core`.
- [x] Créer `backend/agent/` :
  - `tools.py` : `search_brochure`, `search_images_by_text`, `search_images_by_caption`, `match_uploaded_image` (wrappers des fonctions actuelles).
  - `prompts.py` : prompts de l'agent et de vision hors de `main.py`.
  - Historique applicatif persisté dans Supabase ; les 6 derniers échanges sont rechargés dans le graphe pour maintenir le contexte après redémarrage.
  - `graph.py` : graphe d'agent avec *tool-calling* Groq et branchement conditionnel des outils.
- [x] Étendre `ChatRequest` : `session_id: str | None` ; garder `history` pour compatibilité avec les clients actuels.
- [x] Nouveaux événements NDJSON : `step` (outil et statut) et `transcript`, en plus de `sources`, `images`, `token`, `done`, `error`.
- [x] Streaming via `astream_events()` avec adaptateur NDJSON.
- [x] En cas d'erreur d'outil, renvoyer les éléments déjà récupérés et un événement `error` explicite.
- [x] Tests sans appel réseau : cycle multi-outils, mémoire isolée entre sessions sur 3 tours, adaptation NDJSON.
- [x] **Validation réelle** : question texte, question combinant brochure + images et 3 tours avec le même `session_id` contre Groq et Qdrant.

> Flutter transmet maintenant le `session_id` de la conversation côté serveur. Le backend recharge les derniers échanges depuis Supabase à chaque requête ; la validation réelle avec Groq/Qdrant est terminée.

---

### ✅ Phase 4 — Authentification et persistance backend

- [x] Vérifier le jeton Supabase sur les routes chat et conversations via Auth Supabase.
- [x] Ajouter les tables `conversations` / `chat_messages`, politiques RLS et index dans `backend/migrations/001_chat_history.sql`.
- [x] Ajouter les routes authentifiées pour créer, lister, charger et supprimer les conversations.
- [x] Persister messages, sources et résultats d'image ; recharger jusqu'à 6 échanges pour le contexte de l'agent.
- [x] CORS configurable et refus du wildcard lorsque `APP_ENV=production`.
- [x] Limiter le chat à 30 requêtes/minute par adresse IP, l'image encodée à 14 Mo et l'audio à 10 Mo.
- [x] `/health` expose l'état de configuration auth/persistance sans divulguer de secrets.
- [x] Appliquer la migration SQL dans Supabase et renseigner les variables `SUPABASE_*` dans `backend/.env`.
- [x] Valider les accès avec deux comptes distincts et les requêtes réelles Flutter.
- [x] Docker et durcissement du déploiement reportés (aucun déploiement prévu maintenant).

---

### ✅ Phase 5 — Flutter s'adapte à l'agent

- [x] Créer des conversations via le backend, liées au compte Supabase ; chaque discussion a un `session_id` distinct.
- [x] `chat_api.dart` : décoder les événements NDJSON `step`.
- [x] `chat_models.dart` : ajouter les données d'étape à `ChatChunk`.
- [x] `chat_page.dart` : afficher la progression des outils de recherche et d'analyse d'image.
- [x] Historique latéral sur grand écran, tiroir sur mobile, création, sélection et suppression de discussions.
- [x] Charger les anciens messages et leurs sources/images depuis le serveur ; le contexte client n'est plus renvoyé au backend.
- [ ] Option reportée : archiver les fichiers des images téléversées (seule leur présence est indiquée dans l'historique).
- [ ] Option reportée : TTS de la réponse finale (le package `flutter_tts` est déjà présent).
- [x] Tests automatisés : `flutter analyze` et `flutter test`, dont navigation historique desktop/mobile.
- [x] Test réel Web / émulateur / appareil physique après configuration de Supabase et exécution de la migration.
- [x] **Critère de sortie** : streaming fluide, sources/images affichés, mémoire serveur effective.

---

### 🔄 Phase 6 — Client Telegram et messages vocaux

- [x] Bot `backend/telegram_bot.py` avec `python-telegram-bot`, polling et commandes `/start`, `/help`, `/new`.
- [x] Historique Telegram persistant dans SQLite, distinct de Supabase et isolé par utilisateur/chat.
- [x] Questions texte et photos routées vers le même agent via une route interne protégée par secret.
- [x] Audio entrant Telegram (messages vocaux et fichiers courants) transcrit puis traité comme une question écrite.
- [x] Flutter : enregistrement microphone multiplateforme et affichage de la transcription dans le fil de discussion.
- [x] Transcription via endpoint OpenAI-compatible (Groq Whisper par défaut) ; seul le texte transcrit est conservé.
- [x] Réponses NDJSON avec progression, sources et images dans Telegram ; édition limitée aux intervalles supportés.
- [x] Limite audio 10 Mo et refus des commandes dans les groupes pour préserver la confidentialité.
- [x] Tests automatisés du flux audio, de l’authentification interne et de l’isolation/persistance SQLite.
- [ ] Configurer `TELEGRAM_BOT_TOKEN`, un secret interne aléatoire (32 caractères minimum) et les paramètres de transcription dans `backend/.env`.
- [ ] Essai réel du bot en polling : texte, photo, note vocale, `/new`, puis redémarrage pour vérifier la persistance.
- [ ] Essai réel Flutter Web et appareil avec autorisation micro ; vérifier la transcription Groq et le streaming de réponse.
- [ ] Build/test Windows desktop après activation du Mode développeur Windows (requis par les liens symboliques des plugins Flutter).
- [ ] Webhook/TLS et exécution Docker reportés jusqu’au déploiement.
- [ ] **Critère de sortie** : la même question texte ou vocale donne une réponse cohérente et les mêmes sources dans Flutter et Telegram.

> Sur Linux, le plugin `record` nécessite aussi `parecord`, `pactl` et `ffmpeg`. Le navigateur doit être sur localhost ou HTTPS et l'utilisateur doit autoriser le microphone.

---

### ⬜ Phase 7 — Recette, coûts et évolution

- [ ] Rejouer `backend/eval/run_eval.py` sur l'agent et comparer avant/après.
- [ ] Tableau de bord simple : tokens Grok in/out, latence p50/p95, taux d'erreur.
- [ ] Ajout de nouvelles sources (FAQ, fiches formations) via les scripts d'ingestion existants.
- [ ] README racine : démarrage complet (Qdrant → ingestion → API → Flutter → Telegram).

---

## 5. Journal de décisions

| Date | Décision | Raison |
|---|---|---|
| 2026-12-14 | Remplacer Ollama par l'API Grok | Qualité de rédaction, latence, plus de RAM locale pour le LLM |
| 2026-12-14 | Conserver BGE-M3 + CLIP en local | Embeddings déjà ingérés, gratuits, privés → zéro réingestion |
| 2026-12-14 | Finaliser le RAG avant l'agent | Besoin d'une base mesurable avant d'ajouter de la complexité |
| 2026-12-14 | Agent LangGraph avec mémoire par `session_id` | Nécessaire pour partager une conversation entre Flutter et Telegram |
| 2026-12-14 | LangGraph plutôt que `AgentExecutor` | Le graphe explicite l'appel d'outils, le routage conditionnel et l'état de conversation par session |
| 2026-12-14 | Telegram comme second client, pas un second backend | Une seule source de vérité pour les réponses |

---

## 6. Risques et points d'attention

1. **Coût** : un tour d'agent peut appeler plusieurs outils et modèles ; limiter les cycles (récursion) et surveiller les tokens Groq/xAI.
2. **Noms de modèles** : très évolutifs chez xAI → toujours via variables d'environnement, à confirmer en console.
3. **Vision** : Grok attend un format `image_url` (data URI) différent du format Ollama ; garder le chemin « pas de correspondance » sans appel VLM.
4. **Contexte de conversation** : le backend est la source de vérité ; Flutter ne renvoie pas d'historique libre dans les requêtes de chat.
5. **Comparabilité** : ne pas modifier les seuils RAG en même temps que le générateur, sinon impossible d'attribuer une régression.
6. **Sécurité** : la clé Grok ne doit jamais transiter par le mobile ou le bot ; seul le backend l'utilise.
7. **Cohérence du contrat** : tout changement du format NDJSON doit être répercuté dans `chat_api.dart` **et** dans le bot Telegram.
8. **Audio et confidentialité** : les audios sont envoyés au fournisseur de transcription configuré ; seuls les transcriptions textuelles sont conservées dans l'historique.
9. **Bot Telegram** : l'endpoint interne est protégé par `TELEGRAM_INTERNAL_TOKEN` ; ne jamais l'exposer au mobile ni le publier.

---

## 7. Commandes utiles

```bash
# Infrastructure (depuis WSL, là où tourne Docker)
docker compose -f infra/docker-compose.yml up -d

# Ingestion (une seule fois, ou après ajout de documents)
cd backend
python extract_images.py
python ingest_text.py
python ingest_images.py

# Évaluation du RAG (phase 1) — 100 % local, sans clé API
# Depuis Windows : utiliser le venv  backend\.venv\Scripts\python.exe
# Depuis WSL     : python3 (après activation du venv correspondant)
python eval/run_eval.py --strict
python eval/run_eval.py --no-expand      # référence avant expansion métier
python eval/snapshot_qdrant.py

# API
# Exécuter une fois backend/migrations/001_chat_history.sql dans Supabase > SQL Editor.
# Configurer les trois variables SUPABASE_* dans backend/.env ; la service role key reste backend-only.
uvicorn main:app --reload --port 8000

# Bot Telegram (depuis backend ; polling pour le développement)
# Configurer TELEGRAM_BOT_TOKEN, TELEGRAM_INTERNAL_TOKEN et AUDIO_TRANSCRIPTION_* dans .env.
python -m telegram_bot

# Flutter
flutter run -d edge --dart-define=API_BASE_URL=http://127.0.0.1:8000

# Vérification rapide
curl http://localhost:8000/health
# Les routes /chat et /conversations exigent Authorization: Bearer <jeton Supabase>.
```

---

## 8. Suivi d'avancement

| Phase | Statut | Date | Note |
|---|---|---|---|
| 1. Figer le RAG | ✅ Terminé | 14/12/2026 | 5/5 questions, snapshots créés, expansion métier ajoutée |
| 2. Migration Grok | ✅ Terminé | 19/12/2026 | Streaming, suivi et photo validés ; latence/coût mesurés |
| 3. Agent LangGraph | ✅ Terminé | 19/12/2026 | Outils, mémoire serveur et validation réelle Groq/Qdrant |
| 4. Backend auth/persistance | ✅ Terminé | 19/12/2026 | Migration appliquée ; accès vérifiés avec deux comptes ; déploiement reporté |
| 5. Flutter | ✅ Terminé | 19/12/2026 | Historique, streaming et recette réelle validés |
| 6. Telegram + audio | 🔄 En cours | 19/12/2026 | Bot, historique séparé et transcription ajoutés ; clés et essais réels restants |
| 7. Recette | ⬜ À faire | — | Éval + coûts + README |

> **Prochaine action** : configurer localement les clés Telegram/transcription, lancer le bot en polling et vérifier les notes vocales dans Telegram et Flutter.
