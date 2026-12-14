"""Unit and integration tests for Phase 10 validation & quality assurance."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont
import pytest

from app.core.config import Settings
from app.core.exceptions import ValidationPipelineError
from app.orchestration import SPECIALIST_AGENT_NAMES, analyze_screenshot
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult, SpecialistFinding
from app.validation import (
    QualityScorer,
    ValidationConfig,
    ValidationPipeline,
    run_validation_pipeline,
)


def _sample_analysis(
    specialist_results: dict[str, Any] | None = None,
    *,
    perception: dict[str, Any] | None = None,
    browser_analysis: dict[str, Any] | None = None,
    recommendations: dict[str, Any] | None = None,
    status: str = "success",
) -> dict[str, Any]:
    base_perception = perception or {
        "agent_name": "perception",
        "status": "success",
        "image_id": "shot-1",
        "components": [
            {"id": "COMP-001", "type": "button", "label": "Login", "visible_text": "Login"},
            {"id": "COMP-002", "type": "input", "label": "Email", "visible_text": "Email"},
        ],
    }
    return {
        "status": status,
        "perception": base_perception,
        "ocr_text": {"full_text": "Login Email Password Submit"},
        "specialist_results": specialist_results or {},
        "browser_analysis": browser_analysis,
        "recommendations": recommendations,
    }


def _finding(
    *,
    issue: str = "Low contrast on Login button text.",
    category: str = "contrast",
    severity: str = "high",
    evidence: str = "Screenshot shows light grey text on Login button at y=240.",
    recommendation: str = "Increase contrast ratio of the Login button text to at least 4.5:1.",
    confidence: float = 0.88,
    uncertain: bool = False,
) -> dict[str, Any]:
    return {
        "issue": issue,
        "category": category,
        "severity": severity,
        "evidence": evidence,
        "recommendation": recommendation,
        "confidence": confidence,
        "uncertain": uncertain,
    }


def test_1_valid_findings_pass_with_confirmed_evidence() -> None:
    """1. Grounded visual/OCR findings are validated cleanly and quality score is high."""
    analysis = _sample_analysis(
        specialist_results={
            "visual_design": {
                "status": "success",
                "findings": [_finding(confidence=0.92)],
            },
            "usability": {"status": "success", "findings": []},
            "accessibility": {"status": "success", "findings": []},
            "ux_heuristics": {"status": "success", "findings": []},
            "content_architecture": {"status": "success", "findings": []},
        },
        recommendations={
            "status": "success",
            "findings": [
                {
                    "issue": "Low contrast on Login button text.",
                    "category": "contrast",
                    "severity": "high",
                    "evidence": "Login button text",
                    "recommendation": "Increase contrast ratio of the Login button text to meet 4.5:1.",
                    "confidence": 0.90,
                }
            ],
        },
    )

    result = run_validation_pipeline(analysis)

    assert result["validation_status"] == "completed"
    assert result["overall_quality_score"] >= 80
    assert result["metrics"]["total_findings"] == 1
    assert result["metrics"]["validated_findings"] == 1
    assert result["metrics"]["rejected_findings"] == 0
    item = result["validated_findings"][0]
    assert item["validation_status"] == "validated"
    assert item["verification_status"] == "confirmed"
    assert item["evidence_quality"] == "strong"
    assert item["confidence_is_estimated"] is True


def test_2_missing_evidence_rejected_and_behavioral_without_browser_flagged() -> None:
    """2. Empty/placeholder evidence is rejected; unverified behavioral claims cannot be confirmed."""
    analysis = _sample_analysis(
        specialist_results={
            "accessibility": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Poor button styling.",
                        category="styling",
                        severity="medium",
                        evidence="N/A",
                        confidence=0.80,
                    ),
                    _finding(
                        issue="Keyboard trap occurs when tabbing past Email input.",
                        category="keyboard",
                        severity="high",
                        evidence="Screenshot shows an Email input box in form.",
                        confidence=0.82,
                    ),
                ],
            }
        }
    )

    result = run_validation_pipeline(analysis)

    assert result["metrics"]["rejected_findings"] == 1
    assert result["metrics"]["needs_review"] == 1
    by_issue = {f["issue"]: f for f in result["validated_findings"]}
    assert by_issue["Poor button styling."]["validation_status"] == "rejected"
    assert by_issue["Poor button styling."]["evidence_quality"] == "missing"

    behavioral = by_issue["Keyboard trap occurs when tabbing past Email input."]
    assert behavioral["validation_status"] == "needs_review"
    assert behavioral["verification_status"] == "potential_issue"
    assert behavioral["evidence_quality"] == "partial"


def test_3_low_confidence_and_configurable_thresholds() -> None:
    """3. Low confidence (<0.50 or custom threshold) marks findings uncertain; inflated high confidence flagged."""
    analysis = _sample_analysis(
        specialist_results={
            "usability": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Icon meaning might confuse new users.",
                        category="clarity",
                        severity="low",
                        evidence="Screenshot top-right icon next to Login label.",
                        confidence=0.42,
                    ),
                    _finding(
                        issue="Subtle hierarchy imbalance.",
                        category="hierarchy",
                        severity="low",
                        evidence="General layout intuition.",
                        confidence=0.95,
                    ),
                ],
            }
        }
    )

    result = run_validation_pipeline(analysis)
    by_issue = {f["issue"]: f for f in result["validated_findings"]}

    low_item = by_issue["Icon meaning might confuse new users."]
    assert low_item["confidence_tier"] == "low"
    assert low_item["validation_status"] == "uncertain"

    inflated = by_issue["Subtle hierarchy imbalance."]
    assert inflated["confidence_tier"] == "high"
    assert inflated["evidence_quality"] == "weak"
    assert inflated["validation_status"] == "needs_review"

    custom_cfg = ValidationConfig(
        high_confidence_threshold=0.95,
        good_confidence_threshold=0.85,
        moderate_confidence_threshold=0.70,
    )
    custom_res = ValidationPipeline(config=custom_cfg).run(
        _sample_analysis(
            specialist_results={
                "usability": {
                    "status": "success",
                    "findings": [
                        _finding(
                            issue="Spacing tightness around Login button.",
                            severity="medium",
                            evidence="Screenshot shows Login button y=240.",
                            confidence=0.65,
                        )
                    ],
                }
            }
        )
    )
    assert custom_res["validated_findings"][0]["confidence_tier"] == "low"
    assert custom_res["validated_findings"][0]["validation_status"] == "uncertain"


def test_4_incorrect_or_overstated_severity_flagged() -> None:
    """4. Overstated severity without evidence and invalid severity strings are flagged cleanly."""
    analysis = _sample_analysis(
        specialist_results={
            "visual_design": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Cosmetic border polish opportunity on card.",
                        category="polish",
                        severity="critical",
                        evidence="Border color looks slightly muted in screenshot.",
                        confidence=0.80,
                    ),
                    _finding(
                        issue="Alignment off by 2px.",
                        category="alignment",
                        severity="urgent",
                        evidence="Screenshot shows Email input misaligned by 2px.",
                        confidence=0.80,
                    ),
                ],
            }
        }
    )

    result = run_validation_pipeline(analysis)
    by_issue = {f["issue"]: f for f in result["validated_findings"]}

    overstated = by_issue["Cosmetic border polish opportunity on card."]
    assert overstated["severity"] == "critical"
    assert overstated["recommended_severity"] == "low"
    assert overstated["severity_assessment"] == "overstated_impact"
    assert overstated["validation_status"] == "needs_review"

    invalid_sev = by_issue["Alignment off by 2px."]
    assert invalid_sev["severity_assessment"] == "invalid_severity"
    assert invalid_sev["recommended_severity"] == "medium"
    assert invalid_sev["validation_status"] == "needs_review"


def test_5_duplicate_findings_merged_preserving_sources_without_merging_distinct() -> None:
    """5. Cross-agent duplicates are grouped with source attribution; distinct targets stay separate."""
    analysis = _sample_analysis(
        specialist_results={
            "visual_design": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Insufficient contrast between text and background on Login button.",
                        category="contrast",
                        severity="high",
                        evidence="Screenshot shows pale text on Login button at y=240.",
                        confidence=0.89,
                    )
                ],
            },
            "accessibility": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Text color on Login button does not provide sufficient contrast.",
                        category="contrast_wcag",
                        severity="high",
                        evidence="Screenshot shows Login button contrast appears weak.",
                        confidence=0.84,
                    ),
                    _finding(
                        issue="Email input is missing an explicit visible label.",
                        category="labels",
                        severity="high",
                        evidence="OCR shows placeholder inside Email box without external label.",
                        confidence=0.87,
                    ),
                ],
            },
        }
    )

    result = run_validation_pipeline(analysis)

    assert result["metrics"]["total_findings"] == 3
    assert result["metrics"]["duplicate_findings"] == 1
    assert len(result["duplicate_groups"]) == 1
    group = result["duplicate_groups"][0]
    assert set(group["source_agents"]) == {"visual_design", "accessibility"}
    assert "Email input" not in group["canonical_issue"]

    by_issue = {f["issue"]: f for f in result["validated_findings"]}
    assert by_issue["Email input is missing an explicit visible label."]["validation_status"] == "validated"
    assert by_issue["Text color on Login button does not provide sufficient contrast."]["validation_status"] == "duplicate"
    assert set(by_issue["Insufficient contrast between text and background on Login button."]["source_agents"]) == {
        "visual_design",
        "accessibility",
    }


def test_6_contradictions_and_functional_vs_usability_distinction() -> None:
    """6. Opposing agent claims trigger review; working browser nav does not refute unclear navigation UX."""
    analysis = _sample_analysis(
        specialist_results={
            "visual_design": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Submit button is visible at bottom of form.",
                        category="visibility",
                        severity="info",
                        evidence="Screenshot bottom region shows Submit button.",
                        confidence=0.90,
                    )
                ],
            },
            "usability": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Submit button is missing from the form.",
                        category="visibility",
                        severity="high",
                        evidence="Screenshot form area lacks clear submit control.",
                        confidence=0.80,
                    ),
                    _finding(
                        issue="Navigation menu labels are unclear and ambiguous.",
                        category="navigation",
                        severity="medium",
                        evidence="Screenshot header menu shows vague icon-only items.",
                        confidence=0.83,
                    ),
                ],
            },
        },
        browser_analysis={
            "status": "success",
            "navigation_results": [
                {"label": "Home", "destination_type": "internal", "status": "ok", "http_status": 200},
                {"label": "Items", "destination_type": "internal", "status": "ok", "http_status": 200},
            ],
        },
    )

    result = run_validation_pipeline(analysis)
    contras = result["contradictions"]

    opposing = [c for c in contras if c["contradiction_type"] == "opposing_agent_claims"]
    assert len(opposing) == 1
    assert opposing[0]["requires_manual_review"] is True

    func_vs_ux = [c for c in contras if c["contradiction_type"] == "functional_vs_usability"]
    assert len(func_vs_ux) == 1
    assert func_vs_ux[0]["functional_vs_usability"] is True
    assert func_vs_ux[0]["requires_manual_review"] is False

    by_issue = {f["issue"]: f for f in result["validated_findings"]}
    assert by_issue["Navigation menu labels are unclear and ambiguous."]["validation_status"] == "validated"
    assert by_issue["Submit button is missing from the form."]["validation_status"] == "needs_review"


def test_7_invalid_generic_unrelated_and_contradictory_recommendations() -> None:
    """7. Generic, unrelated, and mutually contradictory recommendations are caught cleanly."""
    analysis = _sample_analysis(
        specialist_results={
            "usability": {
                "status": "success",
                "findings": [
                    _finding(
                        issue="Search bar in header lacks clear visual border.",
                        category="search",
                        severity="medium",
                        evidence="Screenshot header shows faint Search input.",
                        recommendation="Add high-contrast border to the header Search input.",
                        confidence=0.88,
                    )
                ],
            }
        },
        recommendations={
            "status": "success",
            "findings": [
                {
                    "issue": "General polish",
                    "category": "general",
                    "severity": "low",
                    "recommendation": "Improve UI",
                },
                {
                    "issue": "Dark mode setting",
                    "category": "theming",
                    "severity": "low",
                    "recommendation": "Add a dark mode toggle inside the user profile settings menu.",
                },
                {
                    "issue": "Search visibility",
                    "category": "search",
                    "severity": "medium",
                    "recommendation": "Keep and expand the search bar in the header with clearer border.",
                },
                {
                    "issue": "Search clutter",
                    "category": "search",
                    "severity": "medium",
                    "recommendation": "Remove the search bar from the header completely.",
                },
            ],
        },
    )

    result = run_validation_pipeline(analysis)
    recs = {r["recommendation"]: r for r in result["recommendation_validation"]}

    assert recs["Improve UI"]["is_generic"] is True
    assert recs["Add a dark mode toggle inside the user profile settings menu."]["is_unrelated"] is True
    assert recs["Add a dark mode toggle inside the user profile settings menu."]["status"] == "invalid_unrelated"
    assert recs["Keep and expand the search bar in the header with clearer border."]["status"] == "contradictory"
    assert recs["Remove the search bar from the header completely."]["status"] == "contradictory"


def test_8_and_9_empty_analysis_and_partial_agent_failures() -> None:
    """8 & 9. Empty findings and partial specialist failures validate without crashing."""
    empty_res = run_validation_pipeline(_sample_analysis(specialist_results={}))
    assert empty_res["validation_status"] == "completed"
    assert empty_res["metrics"]["total_findings"] == 0
    assert empty_res["overall_quality_score"] >= 80

    partial_res = run_validation_pipeline(
        _sample_analysis(
            status="partial_success",
            specialist_results={
                "visual_design": {"status": "success", "findings": [_finding()]},
                "usability": None,
                "accessibility": None,
                "ux_heuristics": {"status": "success", "findings": []},
                "content_architecture": {"status": "success", "findings": []},
            },
            recommendations={
                "status": "success",
                "findings": [
                    {
                        "issue": "Contrast",
                        "category": "contrast",
                        "severity": "high",
                        "recommendation": "Increase Login button text contrast ratio to 4.5:1.",
                    }
                ],
            },
        )
    )
    assert partial_res["validation_status"] == "completed"
    assert partial_res["metrics"]["validated_findings"] == 1
    assert partial_res["quality_metrics"]["specialist_agent_coverage"] < 1.0


def test_10_invalid_json_and_malformed_payloads_rejected() -> None:
    """10. Corrupted JSON strings and malformed schema structures raise ValidationPipelineError."""
    with pytest.raises(ValidationPipelineError):
        run_validation_pipeline("{invalid json payload")

    with pytest.raises(ValidationPipelineError):
        run_validation_pipeline({"specialist_results": ["not-a-dict"]})

    with pytest.raises(ValidationPipelineError):
        run_validation_pipeline({"specialist_results": {"visual_design": {"findings": "not-a-list"}}})


def test_11_quality_scoring_formula_and_custom_weights() -> None:
    """11. QualityScorer weights apply deterministically and strictly measure analysis quality."""
    heavy_evidence_cfg = ValidationConfig(
        quality_weights={
            "evidence_completeness": 0.70,
            "confidence_quality": 0.05,
            "finding_consistency": 0.05,
            "uniqueness": 0.05,
            "recommendation_relevance": 0.05,
            "validation_coverage": 0.10,
        }
    )
    analysis = _sample_analysis(
        specialist_results={
            "visual_design": {"status": "success", "findings": [_finding(evidence="N/A", confidence=0.95)]}
        }
    )
    res_heavy = ValidationPipeline(config=heavy_evidence_cfg).run(analysis)
    res_default = run_validation_pipeline(analysis)

    assert res_heavy["quality_metrics"]["score_scope"] == "analysis_quality_not_website_quality"
    assert 0 <= res_heavy["overall_quality_score"] <= 100
    assert res_heavy["overall_quality_score"] < res_default["overall_quality_score"]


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


def _create_shot(path: Path) -> Path:
    img = Image.new("RGB", (600, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), "Login Form", fill=(0, 0, 0), font=ImageFont.load_default(size=24))
    img.save(path, format="PNG")
    return path


def _mock_agents_for_phase10() -> dict[str, Any]:
    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="p10-shot",
        interface_description="Login form with Submit button.",
    )

    specs: dict[str, Any] = {}
    for name in SPECIALIST_AGENT_NAMES:
        m = MagicMock()
        findings = (
            [
                SpecialistFinding(
                    issue="Low contrast on Login text.",
                    category="contrast",
                    severity="high",
                    evidence="Screenshot shows Login text at top with low contrast.",
                    recommendation="Increase contrast ratio of Login text to 4.5:1.",
                    confidence=0.88,
                )
            ]
            if name in {"visual_design", "accessibility"}
            else []
        )
        m.run.return_value = SpecialistAgentResult(
            agent_name=name,
            status="success",
            summary=f"{name} completed",
            findings=findings,
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
        )
        specs[name] = m

    rec = MagicMock()
    rec.consolidate.return_value = SpecialistAgentResult(
        agent_name="recommendation",
        status="success",
        summary="Consolidated recommendations.",
        findings=[
            SpecialistFinding(
                issue="Low contrast on Login text.",
                category="contrast",
                severity="high",
                evidence="Visual design & accessibility findings",
                recommendation="Increase contrast ratio of Login text to at least 4.5:1.",
                confidence=0.90,
            )
        ],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    return {"perception": perc, **specs, "recommendation": rec}


def test_12_langgraph_integration_runs_validation_after_recommendation(tmp_path: Path) -> None:
    """12. LangGraph runs validation after Recommendation and keeps original agent results intact."""
    shot = _create_shot(tmp_path / "shot.png")
    result = analyze_screenshot(
        shot,
        image_id="p10-shot",
        agents=_mock_agents_for_phase10(),
        settings=_make_settings(tmp_path),
    )

    assert result["status"] == "success"
    assert result["execution_metadata"]["validation"] == "success"
    assert result["execution_metadata"]["agents"]["validation"] == "success"

    val = result["validation"]
    assert val["validation_status"] == "completed"
    assert val["metrics"]["total_findings"] == 2
    assert val["metrics"]["duplicate_findings"] == 1
    assert val["metrics"]["validated_findings"] == 1
    assert len(result["specialist_results"]["visual_design"]["findings"]) == 1
    assert len(result["specialist_results"]["accessibility"]["findings"]) == 1


def test_13_validation_pipeline_failure_preserves_original_analysis(tmp_path: Path) -> None:
    """13. If Validation fails in LangGraph, original analysis survives with explicit failure status."""
    shot = _create_shot(tmp_path / "shot_fail_val.png")
    failing_validator = MagicMock(side_effect=ValidationPipelineError("Simulated validator crash"))
    agents = {**_mock_agents_for_phase10(), "validation": failing_validator}

    result = analyze_screenshot(
        shot,
        image_id="p10-fail",
        agents=agents,
        settings=_make_settings(tmp_path),
    )

    # Original upstream results survive untouched
    assert result["status"] == "success"
    assert len(result["specialist_results"]["visual_design"]["findings"]) == 1
    assert len(result["recommendations"]["findings"]) == 1

    # Explicit validation failure recorded cleanly
    assert result["execution_metadata"]["validation"] == "failed"
    assert result["execution_metadata"]["agents"]["validation"] == "failed"
    assert result["validation"]["validation_status"] == "failed"
    assert any(err["stage"] == "validation" for err in result["errors"])
