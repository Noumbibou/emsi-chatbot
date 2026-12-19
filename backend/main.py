import base64
import binascii
import asyncio
import gc
import hmac
import io
import json
import logging
import re
import sqlite3
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from openai import APIError

from llm import chat_once as llm_chat_once
from llm import transcribe_audio as llm_transcribe_audio
from llm import vision_once as llm_vision_once
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field, model_validator
from qdrant_client import QdrantClient
from sentence_transformers import SentenceTransformer
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from auth import AuthenticatedUser, require_authenticated_user
from agent.graph import build_agent
from agent.prompts import (
    REWRITE_SYSTEM,
    VISION_SYSTEM_PROMPT,
)
from agent.tools import AgentArtifacts, create_tools
from conversation_store import ConversationStoreError, SupabaseConversationStore
from config import (
    CORS_ORIGINS,
    COLLECTION,
    EMBEDDING_MODEL,
    GROK_BASE_URL,
    GROK_MAX_TOKENS,
    GROK_MODEL,
    GROK_REWRITE,
    GROK_TEMPERATURE,
    GROK_VISION_MODEL,
    IMAGE_COLLECTION,
    IMAGE_CAPTION_COLLECTION,
    IMAGE_MODEL,
    QDRANT_TIMEOUT,
    QDRANT_URL,
    SUPABASE_ANON_KEY,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
    TELEGRAM_INTERNAL_TOKEN,
    TEXT_IMAGE_MODEL,
    TOP_K,
    XAI_API_KEY,
)
from synonyms import expand_query
from telemetry import (
    TelemetryStore,
    TokenUsage,
    collect_token_usage,
    record_token_usage,
)

GREETINGS = re.compile(
    r"^\s*(bonjour|salut|salam|bonsoir|hello|hi|coucou)\b[\s!.?]*$", re.IGNORECASE
)
GREETING_ANSWER = (
    "Bonjour ! Posez-moi une question sur l'EMSI : filières, admission, campus…"
)
UNRESOLVED_REFERENCE = re.compile(
    r"^\s*(?:(?:et\s+)?(?:lui|elle)(?:\s*,?\s*(?:c['’]est\s+qui|"
    r"(?:il|elle)\s+est\s+qui))?|c['’]est\s+qui\s*,?\s*(?:lui|elle)|"
    r"qui\s+est-(?:il|elle))\s*[?!.,\s]*$",
    re.IGNORECASE,
)
UNRESOLVED_REFERENCE_ANSWER = (
    "Je n’ai pas assez de contexte pour savoir de qui vous parlez. "
    "Pouvez-vous préciser la personne ?"
)

# Les images ne sont recherchées que si la question les demande.
VISUAL_REQUEST = re.compile(
    r"\b(photos?|images?|illustrations?|logos?|montre[rz]?(?:-moi)?|affiche[rz]?|voir)\b",
    re.IGNORECASE,
)

# Au pluriel ("les photos des labos"), plusieurs images ; sinon une seule.
PLURAL_VISUAL = re.compile(
    r"\b(photos|images|logos|illustrations|plusieurs|quelques|toutes|tous)\b",
    re.IGNORECASE,
)

MAX_HISTORY_MESSAGES = 4  # les 2 derniers échanges
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_BASE64_CHARS = 14_000_000
MIN_TELEGRAM_TOKEN_LENGTH = 32

# Réécriture des questions de suivi en questions autonomes (un appel court au modèle).
# Mettre GROK_REWRITE=false dans .env pour désactiver : plus rapide, mais les
# questions de suivi ("et lui ?", "et pour la deuxième ?") sont moins bien comprises.

IMAGES_DIR = Path("data/images")
IMAGE_TOP_K = 4  # nombre maximal d'images (demande au pluriel)
IMAGE_MIN_SCORE = 0.22  # seuil texte -> image (CLIP)
IMAGE_MATCH_STRONG = 0.90  # seuil image -> image : "c'est la même image"
CAPTION_MIN_SCORE = 0.45  # seuil texte -> légende d'image (BGE-M3), à calibrer
CAPTION_STRONG = 0.55  # légende très proche de la question (ex. nom + titre)
CAPTION_MARGIN = 0.02  # écart minimal avec la légende suivante pour trancher seule
RRF_K = 60
CLIP_ONLY_MIN_SCORE = 0.27
IMAGE_QUERY_STOPWORDS = {
    "affiche",
    "afficher",
    "affichez",
    "de",
    "des",
    "directeur",
    "directrice",
    "du",
    "ecole",
    "école",
    "emsi",
    "general",
    "général",
    "image",
    "images",
    "illustration",
    "illustrations",
    "la",
    "le",
    "les",
    "logo",
    "logos",
    "montre",
    "montrez",
    "moi",
    "photo",
    "photos",
    "voir",
}

