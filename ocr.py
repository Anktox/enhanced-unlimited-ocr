#!/usr/bin/env python3
"""CLI tool for Unlimited-OCR-2 (images, PDFs, or folders of page images)."""
import argparse
import tempfile
from pathlib import Path

from ocr_engine import IMAGE_EXTS, OCREngine, natural_sort_key, pdf_to_images


def collect_inputs(input_path: Path, tmp_dir: Path, dpi: int) -> tuple[list[str], str]:
    if not input_path.exists():
        raise SystemExit(f"Input not found: {input_path}")

    if input_path.is_dir():
        images = sorted(
            [p for p in input_path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS],
            key=natural_sort_key,
        )
        if not images:
            raise SystemExit(f"No images found in directory: {input_path}")
        return [str(p) for p in images], input_path.name

    ext = input_path.suffix.lower()
    if ext == ".pdf":
        images = pdf_to_images(input_path, tmp_dir, dpi)
        if not images:
            raise SystemExit(f"PDF has no pages: {input_path}")
        return images, input_path.stem

    if ext in IMAGE_EXTS:
        return [str(input_path)], input_path.stem

    raise SystemExit(f"Unsupported file type: {input_path.suffix}")


def main():
    parser = argparse.ArgumentParser(description="Run Unlimited-OCR-2 on an image, PDF, or folder of images.")
    parser.add_argument("input", help="Path to an image, PDF, or directory of page images")
    parser.add_argument("-o", "--output", default=None, help="Output directory (default: ./output/<name>)")
    parser.add_argument("--dpi", type=int, default=200, help="PDF render DPI (default: 200)")
    parser.add_argument("--model", default="baidu/Unlimited-OCR-2", help="Hugging Face model id or local path")
    parser.add_argument("--per-page", action="store_true", help="Run each page independently instead of multi-page mode")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    repo_root = Path(__file__).resolve().parent

    with tempfile.TemporaryDirectory(prefix="uocr_") as tmp:
        image_files, stem = collect_inputs(input_path, Path(tmp), args.dpi)
        out_dir = Path(args.output).resolve() if args.output else (repo_root / "output" / stem)

        print(f"Found {len(image_files)} page(s). Loading {args.model} on CUDA...", flush=True)
        engine = OCREngine(model_name=args.model)
        markdown, _raw = engine.infer_images(image_files, out_dir, per_page=args.per_page)

        if markdown:
            md_path = out_dir / f"{stem}.md"
            md_path.write_text(markdown, encoding="utf-8")
            print(f"Saved markdown -> {md_path}")
        else:
            print(f"Done. Results saved in {out_dir}")


if __name__ == "__main__":
    main()
