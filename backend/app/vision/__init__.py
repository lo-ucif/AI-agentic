"""Vision and image processing package for Phase 03 screenshot preparation."""

from app.vision.image_annotator import (
    BoundingBox,
    add_label,
    annotate_image,
    draw_bounding_box,
    draw_rectangle,
    save_annotated_image,
)
from app.vision.image_loader import (
    ImageLoadInfo,
    detect_image_format,
    get_image_channels,
    inspect_image,
    load_image_cv2,
    verify_image_exists,
)
from app.vision.image_metadata import ImageMetadata, extract_image_metadata
from app.vision.image_preprocessor import (
    PreprocessResult,
    analyze_brightness,
    analyze_contrast,
    convert_color_space,
    convert_to_grayscale,
    crop_image,
    normalize_image,
    preprocess_image_file,
    resize_image,
)
from app.vision.image_quality import analyze_image_quality, compute_laplacian_variance
from app.vision.image_validator import (
    StoredUploadResult,
    ValidatedImageInfo,
    find_processed_image,
    find_uploaded_image,
    sanitize_filename,
    save_validated_upload,
    validate_extension,
    validate_image_content,
    validate_size,
)

__all__ = [
    "BoundingBox",
    "ImageLoadInfo",
    "ImageMetadata",
    "PreprocessResult",
    "StoredUploadResult",
    "ValidatedImageInfo",
    "add_label",
    "analyze_brightness",
    "analyze_contrast",
    "analyze_image_quality",
    "annotate_image",
    "compute_laplacian_variance",
    "convert_color_space",
    "convert_to_grayscale",
    "crop_image",
    "detect_image_format",
    "draw_bounding_box",
    "draw_rectangle",
    "extract_image_metadata",
    "find_processed_image",
    "find_uploaded_image",
    "get_image_channels",
    "inspect_image",
    "load_image_cv2",
    "normalize_image",
    "preprocess_image_file",
    "resize_image",
    "sanitize_filename",
    "save_annotated_image",
    "save_validated_upload",
    "validate_extension",
    "validate_image_content",
    "validate_size",
    "verify_image_exists",
]
