# Project Progress & Agent Handoff

> **Single Source of Truth:** Every agent working on this repository must read this file completely before starting any task, inspect the codebase to confirm the current state, and update this file immediately upon completing meaningful work.

---

## 1. Current Project Status

- **Project:** Usability Evaluator — Agentic AI System for Automatic Usability Evaluation of Graphical Interfaces
- **Current Phase:** **PHASE 02 — LLM API Integration** (Completed & Verified)
- **Overall Completion Progress:** `2` phases completed (Phase 01 Project Setup + Phase 02 LLM API Integration; Phase 03+ awaiting user specification/approval).
- **Last Updated:** 2026-12-14

---

## 2. Completed Features & Tasks

### Phase 02 — LLM API Integration (Completed — 2026-12-14)
- **Description:** Establish a provider-independent OpenAI-compatible LLM connection layer (`LLMClient` + `LLMService`), environment-based configuration with validation and secret protection, structured error handling, FastAPI status/test endpoints, and mocked + optional live verification tests without implementing any AI agents, vision/OCR, LangGraph, or frontend code.
- **Implementation Details:**
  - Added `openai` (`openai==3.68.0`, `jiter==0.19.0`) via `uv add openai` and updated `backend/uv.lock` and `backend/requirements.txt`.
  - Updated `backend/.env.example` with `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TEMPERATURE`, `LLM_MAX_TOKENS`, and `LLM_TIMEOUT`.
  - Updated `backend/app/core/config.py` using `SecretStr` for `llm_api_key`, `validate_default=True` validators on numeric/URL fields, `is_llm_configured()`, and `validate_llm_config()`.
  - Created `backend/app/core/exceptions.py` defining `LLMError` subclasses (`LLMConfigurationError`, `LLMAuthenticationError`, `LLMRateLimitError`, `LLMRequestTooLargeError`, `LLMConnectionError`, `LLMTimeoutError`, `LLMInvalidModelError`, `LLMProviderError`, `LLMEmptyResponseError`) and `sanitize_error_message()`.
  - Created `backend/app/services/llm_client.py` (`LLMClient`, `LLMCompletionResult`) using `openai.OpenAI(..., max_retries=0)` with per-call model/parameter overrides, safe metadata logging, `Retry-After` extraction on 429s, token usage extraction, and empty-response validation.
  - Created `backend/app/services/llm_service.py` (`LLMService`, `generate_response`, `generate_response_with_system_prompt`, `test_connection`) returning normalized `{success, model, content, usage}` payloads.
  - Created `backend/app/api/routes.py` and wired it into `backend/app/main.py` with `lifespan` startup config logging, `LLMError` exception handler, `GET /api/v1/llm/status` (no API key exposed), and `POST /api/v1/llm/test`.
  - Created unit and optional live integration tests in `backend/tests/test_llm_config.py`, `backend/tests/test_llm_client.py`, and `backend/tests/test_llm_service.py`.
- **Files Created or Modified:**
  - Created: `backend/app/core/exceptions.py`, `backend/app/services/__init__.py`, `backend/app/services/llm_client.py`, `backend/app/services/llm_service.py`, `backend/app/api/routes.py`, `backend/tests/test_llm_config.py`, `backend/tests/test_llm_client.py`, `backend/tests/test_llm_service.py`
  - Modified: `backend/pyproject.toml`, `backend/uv.lock`, `backend/requirements.txt`, `backend/.env.example`, `backend/app/core/config.py`, `backend/app/main.py`, `README.md`, `PROJECT_PROGRESS.md`
  - Local gitignored env file configured for verification: `backend/.env` (provider `groq`, `base_url=https://api.groq.com/openai/v1`, `model=openai/gpt-oss-20b`, API key stored locally only and never committed or logged)
- **Technologies & Libraries Added:**
  - `openai==3.68.0`, `jiter==0.19.0`
- **Tests Performed & Results:**
  - `uv run pytest -v` (from `backend/`): **38 passed, 1 skipped in 1.60s** (all Phase 01 + mocked Phase 02 unit tests passed; live integration test skipped by default).
  - `RUN_LLM_INTEGRATION=1 uv run pytest tests/test_llm_service.py -k test_manual_live_llm_integration -v`: **1 passed in 1.31s** against Groq (`openai/gpt-oss-20b`).
  - Live ASGI server check (`uvicorn app.main:app --host 127.0.0.1 --port 8766`):
    - `GET /health` -> `200 OK` (`{"status":"ok","project":"Usability Evaluator","phase":"01"}`)
    - `GET /api/v1/llm/status` -> `200 OK` (`configured: true`, `provider: "groq"`, `model: "openai/gpt-oss-20b"`, no API key exposed)
    - `POST /api/v1/llm/test` -> `200 OK` (`success: true`, `model: "openai/gpt-oss-20b"`, full usability definition returned)

