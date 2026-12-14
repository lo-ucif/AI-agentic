# Usability Evaluator — Agentic AI System for Automatic Usability Evaluation

An Agentic AI system for automatic usability evaluation of graphical interfaces (Web and Mobile). The system is designed to analyze interface screenshots, detect usability issues, evaluate accessibility and usability heuristics, and produce structured reports with evidence and actionable recommendations.

> **Current Status:** **Phase 04 — OCR Integration** (modular image processing pipeline + Tesseract OCR text and bounding-box extraction via FastAPI).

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

### Backend (Phases 01–04)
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
│   │   │       └── ocr.py       # OCR status, extract & saved results endpoints
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py        # Application, LLM, image & OCR settings (.env)
│   │   │   └── exceptions.py    # Custom LLM, image & OCR exceptions
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── llm_client.py    # OpenAI-compatible client wrapper
│   │   │   └── llm_service.py   # High-level text generation & connection check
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
│   │   │   ├── text_extractor.py# Word-level coordinate & confidence filtering
│   │   │   ├── text_processor.py# Whitespace normalization & line grouping
│   │   │   └── ocr_service.py   # Reusable extraction, persistence & status service
│   │   ├── agents/              # 7 specialized AI agents (future phases)
│   │   ├── checks/              # Accessibility & heuristic checks (future phases)
│   │   ├── graph/               # LangGraph workflows (future phases)
│   │   ├── browser/             # Playwright automation (future phases)
│   │   └── reports/             # Report generation (future phases)
│   ├── storage/                 # Runtime uploads, processed, annotated & OCR JSON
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
│   │   └── test_ocr.py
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

## Running Tests

From the `backend` directory (runs mocked LLM unit tests + Phase 03 image + Phase 04 OCR tests without consuming LLM API credits):

```powershell
uv run pytest -v
```

Run only OCR tests:

```powershell
uv run pytest tests/test_ocr.py -v
```

To run the optional live integration test using your configured `backend/.env`:

```powershell
$env:RUN_LLM_INTEGRATION = "1"
uv run pytest tests/test_llm_service.py -k test_manual_live_llm_integration -v
Remove-Item Env:RUN_LLM_INTEGRATION
```
