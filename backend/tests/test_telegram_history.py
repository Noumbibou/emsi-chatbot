import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import telegram_bot
from telegram_bot import TelegramChatService
from telegram_history import TelegramHistory


class TelegramHistoryTests(unittest.TestCase):
    def test_histories_are_separate_and_new_sessions_keep_old_messages(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = str(Path(temporary_directory) / "telegram.sqlite3")
            history = TelegramHistory(database_path)

            first_session = history.active_session(telegram_user_id=101, chat_id=101)
            history.append_turn(first_session, "Question", "Réponse")
            other_user_session = history.active_session(
                telegram_user_id=202, chat_id=202
            )
            new_session = history.new_session(telegram_user_id=101, chat_id=101)

            self.assertNotEqual(first_session, new_session)
            self.assertEqual(
                history.history(first_session),
                [
                    {"role": "user", "content": "Question"},
                    {"role": "assistant", "content": "Réponse"},
                ],
            )
            self.assertEqual(history.history(new_session), [])
            self.assertEqual(history.history(other_user_session), [])

            reopened = TelegramHistory(database_path)
            self.assertEqual(
                reopened.active_session(telegram_user_id=101, chat_id=101),
                new_session,
            )

    def test_audio_mime_detection_normalizes_telegram_formats(self):
        self.assertEqual(
            TelegramChatService._audio_mime("audio/ogg", None), "audio/ogg"
        )
        self.assertEqual(
            TelegramChatService._audio_mime("audio/x-m4a", None), "audio/mp4"
        )
        self.assertEqual(
            TelegramChatService._audio_mime(None, "voice.wav"), "audio/wav"
        )
        self.assertIsNone(
            TelegramChatService._audio_mime("application/octet-stream", "file.bin")
        )

    def test_image_attachment_cannot_be_described_as_not_found(self):
        answer = "Je n’ai pas trouvé d’image du directeur dans les ressources."

        reconciled = telegram_bot.reconcile_image_answer(
            answer,
            [{"page": 5, "url": "/images/p05_x695.jpg"}],
        )

        self.assertEqual(
            reconciled,
            "Une image de la brochure EMSI est jointe (page 5).",
        )

    def test_image_answer_is_preserved_when_no_contradiction_exists(self):
        answer = "Voici l’image du directeur de l’EMSI."

        self.assertEqual(
            telegram_bot.reconcile_image_answer(
                answer,
                [{"page": 5, "url": "/images/p05_x695.jpg"}],
            ),
            answer,
        )

    def test_delivery_notice_reports_partial_or_unconfirmed_sends(self):
        self.assertEqual(
            telegram_bot.image_delivery_notice(1, 1),
            "1 image jointe ; l’envoi d’une autre image n’a pas pu être confirmé.",
        )
        self.assertEqual(
            telegram_bot.image_delivery_notice(0, 1),
            "Je n’ai pas pu confirmer l’envoi des images.",
        )
        self.assertIsNone(telegram_bot.image_delivery_notice(1, 0))

    def test_bot_application_registers_commands_text_photos_and_audio(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch.object(
                    telegram_bot,
                    "TELEGRAM_BOT_TOKEN",
                    "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcdefghijk",
                ),
                patch.object(
                    telegram_bot,
                    "TELEGRAM_INTERNAL_TOKEN",
                    "a-long-internal-token-for-testing-123456",
                ),
                patch.object(
                    telegram_bot,
                    "TELEGRAM_DATABASE_PATH",
                    str(Path(temporary_directory) / "telegram.sqlite3"),
                ),
            ):
                application = telegram_bot.build_application()

        self.assertEqual(len(application.handlers[0]), 6)


class TelegramImageDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_send_images_continues_after_one_image_fails(self):
        class FakeResponse:
            content = b"image"

            def raise_for_status(self):
                return None

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def get(self, url):
                if url.endswith("/broken.jpg"):
                    raise httpx.ConnectError("unavailable")
                return FakeResponse()

        service = TelegramChatService(
            internal_token="a-long-internal-token-for-testing-123456",
            backend_url="http://backend",
            history=AsyncMock(),
        )
        context = SimpleNamespace(bot=SimpleNamespace(send_photo=AsyncMock()))
        message = SimpleNamespace(chat_id=7, message_id=8)
        images = [
            {"file": "first.jpg", "url": "/images/first.jpg", "page": 5},
            {"file": "broken.jpg", "url": "/images/broken.jpg", "page": 29},
            {"file": "last.jpg", "url": "/images/last.jpg", "page": 5},
        ]

        with patch.object(telegram_bot.httpx, "AsyncClient", return_value=FakeClient()):
            sent, failed = await service._send_images(context, message, images)

        self.assertEqual((sent, failed), (2, 1))
        self.assertEqual(context.bot.send_photo.await_count, 2)


if __name__ == "__main__":
    unittest.main()
