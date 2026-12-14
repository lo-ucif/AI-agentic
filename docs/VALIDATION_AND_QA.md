# Validation & Quality Assurance Layer (Phase 10)

This document describes the modular **Validation & Quality Assurance** architecture (`backend/app/validation/`) added in **Phase 10** and its integration into the LangGraph multi-agent workflow.

---

## 1. Why Validation Is Necessary

LLM-based specialist agents can occasionally produce:

- Claims lacking concrete visual, OCR, or browser evidence.
- Speculative claims about runtime behavior (for example, keyboard traps or broken links) inferred purely from a static screenshot without Playwright confirmation.
- Overlapping findings reported independently by two or more specialist agents.
- Contradictory claims between agents or between static visual perception and browser inspection.
- Generic or ungrounded recommendations, or mutually conflicting design suggestions.

Validation separates **raw agent hypotheses** from **audited, traceable findings** without replacing or modifying any upstream agent.

---

## 2. Understanding False Positives

A **false positive** in automated UI/UX evaluation is an issue reported by an AI agent that either:

1. Lacks visible, textual, or behavioral support in the actual interface evidence,
2. Misinterprets a static screenshot as proof of a runtime interaction failure, or
3. Contradicts direct Perception or Browser DOM observations.

Instead of silently deleting questionable items, the Phase 10 pipeline retains every extracted finding with an explicit `validation_status` (`validated`, `needs_review`, `rejected`, `duplicate`, or `uncertain`) and explanation trail.

---

## 3. Modular Validation Architecture

| Module | Single Responsibility |
| :--- | :--- |
| `base_validator.py` | `ValidationConfig` (configurable thresholds and scoring weights), `NormalizedFinding`, `ValidationContext`, and `BaseValidator` contract. |
| `evidence_validator.py` | Verifies supporting evidence, tags `evidence_source` (`screenshot`, `OCR`, `browser`, `accessibility inspection`, `AI analysis`), distinguishes `confirmed` vs `potential_issue` vs `unsupported`, and flags behavioral claims lacking Playwright corroboration. |
| `confidence_validator.py` | Maps estimated AI confidence scores to configurable tiers (`>=0.90` high, `>=0.75` good, `>=0.50` moderate, `<0.50` low), marks uncertain/low-confidence items, and treats AI confidence explicitly as an estimated score rather than a calibrated probability (`confidence_is_estimated: True`). |
| `severity_validator.py` | Checks severity proportionality (`critical`, `high`, `medium`, `low`, `info`) against user/accessibility/functional impact and prevents severity inflation without supporting evidence. |
| `duplicate_validator.py` | Groups cross-agent findings describing the same underlying problem (preserving all `source_agents` in `duplicate_groups`) while avoiding false merges across distinct UI targets. |
| `consistency_validator.py` | Detects opposing claims across agents or vs Perception/Browser, while separating **functional correctness** (e.g., Playwright HTTP 200 navigation) from **usability quality** (e.g., ambiguous menu labels). |
| `recommendation_validator.py` | Checks that recommendations address surviving findings, flags generic/unrelated or contradictory proposals, and prioritizes valid items by impact (`P1`–`P5`) without inventing new problems. |
| `quality_scorer.py` | Computes six normalized sub-metrics and an overall **0–100 analysis quality score**. |
| `validation_pipeline.py` | Runs all validators sequentially on a LangGraph result payload and emits the standardized Phase 10 validation JSON. |

---

## 4. Quality Scoring Formula

> **Critical Distinction:** `overall_quality_score` measures the **reliability and completeness of the generated AI analysis**, **NOT** the usability quality of the evaluated website.

Weighted formula (default weights configurable via `ValidationConfig`):

$$\text{overall\_quality\_score} = \operatorname{round}\!\left(100 \times \frac{\sum_{i} w_i \cdot m_i}{\sum_{i} w_i}\right)$$

| Metric $m_i$ | Default Weight $w_i$ | Definition |
| :--- | :--- | :--- |
| `evidence_completeness` | `0.25` | Average evidence quality weight (`strong=1.0`, `good=0.85`, `partial=0.55`, `weak=0.25`, `missing=0.0`). |
| `confidence_quality` | `0.20` | Equally weighted combination of average valid confidence score and non-rejected/non-uncertain reliability. |
| `finding_consistency` | `0.20` | `1.0 - min(1.0, unresolved_contradictions / total_findings)` (functional-vs-usability notes do not penalize). |
| `uniqueness` | `0.10` | `1.0 - duplicate_rate` where `duplicate_rate = duplicate_findings / total_findings`. |
| `recommendation_relevance` | `0.15` | Fraction of consolidated recommendations verified as `valid` (grounded, specific, non-contradictory). |
| `validation_coverage` | `0.10` | Non-rejected finding ratio scaled by specialist agent coverage (`active_specialists / 5`). |

---

## 5. LangGraph Integration

```mermaid
flowchart TD
    START(["START"]) --> PERC["Perception Agent"]
    PERC -->|"success"| SPEC["5 Parallel Specialist Agents"]
    PERC -->|"failed"| AGG["aggregate_results_node"]
    SPEC --> BRW["Playwright Browser Analysis (Optional)"]
    BRW --> REC["Recommendation Agent"]
    REC --> VAL["validation_node (Phase 10 ValidationPipeline)"]
    VAL -->|"completed or isolated failure"| AGG
    AGG --> END(["END"])
```

- **Order:** `validation_node` executes immediately after `recommendation_node` and before `aggregate_results_node`.
- **Traceability:** Original upstream outputs (`perception`, `specialist_results`, `browser_analysis`, `recommendations`) are preserved untouched, while `final_result["validation"]` stores the separate Phase 10 audit object.
- **Fault Isolation:** If `validation_node` raises an error, `aggregate_results_node` preserves the original analysis results and returns `validation.validation_status = "failed"` and `execution_metadata.validation = "failed"`.

---

## 6. Running Validation & Tests (PowerShell)

```powershell
cd backend
# Run Phase 10 validation unit & LangGraph integration tests
uv run pytest tests/test_validation.py -v

# Run standalone validation on a saved LangGraph result dictionary
uv run python -c "import json; from app.validation import run_validation_pipeline; print(json.dumps(run_validation_pipeline({'specialist_results': {}}), indent=2))"
```
