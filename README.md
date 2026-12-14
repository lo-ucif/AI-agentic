# Usability Evaluator — Agentic AI System for Automatic Usability Evaluation

An Agentic AI system for automatic usability evaluation of graphical interfaces (Web and Mobile). The system is designed to analyze interface screenshots, detect usability issues, evaluate accessibility and usability heuristics, and produce structured reports with evidence and actionable recommendations.

> **Current Status:** **Agent Context & API Optimization** (Per-agent dedicated API key isolation, centralized `AgentContextController` with strict role schemas & token budgets, local `ocr_optimizer`, per-key `RateLimitManager` with 429 exponential backoff + 413 payload shrink-and-retry, `GET /api/system/agents-status`, and React 6-tab optimization telemetry panel) built atop completed Phases 01–13.

---

## Architecture Overview

In future phases, a **LangGraph** workflow will coordinate 7 specialized AI agents:

1. **Interface Perception Agent** — detects UI components and extracts text/visual structure.
2. **Layout Analysis Agent** — evaluates alignment, spacing, visual hierarchy, and layout balance.
3. **Accessibility Agent** — checks contrast, readability, and accessibility compliance.
4. **Heuristic Evaluation Agent** — evaluates interfaces against established usability heuristics.
5. **Interaction Simulation Agent** — simulates user flows and interaction behavior via Playwright.
6. **Recommendation Agent** — generates prioritized, actionable UX/UI improvement recommendations.
7. **Validation Agent** — cross-checks findings, evidence, and final report consistency.

The backend is built with **Python + FastAPI**, and the frontend uses **React + Vite + TypeScript + Tailwind CSS** (`frontend/`).

---

## Technologies Used

### Backend (Phases 01–12)
- **Python 3.11+** (tested with Python 3.13 via `uv`)
- **uv** — fast Python environment and dependency manager
- **FastAPI** & **Uvicorn** — API framework and ASGI server
- **OpenAI Python SDK (`openai`)** — provider-independent OpenAI-compatible LLM client
- **Pydantic** & **python-dotenv** — configuration and data modeling
- **OpenCV (`opencv-python`)** & **Pillow** — screenshot validation, metadata, preprocessing, quality checks, and annotation
- **Tesseract OCR** & **pytesseract** — visible text and bounding-box extraction
- **Playwright** — headless browser automation
- **LangGraph** — stateful multi-agent orchestration (for upcoming phases)
- **pytest** — automated testing

### Frontend (Planned)
- **React + Vite + TypeScript** (not yet generated in Phase 01)

---

