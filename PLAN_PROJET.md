# Feuille de route — EMSI ChatBot

> **Document de pilotage unique** : analyse, décisions, phases et suivi du projet.
> On avance **étape par étape** : à chaque phase, je te propose les modifications, tu valides, on coche les cases ici.
>
> Dernière mise à jour : **14 décembre 2026** — **Phase 1 en cours** (code prêt, évaluation à lancer depuis WSL).

---

## 1. Analyse de l'existant

### 1.1 Architecture actuelle

```
lab_flutter/
├── backend/              API FastAPI : RAG texte + images + streaming NDJSON
│   ├── main.py           Endpoints /health, /chat, /chat/stream (≈690 lignes)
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
| **Streaming** | ✅ | `/chat/stream` en NDJSON : `sources`, `images`, `token`, `done`, `error`. Déjà consommé par Flutter. |
| **Interface Flutter** | ✅ | Auth Supabase (e-mail/mot de passe), home, écran d'accueil vocal (TTS), chat avec streaming, sources, images et pièce jointe. |
| **Sécurité de base** | ✅ | Clés dans `.env`, déjà ignorées par Git (`.env`, `.env.*`, `!.env.example`). |

### 1.3 Limites et dette technique identifiées

- **LLM local (Ollama)** : `gemma3:4b` / `qwen2.5:3b` → RAM, latence, qualité de rédaction limitée ; le même `LLM_MODEL` est utilisé comme modèle de vision, ce qui est discutable.
- **Mémoire** : l'historique est envoyé par Flutter (6 derniers messages) et tronqué côté serveur à 4 messages / 400 caractères. **Aucune mémoire serveur**, donc pas de session partageable avec Telegram.
- **Prompting dispersé** : `SYSTEM_PROMPT`, `REWRITE_SYSTEM` et les prompts vision sont codés en dur dans `main.py` (≈690 lignes) ; difficile à faire évoluer.
- **API non protégée** : CORS `*` (dev uniquement), pas de vérification du token Supabase côté backend, pas de rate limiting.
- **Qualité non mesurée** : aucun jeu de test, aucun score de retrieval, ajustement des seuils « à la main ».
- **Déploiement** : seul Qdrant est dockerisé ; le backend et le bot ne le sont pas.
- **Petits bugs** : doublon `import uuid` dans `ingest_text.py` (lignes 1 et 3), scripts de test qui chargeront les modèles à chaque exécution (normal).
- **Pas de contrat de sortiestable** : si on remplace le générateur, il faut préserver le format NDJSON pour ne pas casser Flutter.

### 1.4 Décision stratégique

1. **On garde les embeddings en local** (`bge-m3` + CLIP) : c'est le cœur du RAG, déjà ingéré dans Qdrant. **Aucune réingestion n'est nécessaire** pour changer de LLM.
2. **On remplace Ollama par l'API Grok (xAI)** pour trois usages : génération des réponses, réécriture des questions de suivi, description d'image (vision).
3. **On finalise le RAG avant de construire l'agent** (ordre demandé), puis on introduit **LangChain** avec outils + mémoire serveur.
4. **Telegram devient un second client** du même backend, avec sa propre session de conversation.

---

## 2. Architecture cible

```mermaid
flowchart LR
    F[Flutter<br/>Supabase Auth] -->|JSON / NDJSON| API
    T[Telegram Bot<br/>texte + photos] -->|JSON / NDJSON| API
    API[FastAPI<br/>Agent LangChain<br/>session_id] -->|chat/completions<br/>streaming| G[Grok API · xAI]
    API -->|recherche vectorielle| Q[(Qdrant<br/>texte · images · légendes)]
    I[Ingestion locale<br/>BGE-M3 + CLIP] --> Q
    F --> S[(Supabase<br/>auth + JWT)]
    API -. vérification JWT .-> S
```

**Principe clé** : un seul backend, deux clients. La clé Grok reste **exclusivement côté backend**.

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

# Nouveau — Grok / xAI (API compatible OpenAI)
XAI_API_KEY=...              # ⚠️ secret, jamais commité
GROK_BASE_URL=https://api.x.ai/v1
GROK_MODEL=grok-4-fast       # à confirmer dans la console xAI au moment de l'implémentation
GROK_VISION_MODEL=grok-2-vision  # idem
GROK_TEMPERATURE=0.2
GROK_MAX_TOKENS=400

# Phase 4+
SUPABASE_URL=...
SUPABASE_JWT_SECRET=...      # vérification des tokens côté API
CORS_ORIGINS=http://localhost,http://192.168.1.20
TELEGRAM_BOT_TOKEN=...       # uniquement dans le service bot
```

> Les noms de modèles xAI évoluent vite : ils restent **configurables** par variables d'environnement. À valider dans la console xAI avant la phase 2.

