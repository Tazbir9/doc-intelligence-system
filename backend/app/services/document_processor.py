import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Any, Callable, Optional
import pandas as pd


@dataclass
class ProcessedDocument:
    file_type: str
    page_count: int
    raw_text: str
    chunks: List[Dict[str, Any]] = field(default_factory=list)  # [{source_ref, text, structured_row}]
    warnings: List[str] = field(default_factory=list)


SUPPORTED_EXTENSIONS = {
    ".pdf": "pdf",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".tif": "image",
    ".tiff": "image",
    ".xlsx": "excel",
    ".xls": "excel",
    ".csv": "csv",
}


def detect_file_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension: {ext}")
    return SUPPORTED_EXTENSIONS[ext]


def preprocess_image_for_ocr(pil_image):
    """Enhance low-quality / skewed / noisy scans before OCR."""
    try:
        import cv2
        import numpy as np
        from PIL import Image

        img = np.array(pil_image.convert("RGB"))
        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)

        # Upscale small images for better OCR accuracy
        h, w = gray.shape
        if max(h, w) < 1200:
            scale = 1200 / max(h, w)
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        # Denoise + adaptive threshold for uneven lighting / poor scans
        denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)
        thresh = cv2.adaptiveThreshold(
            denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
        )
        return Image.fromarray(thresh)
    except Exception:
        return pil_image.convert("L")


def run_ocr_on_image(pil_image) -> str:
    import pytesseract
    processed = preprocess_image_for_ocr(pil_image)
    return pytesseract.image_to_string(processed, config="--oem 3 --psm 6").strip()


def process_image_file(file_path: str) -> ProcessedDocument:
    from PIL import Image, ImageSequence

    chunks = []
    all_text = []
    warnings = []
    try:
        with Image.open(file_path) as img:
            frames = list(ImageSequence.Iterator(img))
            for idx, frame in enumerate(frames, start=1):
                text = run_ocr_on_image(frame.copy())
                if not text:
                    warnings.append(f"Frame {idx} produced empty OCR output (possible poor image quality).")
                chunks.append({"source_ref": f"page {idx}", "text": text})
                all_text.append(text)
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable image file: {e}") from e

    return ProcessedDocument(
        file_type="image",
        page_count=len(chunks),
        raw_text="\n\n---\n\n".join(all_text),
        chunks=chunks,
        warnings=warnings,
    )


def process_pdf_file(
    file_path: str,
    progress_callback: Optional[Callable[[int], None]] = None,
    min_digital_chars: int = 30,
) -> ProcessedDocument:
    """
    Streaming multi-page PDF processor capable of handling ~1000-page PDFs
    without loading all rendered images into memory simultaneously.
    Automatically falls back to OCR on scanned pages.
    """
    import fitz  # PyMuPDF
    from PIL import Image

    chunks = []
    all_text = []
    warnings = []

    try:
        doc = fitz.open(file_path)
    except Exception as e:
        raise ValueError(f"Corrupted or encrypted PDF file: {e}") from e

    total_pages = len(doc)
    if total_pages == 0:
        doc.close()
        raise ValueError("PDF contains 0 pages.")

    try:
        for idx in range(total_pages):
            page = doc[idx]
            text = page.get_text("text").strip()
            used_ocr = False

            if len(text) < min_digital_chars:
                # Likely a scanned page -> render & OCR
                pix = page.get_pixmap(dpi=220)
                pil_img = Image.open(io.BytesIO(pix.tobytes("png")))
                try:
                    ocr_text = run_ocr_on_image(pil_img)
                    if ocr_text:
                        text = ocr_text
                        used_ocr = True
                except Exception as ocr_err:
                    warnings.append(f"OCR failed on page {idx + 1}: {ocr_err}")
                finally:
                    pix = None
                    pil_img.close()

            chunks.append({
                "source_ref": f"page {idx + 1}" + (" (OCR)" if used_ocr else ""),
                "text": text,
            })
            all_text.append(f"[Page {idx + 1}]\n{text}")

            if progress_callback and (idx % 10 == 0 or idx == total_pages - 1):
                pct = int(((idx + 1) / total_pages) * 60)  # 0-60% for ingestion
                progress_callback(pct)
    finally:
        doc.close()

    return ProcessedDocument(
        file_type="pdf",
        page_count=total_pages,
        raw_text="\n\n".join(all_text),
        chunks=chunks,
        warnings=warnings,
    )


def _dataframe_to_chunks(df: pd.DataFrame, sheet_name: str) -> List[Dict[str, Any]]:
    df = df.dropna(how="all").fillna("")
    chunks = []
    for row_idx, row in df.iterrows():
        row_dict = {str(k).strip(): (v.item() if hasattr(v, "item") else v) for k, v in row.items()}
        row_text = " | ".join(f"{k}: {v}" for k, v in row_dict.items() if str(v).strip() != "")
        if row_text:
            chunks.append({
                "source_ref": f"{sheet_name}:row {row_idx + 2}",
                "text": row_text,
                "structured_row": row_dict,
            })
    return chunks


def process_spreadsheet_file(file_path: str, file_type: str) -> ProcessedDocument:
    chunks = []
    warnings = []
    try:
        if file_type == "csv":
            df = pd.read_csv(file_path, dtype=str, keep_default_na=False)
            chunks.extend(_dataframe_to_chunks(df, "CSV"))
            sheet_count = 1
        else:
            xl = pd.ExcelFile(file_path)
            sheet_count = len(xl.sheet_names)
            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                if df.empty:
                    warnings.append(f"Sheet '{sheet}' is empty.")
                    continue
                chunks.extend(_dataframe_to_chunks(df, sheet))
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable {file_type.upper()} file: {e}") from e

    raw_text = "\n".join(c["text"] for c in chunks)
    return ProcessedDocument(
        file_type=file_type,
        page_count=sheet_count,
        raw_text=raw_text,
        chunks=chunks,
        warnings=warnings,
    )


def process_document(
    file_path: str,
    filename: str,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> ProcessedDocument:
    if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
        raise ValueError("File is missing or empty (0 bytes).")

    file_type = detect_file_type(filename)
    if file_type == "pdf":
        return process_pdf_file(file_path, progress_callback=progress_callback)
    if file_type == "image":
        return process_image_file(file_path)
    if file_type in ("excel", "csv"):
        return process_spreadsheet_file(file_path, file_type)
    raise ValueError(f"Unsupported file type: {file_type}")
