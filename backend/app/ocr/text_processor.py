"""OCR text normalization and line grouping while preserving word coordinates."""

from collections import defaultdict
from collections.abc import Sequence

from app.ocr.ocr_models import BoundingBox, OCRTextElement, OCRWord


def normalize_ocr_text(text: str) -> str:
    """Normalize internal whitespace without altering or translating visible UI text."""
    return " ".join(text.split())


def _sort_key(word: OCRWord) -> tuple[int, int, int, int, int, int, int]:
    """Deterministic reading-order sort key using Tesseract layout hierarchy and coordinates."""
    return (
        word.page_num if word.page_num is not None else 1,
        word.block_num if word.block_num is not None else 0,
        word.par_num if word.par_num is not None else 0,
        word.line_num if word.line_num is not None else 0,
        word.word_num if word.word_num is not None else 0,
        word.bounding_box.y,
        word.bounding_box.x,
    )


def process_extracted_words(
    words: Sequence[OCRWord],
) -> tuple[list[OCRTextElement], list[OCRWord], str]:
    """Normalize words, group them into lines with union bounding boxes, and build full_text."""
    if not words:
        return [], [], ""

    normalized_words: list[OCRWord] = []
    for word in sorted(words, key=_sort_key):
        cleaned = normalize_ocr_text(word.text)
        if not cleaned:
            continue
        normalized_words.append(word.model_copy(update={"text": cleaned}))

    if not normalized_words:
        return [], [], ""

    grouped: dict[tuple[int, int, int, int], list[OCRWord]] = defaultdict(list)
    for idx, word in enumerate(normalized_words):
        if (
            word.page_num is not None
            and word.block_num is not None
            and word.par_num is not None
            and word.line_num is not None
        ):
            key = (word.page_num, word.block_num, word.par_num, word.line_num)
        else:
            key = (1, 0, 0, idx)
        grouped[key].append(word)

    elements: list[OCRTextElement] = []
    line_texts: list[str] = []

    for (page_num, block_num, par_num, line_num), line_words in grouped.items():
        ordered_line_words = sorted(line_words, key=lambda w: (w.bounding_box.x, w.word_num or 0))
        min_x = min(w.bounding_box.x for w in ordered_line_words)
        min_y = min(w.bounding_box.y for w in ordered_line_words)
        max_x = max(w.bounding_box.x + w.bounding_box.width for w in ordered_line_words)
        max_y = max(w.bounding_box.y + w.bounding_box.height for w in ordered_line_words)
        avg_conf = round(
            sum(w.confidence for w in ordered_line_words) / len(ordered_line_words),
            2,
        )
        line_text = " ".join(w.text for w in ordered_line_words)

        elements.append(
            OCRTextElement(
                text=line_text,
                confidence=avg_conf,
                bounding_box=BoundingBox(
                    x=min_x,
                    y=min_y,
                    width=max_x - min_x,
                    height=max_y - min_y,
                ),
                page_num=page_num,
                block_num=block_num,
                par_num=par_num,
                line_num=line_num,
                words=ordered_line_words,
            )
        )
        line_texts.append(line_text)

    full_text = "\n".join(line_texts)
    return elements, normalized_words, full_text