state = {}
model_lock = RLock()
logger = logging.getLogger("emsi.dashboard")
TELEMETRY_DB_PATH = Path(__file__).resolve().parent / "data" / "telemetry.sqlite3"
EVALUATION_REPORT_PATH = (
    Path(__file__).resolve().parent / "eval" / "last_report.json"
)
_telemetry_store: TelemetryStore | None = None
_evaluation_lock = asyncio.Lock()


def get_model(key: str, name: str) -> SentenceTransformer:
    """Charge un modèle à la première utilisation seulement (économise la RAM)."""
    with model_lock:
        if key not in state:
            other_clip_model = {
                "clip_text": "clip_image",
                "clip_image": "clip_text",
            }.get(key)
            if other_clip_model in state:
                del state[other_clip_model]
                gc.collect()
            state[key] = SentenceTransformer(name)
        return state[key]


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["embedder"] = SentenceTransformer(EMBEDDING_MODEL)
    state["qdrant"] = QdrantClient(url=QDRANT_URL, timeout=QDRANT_TIMEOUT)
    yield
    state.clear()


app = FastAPI(title="EMSI ChatBot API", lifespan=lifespan)
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,  # piloté par CORS_ORIGINS (.env)
    allow_methods=["*"],
    allow_headers=["*"],
)

if IMAGES_DIR.exists():
    app.mount("/images", StaticFiles(directory=str(IMAGES_DIR)), name="images")


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    print(
        f"[422] {request.url.path} | "
        f"content-type={request.headers.get('content-type')!r} | "
        f"erreurs={[(e['loc'], e['type']) for e in exc.errors()]}"
    )
    return JSONResponse(status_code=422, content={"detail": "Requête invalide."})


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=5000)


class ChatRequest(BaseModel):
    question: str = Field(default="", max_length=5000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)
    image_base64: str | None = Field(default=None, max_length=14_000_000)
    audio_base64: str | None = Field(
        default=None, max_length=MAX_AUDIO_BASE64_CHARS
    )
    audio_mime: Literal[
        "audio/ogg",
        "audio/webm",
        "audio/mp4",
        "audio/mpeg",
        "audio/wav",
        "audio/x-wav",
        "audio/flac",
        "audio/aac",
    ] = "audio/webm"
    session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=36,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$",
    )

    @model_validator(mode="after")
    def require_question_or_attachment(self):
        if (
            not self.question.strip()
            and not self.image_base64
            and not self.audio_base64
        ):
            raise ValueError("Une question, une image ou un audio est requis.")
        return self


class Source(BaseModel):
    page: int
    score: float
    text: str


