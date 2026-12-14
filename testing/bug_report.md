# Phase 13 — Bug Report & Resolution Log

Two genuine bugs were discovered during Phase 13 system and end-to-end testing. Both were fixed cleanly without altering intended application functionality, and verified via re-running the full backend + E2E + frontend suites.

---

## BUG-001 — Groq `gsk_*` API Keys Bypassed `_SECRET_PATTERN` Error Sanitization

- **Bug ID:** `BUG-001`
- **Severity:** **High** (Security / Secret Redaction)
- **Affected Component:** `backend/app/core/exceptions.py` (`_SECRET_PATTERN`, `sanitize_error_message`)
- **Steps to Reproduce:**
  1. Trigger `LLMRateLimitError` (or another exception whose message contains a provider key different from `settings.llm_api_key`, such as `gsk_secret_token_leaked`).
  2. Inspect the serialized workflow error record rendered in `AnalysisDetails.tsx` during Scenario 3 E2E testing.
- **Expected Result:** Any `gsk_...`, `sk-...`, `pk_...`, or `Bearer ...` secret pattern in exception messages must be replaced with `[REDACTED]` before reaching API responses or the UI.
- **Actual Result:** `_SECRET_PATTERN` used `r"\b(?:sk|gsk|pk)-[A-Za-z0-9_-]{8,}\b"`, expecting a hyphen after `gsk-`, whereas Groq keys use an underscore (`gsk_...`). As a result, `gsk_secret_token_leaked` appeared unmasked in the UI error banner during Scenario 3 E2E execution.
- **Proposed & Applied Fix:** Updated `_SECRET_PATTERN` in `backend/app/core/exceptions.py` to:
  ```python
  _SECRET_PATTERN = re.compile(
      r"\b(?:sk-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9_-]{8,}|pk_[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._-]{8,})\b"
  )
  ```
- **Status:** **Fixed & Verified** (Scenario 3 in `backend/tests/test_e2e_fullstack.py` passes with `"gsk_secret_token_leaked" not in body_text`).

---

## BUG-002 — Concurrent Windows `PermissionError` During Parallel LangGraph Progress Writes

- **Bug ID:** `BUG-002`
- **Severity:** **Critical** (Reliability / Windows Concurrency)
- **Affected Component:** `backend/app/services/analysis_service.py` (`_write_record`, `_on_progress`, `_execute_analysis_job`)
- **Steps to Reproduce:**
  1. Start an analysis via `POST /api/analyze` while running the 5 parallel LangGraph specialist branches and concurrent React polling (`GET /api/analyses/{id}/status`).
  2. Observe background job logs on Windows 11 (`NTFS`).
- **Expected Result:** Every parallel progress callback and state transition updates `storage/analyses/{analysis_id}.json` atomically without errors or lost step updates.
- **Actual Result:** `_on_progress` performed unlocked read-modify-write cycles and `_write_record` reused the fixed temp path `.tmp` while concurrent reads/writes triggered `PermissionError: [WinError 5] Access is denied` on `tmp_path.replace(path)` under Windows file locking, causing the background workflow to fail prematurely.
- **Proposed & Applied Fix:**
  1. Changed `_STORE_LOCK` from `threading.Lock()` to reentrant `threading.RLock()` and wrapped full read-modify-write updates in `with _STORE_LOCK:`.
  2. Used unique per-write temporary filenames (`f"{path.stem}.{uuid4().hex[:8]}.tmp"`) with cleanup in `finally`.
  3. Added brief bounded retry (`5` attempts with `10–50ms` backoff) around `tmp_path.replace(path)` for transient Windows file locks.
- **Status:** **Fixed & Verified** (`test_e2e_all_four_fullstack_scenarios` and `test_cooperative_cancellation_endpoint_stops_workflow` pass reliably on Windows).