## Folder Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI entry point (/health + /api/v1)
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   └── routes/
│   │   │       ├── __init__.py  # Aggregated /api/v1 router
│   │   │       ├── llm.py       # LLM status & test endpoints
│   │   │       ├── images.py    # Image upload, metadata, preprocess, quality, preview
│   │   │       ├── ocr.py       # OCR status, extract & saved results endpoints
│   │   │       └── perception.py# Perception Agent status, analyze & results endpoints
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py        # Application, LLM, image & OCR settings (.env)
│   │   │   └── exceptions.py    # Custom LLM, image & OCR exceptions
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── agent_credentials.py # Per-agent isolated API keys, fingerprints & token budgets
│   │   │   ├── analysis_service.py  # Background workflow runner & persistent analysis store
│   │   │   ├── context_controller.py# Centralized role-scoped context projection & shrink control
│   │   │   ├── llm_client.py        # OpenAI-compatible client wrapper (key & queue aware)
│   │   │   ├── llm_service.py       # High-level text generation & connection check
│   │   │   ├── perception_service.py# Coordinates image, OCR & Perception Agent
│   │   │   └── rate_limit_manager.py# Per-key concurrency queues, 429 backoff & telemetry
│   │   ├── schemas/
│   │   │   ├── __init__.py
│   │   │   ├── perception.py        # Pydantic models for Perception Agent I/O
│   │   │   └── specialist_agents.py # Shared schemas for Phase 07 specialist agents
│   │   ├── vision/
│   │   │   ├── __init__.py
│   │   │   ├── image_validator.py     # Upload validation, sanitization & storage
│   │   │   ├── image_loader.py        # OpenCV loading & decoding verification
│   │   │   ├── image_metadata.py      # Width, height, aspect ratio, format, mode
│   │   │   ├── image_preprocessor.py  # Resize, grayscale, normalize, crop, color space
│   │   │   ├── image_quality.py       # Resolution, brightness, contrast, Laplacian blur
│   │   │   └── image_annotator.py     # Manual bounding box & label drawing utility
│   │   ├── ocr/
│   │   │   ├── __init__.py
│   │   │   ├── ocr_models.py    # Pydantic OCR schemas
│   │   │   ├── ocr_engine.py    # Tesseract detection, config & image_to_data
│   │   │   ├── ocr_optimizer.py # Local deduplication, noise stripping & UI role classification
│   │   │   ├── text_extractor.py# Word-level coordinate & confidence filtering
│   │   │   ├── text_processor.py# Whitespace normalization & line grouping
│   │   │   └── ocr_service.py   # Reusable extraction, persistence & status service
│   │   ├── prompts/
│   │   │   ├── __init__.py
│   │   │   ├── prompt_loader.py # Safe prompt loading & structural validation
│   │   │   ├── perception.txt
│   │   │   ├── layout_analysis.txt
│   │   │   ├── accessibility.txt
│   │   │   ├── heuristic_evaluation.txt
│   │   │   ├── interaction_simulation.txt
│   │   │   ├── recommendation.txt
│   │   │   ├── validation.txt
│   │   │   ├── visual_design_prompt.txt
│   │   │   ├── usability_prompt.txt
│   │   │   ├── accessibility_prompt.txt
│   │   │   ├── ux_heuristics_prompt.txt
│   │   │   ├── content_architecture_prompt.txt
│   │   │   └── recommendation_prompt.txt
│   │   ├── agents/
│   │   │   ├── __init__.py
│   │   │   ├── base_agent.py                # Shared BaseAgent (prompts, LLM, JSON, errors)
│   │   │   ├── perception_agent.py          # Interface Perception Agent (Phase 06)
│   │   │   ├── visual_design_agent.py       # Visual Design Agent (Phase 07)
│   │   │   ├── usability_agent.py           # Usability Agent (Phase 07)
│   │   │   ├── accessibility_agent.py       # Accessibility Agent (Phase 07)
│   │   │   ├── ux_heuristics_agent.py       # UX Heuristics Agent (Phase 07)
│   │   │   ├── content_architecture_agent.py# Content & IA Agent (Phase 07)
│   │   │   └── recommendation_agent.py      # Improvement Recommendation Agent (Phase 07)
│   │   ├── orchestration/
│   │   │   ├── __init__.py
│   │   │   ├── state.py         # TypedDict AnalysisState + parallel reducers
│   │   │   ├── error_handler.py # Secret-safe error classification & capture
│   │   │   ├── routing.py       # Conditional routing & overall workflow status
│   │   │   ├── nodes.py         # Agent node wrappers & final aggregation
│   │   │   └── graph.py         # Compiled StateGraph + analyze_screenshot()
│   │   ├── checks/              # Accessibility & heuristic checks (future phases)
│   │   ├── graph/               # Re-exports app.orchestration workflow APIs
│   │   ├── browser/             # Playwright automation & safe UI interaction (Phase 09)
│   │   │   ├── __init__.py
│   │   │   ├── browser_manager.py
│   │   │   ├── page_inspector.py
│   │   │   ├── interaction_simulator.py
│   │   │   ├── form_tester.py
│   │   │   ├── navigation_tester.py
│   │   │   ├── console_monitor.py
│   │   │   └── screenshot_capture.py
│   │   ├── validation/          # Phase 10 Validation & Quality Assurance layer
│   │   │   ├── __init__.py
│   │   │   ├── base_validator.py
│   │   │   ├── evidence_validator.py
│   │   │   ├── confidence_validator.py
│   │   │   ├── severity_validator.py
│   │   │   ├── duplicate_validator.py
│   │   │   ├── consistency_validator.py
│   │   │   ├── recommendation_validator.py
│   │   │   ├── quality_scorer.py
│   │   │   └── validation_pipeline.py
│   │   ├── reporting/           # Phase 12 JSON & HTML Reporting System
│   │   │   ├── __init__.py
│   │   │   ├── base_reporter.py
│   │   │   ├── json_reporter.py
│   │   │   ├── html_reporter.py
│   │   │   ├── report_manager.py
│   │   │   └── report_templates/
│   │   │       ├── base.html
│   │   │       └── report.html
│   │   └── reports/             # Re-exports app.reporting APIs
│   ├── storage/                 # Runtime uploads, processed, annotated, OCR & perception JSON
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── test_setup.py
│   │   ├── test_llm_config.py
│   │   ├── test_llm_client.py
│   │   ├── test_llm_service.py
│   │   ├── test_image_loader.py
│   │   ├── test_image_validator.py
│   │   ├── test_image_metadata.py
│   │   ├── test_image_preprocessor.py
│   │   ├── test_image_quality.py
│   │   ├── test_ocr.py
│   │   ├── test_prompts.py
│   │   ├── test_perception_agent.py
│   │   ├── test_specialist_agents.py
│   │   ├── test_orchestration.py
│   │   ├── test_parallel_execution.py
│   │   ├── test_error_handling.py
│   │   ├── test_browser.py
│   │   ├── test_validation.py
│   │   ├── test_analyses_api.py
│   │   ├── test_reporting.py
│   │   ├── test_system_integration.py
│   │   ├── test_performance.py
│   │   ├── test_e2e_fullstack.py
│   │   └── test_optimization.py
│   ├── data/
│   │   ├── browser_screenshots/ # Captured Playwright viewport/full-page/interaction PNGs
│   │   └── examples/            # Sample inputs for future phases
│   ├── .env.example             # Environment variable template
│   ├── pyproject.toml           # Project metadata and dependencies
│   ├── requirements.txt         # Exported pinned dependencies
│   └── uv.lock                  # Reproducible uv lockfile
├── frontend/                    # Phase 11–13 + Optimization React + Vite + TypeScript Dashboard
│   ├── src/
│   │   ├── __tests__/           # Vitest + React Testing Library tests
│   │   ├── components/          # layout, dashboard, monitoring, upload, analysis, results, validation
│   │   ├── pages/               # Dashboard, NewAnalysis, AnalysisDetails, History
│   │   ├── services/            # Axios API client & analysisService
│   │   ├── hooks/               # useAnalysisPolling
│   │   ├── types/               # TypeScript API contracts
│   │   └── utils/               # Validation & formatting helpers
│   ├── .env.example
│   ├── vitest.config.ts
│   ├── package.json
│   └── README.md
├── testing/                     # Phase 13 System Test Plan, Results & Bug Report
│   ├── test_plan.md
│   ├── test_results.md
│   └── bug_report.md
├── docs/
│   ├── LANGGRAPH_ORCHESTRATION.md # Phase 08 LangGraph architecture & Mermaid diagram
│   ├── BROWSER_AUTOMATION.md      # Phase 09 Playwright automation & Mermaid diagram
│   └── VALIDATION_AND_QA.md       # Phase 10 Validation architecture, scoring & Mermaid diagram
├── .gitignore
├── PROJECT_PROGRESS.md          # Single source of truth for progress & agent handoffs
└── README.md
```

---

## Prerequisites (Windows 11 / PowerShell)

1. **Python 3.11+** (or let `uv` manage Python automatically)
2. **uv** (`0.5+` recommended)
   ```powershell
   winget install --id=astral-sh.uv -e
   ```
3. **Tesseract OCR** *(system binary required for Phase 04 OCR — installing `pytesseract` alone does not install Tesseract)*:
   - Install on Windows via `winget` or the UB Mannheim Windows installer:
     ```powershell
     winget install --id=UB-Mannheim.TesseractOCR -e
     ```
   - Ensure `tesseract.exe` is on your `PATH` (typically `C:\Program Files\Tesseract-OCR\`) or set `TESSERACT_CMD` in `backend/.env`:
     ```env
     TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
     ```
   - Verify installation and available language packs:
     ```powershell
     tesseract --version
     tesseract --list-langs
     ```
   - **Installing French (`fra`) or other language packs on Windows:**
     Select additional languages during the UB Mannheim installer, or download `fra.traineddata` from the official `tessdata_fast` repository into Tesseract's `tessdata` folder (`C:\Program Files\Tesseract-OCR\tessdata\`) in an elevated PowerShell session:
     ```powershell
     Invoke-WebRequest -Uri "https://github.com/tesseract-ocr/tessdata_fast/raw/main/fra.traineddata" -OutFile "C:\Program Files\Tesseract-OCR\tessdata\fra.traineddata"
     tesseract --list-langs
     ```

---

## Installation & Environment Setup (PowerShell)

Navigate to the `backend` directory:

```powershell
cd backend
```

### 1. Create Environment Variables File

```powershell
Copy-Item .env.example .env
```

### 2. Create Virtual Environment & Install Dependencies

```powershell
uv venv --python 3.13
uv sync
```

*(Optional)* Activate the virtual environment in your PowerShell session:

```powershell
.\.venv\Scripts\Activate.ps1
```

> **Note:** With `uv run ...`, you can also execute commands directly inside the `.venv` without manually activating it.

### 3. Install Playwright Browser Binaries

```powershell
uv run playwright install chromium
```

---

## Running the Backend

From the `backend` directory:

```powershell
uv run uvicorn app.main:app --reload
```

The API server will start at `http://127.0.0.1:8000`.