class ImageResult(BaseModel):
    file: str
    page: int
    score: float
    rrf_score: float
    context: str
    url: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    images: list[ImageResult] = Field(default_factory=list)
    transcript: str | None = None


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class StoredMessageResponse(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    metadata: dict = Field(default_factory=dict)
    created_at: str


def get_conversation_store() -> SupabaseConversationStore:
    try:
        return SupabaseConversationStore()
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def get_telemetry_store() -> TelemetryStore:
    global _telemetry_store
    if _telemetry_store is None:
        _telemetry_store = TelemetryStore(TELEMETRY_DB_PATH)
    return _telemetry_store


def _record_message_usage(message) -> None:
    usage = getattr(message, "usage_metadata", None)
    if not isinstance(usage, dict):
        response_metadata = getattr(message, "response_metadata", {})
        usage = (
            response_metadata.get("token_usage")
            if isinstance(response_metadata, dict)
            else None
        )
    if isinstance(usage, dict):
        record_token_usage(
            usage.get("input_tokens", usage.get("prompt_tokens", 0)),
            usage.get("output_tokens", usage.get("completion_tokens", 0)),
        )


def _record_request_metrics(
    user_id: str | None,
    started_at: float,
    first_token_at: float | None,
    usage,
    succeeded: bool,
) -> None:
    if user_id is None:
        return
    try:
        get_telemetry_store().record_request(
            user_id,
            latency_ms=(time.perf_counter() - started_at) * 1000,
            first_token_ms=(
                (first_token_at - started_at) * 1000
                if first_token_at is not None
                else None
            ),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            succeeded=succeeded,
        )
    except (OSError, sqlite3.Error):
        logger.exception("Impossible d’enregistrer les métriques du chat.")


async def require_owned_conversation(
    store: SupabaseConversationStore,
    user: AuthenticatedUser,
    conversation_id: str | None,
) -> str:
    if conversation_id is None:
        raise HTTPException(
            status_code=400,
            detail="Une session de conversation est requise.",
        )
    try:
        conversation = await store.get_conversation(user.id, conversation_id)
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return conversation_id


async def prepare_chat(
    req: ChatRequest,
    user: AuthenticatedUser,
    store: SupabaseConversationStore,
) -> tuple[ChatRequest, list[HistoryMessage]]:
    conversation_id = await require_owned_conversation(
        store, user, req.session_id
    )
    try:
        previous_messages = await store.list_messages(
            user.id, conversation_id, limit=12
        )
        history = [
            HistoryMessage(role=item["role"], content=item["content"][:5000])
            for item in previous_messages[-12:]
        ]
        if not previous_messages:
            await store.set_title_if_new(user.id, conversation_id, req.question)
        await store.add_message(
            conversation_id,
            role="user",
            content=req.question,
            metadata={
                "has_image": req.image_base64 is not None,
                "has_audio": req.audio_base64 is not None,
            },
        )
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return req.model_copy(
        update={"history": history, "audio_base64": None}
    ), history


async def transcribe_chat_audio(
    req: ChatRequest,
) -> tuple[ChatRequest, str | None]:
    if not req.audio_base64:
        return req, None
    try:
        audio_bytes = base64.b64decode(req.audio_base64, validate=True)
    except (ValueError, binascii.Error) as error:
        raise HTTPException(status_code=422, detail="Le fichier audio est invalide.") from error
    if not audio_bytes:
        raise HTTPException(status_code=422, detail="Le fichier audio est vide.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail="L’audio dépasse la taille maximale de 10 Mo.",
        )
    try:
        transcript = await asyncio.to_thread(
            llm_transcribe_audio, audio_bytes, req.audio_mime
        )
    except APIError as error:
        print(f"[audio] erreur de transcription : {type(error).__name__}: {error}")
        raise HTTPException(
            status_code=502,
            detail="Le service de transcription audio est indisponible.",
        ) from error
    except RuntimeError as error:
        print(f"[audio] transcription non configurée : {error}")
        raise HTTPException(
            status_code=503,
            detail="La transcription audio n’est pas configurée.",
        ) from error
    if not transcript:
        raise HTTPException(
            status_code=422,
            detail="Aucune parole claire n’a été détectée dans l’audio.",
        )
    question = "\n\n".join(
        part for part in (req.question.strip(), transcript) if part
    )
    if len(question) > 5000:
        raise HTTPException(
            status_code=413,
            detail="La transcription dépasse la longueur maximale autorisée.",
        )
    return req.model_copy(update={"question": question}), transcript


def decode_base64_image(b64_str: str) -> Image.Image:
    """Décode une chaîne base64 (avec ou sans préfixe data:image/...) en image RGB."""
    if "," in b64_str and b64_str.strip().startswith("data:"):
        b64_str = b64_str.split(",", 1)[1]
    raw = base64.b64decode(b64_str)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def image_to_bytes(img: Image.Image, max_side: int = 896) -> bytes:
    """Réduit l'image et l'encode en JPEG pour l'envoyer au modèle de vision."""
    img = img.copy()
    img.thumbnail((max_side, max_side))
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def image_to_data_uri(img: Image.Image, max_side: int = 896) -> str:
    """Data URI JPEG d'une image PIL, prête pour l'API vision (xAI / OpenAI)."""
    raw = image_to_bytes(img, max_side)
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def retrieve_text(query: str):
    """Retrieval texte : texte -> vecteur BGE-M3 -> chunks proches dans Qdrant."""
    with model_lock:
        vec = state["embedder"].encode(query, normalize_embeddings=True).tolist()
    result = state["qdrant"].query_points(
        collection_name=COLLECTION, query=vec, limit=TOP_K
    )
    return result.points


def retrieve_images(query: str):
    """Retrieval texte -> image : texte -> vecteur CLIP -> images proches."""
    if not state["qdrant"].collection_exists(IMAGE_COLLECTION):
        return []
    with model_lock:
        model = get_model("clip_text", TEXT_IMAGE_MODEL)
        vec = model.encode(query, normalize_embeddings=True).tolist()
        del model
    result = state["qdrant"].query_points(
        collection_name=IMAGE_COLLECTION, query=vec, limit=IMAGE_TOP_K
    )
    return [p for p in result.points if p.score >= IMAGE_MIN_SCORE]


def retrieve_image_captions(query: str):
    """Retrieval texte -> légendes : BGE-M3 sur le texte qui accompagne chaque image."""
    if not state["qdrant"].collection_exists(IMAGE_CAPTION_COLLECTION):
        return []
    with model_lock:
        vec = state["embedder"].encode(query, normalize_embeddings=True).tolist()
    result = state["qdrant"].query_points(
        collection_name=IMAGE_CAPTION_COLLECTION, query=vec, limit=IMAGE_TOP_K * 2
    )
    points = [p for p in result.points if p.score >= CAPTION_MIN_SCORE]
    return filter_image_captions(query, points)


def retrieve_by_image(img: Image.Image):
    """Retrieval image -> image : image -> vecteur CLIP -> images proches."""
    if not state["qdrant"].collection_exists(IMAGE_COLLECTION):
        return []
    with model_lock:
        model = get_model("clip_image", IMAGE_MODEL)
        vec = model.encode(img, normalize_embeddings=True).tolist()
        del model
    result = state["qdrant"].query_points(
        collection_name=IMAGE_COLLECTION, query=vec, limit=IMAGE_TOP_K
    )
    return result.points


def rrf_fuse(*ranked_lists, k: int = RRF_K) -> dict[str, float]:
    """Fusion RRF (Reciprocal Rank Fusion) sur une ou plusieurs listes ordonnées."""
    scores: dict[str, float] = {}
    for ranking in ranked_lists:
        for rank, item_key in enumerate(ranking, start=1):
            scores[item_key] = scores.get(item_key, 0.0) + 1.0 / (k + rank)
    return dict(sorted(scores.items(), key=lambda kv: kv[1], reverse=True))


def fuse_image_results(clip_points, caption_points):
    """Fusionne par RRF le classement CLIP (apparence) et celui des légendes (texte).

    Les légendes comptent double : l'apparence seule ne dit pas qui est une personne.
    """
    by_file = {}
    for p in [*clip_points, *caption_points]:
        by_file.setdefault(p.payload["file"], p)
    clip_keys = [p.payload["file"] for p in clip_points]
    caption_keys = [p.payload["file"] for p in caption_points]
    fused = rrf_fuse(clip_keys, caption_keys, caption_keys)
    return [(score, by_file[name]) for name, score in fused.items()][:IMAGE_TOP_K]


def retrieval_query(question: str, history: list[HistoryMessage]) -> str:
    """Réécrit la question en question autonome grâce à l'historique (toute longueur)."""
    if not history or not GROK_REWRITE:
        return question

    transcript = "\n".join(
        f"{'Utilisateur' if m.role == 'user' else 'Assistant'} : {m.content[:300]}"
        for m in history[-MAX_HISTORY_MESSAGES:]
    )
    t0 = time.perf_counter()
    try:
        rewritten = llm_chat_once(
            messages=[
                {"role": "system", "content": REWRITE_SYSTEM},
                {
                    "role": "user",
                    "content": (
                        f"Historique :\n{transcript}\n\n"
                        f"Dernière question : {question}\n\n"
                        "Question autonome :"
                    ),
                },
            ],
            max_tokens=60,
            temperature=0,
        )
        rewritten = rewritten.strip().split("\n")[0].strip(' "«»')
        rewritten = re.sub(
            r"^(question autonome|question)\s*:\s*", "", rewritten, flags=re.IGNORECASE
        )
    except Exception as e:
        print(f"[rewrite] échec, question d'origine utilisée : {e}")
        return question

    if not (3 <= len(rewritten) <= 400):
        return question
    print(f"[rewrite] {time.perf_counter() - t0:.1f}s | {question!r} -> {rewritten!r}")
    return rewritten


def to_sources(points) -> list[Source]:
    return [
        Source(page=p.payload["page"], score=p.score, text=p.payload["text"][:200])
        for p in points
    ]


def to_images(ranked_images) -> list[ImageResult]:
    results = []
    for rrf_val, p in ranked_images:
        filename = p.payload["file"]
        results.append(
            ImageResult(
                file=filename,
                page=p.payload["page"],
                score=p.score,
                rrf_score=round(rrf_val, 6),
                context=p.payload.get("context", "")[:200],
                url=f"/images/{filename}",
            )
        )
    return results


def strong_uploaded_image_match(image_points):
    """Renvoie la meilleure correspondance de brochure si elle est assez forte."""
    best = image_points[0] if image_points else None
    score = best.score if best is not None else 0.0
    print(
        f"[image] meilleur score image->image = {score:.3f} "
        f"(seuil {IMAGE_MATCH_STRONG})"
    )

    if best is None or best.score < IMAGE_MATCH_STRONG:
        return None
    return best

def build_uploaded_vlm_text(
    question: str, best, history: list[HistoryMessage]
) -> str:
    """Texte unique (instructions + contexte + question) pour la vision Grok."""
    if best is not None:
        context = (best.payload.get("context") or "")[:350]
        info = (
            f"Résultat de la recherche dans la brochure : cette photo correspond à "
            f"une image de la page {best.payload['page']} de la brochure EMSI. "
            f"Texte associé dans la brochure : {context or '(aucun)'}"
        )
    else:
        info = (
            "Résultat de la recherche dans la brochure : cette photo ne correspond "
            "à aucune image de la brochure EMSI."
        )

    hist = "\n".join(
        f"{'Utilisateur' if m.role == 'user' else 'Assistant'} : {m.content[:300]}"
        for m in history[-MAX_HISTORY_MESSAGES:]
    )
    return (
        f"{VISION_SYSTEM_PROMPT}\n\n"
        f"{hist}\n\n{info}\n\nQuestion de l'utilisateur : {question}"
    )


def clear_caption_match(caption_points) -> bool:
    """Vrai si une légende répond nettement à la question (ex. un nom + un titre)."""
    if not caption_points:
        return False
    best = caption_points[0].score
    second = caption_points[1].score if len(caption_points) > 1 else 0.0
    return best >= CAPTION_STRONG and best - second >= CAPTION_MARGIN


def image_identity_terms(query: str) -> set[str]:
    terms = {
        term.casefold()
        for term in re.findall(r"[^\W_]+", query, flags=re.UNICODE)
        if term.casefold() not in IMAGE_QUERY_STOPWORDS
    }
    return terms if len(terms) >= 2 else set()


def filter_image_captions(query: str, points: list) -> list:
    required_terms = image_identity_terms(query)
    if not required_terms:
        return points
    return [
        point
        for point in points
        if required_terms.issubset(
            {
                term.casefold()
                for term in re.findall(
                    r"[^\W_]+", point.payload.get("context", ""), flags=re.UNICODE
                )
            }
        )
    ]


def retrieve_relevant_images(question: str, query: str):
    if not VISUAL_REQUEST.search(question):
        return []

    plural = bool(PLURAL_VISUAL.search(question))
    caption_points = retrieve_image_captions(query)
    clip_points = []

    identity_terms = image_identity_terms(query)
    if identity_terms:
        limit = IMAGE_TOP_K if plural else 1
        ranked_images = [(point.score, point) for point in caption_points[:limit]]
        mode = "identité vérifiée"
    elif not plural and clear_caption_match(caption_points):
        ranked_images = [(caption_points[0].score, caption_points[0])]
        mode = "légende nette"
    else:
        clip_points = retrieve_images(query)
        limit = IMAGE_TOP_K if plural else 1
        fused = fuse_image_results(clip_points, caption_points)
        caption_files = {p.payload["file"] for p in caption_points}
        supported = [
            (score, p)
            for score, p in fused
            if p.payload["file"] in caption_files or p.score >= CLIP_ONLY_MIN_SCORE
        ]
        ranked_images = supported[:limit]
        mode = "fusion RRF"

    print(
        f"[images] mode={mode} | requête={query[:80]!r} | "
        f"légendes={[round(p.score, 2) for p in caption_points]} | "
        f"clip={[round(p.score, 2) for p in clip_points]} | "
        f"retenues={[p.payload['file'] for _, p in ranked_images]}"
    )
    return ranked_images


def ndjson(event: dict) -> str:
    """Un événement = une ligne JSON (format NDJSON)."""
    return json.dumps(event, ensure_ascii=False) + "\n"


@app.get("/health")
def health():
    auth_configured = bool(SUPABASE_URL and SUPABASE_ANON_KEY)
    conversation_store_configured = bool(
        SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY
    )
    return {
        "status": (
            "ok" if auth_configured and conversation_store_configured else "degraded"
        ),
        "auth_configured": auth_configured,
        "conversation_store_configured": conversation_store_configured,
    }


@app.get("/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    store: SupabaseConversationStore = Depends(get_conversation_store),
):
    try:
        return await store.list_conversations(user.id)
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=201,
)
async def create_conversation(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    store: SupabaseConversationStore = Depends(get_conversation_store),
):
    try:
        return await store.create_conversation(user.id)
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[StoredMessageResponse],
)
async def get_conversation_messages(
    conversation_id: UUID,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    store: SupabaseConversationStore = Depends(get_conversation_store),
):
    conversation_id = str(conversation_id)
    await require_owned_conversation(store, user, conversation_id)
    try:
        return await store.list_messages(user.id, conversation_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    store: SupabaseConversationStore = Depends(get_conversation_store),
):
    try:
        deleted = await store.delete_conversation(user.id, str(conversation_id))
    except ConversationStoreError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return Response(status_code=204)


