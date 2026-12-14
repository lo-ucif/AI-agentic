"""Service coordinating screenshot, metadata, OCR, and the Interface Perception Agent."""

import logging

from app.agents.perception_agent import InterfacePerceptionAgent, model_supports_vision
from app.core.config import Settings, get_settings
from app.core.exceptions import AgentResultNotFoundError, PromptNotFoundError
from app.ocr.ocr_engine import is_tesseract_available
from app.ocr.ocr_service import OCRService
from app.prompts import load_system_prompt
from app.schemas.perception import (
    PerceptionInput,
    PerceptionResult,
    PerceptionStatusResponse,
)
from app.services.llm_client import LLMClient
from app.vision.image_metadata import extract_image_metadata
from app.vision.image_quality import analyze_image_quality
from app.vision.image_validator import (
    find_uploaded_image,
    safe_resolve_storage_path,
    validate_safe_id,
)

logger = logging.getLogger(__name__)


class PerceptionService:
    """Coordinates Phase 03 image data, Phase 04 OCR results, and Phase 06 Perception Agent."""

    def __init__(
        self,
        settings: Settings | None = None,
        agent: InterfacePerceptionAgent | None = None,
        ocr_service: OCRService | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._agent = agent
        self._ocr_service = ocr_service or OCRService(settings=self._settings)

    def _get_agent(self) -> InterfacePerceptionAgent:
        if self._agent is None:
            client = LLMClient(settings=self._settings)
            self._agent = InterfacePerceptionAgent(llm_client=client, settings=self._settings)
        return self._agent

    def get_status(self) -> PerceptionStatusResponse:
        """Report readiness of Perception Agent, prompt, LLM, vision capability, and OCR."""
        try:
            load_system_prompt("perception")
            prompt_available = True
        except Exception:
            prompt_available = False

        llm_configured = self._settings.is_llm_configured()
        vision_supported = (
            model_supports_vision(self._settings.llm_model, self._settings)
            if llm_configured
            else False
        )
        ocr_available = is_tesseract_available(self._settings)
        available = prompt_available and llm_configured and ocr_available

        if available:
            msg = (
                "Interface Perception Agent is ready "
                f"({'vision + OCR' if vision_supported else 'OCR + metadata text-only mode'})."
            )
        else:
            missing = []
            if not prompt_available:
                missing.append("perception system prompt")
            if not llm_configured:
                missing.append("LLM configuration")
            if not ocr_available:
                missing.append("Tesseract OCR")
            msg = f"Interface Perception Agent unavailable; missing: {', '.join(missing)}."

        return PerceptionStatusResponse(
            available=available,
            agent_name="perception",
            prompt_available=prompt_available,
            llm_configured=llm_configured,
            configured_provider=self._settings.llm_provider or None,
            configured_model=self._settings.llm_model or None,
            vision_supported=vision_supported,
            ocr_available=ocr_available,
            message=msg,
        )

    def analyze_image(
        self,
        image_id: str,
        *,
        use_vision: bool | None = None,
        model: str | None = None,
    ) -> PerceptionResult:
        """Retrieve screenshot, metadata, quality, and OCR results, run Agent, and persist output."""
        safe_id = validate_safe_id(image_id, "image_id")

        image_path, _ = find_uploaded_image(safe_id, settings=self._settings)
        logger.info("Screenshot retrieved: image_id=%s", safe_id)

        metadata = extract_image_metadata(image_path)
        quality = analyze_image_quality(image_path)

        ocr_results = self._ocr_service.get_results(safe_id)
        logger.info(
            "OCR results retrieved: image_id=%s words=%d",
            safe_id,
            ocr_results.total_detected_words,
        )

        perception_input = PerceptionInput.from_sources(
            image_id=safe_id,
            metadata=metadata,
            ocr=ocr_results,
            quality=quality,
        )

        agent = self._get_agent()
        result = agent.run(
            perception_input,
            image_path=image_path,
            use_vision=use_vision,
            model=model,
        )

        perception_dir = self._settings.get_perception_dir()
        result_path = safe_resolve_storage_path(perception_dir, f"{safe_id}.perception.json")
        result_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result

    def get_results(self, image_id: str) -> PerceptionResult:
        """Retrieve previously persisted Perception Agent results for image_id."""
        safe_id = validate_safe_id(image_id, "image_id")
        perception_dir = self._settings.get_perception_dir()
        result_path = safe_resolve_storage_path(perception_dir, f"{safe_id}.perception.json")

        if not result_path.is_file():
            raise AgentResultNotFoundError(
                f"No perception results found for image '{safe_id}'. "
                f"Run POST /api/v1/agents/perception/{safe_id}/analyze first."
            )

        return PerceptionResult.model_validate_json(result_path.read_text(encoding="utf-8"))
