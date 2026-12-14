# Usability Evaluator — Agentic AI System for Automatic Usability Evaluation

An Agentic AI system for automatic usability evaluation of graphical interfaces (Web and Mobile). The system is designed to analyze interface screenshots, detect usability issues, evaluate accessibility and usability heuristics, and produce structured reports with evidence and actionable recommendations.

> **Current Status:** **Phase 01 — Project Setup** (environment, modular backend skeleton, health check endpoint, and setup verification tests).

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

### Backend (Phase 01)
- **Python 3.11+** (tested with Python 3.13 via `uv`)
- **uv** — fast Python environment and dependency manager
- **FastAPI** & **Uvicorn** — API framework and ASGI server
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
│   │   ├── main.py              # FastAPI entry point (/health)
│   │   ├── api/                 # API routes (future phases)
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   └── config.py        # Application settings (.env)
│   │   ├── agents/              # 7 specialized AI agents (future phases)
│   │   ├── vision/              # Image & OCR modules (future phases)
│   │   ├── checks/              # Accessibility & heuristic checks (future phases)
│   │   ├── graph/               # LangGraph workflows (future phases)
│   │   ├── browser/             # Playwright automation (future phases)
│   │   └── reports/             # Report generation (future phases)
│   ├── tests/
│   │   ├── __init__.py
│   │   └── test_setup.py        # Phase 01 setup verification tests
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

## Verifying the Health Endpoint

With the server running, open a second PowerShell terminal and run:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
```

Expected response:

```json
{
    "status": "ok",
    "project": "Usability Evaluator",
    "phase": "01"
}
```

---

## Running Tests

From the `backend` directory:

```powershell
uv run pytest -v
```