@app.get("/dashboard/metrics")
async def dashboard_metrics(
    user: AuthenticatedUser = Depends(require_authenticated_user),
    telemetry: TelemetryStore = Depends(get_telemetry_store),
):
    return telemetry.summary(user.id)


@app.get("/dashboard/evaluation")
async def dashboard_evaluation(
    user: AuthenticatedUser = Depends(require_authenticated_user),
):
    if not EVALUATION_REPORT_PATH.exists():
        return {"report": None}
    try:
        report = json.loads(EVALUATION_REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=503,
            detail="Le dernier rapport d’évaluation est illisible.",
        ) from error
    if not isinstance(report, dict) or not isinstance(report.get("summary"), dict):
        raise HTTPException(
            status_code=503,
            detail="Le dernier rapport d’évaluation est invalide.",
        )
    return {"report": report}


def _run_agent_evaluation() -> dict:
    from eval.run_eval import run_evaluation

    if "embedder" not in state or "qdrant" not in state:
        raise RuntimeError("Les modèles de recherche ne sont pas initialisés.")
    with model_lock:
        return run_evaluation(
            state["embedder"],
            state["qdrant"],
            report_path=EVALUATION_REPORT_PATH,
        )


@app.post("/dashboard/evaluation/run")
@limiter.limit("1/minute")
async def run_dashboard_evaluation(
    request: Request,
    user: AuthenticatedUser = Depends(require_authenticated_user),
):
    if _evaluation_lock.locked():
        raise HTTPException(
            status_code=409,
            detail="Une évaluation est déjà en cours.",
        )
    async with _evaluation_lock:
        try:
            return await asyncio.to_thread(_run_agent_evaluation)
        except Exception as error:
            logger.exception("Échec du benchmark de retrieval.")
            raise HTTPException(
                status_code=503,
                detail="Impossible de lancer l’évaluation. Vérifiez Qdrant et réessayez.",
            ) from error


