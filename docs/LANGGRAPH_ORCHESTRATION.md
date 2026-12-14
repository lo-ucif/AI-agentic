# LangGraph Multi-Agent Orchestration (Phase 08)

## 1. What LangGraph Does in This Project
**LangGraph** orchestrates the seven existing UI/UX AI agents as a stateful, fault-tolerant directed graph. Instead of calling agents in brittle ad-hoc scripts, LangGraph manages:
- **Execution order:** `Perception` -> `5 Parallel Specialist Agents` -> `Recommendation` -> `Result Aggregation`.
- **Parallel fan-out / fan-in:** Executes Visual Design, Usability, Accessibility, UX Heuristics, and Content Architecture concurrently after Perception succeeds, then joins their results before Recommendation runs.
- **Conditional routing & resilience:** Stops early if screenshot processing or Perception fails; continues with surviving agents if one or more specialists fail.
- **Unified output:** Aggregates findings, errors, and per-agent execution metadata into a single structured response.

---

## 2. What `StateGraph` Means
`StateGraph(AnalysisState)` (`backend/app/orchestration/graph.py`) defines a state-machine graph whose nodes read and return partial updates to a typed shared dictionary (`AnalysisState`). Compiling the graph (`workflow.compile()`) validates node connections, superstep barriers, and conditional edges, producing a runnable `CompiledStateGraph`.

---

## 3. How Shared State Works
[`AnalysisState`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/orchestration/state.py) is a `TypedDict` containing:
- **Inputs:** `screenshot_path`, `image_id`, `ocr_language`, `image_metadata`, `image_quality`, `ocr_text`.
- **Dedicated per-agent result keys:** `perception_result`, `visual_design_result`, `usability_result`, `accessibility_result`, `ux_heuristics_result`, `content_architecture_result`, `recommendation_result`.
- **Parallel-safe reducers:**
  - `errors: Annotated[list[dict[str, Any]], operator.add]` appends error records across parallel branches without overwriting.
  - `agent_statuses: Annotated[dict[str, str], merge_agent_statuses]` merges each branch's status (`success` / `failed` / `skipped`) cleanly.
- **Tracking & Output:** `workflow_id`, `started_at`, `completed_at`, `execution_status`, `final_result`.

---

## 4. Architecture Diagram

```mermaid
flowchart TD
    START([START]) --> perception[Perception Agent Node]
    perception -->|route_after_perception: success| vd[Visual Design Agent]
    perception -->|route_after_perception: success| us[Usability Agent]
    perception -->|route_after_perception: success| a11y[Accessibility Agent]
    perception -->|route_after_perception: success| ux[UX Heuristics Agent]
    perception -->|route_after_perception: success| ca[Content Architecture Agent]
    perception -->|route_after_perception: failed| agg[Result Aggregation Node]

    vd --> rec[Recommendation Agent Node]
    us --> rec
    a11y --> rec
    ux --> rec
    ca --> rec

    rec --> agg
    agg --> END([END])
```

---

## 5. How Nodes, Parallel Execution & Conditional Routing Work
- **Nodes (`backend/app/orchestration/nodes.py`):** Each node extracts only the inputs its agent needs, invokes the existing Phase 06/07 agent class, validates the Pydantic result, and returns updates only to its own state keys.
- **Parallel Execution:** `route_after_perception` returns a list of all five specialist node names (`["visual_design", "usability", "accessibility", "ux_heuristics", "content_architecture"]`). LangGraph runs all five concurrently in one superstep, and `workflow.add_edge(list(SPECIALIST_AGENT_NAMES), "recommendation")` waits for every branch to finish before invoking `recommendation_node`.
- **Conditional Routing (`backend/app/orchestration/routing.py`):**
  - If Perception or screenshot loading/OCR fails, `route_after_perception` routes straight to `aggregate`, skipping all downstream agents.
  - Inside `recommendation_node`, `has_usable_specialist_results` checks if at least one specialist succeeded; if all five failed, `recommendation` is marked `skipped` and `aggregate` sets `status = "failed"`.

---

## 6. How Errors Are Handled
[`backend/app/orchestration/error_handler.py`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/orchestration/error_handler.py) catches `LLMRateLimitError` (429 + `retry_after`), `LLMRequestTooLargeError` (413), `LLMAuthenticationError` (401), `LLMConnectionError` (503), `LLMTimeoutError` (504), `InvalidLLMResponseError`, `LLMEmptyResponseError`, `ImageProcessingError`, `OCRError`, and unexpected errors:
- Sanitizes every error message with `sanitize_error_message(..., secret=...)` so API keys never leak.
- Records structured error entries in `state["errors"]`.
- Isolates specialist failures so surviving branches still reach Recommendation and produce `status = "partial_success"`.

---

## 7. How to Execute the Complete Workflow

From `backend/` in Windows PowerShell:

```powershell
uv run python -c "from app.orchestration import analyze_screenshot; res = analyze_screenshot('path/to/screenshot.png'); print(res['status'], res['execution_metadata'])"
```

---

## 8. How to Add Another Agent in the Future
1. Create the agent class inheriting from `BaseAgent` (e.g., `backend/app/agents/my_new_agent.py`) and its `.txt` System Prompt (`backend/app/prompts/`).
2. Add `<name>_result` to `AnalysisState` and add `<name>` to `SPECIALIST_AGENT_NAMES` in [`state.py`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/orchestration/state.py).
3. Register the node in `build_nodes()` inside [`nodes.py`](file:///c:/Users/Ahmed%20Loucif/Desktop/ing%204/ihm/version02/backend/app/orchestration/nodes.py).
4. `graph.py` and `routing.py` automatically include all names in `SPECIALIST_AGENT_NAMES` for parallel fan-out, fan-in, and aggregation.
