import unittest

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver

from agent.graph import build_agent
from agent.tools import AgentArtifacts, create_tools


class AgentGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_calls_multiple_tools_and_keeps_memory_per_session(self):
        searches = []
        call_number = 0

        @tool
        def search_brochure(query: str) -> str:
            """Search the brochure for the supplied query."""
            searches.append(("brochure", query))
            return f"document result for {query}"

        @tool
        def search_images_by_text(query: str) -> str:
            """Search brochure images for the supplied query."""
            searches.append(("images", query))
            return f"image result for {query}"

        def fake_model(messages):
            nonlocal call_number
            last_message = messages[-1]
            if isinstance(last_message, HumanMessage):
                call_number += 1
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_brochure",
                            "args": {"query": last_message.content},
                            "id": f"search-{call_number}",
                            "type": "tool_call",
                        },
                        {
                            "name": "search_images_by_text",
                            "args": {"query": last_message.content},
                            "id": f"images-{call_number}",
                            "type": "tool_call",
                        },
                    ],
                )
            if isinstance(last_message, ToolMessage):
                turns = sum(isinstance(message, HumanMessage) for message in messages)
                return AIMessage(content=f"history turns: {turns}")
            raise AssertionError(f"Unexpected last message: {last_message!r}")

        graph = build_agent(
            [search_brochure, search_images_by_text],
            model_name="fake",
            base_url="http://localhost",
            api_key="test",
            temperature=0,
            max_tokens=50,
            checkpointer=MemorySaver(),
            agent_model=RunnableLambda(fake_model),
        )

        first = await graph.ainvoke(
            {"messages": [HumanMessage(content="directeur")], "tool_rounds": 0},
            config={"configurable": {"thread_id": "session-a"}},
        )
        follow_up = await graph.ainvoke(
            {"messages": [HumanMessage(content="qui est-il ?")], "tool_rounds": 0},
            config={"configurable": {"thread_id": "session-a"}},
        )
        third_turn = await graph.ainvoke(
            {"messages": [HumanMessage(content="et le campus ?")], "tool_rounds": 0},
            config={"configurable": {"thread_id": "session-a"}},
        )
        for turn_number in range(4, 8):
            latest = await graph.ainvoke(
                {
                    "messages": [HumanMessage(content=f"question {turn_number}")],
                    "tool_rounds": 0,
                },
                config={"configurable": {"thread_id": "session-a"}},
            )
        isolated = await graph.ainvoke(
            {"messages": [HumanMessage(content="campus")], "tool_rounds": 0},
            config={"configurable": {"thread_id": "session-b"}},
        )

        self.assertEqual(first["messages"][-1].content, "history turns: 1")
        self.assertEqual(follow_up["messages"][-1].content, "history turns: 2")
        self.assertEqual(third_turn["messages"][-1].content, "history turns: 3")
        self.assertEqual(latest["messages"][-1].content, "history turns: 6")
        self.assertEqual(isolated["messages"][-1].content, "history turns: 1")
        self.assertEqual(len(searches), 16)
        self.assertCountEqual({tool_name for tool_name, _ in searches}, {"brochure", "images"})

    async def test_repeated_tool_calls_are_bounded_and_finalized(self):
        searches = []

        @tool
        def search_brochure(query: str) -> str:
            """Search the brochure."""
            searches.append(query)
            return f"document result for {query}"

        def looping_model(messages):
            if "budget d'appels aux outils est atteint" in messages[0].content:
                return AIMessage(content="Synthèse finale à partir des résultats.")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_brochure",
                        "args": {"query": "EMSI"},
                        "id": f"search-{len(searches)}-{len(messages)}",
                        "type": "tool_call",
                    }
                ],
            )

        graph = build_agent(
            [search_brochure],
            model_name="fake",
            base_url="http://localhost",
            api_key="test",
            temperature=0,
            max_tokens=50,
            checkpointer=None,
            agent_model=RunnableLambda(looping_model),
        )

        result = await graph.ainvoke(
            {"messages": [HumanMessage(content="Présente l'EMSI")], "tool_rounds": 0}
        )

        self.assertEqual(len(searches), 3)
        self.assertEqual(
            result["messages"][-1].content,
            "Synthèse finale à partir des résultats.",
        )


class AgentToolTests(unittest.TestCase):
    def test_tools_collect_sources_images_and_upload_result(self):
        artifacts = AgentArtifacts()
        tools = create_tools(
            artifacts,
            brochure_search=lambda query: (
                [{"page": 9, "score": 0.9, "text": query}],
                f"brochure: {query}",
            ),
            image_text_search=lambda query: (
                [{"file": "image.jpg", "page": 5, "context": query}],
                f"image context: {query}",
            ),
            image_caption_search=lambda query: ([], ""),
            uploaded_image_match=lambda question: (f"matched: {question}", []),
        )
        tool_by_name = {item.name: item for item in tools}

        brochure_result = tool_by_name["search_brochure"].invoke(
            {"query": "filières"}
        )
        image_result = tool_by_name["search_images_by_text"].invoke(
            {"query": "campus"}
        )
        upload_result = tool_by_name["match_uploaded_image"].invoke(
            {"question": "décris la photo"}
        )

        self.assertEqual(brochure_result, "brochure: filières")
        self.assertEqual(
            image_result,
            "Image trouvée dans la brochure EMSI (page 5). Texte associé : campus",
        )
        self.assertEqual(upload_result, "matched: décris la photo")
        self.assertEqual(artifacts.sources[0]["page"], 9)
        self.assertEqual(artifacts.images[0]["file"], "image.jpg")

    def test_image_tools_distinguish_empty_search_from_found_image(self):
        tools = create_tools(
            AgentArtifacts(),
            brochure_search=lambda query: ([], ""),
            image_text_search=lambda query: ([], ""),
            image_caption_search=lambda query: (
                [{"file": "image.jpg", "page": 5, "context": "Mohammed EL RHABI"}],
                "",
            ),
        )
        tool_by_name = {item.name: item for item in tools}

        found = tool_by_name["search_images_by_caption"].invoke(
            {"query": "Mohammed EL RHABI"}
        )
        missing = tool_by_name["search_images_by_text"].invoke(
            {"query": "campus introuvable"}
        )

        self.assertIn("Image trouvée", found)
        self.assertIn("page 5", found)
        self.assertEqual(missing, "Aucune illustration pertinente trouvée.")

    def test_artifacts_respect_single_image_limit(self):
        artifacts = AgentArtifacts(max_images=1)
        artifacts.add_images(
            [
                {"file": "first.jpg"},
                {"file": "second.jpg"},
            ]
        )

        self.assertEqual([image["file"] for image in artifacts.images], ["first.jpg"])


if __name__ == "__main__":
    unittest.main()