@app.get("/v1/models")
def models():
    """Compatibilite avec les clients OpenAI qui interrogent la liste des modeles."""
    return {
        "object": "list",
        "data": [
            {
                "id": GROK_MODEL,
                "object": "model",
                "owned_by": "emsi-chatbot",
            },
            {
                "id": GROK_VISION_MODEL,
                "object": "model",
                "owned_by": "emsi-chatbot",
            },
        ],
    }


def build_request_agent(req: ChatRequest, artifacts: AgentArtifacts):
    history = req.history

    def search_brochure(query: str):
        search_query = expand_query(retrieval_query(query, history))
        points = retrieve_text(search_query)
        sources = [source.model_dump() for source in to_sources(points)]
        context = "\n\n".join(
            f"[Page {point.payload['page']}] {point.payload['text']}"
            for point in points
        )
        return sources, context

    def search_images_by_text(query: str):
        search_query = expand_query(retrieval_query(query, history))
        ranked = retrieve_relevant_images(req.question, search_query)
        images = [image.model_dump() for image in to_images(ranked)]
        context = "\n\n".join(
            f"[Page {point.payload['page']}] "
            f"{point.payload.get('context') or '(aucun texte associé)'}"
            for _, point in ranked
        )
        return images, context

    def search_images_by_caption(query: str):
        if not VISUAL_REQUEST.search(req.question):
            return [], ""
        search_query = expand_query(retrieval_query(query, history))
        points = retrieve_image_captions(search_query)
        limit = IMAGE_TOP_K if PLURAL_VISUAL.search(req.question) else 1
        points = points[:limit]
        ranked = [(point.score, point) for point in points]
        images = [image.model_dump() for image in to_images(ranked)]
        context = "\n\n".join(
            f"[Page {point.payload['page']}] "
            f"{point.payload.get('context') or '(aucun texte associé)'}"
            for point in points
        )
        return images, context

    image_match_tool = None
    if req.image_base64:
        def uploaded_image_match(question: str):
            image = decode_base64_image(req.image_base64)
            image_points = retrieve_by_image(image)
            best = strong_uploaded_image_match(image_points)
            images = (
                [image.model_dump() for image in to_images([(best.score, best)])]
                if best is not None
                else []
            )
            answer = llm_vision_once(
                image_data_uri=image_to_data_uri(image),
                text=build_uploaded_vlm_text(question, best, history),
            )
            return answer, images
        image_match_tool = uploaded_image_match

    tools = create_tools(
        artifacts,
        brochure_search=search_brochure,
        image_text_search=search_images_by_text,
        image_caption_search=search_images_by_caption,
        uploaded_image_match=image_match_tool,
    )
    return build_agent(
        tools,
        model_name=GROK_MODEL,
        base_url=GROK_BASE_URL,
        api_key=XAI_API_KEY,
        temperature=GROK_TEMPERATURE,
        max_tokens=GROK_MAX_TOKENS,
        checkpointer=None,
    )