---

## Verifying the Endpoints

With the server running, open a second PowerShell terminal (or visit `http://127.0.0.1:8000/docs` in your browser for Swagger UI):

### Health Check
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
```

### LLM Status (does not expose API key)
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/llm/status"
```

### LLM Connection Test
```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/llm/test" `
  -ContentType "application/json" `
  -Body '{"prompt": "Explain what usability means in UI/UX design."}'
```

---

## Image Processing & OCR Endpoints (Phases 03–04)

Supported image formats: **PNG, JPG, JPEG, WEBP** (max upload size configurable via `MAX_IMAGE_SIZE_MB=10`). Uploaded originals are validated by both extension and actual binary decoding, stored under unique IDs in `backend/storage/uploads/`, and never mutated by preprocessing or OCR.

### 1. Check OCR Status
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ocr/status"
```

### 2. Upload a Screenshot
```powershell
$upload = curl.exe -s -F "file=@C:\path\to\screenshot.png" "http://127.0.0.1:8000/api/v1/images/upload" | ConvertFrom-Json
$imageId = $upload.image.image_id
```

### 3. Inspect Metadata, Quality & Preprocess (Optional)
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/images/$imageId/metadata"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/images/$imageId/quality"

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/images/$imageId/preprocess" `
  -ContentType "application/json" `
  -Body '{"operations": ["grayscale", "resize"], "max_width": 1200}'
```

