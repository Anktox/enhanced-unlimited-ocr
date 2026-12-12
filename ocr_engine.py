"""Shared Unlimited-OCR-2 engine with lazy loading, VRAM unload, and Markdown post-processing."""
import gc
import os

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import re
import threading
from pathlib import Path
from typing import Callable

import pymupdf as fitz
import torch
from transformers import AutoModel, AutoTokenizer

from utils.process_unlimitedOCR2 import convert as raw_to_markdown

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
ProgressCallback = Callable[[int | None, str], None]


def natural_sort_key(path: Path):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", path.name)]


def pdf_to_images(pdf_path: Path, out_dir: Path, dpi: int = 200) -> list[str]:
    doc = fitz.open(str(pdf_path))
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    image_paths = []
    for i, page in enumerate(doc):
        img_path = out_dir / f"page_{i + 1:04d}.png"
        page.get_pixmap(matrix=mat).save(str(img_path))
        image_paths.append(str(img_path))
    doc.close()
    return image_paths


def clean_markdown(raw_text: str) -> str:
    if not raw_text:
        return ""
    try:
        md = raw_to_markdown(raw_text)
        if md and md.strip():
            return md.strip()
    except Exception:
        pass
    return raw_text.strip()


class OCREngine:
    """Thread-safe wrapper around baidu/Unlimited-OCR-2 that keeps the model warm in VRAM."""

    def __init__(self, model_name: str = "baidu/Unlimited-OCR-2"):
        self.model_name = model_name
        self._lock = threading.Lock()
        self._tokenizer = None
        self._model = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self, on_progress: ProgressCallback | None = None) -> None:
        def report(pct: int | None, msg: str):
            if on_progress:
                on_progress(pct, msg)

        with self._lock:
            if self._model is not None:
                report(100, "Model ready")
                return

            report(10, "Loading tokenizer...")
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_name, trust_remote_code=True)

            report(30, "Loading model weights (CPU)...")
            model = AutoModel.from_pretrained(
                self.model_name,
                trust_remote_code=True,
                use_safetensors=True,
                torch_dtype=torch.bfloat16,
            ).eval()

            report(80, "Moving model to GPU (CUDA)...")
            self._model = model.cuda()
            report(100, "Model loaded in VRAM")

    def unload(self) -> None:
        with self._lock:
            if self._model is None:
                return
            del self._model
            del self._tokenizer
            self._model = None
            self._tokenizer = None
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def infer_images(
        self,
        image_files: list[str],
        output_dir: Path,
        per_page: bool = False,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[str, str]:
        """Run OCR on one or more images. Returns (clean_markdown, raw_text)."""
        if not image_files:
            raise ValueError("No images provided")

        def report(pct: int | None, msg: str):
            if on_progress:
                on_progress(pct, msg)

        output_dir.mkdir(parents=True, exist_ok=True)
        self.load(on_progress=on_progress)

        with self._lock:
            if len(image_files) == 1:
                report(None, "Running OCR on GPU...")
                result = self._model.infer(
                    self._tokenizer,
                    image_file=image_files[0],
                    output_path=str(output_dir),
                    save_results=True,
                )
                raw_text = result[0] if isinstance(result, tuple) else (result or "")
                report(100, "Formatting Markdown...")
                return clean_markdown(raw_text), raw_text

            if per_page:
                raw_chunks = []
                md_chunks = []
                total = len(image_files)
                for idx, img in enumerate(image_files, start=1):
                    pct = int(((idx - 1) / total) * 100)
                    report(pct, f"Extracting page {idx}/{total}...")
                    page_out = output_dir / f"page_{idx:04d}"
                    page_out.mkdir(parents=True, exist_ok=True)
                    res = self._model.infer(
                        self._tokenizer,
                        image_file=img,
                        output_path=str(page_out),
                        save_results=True,
                    )
                    page_raw = res[0] if isinstance(res, tuple) else (res or "")
                    raw_chunks.append(page_raw)
                    md_chunks.append(f"<!-- Page {idx} -->\n{clean_markdown(page_raw)}")
                report(100, "Done")
                return "\n\n".join(md_chunks), "\n".join(raw_chunks)

            report(None, f"Extracting {len(image_files)} pages...")
            raw_text, _num_tokens = self._model.infer_multi(
                self._tokenizer,
                image_files=image_files,
                output_path=str(output_dir),
                save_results=True,
            )
            raw_text = raw_text or ""
            report(100, "Formatting Markdown...")
            return clean_markdown(raw_text), raw_text