def agent_input(req: ChatRequest) -> dict:
    messages = []
    for item in req.history:
        message_type = HumanMessage if item.role == "user" else AIMessage
        messages.append(message_type(content=item.content))
    messages.append(HumanMessage(content=req.question))
    return {"messages": messages, "tool_rounds": 0}


def agent_config() -> dict:
    return {"recursion_limit": 12}


def message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


@app.post("/chat", response_model=ChatResponse)
@limiter.limit("30/minute")
async def chat(
    req: ChatRequest,
    request: Request,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    store: SupabaseConversationStore = Depends(get_conversation_store),
):
    """Version sans streaming : la réponse arrive d'un bloc."""
    req, transcript = await transcribe_chat_audio(req)
    req, _ = await prepare_chat(req, user, store)
    started_at = time.perf_counter()
    succeeded = False
    with collect_token_usage() as usage:
        try:
            if not req.image_base64 and GREETINGS.match(req.question):
                answer = GREETING_ANSWER
                await store.add_message(
                    req.session_id, role="assistant", content=answer
                )
                succeeded = True
                return ChatResponse(
                    answer=answer, sources=[], images=[], transcript=transcript
                )
            if (
                not req.image_base64
                and not req.history
                and UNRESOLVED_REFERENCE.match(req.question)
            ):
                await store.add_message(
                    req.session_id,
                    role="assistant",
                    content=UNRESOLVED_REFERENCE_ANSWER,
                )
                succeeded = True
                return ChatResponse(
                    answer=UNRESOLVED_REFERENCE_ANSWER,
                    sources=[],
                    images=[],
                    transcript=transcript,
                )

            artifacts = AgentArtifacts(
                max_images=IMAGE_TOP_K if PLURAL_VISUAL.search(req.question) else 1
            )
            graph = build_request_agent(req, artifacts)
            result = await asyncio.to_thread(
                graph.invoke, agent_input(req), config=agent_config()
            )
            for message in result["messages"]:
                _record_message_usage(message)
            answer = message_text(result["messages"][-1].content)
            if not answer:
                raise RuntimeError("L'agent a terminé sans réponse textuelle.")
            await store.add_message(
                req.session_id,
                role="assistant",
                content=answer,
                metadata={
                    "sources": artifacts.sources,
                    "images": artifacts.images,
                },
            )
            succeeded = True
            return ChatResponse(
                answer=answer,
                sources=[
                    Source.model_validate(source) for source in artifacts.sources
                ],
                images=[
                    ImageResult.model_validate(image) for image in artifacts.images
                ],
                transcript=transcript,
            )
        finally:
            _record_request_metrics(user.id, started_at, None, usage, succeeded)