---

### Phase 01 — Project Setup (Completed — 2026-12-14)
- **Description:** Set up a clean, modular, scalable Python backend project structure, `uv`-managed virtual environment, minimal FastAPI health endpoint, and setup verification tests without implementing any AI agents, OCR, vision, LangGraph workflows, Playwright scenarios, or frontend code.
- **Implementation Details:**
  - Created the modular backend package layout under `backend/app/` (`api`, `core`, `agents`, `vision`, `checks`, `graph`, `browser`, `reports`), `backend/tests/`, `backend/data/examples/`, `frontend/`, and `docs/`.
  - Implemented minimal settings management in `backend/app/core/config.py` loading `backend/.env` via `python-dotenv` and `pydantic.BaseModel`.
  - Implemented minimal FastAPI app in `backend/app/main.py` exposing `GET /health` returning `{"status": "ok", "project": "Usability Evaluator", "phase": "01"}`.
  - Initialized Python `3.13.12` virtual environment in `backend/.venv` using `uv 0.11.21`, synchronized `backend/uv.lock`, exported `backend/requirements.txt`, and installed Playwright Chromium (`v1259`).
  - Added setup verification tests in `backend/tests/test_setup.py`.
- **Files Created:**
  - `.gitignore`
  - `README.md`
  - `PROJECT_PROGRESS.md`
  - `frontend/README.md`
  - `backend/pyproject.toml`
  - `backend/uv.lock`
  - `backend/requirements.txt`
  - `backend/.env.example`
  - `backend/app/__init__.py`
  - `backend/app/main.py`
  - `backend/app/core/__init__.py`
  - `backend/app/core/config.py`
  - `backend/app/api/__init__.py`
  - `backend/app/agents/__init__.py`
  - `backend/app/vision/__init__.py`
  - `backend/app/checks/__init__.py`
  - `backend/app/graph/__init__.py`
  - `backend/app/browser/__init__.py`
  - `backend/app/reports/__init__.py`
  - `backend/tests/__init__.py`
  - `backend/tests/test_setup.py`
- **Technologies & Libraries Verified:**
  - Python `3.13.12` (`requires-python = ">=3.11"`), `uv 0.11.21`
  - `fastapi==0.168.0`, `uvicorn==0.56.0`, `pydantic==2.14.4`, `python-dotenv==1.2.4`, `python-multipart==0.0.34`
  - `opencv-python==5.1.0.95`, `pillow==13.0.0`, `pytesseract==0.3.13`
  - `playwright==1.66.0` (Chromium & Chromium Headless Shell `v1259`)
  - `langgraph==1.3.3`
  - `pytest==9.2.0`
- **Tests Performed & Results:**
  - `uv run pytest -v` (from `backend/`): **15 passed in 6.20s**
    - `test_python_version`: PASSED
    - `test_required_packages_importable` (11 packages: `cv2`, `PIL`, `pytesseract`, `playwright`, `langgraph`, `fastapi`, `uvicorn`, `python_multipart`, `dotenv`, `pydantic`, `pytest`): 11/11 PASSED
    - `test_opencv_and_pillow_load_image`: PASSED
    - `test_health_endpoint`: PASSED
    - `test_playwright_launches_browser`: PASSED
  - Live ASGI check (`uvicorn app.main:app --host 127.0.0.1 --port 8765` + `Invoke-RestMethod http://127.0.0.1:8765/health`): **200 OK** with `{"status":"ok","project":"Usability Evaluator","phase":"01"}`.

---

## 3. Features Currently Being Developed

- None (Phase 02 is complete; awaiting user instructions/approval for Phase 03).

---

## 4. Pending Tasks