### 3.2 Flutter `smart_app_william/.env` + `--dart-define`

```dotenv
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
```
```bash
flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000
```

### 3.3 Règles absolues

- ❌ Jamais `XAI_API_KEY` dans Flutter, Telegram ou un fichier versionné.
- ✅ `.env.example` ne contient que des **placeholders**.
- ✅ Appliquer un **plafond de dépense** sur le compte xAI et logger les tokens consommés par requête.

---

## 4. Phases de travail

Légende : ⬜ à faire · 🔄 en cours · ✅ terminé

### 🔄 Phase 1 — Finaliser et figer le RAG actuel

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

### 🔄 Phase 2 — Migration Ollama → LLM cloud (Groq / xAI)

*Objectif : même contrat HTTP, même NDJSON, génération cloud. Le fournisseur est détecté automatiquement depuis la clé (`gsk_` = Groq, sinon xAI). Clé uniquement côté backend.*

- [x] `requirements.txt` : `openai` + `httpx` ajoutés, `ollama` retiré.
- [x] `config.py` : `XAI_API_KEY`, `LLM_PROVIDER` (auto-détecté), `GROK_BASE_URL`, `GROK_MODEL`, `GROK_VISION_MODEL`, `GROK_TEMPERATURE`, `GROK_MAX_TOKENS` (2000 pour laisser place au reasoning des modèles gpt-oss), `GROK_REWRITE`.
- [x] Nouveau `backend/llm.py` : client OpenAI-compatible, `chat_once` / `chat_stream` / `vision_once`, logging des tokens.
- [x] `main.py` : plus aucune référence à Ollama. `chat()` / `chat_stream()` utilisent `llm.py` et émettent les **mêmes** événements NDJSON. Vision via `image_url` (data URI).
- [x] `synonyms.json` + `synonyms.py` : expansion métier de la requête (comble le manque de mot « filière » p.9).
- [x] **Test `/chat` (non-stream)** : OK — réponse correcte avec sources (5 filières + page 9 trouvée).
- [x] **Bug streaming identifié et corrigé** : l'endpoint FastAPI `chat_stream` écrasait l'import `llm.chat_stream` (même nom). L'import est renommé en `llm_chat_stream` / `llm_chat_once` / `llm_vision_once`.
- [ ] **Test `/chat/stream` (streaming)** : à re-tester sur serveur propre (en cours).
- [ ] **Test suivi** (« et lui ? ») et upload photo.
- [ ] **Critère de sortie** : aucune régression fonctionnelle, latence et coût par requête mesurés.

> Clé détectée : `gsk_...` → fournisseur **Groq** (`https://api.groq.com/openai/v1`). Modèles disponibles pour ce compte : `openai/gpt-oss-120b` (texte, reasoning), `qwen/qwen3.8-27b` (texte+vision). Les modèles xAI (`grok-4-fast`…) resteraient disponibles si la clé changeait.

---

### ⬜ Phase 3 — Agent LangChain

*Objectif : passer d'un pipeline figé à un agent qui choisit ses outils et mémorise la conversation.*

- [ ] `requirements.txt` : `langchain`, `langchain-openai`, `langchain-core`.
- [ ] Créer `backend/agent/` :
  - `tools.py` : `search_brochure`, `search_images_by_text`, `search_images_by_caption`, `match_uploaded_image` (wrappers des fonctions actuelles).
  - `prompts.py` : déplacer `SYSTEM_PROMPT`, `REWRITE_SYSTEM` et les prompts vision hors de `main.py`.
  - `memory.py` : mémoire par `session_id` (`ConversationBufferWindowMemory`, fenêtre 6 tours) — **côté serveur**.
  - `chain.py` : d'abord une chaîne LCEL simple, puis `AgentExecutor` avec *tool-calling* Grok.
- [ ] Étendre `ChatRequest` : `session_id: str | None` ; garder `history` pour compatibilité Flutter.
- [ ] Nouveaux événements NDJSON : `step` (outil utilisé), optionnel `thinking`, en plus de `sources`, `images`, `token`, `done`, `error`.
- [ ] Streaming via `astream()` / `astream_events()` avec adaptateur NDJSON.
- [ ] Fallback : si un outil échoue, répondre avec le contexte disponible + message explicite.
- [ ] **Critère de sortie** : une question nécessitant 2 outils (texte + image) est traitée correctement ; le fil est conservé sur 3 tours avec le même `session_id`.

---

### ⬜ Phase 4 — Backend « production »

