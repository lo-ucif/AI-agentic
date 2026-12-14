"""Local deterministic OCR cleaning, deduplication, classification, and size-limiting."""

import re
import time
from typing import Any

_NOISE_ONLY_RE = re.compile(r"^[\W_]+$", re.UNICODE)

_CTA_KEYWORDS: frozenset[str] = frozenset(
    {
        "login",
        "log in",
        "sign in",
        "sign up",
        "register",
        "submit",
        "save",
        "cancel",
        "continue",
        "next",
        "back",
        "confirm",
        "send",
        "apply",
        "search",
        "upload",
        "download",
        "get started",
        "start",
        "pay",
        "checkout",
    }
)

_FORM_KEYWORDS: frozenset[str] = frozenset(
    {
        "email",
        "password",
        "username",
        "user name",
        "name",
        "phone",
        "address",
        "zip",
        "postal",
        "country",
        "city",
        "confirm password",
        "required",
    }
)

_NAV_KEYWORDS: frozenset[str] = frozenset(
    {
        "home",
        "about",
        "contact",
        "pricing",
        "docs",
        "documentation",
        "features",
        "dashboard",
        "settings",
        "profile",
        "history",
        "help",
        "faq",
        "products",
        "services",
    }
)

_ERROR_KEYWORDS: frozenset[str] = frozenset(
    {
        "error",
        "invalid",
        "failed",
        "warning",
        "alert",
        "must be",
        "cannot",
        "incorrect",
        "required field",
        "try again",
        "404",
        "500",
    }
)


def classify_ocr_element_role(
    text: str,
    bbox: dict[str, int] | None,
    image_height: int,
) -> str:
    """Classify an OCR text element locally into a semantic UI role."""
    lowered = " ".join(text.lower().split())
    if any(kw in lowered for kw in _ERROR_KEYWORDS):
        return "error_or_status"
    if lowered in _CTA_KEYWORDS or (
        len(lowered) <= 24 and any(lowered.startswith(f"{kw} ") for kw in ("sign ", "log ", "add ", "create "))
    ):
        return "button_or_cta"
    if lowered.rstrip(":*") in _FORM_KEYWORDS or any(
        lowered.startswith(f"{kw}") for kw in ("enter your ", "email", "password")
    ):
        return "form_label"
    y = int((bbox or {}).get("y", 0))
    h = int((bbox or {}).get("height", 0))
    if image_height > 0 and y <= int(image_height * 0.16) and (lowered in _NAV_KEYWORDS or len(lowered.split()) <= 2):
        return "navigation"
    if h >= 26 or (len(lowered) <= 45 and y <= int(image_height * 0.30) and len(lowered.split()) <= 6):
        return "heading"
    return "body_text"


def _bbox_to_compact(raw_bbox: Any) -> dict[str, int]:
    if isinstance(raw_bbox, dict):
        return {
            "x": max(0, int(raw_bbox.get("x", 0))),
            "y": max(0, int(raw_bbox.get("y", 0))),
            "width": max(1, int(raw_bbox.get("width", 1))),
            "height": max(1, int(raw_bbox.get("height", 1))),
        }
    return {"x": 0, "y": 0, "width": 1, "height": 1}