### 4. Extract Visible Text & Bounding Boxes via OCR
*(Uses the latest preprocessed image when available, or set `"use_processed": false` to run directly on the original upload.)*

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/ocr/$imageId/extract" `
  -ContentType "application/json" `
  -Body '{"language": "eng", "psm": 6, "use_processed": true}'
```

Example response:
```json
{
  "image_id": "example-001",
  "status": "success",
  "source_variant": "original",
  "image_dimensions": { "width": 900, "height": 420 },
  "language": "eng",
  "psm": 6,
  "total_detected_words": 7,
  "full_text": "Welcome to our website\nLogin\nEmail\nPassword",
  "detected_elements": [
    {
      "text": "Login",
      "confidence": 96.0,
      "bounding_box": { "x": 90, "y": 135, "width": 92, "height": 34 }
    }
  ],
  "processing_time_ms": 145
}
```

### 5. Retrieve Saved OCR Results & Preview Images
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ocr/$imageId/results"
# Preview original or processed image in browser:
# http://127.0.0.1:8000/api/v1/images/$imageId/preview?variant=original
# http://127.0.0.1:8000/api/v1/images/$imageId/preview?variant=processed
```

---

## System Prompts Architecture (Phase 05)

### Why System Prompts Instead of RAG
In this architecture, each specialized AI Agent is governed exclusively by its own **System Prompt** stored in `backend/app/prompts/`. We intentionally do **not** use RAG, embeddings, vector databases, or external document-retrieval pipelines:
- Usability heuristics (Nielsen's 10 heuristics), WCAG visual principles, evidence rules, severity levels, confidence rubrics, and JSON schemas are finite, well-defined domain rules that fit cleanly and deterministically inside structured System Prompts.
- Grounding comes directly from the screenshot metadata, OpenCV image indicators, Tesseract OCR results, and Playwright execution logs supplied at runtime—preventing retrieval drift or hallucinated external citations.

### Seven Specialized Agent Prompts
1. **`perception.txt` (`perception`)** — Inventories visible UI components, text, bounding boxes, and interface regions from visual/OCR inputs without evaluating or recommending changes.
2. **`layout_analysis.txt` (`layout_analysis`)** — Evaluates spatial alignment, spacing, margins, grouping, visual hierarchy, density, overlap, and responsive clues.
3. **`accessibility.txt` (`accessibility`)** — Evaluates visually observable accessibility barriers (readability, contrast clues, labels, color-only cues, focus/target indicators) referencing WCAG while explicitly flagging non-verifiable DOM/keyboard/screen-reader limits.
4. **`heuristic_evaluation.txt` (`heuristic_evaluation`)** — Evaluates the interface against Nielsen's 10 Usability Heuristics based on observable evidence.
5. **`interaction_simulation.txt` (`interaction_simulation`)** — Analyzes interactive flows and Playwright execution logs while distinguishing verified browser outcomes from static assumptions.
6. **`recommendation.txt` (`recommendation`)** — Converts validated/grouped findings into prioritized, actionable improvements without inventing new problems.
7. **`validation.txt` (`validation`)** — Audits all findings and recommendations for evidential support, duplicates, contradictions, severity proportionality, and calibrated confidence.

### Loading & Validating Prompts
Use [`backend/app/prompts/prompt_loader.py`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/prompts/prompt_loader.py):

```python
from app.prompts import load_system_prompt, validate_all_prompts

