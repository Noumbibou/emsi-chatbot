import asyncio
import base64
import io
import json
import logging
import mimetypes
import re
import time
import sqlite3

import httpx
from telegram import Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import (
    TELEGRAM_BACKEND_URL,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_DATABASE_PATH,
    TELEGRAM_INTERNAL_TOKEN,
)
from telegram_history import TelegramHistory

logger = logging.getLogger("emsi.telegram")
MAX_MEDIA_BYTES = 10 * 1024 * 1024
MAX_TELEGRAM_TEXT = 4000
NO_IMAGE_FOUND = re.compile(
    r"(?:pas\s+trouv[eé].{0,80}\b(?:image|photo)\b|aucun[e]?\s+(?:image|photo)\b)",
    re.IGNORECASE | re.DOTALL,
)

MIME_ALIASES = {
    "audio/x-m4a": "audio/mp4",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
}


def reconcile_image_answer(answer: str, images: list[dict]) -> str:
    if not images or not NO_IMAGE_FOUND.search(answer):
        return answer
    pages = sorted(
        {
            image["page"]
            for image in images
            if isinstance(image.get("page"), int)
        }
    )
    page_text = ""
    if pages:
        page_label = "page" if len(pages) == 1 else "pages"
        page_text = f" ({page_label} {', '.join(map(str, pages))})"
    return f"Une image de la brochure EMSI est jointe{page_text}."


def image_delivery_notice(sent: int, failed: int) -> str | None:
    if failed == 0:
        return None
    if sent == 0:
        return "Je n’ai pas pu confirmer l’envoi des images."
    sent_text = "1 image jointe" if sent == 1 else f"{sent} images jointes"
    failed_text = (
        "l’envoi d’une autre image"
        if failed == 1
        else f"l’envoi de {failed} autres images"
    )
    return (
        f"{sent_text} ; {failed_text} n’a pas pu être confirmé."
    )