def agent_stream_response(
    req: ChatRequest,
    *,
    store: SupabaseConversationStore | None,
    transcript: str | None,
    owner_id: str | None = None,
) -> StreamingResponse:
    async def generate():
        started_at = time.perf_counter()
        first_token_at = None
        succeeded = False
        if transcript is not None:
            yield ndjson({"type": "transcript", "content": transcript})
        if not req.image_base64 and GREETINGS.match(req.question):
            if store is not None:
                await store.add_message(
                    req.session_id, role="assistant", content=GREETING_ANSWER
                )
            succeeded = True
            _record_request_metrics(
                owner_id, started_at, first_token_at, TokenUsage(), succeeded
            )
            yield ndjson({"type": "token", "content": GREETING_ANSWER})
            yield ndjson({"type": "done"})
            return
        if (
            not req.image_base64
            and not req.history
            and UNRESOLVED_REFERENCE.match(req.question)
        ):
            if store is not None:
                await store.add_message(
                    req.session_id,
                    role="assistant",
                    content=UNRESOLVED_REFERENCE_ANSWER,
                )
            succeeded = True
            _record_request_metrics(
                owner_id, started_at, first_token_at, TokenUsage(), succeeded
            )
            yield ndjson({"type": "token", "content": UNRESOLVED_REFERENCE_ANSWER})
            yield ndjson({"type": "done"})
            return

        artifacts = AgentArtifacts(
            max_images=IMAGE_TOP_K if PLURAL_VISUAL.search(req.question) else 1
        )
        tools_called = []
        answer_parts = []
        usage_scope = collect_token_usage()
        usage = usage_scope.__enter__()
        try:
            graph = build_request_agent(req, artifacts)
            async for event in graph.astream_events(
                agent_input(req),
                config=agent_config(),
                version="v2",
            ):
                event_type = event.get("event")
                metadata = event.get("metadata", {})
                if (
                    event_type == "on_tool_start"
                    and metadata.get("langgraph_node") == "tools"
                ):
                    tool_name = event.get("name", "outil")
                    tools_called.append(tool_name)
                    yield ndjson(
                        {
                            "type": "step",
                            "tool": tool_name,
                            "status": "started",
                        }
                    )
                elif (
                    event_type == "on_tool_end"
                    and metadata.get("langgraph_node") == "tools"
                ):
                    yield ndjson(
                        {
                            "type": "step",
                            "tool": event.get("name", "outil"),
                            "status": "completed",
                        }
                    )
                elif (
                    event_type == "on_chat_model_stream"
                    and metadata.get("langgraph_node") in {"agent", "finalize"}
                ):
                    content = message_text(event["data"]["chunk"].content)
                    if content:
                        answer_parts.append(content)
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        yield ndjson({"type": "token", "content": content})
                elif (
                    event_type == "on_chat_model_end"
                    and metadata.get("langgraph_node") in {"agent", "finalize"}
                ):
                    _record_message_usage(event.get("data", {}).get("output"))

            if store is not None:
                await store.add_message(
                    req.session_id,
                    role="assistant",
                    content="".join(answer_parts),
                    metadata={
                        "sources": artifacts.sources,
                        "images": artifacts.images,
                    },
                )
            succeeded = True
            yield ndjson({"type": "sources", "sources": artifacts.sources})
            yield ndjson({"type": "images", "images": artifacts.images})
            first = f"{first_token_at - started_at:.1f}s" if first_token_at else "?"
            print(
                f"[agent] total={time.perf_counter() - started_at:.1f}s | "
                f"premier token={first} | outils={tools_called} | "
                f"session={req.session_id or 'telegram'}"
            )
            yield ndjson({"type": "done"})
        except Exception as e:
            print(f"[stream] erreur : {type(e).__name__}: {e}")
            traceback.print_exc()
            if store is not None and answer_parts:
                await store.add_message(
                    req.session_id,
                    role="assistant",
                    content="".join(answer_parts),
                    metadata={
                        "partial": True,
                        "sources": artifacts.sources,
                        "images": artifacts.images,
                    },
                )
            if artifacts.sources:
                yield ndjson({"type": "sources", "sources": artifacts.sources})
            if artifacts.images:
                yield ndjson({"type": "images", "images": artifacts.images})
            yield ndjson(
                {
                    "type": "token",
                    "content": (
                        "J’ai trouvé des éléments pertinents, mais je n’ai pas pu "
                        "terminer leur synthèse. Veuillez réessayer."
                        if artifacts.sources or artifacts.images
                        else "Je n’ai pas pu terminer la recherche. Veuillez réessayer."
                    ),
                }
            )
            yield ndjson(
                {"type": "error", "message": "Erreur pendant la génération."}
            )
        finally:
            usage_scope.__exit__(None, None, None)
            _record_request_metrics(
                owner_id, started_at, first_token_at, usage, succeeded
            )

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/chat/stream")
@limiter.limit("30/minute")
async def chat_stream(
    req: ChatRequest,
    request: Request,
    user: AuthenticatedUser = Depends(require_authenticated_user),
    store: SupabaseConversationStore = Depends(get_conversation_store),
):
    """Streaming LangGraph adapté au contrat NDJSON du client Flutter."""
    req, transcript = await transcribe_chat_audio(req)
    req, _ = await prepare_chat(req, user, store)
    return agent_stream_response(
        req, store=store, transcript=transcript, owner_id=user.id
    )


@app.post("/telegram/chat/stream")
@limiter.limit("30/minute")
async def telegram_chat_stream(
    req: ChatRequest,
    request: Request,
    telegram_token: str = Header(default="", alias="X-Telegram-Token"),
):
    """Endpoint NDJSON privé consommé uniquement par le bot Telegram."""
    if len(TELEGRAM_INTERNAL_TOKEN) < MIN_TELEGRAM_TOKEN_LENGTH:
        raise HTTPException(
            status_code=503,
            detail="Le secret interne Telegram doit contenir au moins 32 caractères.",
        )
    if not hmac.compare_digest(
        telegram_token.encode("utf-8"),
        TELEGRAM_INTERNAL_TOKEN.encode("utf-8"),
    ):
        raise HTTPException(status_code=401, detail="Authentification invalide.")
    req, transcript = await transcribe_chat_audio(req)
    req = req.model_copy(update={"audio_base64": None})
    return agent_stream_response(req, store=None, transcript=transcript)