prompt = load_system_prompt("perception")
reports = validate_all_prompts(raise_on_error=True)
```

To add or modify a prompt:
1. Edit the corresponding `.txt` file under `backend/app/prompts/` (or add `<agent_name>.txt` and register it in `AGENT_PROMPT_NAMES`).
2. Keep all required sections (Agent Identity, Main Objective, Responsibilities, Scope and Limitations, Evidence Requirements, Severity, Confidence, Output JSON Schema, Error-Handling Behavior).
3. Run `uv run pytest tests/test_prompts.py -v` (and call `clear_prompt_cache()` if reloading dynamically inside a long-running process).

---

## Interface Perception Agent (Phase 06)

### What It Does & Architecture Position
The **Interface Perception Agent** is the first operational AI Agent in the pipeline (`Image Processing -> OCR Integration -> Interface Perception Agent -> Structured JSON`). It inspects an uploaded screenshot's metadata, quality warnings, OCR text + bounding boxes, and (when a vision-capable LLM is configured) the screenshot image itself to produce a grounded inventory of regions, visible UI components, observations, uncertainties, and limitations.

- **System Prompt:** Loaded exclusively via `load_system_prompt("perception")` from `backend/app/prompts/perception.txt`.
- **LLM Integration:** Reuses `LLMClient` (`app/services/llm_client.py`) with JSON mode (`response_format={"type": "json_object"}` with safe fallback) and explicit vision-capability detection (`model_supports_vision()` / optional `LLM_SUPPORTS_VISION` env var). Text-only models never receive raw image bytes and explicitly report the OCR-only limitation.

### Perception API Endpoints (PowerShell)

1. **Check Agent Readiness:**
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/agents/perception/status"
   ```
2. **Run Perception Analysis** *(requires prior image upload and OCR extraction)*:
   ```powershell
   Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/agents/perception/$imageId/analyze"
   ```
3. **Retrieve Saved Perception Results:**
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/agents/perception/$imageId/results"
   ```

Example response:
```json
{
  "agent_name": "perception",
  "status": "partial",
  "image_id": "2616323fae2c4deda48e95e69b3c9b3b",
  "model": "openai/gpt-oss-20b",
  "vision_used": false,
  "platform_hint": "unknown",
  "interface_description": "unknown",
  "interface_regions": [],
  "components": [
    {
      "id": "COMP-001",
      "type": "heading",
      "label": "Welcome to our website",
      "visible_text": "Welcome to our website",
      "bounding_box": { "x": 61, "y": 48, "width": 391, "height": 28 },
      "confidence": 0.955,
      "evidence_source": "ocr",
      "verification_status": "needs_review"
    }
  ],
  "limitations": [
    "Configured model 'openai/gpt-oss-20b' does not support vision image inputs; analysis was performed using OCR results and image metadata only."
  ],
  "processing_time_ms": 1512
}
```

### Current Limitations
- When the configured model is text-only (such as `openai/gpt-oss-20b` on TokenRouter), the agent cannot inspect unlabelled icons, colors, or purely visual regions; it relies on OCR text/coordinates and flags `vision_used: false`.

---

## Specialist UI/UX Agents (Phase 07)

All six specialist agents inherit from [`BaseAgent`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/agents/base_agent.py), reuse Phase 02 `LLMClient` + Phase 05 `load_system_prompt`, operate independently using System Prompts (no RAG or vector databases), and return standardized [`SpecialistAgentResult`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/schemas/specialist_agents.py) JSON payloads (`agent_name`, `status`, `summary`, `findings`, `execution_metadata`, and `limitations`):

1. **`VisualDesignAgent`** (`visual_design_prompt.txt`): Evaluates visual hierarchy, color consistency, typography, spacing/alignment, component consistency, and visual balance.
2. **`UsabilityAgent`** (`usability_prompt.txt`): Evaluates ease of use, navigation clarity, unnecessary interactions, user flows, button/action clarity, and task-level organization.
3. **`AccessibilityAgent`** (`accessibility_prompt.txt`): Evaluates text readability, measurable contrast cues, missing labels/unclear controls, keyboard accessibility evidence, and potential WCAG barriers.
4. **`UXHeuristicsAgent`** (`ux_heuristics_prompt.txt`): Evaluates the interface against all 10 of Nielsen's Usability Heuristics, returning per-heuristic assessments (`heuristic_evaluations`) alongside structured findings.
5. **`ContentArchitectureAgent`** (`content_architecture_prompt.txt`): Evaluates content clarity, text hierarchy, confusing labels, information grouping, missing/redundant information, and content organization.
6. **`RecommendationAgent`** (`recommendation_prompt.txt`): Consolidates, deduplicates, and prioritizes findings from upstream specialist agents via `.consolidate(agent_results, ...)` without inventing unsupported issues.

### Example Usage
```python
from app.agents import VisualDesignAgent, RecommendationAgent
from app.schemas.specialist_agents import SpecialistAgentInput

