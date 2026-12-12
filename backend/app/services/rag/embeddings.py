"""Gemini embeddings for policy indexing and search queries.

The model name and vector size come from Settings.
"""

from google import genai
from google.genai import types

from ...core.config import Settings


class GeminiEmbeddings:
    """Turns text into vectors for meaning-based search."""

    def __init__(self, settings: Settings):
        """Set up the Gemini client."""
        if not settings.provider_api_key:
            raise ValueError("Set CLAIMS_PROVIDER_API_KEY to index with Gemini")
        self.client = genai.Client(
            api_key=settings.provider_api_key.get_secret_value(), http_options=types.HttpOptions(timeout=30_000)
        )
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        # Embedding 2 may aggregate multimodal parts. One input guarantees one vector.
        """Return one vector for each text."""
        config = types.EmbedContentConfig(output_dimensionality=self.dimensions)
        vectors = []
        for text in texts:
            result = self.client.models.embed_content(model=self.model, contents=text, config=config)
            if not result.embeddings or len(result.embeddings) != 1:
                raise ValueError("Unexpected Gemini embedding count")
            vectors.append(result.embeddings[0].values)
        return vectors
