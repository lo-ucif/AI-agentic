# Usability Evaluator — Agentic AI System for Automatic Usability Evaluation

An Agentic AI system for automatic usability evaluation of graphical interfaces (Web and Mobile). The system is designed to analyze interface screenshots, detect usability issues, evaluate accessibility and usability heuristics, and produce structured reports with evidence and actionable recommendations.

> **Current Status:** **Phase 02 — LLM API Integration** (provider-independent OpenAI-compatible LLM client, service layer, `/api/v1/llm/status` & `/api/v1/llm/test` endpoints, and unit/integration tests).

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

The backend is built with **Python + FastAPI**, and the `frontend/` directory is reserved for a **React + Vite + TypeScript** client in later phases.

---

## Technologies Used

### Backend (Phases 01–02)
- **Python 3.11+** (tested with Python 3.13 via `uv`)
- **uv** — fast Python environment and dependency manager
- **FastAPI** & **Uvicorn** — API framework and ASGI server
- **OpenAI Python SDK (`openai`)** — provider-independent OpenAI-compatible LLM client
- **Pydantic** & **python-dotenv** — configuration and data modeling
- **OpenCV (`opencv-python`)** & **Pillow** — image loading and processing
- **pytesseract** — Python wrapper for Tesseract OCR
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
│   │   │   └── routes.py        # LLM status & test endpoints
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py        # Application & LLM settings (.env)
│   │   │   └── exceptions.py    # Custom LLM exceptions & key sanitization
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── llm_client.py    # OpenAI-compatible client wrapper
│   │   │   └── llm_service.py   # High-level text generation & connection check
│   │   ├── agents/              # 7 specialized AI agents (future phases)
│   │   ├── vision/              # Image & OCR modules (future phases)
│   │   ├── checks/              # Accessibility & heuristic checks (future phases)
│   │   ├── graph/               # LangGraph workflows (future phases)
│   │   ├── browser/             # Playwright automation (future phases)
│   │   └── reports/             # Report generation (future phases)
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── test_setup.py        # Phase 01 setup verification tests
│   │   ├── test_llm_config.py   # Phase 02 config & sanitization unit tests
│   │   ├── test_llm_client.py   # Phase 02 mocked LLMClient & error tests
│   │   └── test_llm_service.py  # Phase 02 service, API & optional live test
│   ├── data/
│   │   └── examples/            # Sample inputs for future phases
│   ├── .env.example             # Environment variable template
│   ├── pyproject.toml           # Project metadata and dependencies
│   ├── requirements.txt         # Exported pinned dependencies
│   └── uv.lock                  # Reproducible uv lockfile
├── frontend/
│   └── README.md                # Placeholder for future React + Vite + TS app
├── docs/                        # Project documentation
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
3. **Tesseract OCR** *(system binary required in later OCR phases — installing `pytesseract` alone does not install Tesseract)*:
   - Install via winget or the UB Mannheim Windows installer, and ensure `tesseract.exe` is on your `PATH` (typically `C:\Program Files\Tesseract-OCR\`).
   ```powershell
   tesseract --version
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

## Running Tests

From the `backend` directory (runs mocked unit tests without consuming API credits):

```powershell
uv run pytest -v
```

To run the optional live integration test using your configured `backend/.env`:

```powershell
$env:RUN_LLM_INTEGRATION = "1"
uv run pytest tests/test_llm_service.py -k test_manual_live_llm_integration -v
Remove-Item Env:RUN_LLM_INTEGRATION
```