- **Phase 03+ (Not Started — awaiting user specification):**
  - Implement the 7 specialized AI agents (`backend/app/agents/`):
    1. Interface Perception Agent
    2. Layout Analysis Agent
    3. Accessibility Agent
    4. Heuristic Evaluation Agent
    5. Interaction Simulation Agent
    6. Recommendation Agent
    7. Validation Agent
  - Implement image/OCR utilities (`backend/app/vision/`).
  - Implement accessibility and heuristic checks (`backend/app/checks/`).
  - Implement LangGraph multi-agent orchestration (`backend/app/graph/`).
  - Implement Playwright interaction scenarios (`backend/app/browser/`).
  - Implement structured report generation (`backend/app/reports/`).
  - Implement evaluation API endpoints (`backend/app/api/`).
  - Implement React + Vite + TypeScript frontend (`frontend/`).

---

## 5. Architecture & Technical Decisions

1. **Workspace Root Layout:** Project root is directly inside `version02/` (confirmed with user) rather than an extra nested `usability-evaluator/` folder.
2. **Python Version (`3.13.12` via `uv`):** Although system Python 3.14.0 is installed on the host, `backend/.venv` was created with Python `3.13.12` (`requires-python = ">=3.11"`) to ensure smooth prebuilt wheel compatibility across `opencv-python`, `playwright`, and `langgraph`.
3. **Configuration Without Extra Dependencies:** `backend/app/core/config.py` uses `python-dotenv` + `pydantic.BaseModel` instead of `pydantic-settings` to strictly adhere to the Phase 01 dependency list. If `backend/.env` is not yet created, defaults (`Usability Evaluator`, `development`, `True`) apply.
4. **Editable Package & Import Resolution:** `backend/pyproject.toml` configures `hatchling` (`packages = ["app"]`) and `[tool.pytest.ini_options] pythonpath = ["."]`, so `app` imports cleanly from both `uv run pytest` and `uv run uvicorn`.
5. **Lockfile & Requirements Sync:** `backend/uv.lock` is the `uv` lockfile; `backend/requirements.txt` was generated with `uv export --no-hashes --no-emit-project -o requirements.txt` and should be regenerated whenever dependencies change.
6. **Module Import Note:** `python-multipart` is imported as `python_multipart`.
7. **Provider-Independent OpenAI-Compatible SDK:** `LLMClient` wraps `openai.OpenAI` with `max_retries=0` so rate-limit (`429`) and timeout errors are surfaced deterministically rather than retrying indefinitely, while extracting `Retry-After` headers when supplied.
8. **Secret Protection & Dynamic Env Validation:** `Settings.llm_api_key` uses `pydantic.SecretStr`, `Field(..., validate_default=True)` ensures `default_factory` environment variables are validated, and `sanitize_error_message()` strips API key patterns before logging or returning HTTP errors.
9. **Per-Agent Model Flexibility:** `LLMClient.chat_completion` and `LLMService` methods accept optional `model`, `temperature`, `max_tokens`, and `timeout` overrides so future agents can target different models as needed.
10. **Preserved Phase 01 `/health` Contract:** `GET /health` continues returning `phase: "01"` to preserve existing Phase 01 tests untouched.

---

## 6. Known Issues, Limitations & Environment Notes

- **Local `.env` File:** `backend/.env` is configured locally (gitignored) for Groq; `.env.example` remains blank for keys/provider/model so secrets are never committed.
- **Groq Model Availability:** Verified against live Groq `/models` endpoint on 2026-12-14 that `llama-3.3-70b-versatile` returned 404 (`model_not_found`) on the configured key, while `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, and `qwen/qwen3.8-27b` are active (`openai/gpt-oss-20b` is configured in local `backend/.env`).
- **Tesseract OCR:** `tesseract v5.5.3.20260724` is installed on this host at `C:\Program Files\Tesseract-OCR\tesseract.exe`, though OCR functionality is not yet implemented. New machines still require installing the Tesseract binary separately from `pytesseract`.
- **Text-Only Scope in Phase 02:** No multimodal/image payloads, OCR pipelines, or agent logic exist yet by design.

---

## 7. Exact Next Steps for Next Agent

1. Read this file and confirm the current directory layout (`backend/app/`, `backend/app/services/`, `backend/tests/`, `frontend/`, `docs/`).
2. Wait for or read the user's **Phase 03** specification before modifying code.
3. Run `Push-Location backend; uv run pytest -v; Pop-Location` before making changes to verify the baseline (38 mocked unit tests) remains green without spending API credits.
4. Reuse `LLMClient` / `LLMService` in `backend/app/services/` when building Phase 03+ agents, and update `PROJECT_PROGRESS.md` immediately after completing any new task or phase.
