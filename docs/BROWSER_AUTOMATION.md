# Playwright Browser Automation & Interaction Simulation (Phase 09)

This document explains how **Phase 09** adds real browser inspection and safe UI interaction simulation to the **Usability Evaluator** backend using Python Playwright, and how it integrates with the existing Phase 08 LangGraph `StateGraph`.

---

## 1. Why Playwright Is Used

Static screenshot analysis (image processing, OCR, and Vision/LLM perception) cannot verify dynamic runtime behavior such as:

- Whether visible buttons respond to hover or click events, navigate, or mutate the DOM.
- Whether forms expose accessible labels, `required` attributes, client-side validation messages, or disabled submit controls.
- Whether internal navigation links return HTTP errors (`404`/`5xx`), redirect unexpectedly, or rely on empty/`#`/`javascript:` placeholders.
- Whether loading or interacting with a page triggers JavaScript console errors, uncaught page exceptions, or failed network requests.

Playwright provides a real Chromium browser runtime so behavioral evidence complements visual and OCR evidence inside `RecommendationAgent`—without making URLs mandatory for screenshot-only evaluations.

---

## 2. Browser Automation Architecture

All Playwright modules live under `backend/app/browser/` and return structured, JSON-serializable dictionaries:

| Module | Responsibility |
| :--- | :--- |
| `browser_manager.py` | `BrowserConfig`, `validate_url()` (`http`/`https` enforcement), and `BrowserManager` context manager for Chromium launch, configurable timeouts/viewports, navigation, and guaranteed cleanup. |
| `page_inspector.py` | `inspect_page()` extracts read-only `page_info` and structured `elements` (`buttons`, `links`, `inputs`, `textareas`, `selects`, `forms`, `images`, `navigation`), masking password inputs (`sensitive: true`) and avoiding secrets. |
| `interaction_simulator.py` | `is_safe_interactive_label()` and `simulate_safe_interactions()` safely hover/click visible non-destructive buttons, detect URL/DOM/visibility/disabled state transitions, and classify findings as `confirmed`, `potential_issue`, or `unable_to_verify`. |
| `form_tester.py` | `test_forms()` inspects labels, placeholders, `required` attributes, and submit availability, then tests empty required validation, invalid email format (`invalid-email`), and dummy inputs (`test_user` / `test.user@example.com` / `12345`) without real PII or external submission. |
| `navigation_tester.py` | `test_navigation()` audits missing/`#` placeholders and `javascript:` links, checks same-origin links via `page.context.request.get()` for status/redirects, and records external origins without off-origin crawling. |
| `console_monitor.py` | `ConsoleMonitor` attaches read-only listeners (`console`, `pageerror`, `requestfailed`, `response >= 400`), assigns severities (`low`/`medium`/`high`), and strips URL query parameters/fragments without storing headers, cookies, tokens, or bodies. |
| `screenshot_capture.py` | `capture_screenshot()`, `capture_initial()`, `capture_full_page()`, and `capture_interaction()` store unique PNG captures under `backend/data/browser_screenshots/`. |
| `__init__.py` | `run_browser_analysis()` orchestrates `BrowserManager`, `ConsoleMonitor`, inspection, navigation/form checks, safe interactions, and screenshot capture into one unified JSON response. |

---

## 3. Architecture & LangGraph Workflow Integration

Phase 09 preserves **Mode A (Screenshot Analysis Only)** and adds **Mode B (Screenshot + Website URL)** inside `backend/app/orchestration/`:

```mermaid
flowchart TD
    START(["START"]) --> PREP["Prepare Screenshot (Phase 03 + Phase 04 OCR)"]
    PREP --> PERC["perception_node (Interface Perception Agent)"]
    PERC -->|"success"| SPEC["5 Parallel Specialist Nodes"]
    PERC -->|"failed"| AGG["aggregate_results_node"]

    subgraph ParallelSpecialists["Parallel Specialist Branches (Phase 07-08)"]
        VD["visual_design_node"]
        US["usability_node"]
        AC["accessibility_node"]
        UX["ux_heuristics_node"]
        CA["content_architecture_node"]
    end

    SPEC --> ParallelSpecialists
    ParallelSpecialists --> BRW["browser_node (Mode Check)"]

    BRW -->|"Mode A: website_url is None"| SKP["browser skipped (Phase 08 parity)"]
    BRW -->|"Mode B: website_url set"| PW["run_browser_analysis (Chromium + Monitor + Safe Checks)"]

    SKP --> REC["recommendation_node"]
    PW -->|"success or isolated failure"| REC
    REC --> AGG
    AGG --> END(["END"])
```

### Mode Behavior & Failure Isolation

1. **Mode A (`website_url=None`):** `browser_node` immediately skips execution (`execution_metadata.mode = "screenshot_only"`, `execution_metadata.browser = "skipped"`), preserving exact Phase 08 behavior and test parity.
2. **Mode B (`website_url="https://..."`):** After the 5 parallel specialists complete, `browser_node` runs `run_browser_analysis()`. Its output is passed into `RecommendationAgent.consolidate(..., extra_context={"browser_analysis": ...})`.
3. **Failure Isolation:** If Playwright raises `BrowserInvalidURLError`, `BrowserTimeoutError`, or `BrowserNavigationError` (or any unexpected error), the failure is recorded in `state["errors"]`, `agent_statuses["browser"] = "failed"`, and `RecommendationAgent` + `aggregate_results_node` still run using the successful screenshot analysis results (`status = "partial_success"`).

---

## 4. Safety & Privacy Guarantees

- **Non-Destructive Interactions:** Buttons matching destructive keywords (such as `delete`, `remove`, `pay`, `checkout`, `purchase`, `logout`, `sign out`, `transfer`, `reset password`, etc.) are blocked by `is_safe_interactive_label()`.
- **No External Form Submissions:** Forms targeting external origins are skipped; same-origin form submission stays disabled (`allow_same_origin_submit=False`) unless explicitly enabled in a controlled environment.
- **No Sensitive Capture:** Password fields are marked `sensitive: true` without reading values, and `ConsoleMonitor` strips query parameters/fragments (`_sanitize_url`) and never logs cookies, authorization headers, or response bodies.

---

## 5. Configuration & Execution

Configure defaults in `backend/.env`:

```env
BROWSER_TYPE=chromium
BROWSER_HEADLESS=True
BROWSER_TIMEOUT_MS=15000
BROWSER_VIEWPORT_WIDTH=1280
BROWSER_VIEWPORT_HEIGHT=720
BROWSER_SCREENSHOTS_DIR=data/browser_screenshots
```

### Running Standalone Browser Analysis (PowerShell)

```powershell
cd backend
uv run python -c "import json; from app.browser import run_browser_analysis; print(json.dumps(run_browser_analysis('https://example.com'), indent=2))"
```

### Running LangGraph Mode A vs Mode B

```powershell
cd backend
# Mode A: Screenshot Only
uv run python -c "from app.orchestration import analyze_screenshot; res = analyze_screenshot('path/to/screenshot.png'); print(res['execution_metadata']['mode'], res['status'])"

# Mode B: Screenshot + Website URL
uv run python -c "from app.orchestration import analyze_screenshot; res = analyze_screenshot('path/to/screenshot.png', website_url='http://127.0.0.1:8000'); print(res['execution_metadata']['mode'], res['status'])"
```

### Running Phase 09 Tests

```powershell
cd backend
uv run pytest tests/test_browser.py -v
```
