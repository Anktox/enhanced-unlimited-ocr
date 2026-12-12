# Enhanced Unlimited OCR

**Enhanced Unlimited OCR** is a fast, local Windows **Snip-to-OCR desktop app** and **CLI** powered by [baidu/Unlimited-OCR-2](https://huggingface.co/baidu/Unlimited-OCR-2).

Turn your GPU into a private, offline **Snipping Tool for OCR**: press **`Win+Shift+O`** anywhere on Windows, copy any image on the web, or drag & drop a PDF/image to extract **clean Markdown, headings, and tables** straight to your clipboard.

---

## Why Enhanced Unlimited OCR?

Unlike basic OCR tools that dump messy plain text, **Enhanced Unlimited OCR** combines Baidu's **Unlimited-OCR-2** document layout parser with an instant Windows desktop workflow:

- **Snip & OCR (`Win+Shift+O`)** — Borderless multi-monitor, DPI-aware screen region selector. Drag a box anywhere on screen and get clean Markdown copied to your clipboard automatically.
- **Auto-Watch Clipboard** — Detects any image or PDF you copy (Right-click → *Copy image* in Chrome/Edge/Discord, `Ctrl+C` in File Explorer, or `Win+Shift+S`) and prompts you with a thumbnail preview (`Extract` / `Ignore`).
- **Drag & Drop** — Drop any local image, PDF, or browser image URL directly onto the app window.
- **3-Tab Built-in Viewer** — Inspect **Markdown (Copied)**, **Snip Image**, and **Layout Boxes** (`result_with_boxes_*.jpg`) side-by-side inside the app.
- **VRAM Control & Progress** — Keeps the model warm in VRAM for fast follow-up snips, shows loading progress (`0% → 100%`) and extraction timing, and includes a one-click **Unload VRAM** button.
- **Zero CMD Flash** — Launches cleanly via `Snip OCR.vbs` (`pythonw.exe`) with `CREATE_NO_WINDOW` handling for GPU kernel compilation.
- **CLI & Drag-and-Drop Batch Mode (`ocr.bat`)** — Parse single images, multi-page PDFs (using Unlimited-OCR-2's SR-SWA multi-page context), or entire folders of page images.

---

## Requirements

- **OS:** Windows 10 / 11
- **GPU:** NVIDIA GPU with CUDA support (tested on **RTX 5070 12 GB**; model weights are ~6.7 GB)
- **Python:** 3.10

---

## Installation

### Option 1: One-Click Setup (Recommended)

1. Download or clone this repository:
   ```powershell
   git clone https://github.com/<your-username>/enhanced-unlimited-ocr.git
   cd enhanced-unlimited-ocr
   ```
2. Double-click **`setup.bat`** — it automatically creates `.venv`, installs PyTorch with CUDA, and installs all dependencies from `requirements.txt`.

### Option 2: Manual Setup (with `uv`)

```powershell
uv venv .venv --python 3.10
uv pip install torch==2.13.0 torchvision --index-url https://download.pytorch.org/whl/cu130
uv pip install -r requirements.txt
```

> **Note:** On the first run, `baidu/Unlimited-OCR-2` (~6.7 GB) is downloaded automatically from Hugging Face and cached locally. The very first GPU extraction also compiles Triton kernels once; follow-up snips are significantly faster.

---

## Usage

### Desktop App (Recommended)

Double-click **`Snip OCR.vbs`** (no CMD window flash) or run `.\snip.bat`:

- **`Win+Shift+O`** (or click **Snip**) — Capture any region on screen.
- **Clipboard** / **Watch Clipboard: ON** — Automatically detect copied images/PDFs or manually OCR your clipboard.
- **File / PDF** — Pick an image or PDF to convert to Markdown.
- **Load Model / Unload VRAM** — Preload or free GPU memory anytime.
- Closing the window stops the app and unregisters the hotkey cleanly.

### CLI / Drag-and-Drop

```powershell
# Single image
.\ocr.bat path\to\image.png

# Multi-page PDF
.\ocr.bat path\to\document.pdf

# Folder of page images
.\ocr.bat path\to\pages_folder

# Options: higher PDF DPI, page-by-page mode (lower VRAM), custom output folder
.\ocr.bat document.pdf --dpi 300 --per-page -o custom_output
```

---

## Project Structure

- `setup.bat` — One-click Windows installer (creates `.venv`, installs PyTorch CUDA + dependencies)
- `snip_ocr.py` — Windows Snip-to-OCR desktop app (`Win+Shift+O`, clipboard watcher, drag & drop, 3-tab viewer)
- `Snip OCR.vbs` / `snip.bat` — Silent & terminal launchers for the desktop app
- `ocr_engine.py` — Shared CUDA engine with lazy loading, VRAM unload, and Markdown post-processing
- `ocr.py` / `ocr.bat` — CLI and drag-and-drop runner for images, PDFs, and folders
- `utils/process_unlimitedOCR2.py` — Official raw-to-Markdown layout post-processor
- `requirements.txt` — Python dependencies

---

## License & Credits

- Licensed under the [MIT License](LICENSE).
- Powered by [Baidu Unlimited-OCR-2](https://huggingface.co/baidu/Unlimited-OCR-2).
