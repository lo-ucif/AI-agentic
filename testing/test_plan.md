# Phase 13 — System Test Plan

## 1. Objective

Verify the complete **Usability Evaluator** platform individually (unit/component level) and end-to-end across the Python FastAPI backend, OpenCV/Pillow image processing, Tesseract OCR, AI specialist agents, LangGraph `StateGraph` orchestration, Playwright browser simulation, deterministic validation pipeline, JSON/HTML reporting, and React + Vite + TypeScript frontend.

---

## 2. Testing Strategy

1. **Backend Unit & Component Testing (`pytest` + `pytest-cov`):**
   - Exercise every subsystem cleanly with deterministic inputs and mocked external LLM clients so CI runs remain free of external API quota consumption.
   - Measure statement coverage across `backend/app/` using `pytest-cov`.
2. **LangGraph Orchestration & Fault-Isolation Testing:**
   - Verify concurrent parallel execution of all 5 specialist agents via `threading.Barrier(5)`, early short-circuiting on Perception failure, partial success recovery when 1–4 specialists fail, cooperative cancellation, and isolated Validation failure fallback.
3. **Playwright Target Browser Testing (`test_browser.py`):**
   - Run real headless Chromium against a local `ThreadingHTTPServer` to test navigation, DOM inspection, safe non-destructive clicks, dummy-data form checks, console/HTTP 404 capture, timeouts, and browser resource cleanup.
4. **Frontend Unit & Component Testing (`Vitest` + `React Testing Library`):**
   - Test `Dashboard`, `NewAnalysis`, `ScreenshotDropzone`, `AnalysisProgressTracker`, `AgentResultsSection`, `ValidationResultsPanel`, `AnalysisDetails`, and `History` in `jsdom` with mocked API responses.
5. **Full-Stack E2E Testing (`test_e2e_fullstack.py`):**
   - Spin up a real `uvicorn` FastAPI backend, live `vite` React server, local HTML target website, and real Chromium Playwright browser executing all 4 Section 9 scenarios.
6. **Performance & Memory Benchmarking (`test_performance.py`):**
   - Measure actual wall-clock latency (`time.perf_counter()`) and peak Python traced memory (`tracemalloc`) across image processing, OCR, individual agent invocation, full LangGraph orchestration, Playwright analysis, validation, and JSON/HTML reporting.

---

## 3. Test Scenarios Matrix

| ID | Category | Scope & Verified Scenarios | Test File |
| :--- | :--- | :--- | :--- |
| `S-01` | Setup & Env | Python 3.13+, 11 required imports, `/health`, CV2/Pillow, Playwright launch | `backend/tests/test_setup.py` |
| `S-02` | LLM Integration | Config validation, OpenAI-compatible client, 401/429/413/timeout/connection/empty errors | `backend/tests/test_llm_*.py` |
| `S-03` | Image Processing | PNG/JPG/JPEG/WEBP validation, path traversal block, metadata, resize/gray/blur/crop | `backend/tests/test_image_*.py` |
| `S-04` | OCR Extraction | Tesseract availability, English/French config, bboxes, confidence scores, OCR API | `backend/tests/test_ocr.py` |
| `S-05` | Prompts & Agents | Prompt path-traversal defense, Perception + 6 Specialists, invalid JSON, missing evidence | `backend/tests/test_prompts.py`, `test_perception_agent.py`, `test_specialist_agents.py`, `test_system_integration.py` |
| `S-06` | LangGraph Workflow | Full run, 5-branch parallel barrier, partial/total failure, validation stage & isolation | `backend/tests/test_orchestration.py`, `test_parallel_execution.py`, `test_error_handling.py`, `test_validation.py` |
| `S-07` | Playwright Browser | Init, cleanup, nav, buttons, forms, console/network errors, timeouts, Mode A/B | `backend/tests/test_browser.py` |
| `S-08` | Validation & QA | Evidence, confidence tiers, severity calibration, duplicates, contradictions, quality score | `backend/tests/test_validation.py` |
| `S-09` | Reporting | Versioned JSON schema, HTML sections, Arabic/Unicode UTF-8, `_v2` storage, downloads | `backend/tests/test_reporting.py` |
| `S-10` | Backend APIs & Cancel | `/api/analyze`, `/status`, `/cancel`, `/analyses`, `DELETE`, CORS headers | `backend/tests/test_analyses_api.py`, `test_system_integration.py` |
| `S-11` | Frontend Components | KPI cards, file/URL checks, live progress, tabs, validation filters, downloads, delete dialog | `frontend/src/__tests__/dashboard.test.tsx` |
| `S-12` | Full-Stack E2E | Scenario 1 (Screenshot only + reports), 2 (+URL), 3 (API fail + secret mask), 4 (Invalid file) | `backend/tests/test_e2e_fullstack.py` |
| `S-13` | Performance | Per-stage latency (ms) and peak traced memory (MB) | `backend/tests/test_performance.py` |

---

## 4. Known Limitations

- **Mocked LLM Transport in CI Suite:** External LLM calls are mocked during automated runs; 3 optional live-LLM tests require `RUN_LLM_INTEGRATION=1` and active provider credentials in `backend/.env`.
- **Single-Host Tesseract Language Packs:** Only `eng` and `osd` are installed on the current host; `fra` live extraction requires installing `fra.traineddata`.
- **Synthetic Memory Scope:** `tracemalloc` measures Python allocator peaks inside the backend test process and excludes external Chromium subprocess RSS.
