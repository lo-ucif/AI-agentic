"""Extraction of word-level text, bounding boxes, and confidences from Tesseract data."""

from collections.abc import Mapping
import math
from typing import Any

from app.ocr.ocr_models import BoundingBox, OCRWord


def _to_int(value: Any, default: int | None = None) -> int | None:
    """Safely coerce a Tesseract output value to int."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _to_float(value: Any) -> float | None:
    """Safely coerce a Tesseract confidence value to float."""
    try:
        parsed = float(value)
        if math.isnan(parsed) or math.isinf(parsed):
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def extract_words_from_data(
    ocr_data: Mapping[str, list[Any]],
    *,
    image_width: int,
    image_height: int,
) -> list[OCRWord]:
    """Parse pytesseract.image_to_data dictionary into validated OCRWord records."""
    texts = ocr_data.get("text", [])
    if not texts:
        return []

    lefts = ocr_data.get("left", [])
    tops = ocr_data.get("top", [])
    widths = ocr_data.get("width", [])
    heights = ocr_data.get("height", [])
    confs = ocr_data.get("conf", [])

    page_nums = ocr_data.get("page_num", [])
    block_nums = ocr_data.get("block_num", [])
    par_nums = ocr_data.get("par_num", [])
    line_nums = ocr_data.get("line_num", [])
    word_nums = ocr_data.get("word_num", [])

    extracted: list[OCRWord] = []
    total = len(texts)

    for idx in range(total):
        raw_text = texts[idx]
        if not isinstance(raw_text, str):
            continue
        cleaned_text = raw_text.strip()
        if not cleaned_text:
            continue

        conf_val = _to_float(confs[idx] if idx < len(confs) else None)
        if conf_val is None or conf_val < 0.0 or conf_val > 100.0:
            continue

        raw_x = _to_int(lefts[idx] if idx < len(lefts) else None)
        raw_y = _to_int(tops[idx] if idx < len(tops) else None)
        raw_w = _to_int(widths[idx] if idx < len(widths) else None)
        raw_h = _to_int(heights[idx] if idx < len(heights) else None)

        if raw_x is None or raw_y is None or raw_w is None or raw_h is None:
            continue
        if raw_w <= 0 or raw_h <= 0:
            continue

        # Clamp coordinates so bounding boxes stay strictly within image dimensions.
        x1 = max(0, min(raw_x, image_width))
        y1 = max(0, min(raw_y, image_height))
        x2 = max(0, min(raw_x + raw_w, image_width))
        y2 = max(0, min(raw_y + raw_h, image_height))

        clamped_w = x2 - x1
        clamped_h = y2 - y1
        if clamped_w <= 0 or clamped_h <= 0:
            continue

        extracted.append(
            OCRWord(
                text=cleaned_text,
                confidence=round(conf_val, 2),
                bounding_box=BoundingBox(
                    x=x1,
                    y=y1,
                    width=clamped_w,
                    height=clamped_h,
                ),
                page_num=_to_int(page_nums[idx]) if idx < len(page_nums) else None,
                block_num=_to_int(block_nums[idx]) if idx < len(block_nums) else None,
                par_num=_to_int(par_nums[idx]) if idx < len(par_nums) else None,
                line_num=_to_int(line_nums[idx]) if idx < len(line_nums) else None,
                word_num=_to_int(word_nums[idx]) if idx < len(word_nums) else None,
            )
        )

    return extracted
