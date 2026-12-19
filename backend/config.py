import os

from dotenv import load_dotenv

load_dotenv()


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Variable d'environnement manquante : {name} (voir .env.example)"
        )
    return value


QDRANT_URL = _require("QDRANT_URL")
COLLECTION = os.getenv("QDRANT_COLLECTION", "emsi_text")
LLM_MODEL = os.getenv("LLM_MODEL", "gemma3:4b")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")
TOP_K = int(os.getenv("TOP_K", "5"))

IMAGE_COLLECTION = os.getenv("IMAGE_COLLECTION", "emsi_images")
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "clip-ViT-B-32")
TEXT_IMAGE_MODEL = os.getenv(
    "TEXT_IMAGE_MODEL", "sentence-transformers/clip-ViT-B-32-multilingual-v1"
)
IMAGE_CAPTION_COLLECTION = os.getenv("IMAGE_CAPTION_COLLECTION", "emsi_image_captions")

# Origines autorisées pour le navigateur (Flutter/web et outils de dev).
APP_ENV = os.getenv("APP_ENV", "development").lower()
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
] or ["*"]
if APP_ENV == "production" and "*" in CORS_ORIGINS:
    raise RuntimeError("CORS_ORIGINS doit être explicite en production.")

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")

# Timeout du client Qdrant (évite de bloquer indéfiniment si la VM WSL est éteinte).
QDRANT_TIMEOUT = float(os.getenv("QDRANT_TIMEOUT", "30"))

# Expansion métier des requêtes (vocabulaire utilisateur -> vocabulaire de la brochure).
SYNONYMS_FILE = os.getenv("SYNONYMS_FILE", "synonyms.json")

# --- LLM cloud (remplace Ollama) ---
# Clé obligatoire : jamais dans Flutter, jamais versionnée.
XAI_API_KEY = os.getenv("XAI_API_KEY", "")

# Fournisseur : "groq" ou "xai".
# Détection automatique : une clé commençant par "gsk_" est une clé Groq.
_LLM_PROVIDER_ENV = os.getenv("LLM_PROVIDER", "").lower()
if _LLM_PROVIDER_ENV in ("groq", "xai"):
    LLM_PROVIDER = _LLM_PROVIDER_ENV
elif XAI_API_KEY.startswith("gsk_"):
    LLM_PROVIDER = "groq"
else:
    LLM_PROVIDER = "xai"

# Base URL et modèles par défaut selon le fournisseur (surchargeables dans .env).
if LLM_PROVIDER == "groq":
    GROK_BASE_URL = os.getenv("GROK_BASE_URL", "https://api.groq.com/openai/v1")
    GROK_MODEL = os.getenv("GROK_MODEL", "openai/gpt-oss-120b")
    GROK_VISION_MODEL = os.getenv("GROK_VISION_MODEL", "qwen/qwen3.8-27b")
else:
    GROK_BASE_URL = os.getenv("GROK_BASE_URL", "https://api.x.ai/v1")
    GROK_MODEL = os.getenv("GROK_MODEL", "grok-4-fast")
    GROK_VISION_MODEL = os.getenv("GROK_VISION_MODEL", "grok-2-vision")

GROK_TEMPERATURE = float(os.getenv("GROK_TEMPERATURE", "0.2"))
GROK_MAX_TOKENS = int(os.getenv("GROK_MAX_TOKENS", "2000"))
# Désactiver la réécriture de requête si on veut gagner un appel LLM par question.
GROK_REWRITE = os.getenv("GROK_REWRITE", "true").lower() == "true"

# Transcription audio via une API compatible OpenAI (Groq par défaut).
AUDIO_TRANSCRIPTION_BASE_URL = os.getenv(
    "AUDIO_TRANSCRIPTION_BASE_URL", GROK_BASE_URL
)
AUDIO_TRANSCRIPTION_API_KEY = os.getenv(
    "AUDIO_TRANSCRIPTION_API_KEY", XAI_API_KEY
)
AUDIO_TRANSCRIPTION_MODEL = os.getenv(
    "AUDIO_TRANSCRIPTION_MODEL", "whisper-large-v3-turbo"
)

# Le bot Telegram est un processus séparé; son secret interne ne quitte pas le backend.
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_INTERNAL_TOKEN = os.getenv("TELEGRAM_INTERNAL_TOKEN", "")
TELEGRAM_BACKEND_URL = os.getenv("TELEGRAM_BACKEND_URL", "http://127.0.0.1:8000")
TELEGRAM_DATABASE_PATH = os.getenv(
    "TELEGRAM_DATABASE_PATH",
    os.path.join(os.path.dirname(__file__), "data", "telegram_history.sqlite3"),
)