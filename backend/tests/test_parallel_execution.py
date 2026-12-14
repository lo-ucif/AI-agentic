"""Tests verifying true parallel execution and thread-safe state reducers in LangGraph."""

from pathlib import Path
import threading
import time
from typing import Any
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.orchestration import SPECIALIST_AGENT_NAMES, analyze_screenshot
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="groq",
        llm_api_key="gsk_test_dummy_key_123456",
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="openai/gpt-oss-20b",
        ocr_default_language="eng",
        upload_dir=str(tmp_path / "uploads"),
        processed_dir=str(tmp_path / "processed"),
        annotated_dir=str(tmp_path / "annotated"),
        ocr_dir=str(tmp_path / "ocr"),
        perception_dir=str(tmp_path / "perception"),
    )


def _create_screenshot(path: Path) -> Path:
    img = Image.new("RGB", (600, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), "Dashboard", fill=(0, 0, 0), font=ImageFont.load_default(size=28))
    img.save(path, format="PNG")
    return path


def test_five_specialist_agents_execute_in_parallel_before_recommendation(tmp_path: Path) -> None:
    """9. Prove all 5 specialist branches run concurrently and finish before Recommendation."""
    shot = _create_screenshot(tmp_path / "parallel.png")

    barrier = threading.Barrier(len(SPECIALIST_AGENT_NAMES), timeout=5.0)
    execution_order: list[str] = []
    lock = threading.Lock()

    mock_perception = MagicMock()

    def _run_perception(*args: Any, **kwargs: Any) -> PerceptionResult:
        with lock:
            execution_order.append("perception")
        return PerceptionResult(
            agent_name="perception",
            status="success",
            image_id="par-1",
            interface_description="Dashboard",
        )

    mock_perception.run.side_effect = _run_perception

    def _make_parallel_specialist(name: str) -> MagicMock:
        mock = MagicMock()

        def _run(*args: Any, **kwargs: Any) -> SpecialistAgentResult:
            # All 5 threads must arrive at the barrier simultaneously; sequential execution would timeout.
            barrier.wait()
            time.sleep(0.02)
            with lock:
                execution_order.append(name)
            return SpecialistAgentResult(
                agent_name=name,
                status="success",
                summary=f"{name} parallel OK",
                findings=[],
                execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.02},
            )

        mock.run.side_effect = _run
        return mock

    mock_recommendation = MagicMock()

    def _run_recommendation(results: list[Any], **kwargs: Any) -> SpecialistAgentResult:
        with lock:
            execution_order.append("recommendation")
        return SpecialistAgentResult(
            agent_name="recommendation",
            status="success",
            summary="Consolidated parallel outputs",
            findings=[],
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
        )

    mock_recommendation.consolidate.side_effect = _run_recommendation

    agents = {
        "perception": mock_perception,
        **{name: _make_parallel_specialist(name) for name in SPECIALIST_AGENT_NAMES},
        "recommendation": mock_recommendation,
    }

    result = analyze_screenshot(shot, image_id="par-1", agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "success"
    assert execution_order[0] == "perception"
    assert set(execution_order[1:6]) == set(SPECIALIST_AGENT_NAMES)
    assert execution_order[-1] == "recommendation"
    assert all(result["execution_metadata"]["agents"][name] == "success" for name in SPECIALIST_AGENT_NAMES)
