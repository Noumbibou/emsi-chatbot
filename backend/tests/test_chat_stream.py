import json
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage, AIMessageChunk

import main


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


class FailingGraph:
    async def astream_events(self, *args, **kwargs):
        if False:
            yield {}
        raise RuntimeError("tool failure")


class ChatStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_adapts_graph_events_to_ndjson(self):
        def build_fake_graph(req, artifacts):
            artifacts.add_sources(
                [{"page": 9, "score": 0.9, "text": "Source de test"}]
            )
            return EventGraph()

        with patch.object(main, "build_request_agent", side_effect=build_fake_graph):
            response = await main.chat_stream(main.ChatRequest(question="test"))
            chunks = [
                chunk async for chunk in response.body_iterator
            ]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertEqual(events[0]["type"], "step")
        self.assertEqual(events[0]["tool"], "search_brochure")
        self.assertEqual(events[1]["status"], "completed")
        self.assertEqual(events[2], {"type": "token", "content": "Réponse"})
        self.assertEqual(events[3]["sources"][0]["page"], 9)
        self.assertEqual(events[4], {"type": "images", "images": []})
        self.assertEqual(events[5]["type"], "done")

    async def test_unresolved_first_turn_does_not_start_agent(self):
        with patch.object(
            main, "build_request_agent", side_effect=AssertionError("agent called")
        ):
            response = await main.chat_stream(
                main.ChatRequest(question="C'est qui lui ?")
            )
            chunks = [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertIn("préciser la personne", events[0]["content"])
        self.assertEqual(events[1]["type"], "done")

    async def test_stream_returns_partial_sources_and_error_on_tool_failure(self):
        def build_failing_graph(req, artifacts):
            artifacts.add_sources(
                [{"page": 9, "score": 0.9, "text": "Extrait retrouvé"}]
            )
            return FailingGraph()

        with (
            patch.object(main, "build_request_agent", side_effect=build_failing_graph),
            patch.object(main.traceback, "print_exc"),
        ):
            response = await main.chat_stream(main.ChatRequest(question="filières"))
            chunks = [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in chunks]
        self.assertEqual(events[0]["type"], "sources")
        self.assertIn("Extrait retrouvé", events[1]["content"])
        self.assertEqual(events[2]["type"], "error")

    async def test_non_stream_endpoint_uses_agent_and_returns_artifacts(self):
        class InvokeGraph:
            def invoke(self, graph_input, config):
                return {"messages": [AIMessage(content="Réponse de test")]}

        def build_fake_graph(req, artifacts):
            artifacts.add_sources(
                [{"page": 9, "score": 0.9, "text": "Source de test"}]
            )
            return InvokeGraph()

        with patch.object(main, "build_request_agent", side_effect=build_fake_graph):
            response = main.chat(
                main.ChatRequest(question="filières", session_id="test-session")
            )

        self.assertEqual(response.answer, "Réponse de test")
        self.assertEqual(response.sources[0].page, 9)


if __name__ == "__main__":
    unittest.main()
