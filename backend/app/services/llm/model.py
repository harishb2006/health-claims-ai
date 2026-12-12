"""Build the chat model used for extraction and explanations (Gemini, or a local Ollama model).

The provider and model name come from Settings; nothing is hardcoded per call.
"""

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama

from ...core.config import Settings


def chat_model(settings: Settings):
    """The Gemini or OpenRouter chat model named in the settings."""
    if settings.chat_provider == "ollama":
        return ChatOllama(
            model=settings.ollama_model,
            base_url=settings.ollama_url,
            reasoning=False,
            temperature=0,
            num_ctx=16384,
            num_predict=4096,
            client_kwargs={"timeout": 180, "trust_env": False, "headers": {"Connection": "close"}},
        )
    if not settings.provider_api_key:
        raise ValueError("A server-side key is required for Gemini")
    return ChatGoogleGenerativeAI(
        model=settings.generation_model,
        api_key=settings.provider_api_key.get_secret_value(),
        timeout=45,
        max_retries=3,
        temperature=0,
        max_output_tokens=4096,
    )
