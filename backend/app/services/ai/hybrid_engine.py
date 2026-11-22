import logging
from typing import Any

from app.config import get_settings
from app.schemas import CoachChatMessage, CoachChatResponse
from app.services.ai.base import BaseAIEngine
from app.services.ai.gemini_engine import GeminiAIEngine
from app.services.ai.groq_engine import GroqAIEngine

logger = logging.getLogger(__name__)


class HybridAIEngine(BaseAIEngine):
    # Kétlépcsős AI motor: elsődlegesen a Google Gemini Flash modellt kérdezi le,
    # ha pedig hálózati hiba vagy kvótatúllépés történik, automatikusan átvált a Groq motorra.
    

    def __init__(self) -> None:
        settings = get_settings()
        self.gemini_engine: GeminiAIEngine | None = None
        if settings.gemini_api_key and settings.gemini_api_key.strip():
            try:
                self.gemini_engine = GeminiAIEngine(
                    api_key=settings.gemini_api_key,
                    model=settings.gemini_model,
                )
                logger.info("HybridAIEngine: Google Gemini engine initialized as primary.")
            except Exception as e:
                logger.warning("HybridAIEngine: Could not initialize Gemini engine: %s", e)

        self.groq_engine: GroqAIEngine | None = None
        if settings.groq_api_key and settings.groq_api_key.strip():
            try:
                self.groq_engine = GroqAIEngine(
                    api_key=settings.groq_api_key,
                    model=settings.groq_model,
                )
                logger.info("HybridAIEngine: Groq LPU engine initialized.")
            except Exception as e:
                logger.warning("HybridAIEngine: Could not initialize Groq engine: %s", e)

    @property
    def is_configured(self) -> bool:
        gemini_ok = bool(self.gemini_engine and getattr(self.gemini_engine, "is_configured", True))
        groq_ok = bool(self.groq_engine and getattr(self.groq_engine, "is_configured", True))
        return gemini_ok or groq_ok

    def generate_coach_reply(
        self,
        user_context: dict[str, Any],
        message: str,
        history: list[CoachChatMessage],
        language: str | None = None,
    ) -> CoachChatResponse:
        gemini_ok = bool(self.gemini_engine and getattr(self.gemini_engine, "is_configured", True))
        groq_ok = bool(self.groq_engine and getattr(self.groq_engine, "is_configured", True))

        if not gemini_ok and not groq_ok:
            raise ValueError(
                "Neither GEMINI_API_KEY nor GROQ_API_KEY is configured in backend settings."
            )

        # Google Gemini Flash lekérdezése, ha konfigurálva van
        if gemini_ok and self.gemini_engine is not None:
            try:
                logger.info("HybridAIEngine: querying Google Gemini Flash...")
                return self.gemini_engine.generate_coach_reply(
                    user_context=user_context,
                    message=message,
                    history=history,
                    language=language,
                )
            except Exception as gemini_err:
                if groq_ok and self.groq_engine is not None:
                    logger.warning(
                        "HybridAIEngine: Gemini transient error (%s). Seamlessly failing over to Groq LPU engine...",
                        gemini_err,
                    )
                else:
                    logger.exception(
                        "HybridAIEngine: Gemini request failed and Groq fallback is not configured: %s",
                        gemini_err,
                    )
                    fallback_text = (
                        "Sajnálom, átmeneti kapcsolódási hiba történt. Kérlek próbáld újra egy pillanat múlva!"
                        if language != "en"
                        else "Sorry, a temporary connection error occurred. Please try again in a moment!"
                    )
                    return CoachChatResponse(
                        reply_text=fallback_text,
                        quick_replies=(
                            ["Újrapróbálkozom", "Ma milyen edzésem van?"]
                            if language != "en"
                            else ["Try again", "What is my workout today?"]
                        ),
                    )

        # Automatikus tartalék vagy egyedüli motor: Groq
        if groq_ok and self.groq_engine is not None:
            logger.info("HybridAIEngine: querying Groq LPU engine...")
            return self.groq_engine.generate_coach_reply(
                user_context=user_context,
                message=message,
                history=history,
                language=language,
            )

        raise ValueError(
            "Neither GEMINI_API_KEY nor GROQ_API_KEY is configured in backend settings."
        )