class TelegramChatService:
    def __init__(
        self,
        *,
        internal_token: str,
        backend_url: str,
        history: TelegramHistory,
    ) -> None:
        if len(internal_token) < 32:
            raise RuntimeError("TELEGRAM_INTERNAL_TOKEN doit contenir 32 caractères.")
        self._internal_token = internal_token
        self._backend_url = backend_url.rstrip("/")
        self._history = history
        self._locks: dict[tuple[int, int], asyncio.Lock] = {}

    def _lock_for(self, user_id: int, chat_id: int) -> asyncio.Lock:
        key = (user_id, chat_id)
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if user is None or message is None:
            return
        if await self._reject_group_chat(message):
            return
        self._history.active_session(user.id, message.chat_id)
        await message.reply_text(
            "Bonjour ! Posez votre question sur l’EMSI. Vous pouvez aussi envoyer "
            "une photo ou un message vocal. Utilisez /new pour démarrer une "
            "nouvelle discussion."
        )

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is not None:
            await message.reply_text(
                "Envoyez une question, une photo ou un message vocal. "
                "Les audios sont transcrits puis traités comme une question écrite.\n"
                "/new — démarrer une nouvelle discussion\n"
                "/help — afficher cette aide"
            )

    async def new(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        message = update.effective_message
        if user is None or message is None:
            return
        if await self._reject_group_chat(message):
            return
        self._history.new_session(user.id, message.chat_id)
        await message.reply_text("Nouvelle discussion créée.")

    async def text(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        message = update.effective_message
        if message is not None and message.text:
            await self.respond(update, context, question=message.text)

    async def photo(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        message = update.effective_message
        if message is None or not message.photo:
            return
        if await self._reject_group_chat(message):
            return
        telegram_file = await context.bot.get_file(message.photo[-1].file_id)
        image_bytes = bytes(await telegram_file.download_as_bytearray())
        if len(image_bytes) > MAX_MEDIA_BYTES:
            await message.reply_text("La photo dépasse la limite de 10 Mo.")
            return
        await self.respond(
            update,
            context,
            question=message.caption or "",
            image_bytes=image_bytes,
        )

    async def audio(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        message = update.effective_message
        if message is None:
            return
        if await self._reject_group_chat(message):
            return
        audio_file = message.voice or message.audio or message.document
        if audio_file is None:
            return
        mime_type = self._audio_mime(
            getattr(audio_file, "mime_type", None),
            getattr(audio_file, "file_name", None),
        )
        if mime_type is None:
            await message.reply_text(
                "Format audio non pris en charge. Envoyez un fichier OGG, WAV, "
                "MP3, M4A ou WebM."
            )
            return
        if audio_file.file_size and audio_file.file_size > MAX_MEDIA_BYTES:
            await message.reply_text("L’audio dépasse la limite de 10 Mo.")
            return
        telegram_file = await context.bot.get_file(audio_file.file_id)
        audio_bytes = bytes(await telegram_file.download_as_bytearray())
        if len(audio_bytes) > MAX_MEDIA_BYTES:
            await message.reply_text("L’audio dépasse la limite de 10 Mo.")
            return
        await self.respond(
            update,
            context,
            question=message.caption or "",
            audio_bytes=audio_bytes,
            audio_mime=mime_type,
        )

    @staticmethod
    def _audio_mime(mime_type: str | None, filename: str | None) -> str | None:
        supported = {
            "audio/ogg",
            "audio/webm",
            "audio/mp4",
            "audio/mpeg",
            "audio/wav",
            "audio/flac",
            "audio/aac",
        }
        if mime_type:
            normalized = MIME_ALIASES.get(mime_type.lower(), mime_type.lower())
            if normalized in supported:
                return normalized
        if filename:
            guessed, _ = mimetypes.guess_type(filename)
            normalized = MIME_ALIASES.get(guessed or "", guessed)
            if normalized in supported:
                return normalized
        return None

    async def respond(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        *,
        question: str,
        image_bytes: bytes | None = None,
        audio_bytes: bytes | None = None,
        audio_mime: str = "audio/ogg",
    ) -> None:
        user = update.effective_user
        message = update.effective_message
        if user is None or message is None:
            return
        if await self._reject_group_chat(message):
            return
        if not question.strip() and image_bytes is not None:
            question = (
                "Analyse cette image par rapport à la brochure EMSI."
            )
        lock = self._lock_for(user.id, message.chat_id)
        async with lock:
            session_id = self._history.active_session(user.id, message.chat_id)
            history = self._history.history(session_id)
            payload = {"question": question, "history": history}
            if image_bytes is not None:
                payload["image_base64"] = base64.b64encode(image_bytes).decode("ascii")
            if audio_bytes is not None:
                payload["audio_base64"] = base64.b64encode(audio_bytes).decode("ascii")
                payload["audio_mime"] = audio_mime

            progress = await message.reply_text(
                "Transcription audio en cours…"
                if audio_bytes is not None
                else "Je recherche dans les ressources EMSI…"
            )
            transcript = None
            answer_parts = []
            sources = []
            images = []
            last_edit = 0.0
            completed = False
            try:
                async for event in self._stream_backend(payload):
                    event_type = event.get("type")
                    if event_type == "transcript":
                        transcript = event["content"]
                        progress = await self._edit_progress(
                            progress, f"Transcription : {transcript}"
                        )
                    elif event_type == "token":
                        answer_parts.append(event.get("content", ""))
                        now = time.monotonic()
                        if now - last_edit >= 1:
                            preview = "".join(answer_parts)[:MAX_TELEGRAM_TEXT]
                            progress = await self._edit_progress(progress, preview)
                            last_edit = now
                    elif event_type == "sources":
                        sources = event.get("sources", [])
                    elif event_type == "images":
                        images = event.get("images", [])
                    elif event_type == "error":
                        raise RuntimeError("Le backend n’a pas terminé la réponse.")
                    elif event_type == "done":
                        completed = True
                answer = reconcile_image_answer(
                    "".join(answer_parts).strip(), images
                )
                if not completed or not answer:
                    raise RuntimeError("Le backend a renvoyé une réponse vide.")
                source_pages = sorted(
                    {
                        source["page"]
                        for source in sources
                        if isinstance(source.get("page"), int)
                    }
                )
                final_text = answer
                if source_pages:
                    final_text += "\n\nSources : pages " + ", ".join(
                        str(page) for page in source_pages
                    )
                await self._send_chunks(message, progress, final_text)
                user_text = "\n\n".join(
                    part for part in (question.strip(), transcript) if part
                )
                self._history.append_turn(session_id, user_text, answer)
                sent, failed = await self._send_images(context, message, images)
                notice = image_delivery_notice(sent, failed)
                if notice:
                    await message.reply_text(notice)
            except (
                httpx.HTTPError,
                ValueError,
                RuntimeError,
                TelegramError,
                sqlite3.Error,
                KeyError,
                TypeError,
            ) as error:
                logger.warning(
                    "Échec de réponse Telegram (%s): %s",
                    type(error).__name__,
                    error,
                )
                await self._edit_progress(
                    progress,
                    "Je n’ai pas pu traiter votre demande. Réessayez dans un instant.",
                )

    @staticmethod
    async def _reject_group_chat(message) -> bool:
        if message.chat.type == "private":
            return False
        await message.reply_text(
            "Pour préserver la confidentialité de vos échanges, utilisez le bot "
            "en conversation privée."
        )
        return True

    async def _stream_backend(self, payload: dict):
        timeout = httpx.Timeout(connect=10, read=None, write=30, pool=10)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{self._backend_url}/telegram/chat/stream",
                headers={"X-Telegram-Token": self._internal_token},
                json=payload,
            ) as response:
                if response.is_error:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    raise RuntimeError(
                        f"Le backend a répondu avec le statut {response.status_code}: "
                        f"{body[:300]}"
                    )
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    event = json.loads(line)
                    if isinstance(event, dict):
                        yield event

    @staticmethod
    async def _edit_progress(message, text: str):
        if not text:
            text = "Je traite votre demande…"
        if message.text == text:
            return message
        try:
            return await message.edit_text(text[:MAX_TELEGRAM_TEXT])
        except BadRequest as error:
            if "message is not modified" in str(error).lower():
                return message
            raise

    async def _send_chunks(self, source_message, progress_message, text: str) -> None:
        chunks = [
            text[index : index + MAX_TELEGRAM_TEXT]
            for index in range(0, len(text), MAX_TELEGRAM_TEXT)
        ] or ["Je n’ai pas trouvé de réponse."]
        await self._edit_progress(progress_message, chunks[0])
        for chunk in chunks[1:]:
            await source_message.reply_text(chunk)

    async def _send_images(
        self,
        context: ContextTypes.DEFAULT_TYPE,
        message,
        images: list[dict],
    ) -> tuple[int, int]:
        if not images:
            return 0, 0
        sent = 0
        failed = 0
        async with httpx.AsyncClient(timeout=20) as client:
            for image in images:
                try:
                    url = f"{self._backend_url}{image['url']}"
                    response = await client.get(url)
                    response.raise_for_status()
                    photo = io.BytesIO(response.content)
                    photo.name = image.get("file", "emsi-image.jpg")
                    await context.bot.send_photo(
                        chat_id=message.chat_id,
                        photo=photo,
                        caption=f"Brochure EMSI — page {image.get('page', '?')}",
                        reply_to_message_id=message.message_id,
                    )
                except (httpx.HTTPError, TelegramError, KeyError) as error:
                    failed += 1
                    logger.warning(
                        "Échec de confirmation de l’image Telegram %s (%s): %s",
                        image.get("file", "inconnue"),
                        type(error).__name__,
                        error,
                    )
                else:
                    sent += 1
        return sent, failed


def build_application() -> Application:
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN n’est pas configuré.")
    if len(TELEGRAM_INTERNAL_TOKEN) < 32:
        raise RuntimeError("TELEGRAM_INTERNAL_TOKEN doit contenir 32 caractères.")
    service = TelegramChatService(
        internal_token=TELEGRAM_INTERNAL_TOKEN,
        backend_url=TELEGRAM_BACKEND_URL,
        history=TelegramHistory(TELEGRAM_DATABASE_PATH),
    )
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.bot_data["chat_service"] = service
    application.add_handler(CommandHandler("start", service.start))
    application.add_handler(CommandHandler("help", service.help))
    application.add_handler(CommandHandler("new", service.new))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, service.text)
    )
    application.add_handler(MessageHandler(filters.PHOTO, service.photo))
    application.add_handler(
        MessageHandler(
            filters.VOICE | filters.AUDIO | filters.Document.AUDIO,
            service.audio,
        )
    )
    return application


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    build_application().run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
