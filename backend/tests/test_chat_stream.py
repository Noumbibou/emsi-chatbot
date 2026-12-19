import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from langchain_core.messages import AIMessage, AIMessageChunk
from starlette.requests import Request

import main
from auth import AuthenticatedUser
from telemetry import TelemetryStore


SESSION_ID = "b1c8b52f-c7ac-41a6-a816-a1c7501d0172"


class FakeStore:
    def __init__(self):
        self.messages = []

    async def get_conversation(self, owner_id, conversation_id):
        if owner_id != "user-1" or conversation_id != SESSION_ID:
            return None
        return {"id": SESSION_ID, "title": "Nouvelle discussion"}

    async def list_messages(self, owner_id, conversation_id, *, limit=None):
        messages = list(self.messages)
        return messages[-limit:] if limit is not None else messages

    async def set_title_if_new(self, owner_id, conversation_id, question):
        self.title = question

    async def add_message(self, conversation_id, *, role, content, metadata=None):
        self.messages.append(
            {"role": role, "content": content, "metadata": metadata or {}}
        )


USER = AuthenticatedUser(id="user-1")


def rate_limit_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/chat/stream",
            "headers": [],
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 10000),
            "scheme": "http",
        }
    )


class EventGraph:
    async def astream_events(self, *args, **kwargs):
        yield {
            "event": "on_tool_start",
            "name": "search_brochure",
            "metadata": {"langgraph_node": "tools"},
            "data": {},
        }
        yield {
            "event": "on_tool_end",
            "name": "search_brochure",
            "metadata": {"langgraph_node": "tools"},
            "data": {},
        }
        yield {
            "event": "on_chat_model_stream",
            "name": "ChatOpenAI",
            "metadata": {"langgraph_node": "agent"},
            "data": {"chunk": AIMessageChunk(content="Réponse")},
        }
        yield {
            "event": "on_chat_model_stream",
            "name": "ChatOpenAI",
            "metadata": {"langgraph_node": "finalize"},
            "data": {"chunk": AIMessageChunk(content=" finale")},
        }
        yield {
            "event": "on_chat_model_end",
            "name": "ChatOpenAI",
            "metadata": {"langgraph_node": "finalize"},
            "data": {
                "output": AIMessage(
                    content="",
                    usage_metadata={
                        "input_tokens": 23,
                        "output_tokens": 7,
                        "total_tokens": 30,
                    },
                )
            },
        }


class FailingGraph:
    async def astream_events(self, *args, **kwargs):
        if False:
            yield {}
        raise RuntimeError("tool failure")


class ChatStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_records_token_usage_for_authenticated_user(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            telemetry = TelemetryStore(
                Path(temporary_directory) / "telemetry.sqlite3"
            )
            with (
                patch.object(main, "get_telemetry_store", return_value=telemetry),
                patch.object(main, "build_request_agent", return_value=EventGraph()),
            ):
                response = main.agent_stream_response(
                    main.ChatRequest(question="test"),
                    store=None,
                    transcript=None,
                    owner_id=USER.id,
                )
                chunks = [chunk async for chunk in response.body_iterator]

            events = [json.loads(chunk) for chunk in chunks]
            self.assertEqual(events[-1]["type"], "done")
            summary = telemetry.summary(USER.id)
            self.assertEqual(summary["requests"], 1)
            self.assertEqual(summary["tokens"], {"input": 23, "output": 7, "total": 30})
            self.assertEqual(summary["failures"], 0)

    async def test_authenticated_flutter_audio_is_transcribed_and_persisted_as_text(self):
        store = FakeStore()
        captured_requests = []

        def build_fake_graph(req, artifacts):
            captured_requests.append(req)
            return EventGraph()

        request = main.ChatRequest(
            audio_base64=base64.b64encode(b"audio sample").decode("ascii"),
            audio_mime="audio/wav",
            session_id=SESSION_ID,
        )
        with (
            patch.object(main, "llm_transcribe_audio", return_value="Question vocale"),
            patch.object(main, "build_request_agent", side_effect=build_fake_graph),
        ):
            response = await main.chat_stream(request, rate_limit_request(), USER, store)
            chunks = [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertEqual(
            events[0], {"type": "transcript", "content": "Question vocale"}
        )
        self.assertEqual(store.messages[0]["content"], "Question vocale")
        self.assertTrue(store.messages[0]["metadata"]["has_audio"])
        self.assertIsNone(captured_requests[0].audio_base64)

    async def test_internal_audio_chat_returns_transcript_then_agent_stream(self):
        captured_requests = []

        def build_fake_graph(req, artifacts):
            captured_requests.append(req)
            return EventGraph()

        request = main.ChatRequest(
            audio_base64=base64.b64encode(b"audio sample").decode("ascii"),
            audio_mime="audio/wav",
        )
        with (
            patch.object(
                main,
                "TELEGRAM_INTERNAL_TOKEN",
                "a-long-internal-token-for-testing-123456",
            ),
            patch.object(main, "llm_transcribe_audio", return_value="Quelles filières ?"),
            patch.object(main, "build_request_agent", side_effect=build_fake_graph),
        ):
            response = await main.telegram_chat_stream(
                request,
                rate_limit_request(),
                telegram_token="a-long-internal-token-for-testing-123456",
            )
            chunks = [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertEqual(
            events[0], {"type": "transcript", "content": "Quelles filières ?"}
        )
        self.assertEqual(captured_requests[0].question, "Quelles filières ?")
        self.assertIsNone(captured_requests[0].audio_base64)
        self.assertEqual(events[-1]["type"], "done")

    async def test_internal_telegram_route_rejects_an_invalid_secret(self):
        with patch.object(
            main,
            "TELEGRAM_INTERNAL_TOKEN",
            "a-long-internal-token-for-testing-123456",
        ):
            with self.assertRaises(HTTPException) as raised:
                await main.telegram_chat_stream(
                    main.ChatRequest(question="test"),
                    rate_limit_request(),
                    telegram_token="wrong-secret",
                )

        self.assertEqual(raised.exception.status_code, 401)

    async def test_stream_adapts_graph_events_to_ndjson(self):
        store = FakeStore()

        def build_fake_graph(req, artifacts):
            artifacts.add_sources(
                [{"page": 9, "score": 0.9, "text": "Source de test"}]
            )
            return EventGraph()

        with patch.object(main, "build_request_agent", side_effect=build_fake_graph):
            response = await main.chat_stream(
                main.ChatRequest(question="test", session_id=SESSION_ID),
                rate_limit_request(),
                USER,
                store,
            )
            chunks = [
                chunk async for chunk in response.body_iterator
            ]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertEqual(events[0]["type"], "step")
        self.assertEqual(events[0]["tool"], "search_brochure")
        self.assertEqual(events[1]["status"], "completed")
        self.assertEqual(events[2], {"type": "token", "content": "Réponse"})
        self.assertEqual(events[3], {"type": "token", "content": " finale"})
        self.assertEqual(events[4]["sources"][0]["page"], 9)
        self.assertEqual(events[5], {"type": "images", "images": []})
        self.assertEqual(events[6]["type"], "done")
        self.assertEqual(
            [message["role"] for message in store.messages],
            ["user", "assistant"],
        )

    async def test_unresolved_first_turn_does_not_start_agent(self):
        store = FakeStore()
        with patch.object(
            main, "build_request_agent", side_effect=AssertionError("agent called")
        ):
            response = await main.chat_stream(
                main.ChatRequest(question="C'est qui lui ?", session_id=SESSION_ID),
                rate_limit_request(),
                USER,
                store,
            )
            chunks = [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertIn("préciser la personne", events[0]["content"])
        self.assertEqual(events[1]["type"], "done")

    async def test_stream_returns_partial_sources_and_error_on_tool_failure(self):
        store = FakeStore()

        def build_failing_graph(req, artifacts):
            artifacts.add_sources(
                [{"page": 9, "score": 0.9, "text": "Extrait retrouvé"}]
            )
            return FailingGraph()

        with (
            patch.object(main, "build_request_agent", side_effect=build_failing_graph),
            patch.object(main.traceback, "print_exc"),
        ):
            response = await main.chat_stream(
                main.ChatRequest(question="filières", session_id=SESSION_ID),
                rate_limit_request(),
                USER,
                store,
            )
            chunks = [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertEqual(events[0]["type"], "sources")
        self.assertIn("terminer leur synthèse", events[1]["content"])
        self.assertNotIn("Extrait retrouvé", events[1]["content"])
        self.assertEqual(events[2]["type"], "error")

    async def test_non_stream_endpoint_uses_agent_and_returns_artifacts(self):
        store = FakeStore()

        class InvokeGraph:
            def invoke(self, graph_input, config):
                return {"messages": [AIMessage(content="Réponse de test")]}

        def build_fake_graph(req, artifacts):
            artifacts.add_sources(
                [{"page": 9, "score": 0.9, "text": "Source de test"}]
            )
            return InvokeGraph()

        with patch.object(main, "build_request_agent", side_effect=build_fake_graph):
            response = await main.chat(
                main.ChatRequest(question="filières", session_id=SESSION_ID),
                rate_limit_request(),
                USER,
                store,
            )

        self.assertEqual(response.answer, "Réponse de test")
        self.assertEqual(response.sources[0].page, 9)

    async def test_image_tool_respects_singular_and_plural_request(self):
        points = [
            SimpleNamespace(
                score=0.9 - index / 100,
                payload={
                    "file": f"image-{index}.jpg",
                    "page": index + 1,
                    "context": f"Contexte {index}",
                },
            )
            for index in range(4)
        ]

        for question, expected_count in (
            ("Montre-moi une image du campus", 1),
            ("Montre-moi les images du campus", 4),
        ):
            req = main.ChatRequest(question=question)
            artifacts = main.AgentArtifacts(max_images=expected_count)
            with (
                patch.object(
                    main, "build_agent", side_effect=lambda tools, **kwargs: tools
                ),
                patch.object(main, "retrieve_image_captions", return_value=points),
            ):
                tools = main.build_request_agent(req, artifacts)
                tool_by_name = {item.name: item for item in tools}
                tool_by_name["search_images_by_caption"].invoke(
                    {"query": "campus"}
                )

            self.assertEqual(len(artifacts.images), expected_count)

    async def test_text_image_search_uses_original_visual_request(self):
        req = main.ChatRequest(question="Montre-moi une image du campus")
        artifacts = main.AgentArtifacts(max_images=1)
        with (
            patch.object(
                main, "build_agent", side_effect=lambda tools, **kwargs: tools
            ),
            patch.object(main, "retrieve_relevant_images", return_value=[]) as search,
        ):
            tools = main.build_request_agent(req, artifacts)
            tool_by_name = {item.name: item for item in tools}
            tool_by_name["search_images_by_text"].invoke({"query": "campus"})

        self.assertEqual(search.call_args.args[0], req.question)

    def test_named_image_search_rejects_unrelated_page_portraits(self):
        matching = SimpleNamespace(
            score=0.58,
            payload={
                "file": "p05_x695.jpg",
                "context": "LE MOT DE MOHAMMED EL RHABI Directeur Général de l'EMSI",
            },
        )
        unrelated = SimpleNamespace(
            score=0.56,
            payload={
                "file": "p29_x322.jpg",
                "context": "Alami LACHKAR DRH - Eaux Minérales d'Oulmes",
            },
        )

        filtered = main.filter_image_captions(
            "photo du directeur général Mohammed EL RHABI EMSI",
            [unrelated, matching],
        )

        self.assertEqual([point.payload["file"] for point in filtered], ["p05_x695.jpg"])

    def test_named_image_search_does_not_use_visual_only_candidates(self):
        matching = SimpleNamespace(
            score=0.58,
            payload={"file": "p05_x695.jpg", "page": 5, "context": "Mohammed EL RHABI"},
        )
        visual_only = SimpleNamespace(
            score=0.32,
            payload={"file": "p29_x322.jpg", "page": 29, "context": ""},
        )

        with (
            patch.object(main, "retrieve_image_captions", return_value=[matching]),
            patch.object(
                main, "retrieve_images", return_value=[visual_only]
            ) as visual_search,
        ):
            ranked = main.retrieve_relevant_images(
                "Montre-moi la photo du directeur de l'EMSI",
                "Mohammed EL RHABI EMSI",
            )

        self.assertEqual([point.payload["file"] for _, point in ranked], ["p05_x695.jpg"])
        visual_search.assert_not_called()

    def test_generic_image_search_does_not_require_identity_terms(self):
        points = [
            SimpleNamespace(score=0.58, payload={"context": "Photo du campus Casa"})
        ]

        filtered = main.filter_image_captions("photo du campus Casa", points)

        self.assertEqual(filtered, points)

    async def test_chat_cannot_access_another_users_conversation(self):
        store = FakeStore()
        with self.assertRaises(HTTPException) as raised:
            await main.prepare_chat(
                main.ChatRequest(question="test", session_id=SESSION_ID),
                AuthenticatedUser(id="user-2"),
                store,
            )
        self.assertEqual(raised.exception.status_code, 404)

    async def test_persisted_history_is_reloaded_for_each_agent_turn(self):
        store = FakeStore()
        store.messages = [
            {"role": "user", "content": "Quelles filières ?", "metadata": {}},
            {"role": "assistant", "content": "Génie informatique.", "metadata": {}},
        ]
        effective_request, history = await main.prepare_chat(
            main.ChatRequest(question="Et la deuxième ?", session_id=SESSION_ID),
            USER,
            store,
        )

        self.assertEqual(len(history), 2)
        graph_input = main.agent_input(effective_request)
        self.assertEqual(
            [message.content for message in graph_input["messages"]],
            ["Quelles filières ?", "Génie informatique.", "Et la deuxième ?"],
        )
        self.assertEqual(graph_input["tool_rounds"], 0)
        self.assertEqual(store.messages[-1]["role"], "user")


if __name__ == "__main__":
    unittest.main()
