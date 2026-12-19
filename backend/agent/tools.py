from dataclasses import dataclass, field
from typing import Callable

from langchain_core.tools import tool

SearchResult = tuple[list[dict], str]


def image_search_result(images: list[dict], context: str, not_found: str) -> str:
    if not images:
        return context or not_found
    return "\n\n".join(
        f"Image trouvée dans la brochure EMSI (page {image.get('page', '?')}). "
        f"Texte associé : {image.get('context') or '(aucun texte associé)'}"
        for image in images
    )


@dataclass
class AgentArtifacts:
    _sources: dict[tuple[int, str], dict] = field(default_factory=dict)
    _images: dict[str, dict] = field(default_factory=dict)
    max_images: int = 4

    def add_sources(self, sources: list[dict]) -> None:
        for source in sources:
            self._sources[(source["page"], source["text"])] = source

    def add_images(self, images: list[dict]) -> None:
        for image in images:
            if image["file"] in self._images:
                continue
            if len(self._images) >= self.max_images:
                break
            self._images[image["file"]] = image

    @property
    def sources(self) -> list[dict]:
        return list(self._sources.values())

    @property
    def images(self) -> list[dict]:
        return list(self._images.values())


def create_tools(
    artifacts: AgentArtifacts,
    *,
    brochure_search: Callable[[str], SearchResult],
    image_text_search: Callable[[str], SearchResult],
    image_caption_search: Callable[[str], SearchResult],
    uploaded_image_match: Callable[[str], tuple[str, list[dict]]] | None = None,
) -> list:
    @tool
    def search_brochure(query: str) -> str:
        """Recherche les faits de la brochure EMSI correspondant à la question."""
        sources, context = brochure_search(query)
        artifacts.add_sources(sources)
        return context or "Aucun extrait pertinent trouvé dans la brochure."

    @tool
    def search_images_by_text(query: str) -> str:
        """Recherche des images EMSI et indique explicitement les pages trouvées."""
        images, context = image_text_search(query)
        artifacts.add_images(images)
        return image_search_result(
            images, context, "Aucune illustration pertinente trouvée."
        )

    @tool
    def search_images_by_caption(query: str) -> str:
        """Recherche des images EMSI à partir de leurs légendes et textes associés."""
        images, context = image_caption_search(query)
        artifacts.add_images(images)
        return image_search_result(images, context, "Aucune légende pertinente trouvée.")

    tools = [search_brochure, search_images_by_text, search_images_by_caption]
    if uploaded_image_match is not None:
        @tool
        def match_uploaded_image(question: str) -> str:
            """Compare la photo jointe aux images de la brochure et la décrit."""
            result, images = uploaded_image_match(question)
            artifacts.add_images(images)
            return result

        tools.append(match_uploaded_image)
    return tools