agent_input = SpecialistAgentInput(
    image_id="shot-001",
    image_dimensions={"width": 1280, "height": 720},
    ocr={"language": "eng", "full_text": "Sign In\nEmail\nPassword\nSubmit"},
)
vd_result = VisualDesignAgent().run(agent_input)
rec_result = RecommendationAgent().consolidate([vd_result], screenshot_context=agent_input)
```

---

## LangGraph Multi-Agent Orchestration, Playwright & Validation (Phases 08–10)

[`backend/app/orchestration/`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/orchestration/__init__.py) coordinates the full workflow (`START -> Perception -> 5 Parallel Specialists -> Optional Browser Analysis -> Recommendation -> Validation Pipeline -> Result Aggregation -> END`) using LangGraph `StateGraph`. See [`docs/LANGGRAPH_ORCHESTRATION.md`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/docs/LANGGRAPH_ORCHESTRATION.md), [`docs/BROWSER_AUTOMATION.md`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/docs/BROWSER_AUTOMATION.md), and [`docs/VALIDATION_AND_QA.md`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/docs/VALIDATION_AND_QA.md) for architecture guides and Mermaid diagrams.

```powershell
cd backend
# Mode A (Screenshot Only)
uv run python -c "from app.orchestration import analyze_screenshot; res = analyze_screenshot('path/to/screenshot.png'); print(res['status'])"

# Mode B (Screenshot + Website URL via Playwright)
uv run python -c "from app.orchestration import analyze_screenshot; res = analyze_screenshot('path/to/screenshot.png', website_url='https://example.com'); print(res['status'], res['execution_metadata']['mode'])"
```

---

## Running Tests

From the `backend` directory (runs all mocked LLM, image, OCR, prompt, agent, LangGraph orchestration, and local Playwright tests without consuming LLM API credits):

```powershell
uv run pytest -v
```

Run only Phase 08 LangGraph orchestration tests:

```powershell
uv run pytest tests/test_orchestration.py tests/test_parallel_execution.py tests/test_error_handling.py -v
```

Run only Phase 09 Playwright browser automation & LangGraph integration tests:

```powershell
uv run pytest tests/test_browser.py -v
```

Run only Phase 10 validation & quality assurance tests:

```powershell
uv run pytest tests/test_validation.py -v
```

Run only Phase 11 analysis API tests:

```powershell
uv run pytest tests/test_analyses_api.py -v
```

Run only Phase 12 JSON & HTML reporting tests:

```powershell
uv run pytest tests/test_reporting.py -v
```

Run Phase 13 coverage, performance benchmarks, full-stack Playwright E2E, and optimization tests:

```powershell
uv run pytest --cov=app --cov-report=term-missing -v
uv run pytest tests/test_optimization.py -v
uv run pytest tests/test_performance.py tests/test_e2e_fullstack.py -v -s
```

Run Frontend unit & component tests (Vitest + React Testing Library):

```powershell
cd frontend
npm test
```

## Running the React Dashboard (Phase 11)

Start the backend in Terminal 1:

```powershell
cd backend
uv run uvicorn app.main:app --reload
```

Start the frontend in Terminal 2:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser.

To run the optional live integration tests using your configured `backend/.env`:

```powershell
$env:RUN_LLM_INTEGRATION = "1"
uv run pytest tests/test_specialist_agents.py -k test_manual_live_specialist_agents_integration -v
Remove-Item Env:RUN_LLM_INTEGRATION
```