- [ ] `backend/Dockerfile` et `infra/docker-compose.yml` complet (backend + Qdrant + bot).
- [ ] Vérification du JWT Supabase sur `/chat` et `/chat/stream` (mode invité autorisé pour Telegram).
- [ ] CORS piloté par `CORS_ORIGINS`, rate limiting (`slowapi`), limite de taille d'image.
- [ ] `/health` enrichi : Qdrant + Grok + mémoire.
- [ ] Logs structurés avec `session_id`, outils appelés, tokens Grok.

---

### ⬜ Phase 5 — Flutter s'adapte à l'agent

- [ ] `chat_api.dart` : envoyer `session_id` (UUID généré au login, persisté localement), gérer l'événement `step`.
- [ ] `chat_models.dart` : ajouter `step` à `ChatChunk`.
- [ ] `chat_page.dart` : petit badge « Recherche dans la brochure… » pendant les étapes, suppression de l'envoi de l'historique local une fois la mémoire serveur validée.
- [ ] Option : TTS de la réponse finale (le package `flutter_tts` est déjà présent).
- [ ] Tests émulateur / web / appareil physique (`--dart-define=API_BASE_URL=...`).
- [ ] **Critère de sortie** : streaming fluide, sources/images affichés, mémoire serveur effective.

---

### ⬜ Phase 6 — Client Telegram

- [ ] Nouveau `backend/telegram_bot.py` (ou dossier `telegram_bot/`) avec `python-telegram-bot`.
- [ ] Commandes : `/start`, `/help`, `/new` (nouveau `session_id = "tg:{chat_id}:{user_id}"`).
- [ ] Réception texte **et photos** → appel à la même API `/chat/stream`.
- [ ] Rendu : accumuler les `token`, éditer un message toutes les ~1 s (limite Telegram), puis envoyer sources et images en fin de réponse.
- [ ] Gestion des erreurs API et du bouton « Nouvelle conversation ».
- [ ] Polling en développement, webhook en production (TLS + URL publique).
- [ ] `TELEGRAM_BOT_TOKEN` uniquement dans `.env`, service docker séparé.
- [ ] Option avancée : `/link <token>` pour associer le chat Telegram à un compte Supabase.
- [ ] **Critère de sortie** : la même question dans Flutter et Telegram donne la même réponse et les mêmes sources.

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
| 2026-12-14 | Agent LangChain avec mémoire par `session_id` | Nécessaire pour partager une conversation entre Flutter et Telegram |
| 2026-12-14 | Telegram comme second client, pas un second backend | Une seule source de vérité pour les réponses |

---

## 6. Risques et points d'attention

1. **Coût** : la réécriture de requête ajoute un appel Grok par question. Prévoir un interrupteur (`GROK_REWRITE=false`) et un plafond xAI.
2. **Noms de modèles** : très évolutifs chez xAI → toujours via variables d'environnement, à confirmer en console.
3. **Vision** : Grok attend un format `image_url` (data URI) différent du format Ollama ; garder le chemin « pas de correspondance » sans appel VLM.
4. **Double historique** : si Flutter envoie 6 messages **et** que l'agent a sa mémoire serveur, le prompt grossit et se répète → désactiver l'historique client après validation de la phase 5.
5. **Comparabilité** : ne pas modifier les seuils RAG en même temps que le générateur, sinon impossible d'attribuer une régression.
6. **Sécurité** : la clé Grok ne doit jamais transiter par le mobile ou le bot ; seul le backend l'utilise.
7. **Cohérence du contrat** : tout changement du format NDJSON doit être répercuté dans `chat_api.dart` **et** dans le bot Telegram.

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
uvicorn main:app --reload --port 8000

# Flutter
flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000

# Vérification rapide
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat -H "Content-Type: application/json" \
     -d '{"question":"Quelles sont les filières de l EMSI ?"}'
```

---

## 8. Suivi d'avancement

| Phase | Statut | Date | Note |
|---|---|---|---|
| 1. Figer le RAG | ✅ Terminé | 14/12/2026 | 5/5 questions, snapshots créés, expansion métier ajoutée |
| 2. Migration Grok | ⬜ À faire | — | Contrat NDJSON inchangé — **je demanderai la clé Grok avant de coder cette phase** |
| 3. Agent LangChain | ⬜ À faire | — | Outils + mémoire serveur |
| 4. Backend prod | ⬜ À faire | — | Docker + JWT + rate limit |
| 5. Flutter | ⬜ À faire | — | `session_id` + event `step` |
| 6. Telegram | ⬜ À faire | — | Polling puis webhook |
| 7. Recette | ⬜ À faire | — | Éval + coûts + README |

> **Prochaine action** : Phase 2 — migration Ollama → Grok. **Je te demanderai la clé `XAI_API_KEY` avant de coder cette phase** (elle restera uniquement dans `backend/.env`). Le contrat NDJSON et l'interface Flutter ne changeront pas.
