import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import llm


class AudioTranscriptionTests(unittest.TestCase):
    def test_transcribe_audio_uses_configured_model_and_mime_extension(self):
        create_transcription = Mock(return_value=SimpleNamespace(text="Question EMSI"))
        client = SimpleNamespace(
            audio=SimpleNamespace(
                transcriptions=SimpleNamespace(create=create_transcription)
            )
        )
        with patch.object(llm, "get_transcription_client", return_value=client):
            transcript = llm.transcribe_audio(b"ogg-data", "audio/ogg")

        self.assertEqual(transcript, "Question EMSI")
        arguments = create_transcription.call_args.kwargs
        self.assertEqual(arguments["model"], llm.AUDIO_TRANSCRIPTION_MODEL)
        self.assertEqual(arguments["file"][0], "message.ogg")
        self.assertIsInstance(arguments["file"][1], io.BytesIO)
        self.assertEqual(arguments["file"][1].getvalue(), b"ogg-data")
        self.assertEqual(arguments["file"][2], "audio/ogg")

if __name__ == "__main__":
    unittest.main()