def optimize_ocr_result(
    ocr_data: dict[str, Any] | None,
    *,
    max_elements: int = 60,
    max_text_chars: int = 2500,
    min_confidence: float = 20.0,
) -> dict[str, Any]:
    """Clean, deduplicate, classify, and limit OCR results before agent distribution."""
    started = time.perf_counter()
    if not isinstance(ocr_data, dict):
        return {
            "language": None,
            "image_dimensions": {"width": 0, "height": 0},
            "elements": [],
            "compact_text": "",
            "metrics": {
                "original_dimensions": {"width": 0, "height": 0},
                "original_word_count": 0,
                "original_element_count": 0,
                "original_text_chars": 0,
                "filtered_element_count": 0,
                "removed_duplicates": 0,
                "removed_noise": 0,
                "optimized_text_chars": 0,
                "processing_time_ms": 0.0,
            },
        }

    dims = ocr_data.get("image_dimensions") or {}
    img_w = int(dims.get("width", 0) or 0)
    img_h = int(dims.get("height", 0) or 0)
    raw_elements = ocr_data.get("detected_elements") or []
    orig_full_text = str(ocr_data.get("full_text") or "")
    orig_word_count = int(ocr_data.get("total_detected_words") or 0)

    removed_noise = 0
    removed_duplicates = 0
    dedup_by_key: dict[tuple[str, int, int], dict[str, Any]] = {}
    seen_texts: dict[str, dict[str, Any]] = {}

    for item in raw_elements:
        if not isinstance(item, dict):
            continue
        raw_text = " ".join(str(item.get("text") or "").split())
        conf = float(item.get("confidence", 0.0) or 0.0)
        if not raw_text or len(raw_text) < 2 and not raw_text.isalnum():
            removed_noise += 1
            continue
        if _NOISE_ONLY_RE.match(raw_text) or conf < min_confidence:
            removed_noise += 1
            continue

        bbox = _bbox_to_compact(item.get("bounding_box"))
        norm_key = raw_text.lower()
        # Deduplicate exact or near-coincident repeated lines preserving highest confidence
        pos_bucket = (norm_key, bbox["x"] // 12, bbox["y"] // 12)
        if pos_bucket in dedup_by_key:
            removed_duplicates += 1
            if conf > dedup_by_key[pos_bucket]["confidence"]:
                dedup_by_key[pos_bucket]["confidence"] = round(conf, 2)
            continue

        if norm_key in seen_texts and len(norm_key) >= 4:
            prev_box = seen_texts[norm_key]["bounding_box"]
            if abs(prev_box["x"] - bbox["x"]) <= 16 and abs(prev_box["y"] - bbox["y"]) <= 16:
                removed_duplicates += 1
                if conf > seen_texts[norm_key]["confidence"]:
                    seen_texts[norm_key]["confidence"] = round(conf, 2)
                continue

        role = classify_ocr_element_role(raw_text, bbox, img_h)
        entry = {
            "text": raw_text,
            "confidence": round(conf, 2),
            "role": role,
            "bounding_box": bbox,
        }
        dedup_by_key[pos_bucket] = entry
        seen_texts[norm_key] = entry

    cleaned_elements = list(dedup_by_key.values())
    # Prioritize non-body interactive/heading/label elements if capping by max_elements
    role_priority = {
        "error_or_status": 0,
        "button_or_cta": 1,
        "form_label": 2,
        "navigation": 3,
        "heading": 4,
        "body_text": 5,
    }
    if len(cleaned_elements) > max_elements:
        cleaned_elements.sort(
            key=lambda e: (role_priority.get(e["role"], 9), e["bounding_box"]["y"], e["bounding_box"]["x"])
        )
        cleaned_elements = cleaned_elements[:max_elements]
        cleaned_elements.sort(key=lambda e: (e["bounding_box"]["y"], e["bounding_box"]["x"]))

    compact_lines: list[str] = []
    running_chars = 0
    final_elements: list[dict[str, Any]] = []
    for el in cleaned_elements:
        txt = el["text"]
        if running_chars + len(txt) + 1 > max_text_chars and final_elements:
            break
        final_elements.append(el)
        compact_lines.append(txt)
        running_chars += len(txt) + 1

    compact_text = "\n".join(compact_lines)
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

    return {
        "language": ocr_data.get("language"),
        "source_variant": ocr_data.get("source_variant", "original"),
        "image_dimensions": {"width": img_w, "height": img_h},
        "elements": final_elements,
        "compact_text": compact_text,
        "metrics": {
            "original_dimensions": {"width": img_w, "height": img_h},
            "original_word_count": orig_word_count,
            "original_element_count": len(raw_elements),
            "original_text_chars": len(orig_full_text),
            "filtered_element_count": len(final_elements),
            "removed_duplicates": removed_duplicates,
            "removed_noise": removed_noise,
            "optimized_text_chars": len(compact_text),
            "processing_time_ms": max(0.0, elapsed_ms),
        },
    }
