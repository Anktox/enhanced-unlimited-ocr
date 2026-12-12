#!/usr/bin/env python3
"""Windows Snip-to-OCR desktop app for Unlimited-OCR-2 (Win+Shift+O)."""
import ctypes
from ctypes import wintypes
import datetime
from io import BytesIO
import os
import queue
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path

# Prevent child processes (e.g. Triton kernel compilation) from flashing CMD windows.
if os.name == "nt":
    _orig_popen_init = subprocess.Popen.__init__

    def _no_window_popen_init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        return _orig_popen_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _no_window_popen_init

# Enable Per-Monitor DPI awareness so screen coordinates match mss 1:1.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import mss
from PIL import Image, ImageDraw, ImageEnhance, ImageGrab, ImageTk
import requests
from tkinterdnd2 import DND_FILES, DND_TEXT, TkinterDnD

from ocr_engine import IMAGE_EXTS, OCREngine, pdf_to_images

MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
VK_O = 0x4F
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
HOTKEY_ID = 1

REPO_ROOT = Path(__file__).resolve().parent
SNIPS_DIR = REPO_ROOT / "output" / "snips"

BG = "#090E1A"
SURFACE = "#111827"
SURFACE_ALT = "#1E293B"
BORDER = "#293548"
BANNER_BG = "#172554"
BANNER_BORDER = "#3B82F6"
TEXT = "#F8FAFC"
MUTED = "#94A3B8"
ACCENT = "#3B82F6"
ACCENT_HOVER = "#2563EB"
GREEN = "#22C55E"
AMBER = "#F59E0B"
RED = "#EF4444"


def make_app_icon() -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((4, 4, size - 4, size - 4), radius=14, fill=(37, 99, 235, 255))
    c = (255, 255, 255, 255)
    w = 4
    draw.line((14, 24, 14, 14, 24, 14), fill=c, width=w)
    draw.line((40, 14, 50, 14, 50, 24), fill=c, width=w)
    draw.line((14, 40, 14, 50, 24, 50), fill=c, width=w)
    draw.line((40, 50, 50, 50, 50, 40), fill=c, width=w)
    draw.line((22, 27, 42, 27), fill=c, width=3)
    draw.line((22, 37, 36, 37), fill=c, width=3)
    return img


class SnipOverlay:
    """Fullscreen dimmed screenshot overlay for dragging a snip rectangle."""

    def __init__(self, root: tk.Tk, on_capture):
        self.root = root
        self.on_capture = on_capture
        self.start_x = 0
        self.start_y = 0
        self.rect_id = None
        self.crop_img_id = None
        self.size_label_id = None
        self.crop_tk = None

        with mss.mss() as sct:
            mon = sct.monitors[0]
            self.mon_left = mon["left"]
            self.mon_top = mon["top"]
            self.mon_width = mon["width"]
            self.mon_height = mon["height"]
            raw = sct.grab(mon)
            self.full_img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

        self.dim_img = ImageEnhance.Brightness(self.full_img).enhance(0.45)

        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.mon_width}x{self.mon_height}+{self.mon_left}+{self.mon_top}")
        self.win.configure(cursor="crosshair")

        self.canvas = tk.Canvas(
            self.win,
            width=self.mon_width,
            height=self.mon_height,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.dim_tk = ImageTk.PhotoImage(self.dim_img)
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.dim_tk)
        self.canvas.create_text(
            self.mon_width // 2,
            28,
            text="Drag to select region for OCR  •  Esc or Right-Click to cancel",
            fill=TEXT,
            font=("Segoe UI", 12, "bold"),
        )

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", lambda _e: self._cancel())
        self.win.bind("<Escape>", lambda _e: self._cancel())
        self.win.focus_force()

    def _on_press(self, event):
        self.start_x = event.x
        self.start_y = event.y
        for item in (self.rect_id, self.crop_img_id, self.size_label_id):
            if item:
                self.canvas.delete(item)
        self.crop_img_id = None
        self.size_label_id = None
        self.rect_id = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline="#38BDF8", width=2
        )

    def _on_drag(self, event):
        x1, y1 = min(self.start_x, event.x), min(self.start_y, event.y)
        x2, y2 = max(self.start_x, event.x), max(self.start_y, event.y)

        if x2 - x1 > 2 and y2 - y1 > 2:
            cropped = self.full_img.crop((x1, y1, x2, y2))
            self.crop_tk = ImageTk.PhotoImage(cropped)
            if self.crop_img_id:
                self.canvas.delete(self.crop_img_id)
            self.crop_img_id = self.canvas.create_image(x1, y1, anchor=tk.NW, image=self.crop_tk)

        self.canvas.coords(self.rect_id, x1, y1, x2, y2)
        self.canvas.tag_raise(self.rect_id)

        if self.size_label_id:
            self.canvas.delete(self.size_label_id)
        self.size_label_id = self.canvas.create_text(
            x1 + 6, max(12, y1 - 14),
            anchor=tk.W,
            text=f"{x2 - x1} × {y2 - y1}",
            fill="#38BDF8",
            font=("Segoe UI", 10, "bold"),
        )

    def _on_release(self, event):
        x1, y1 = min(self.start_x, event.x), min(self.start_y, event.y)
        x2, y2 = max(self.start_x, event.x), max(self.start_y, event.y)
        self.win.destroy()
        if x2 - x1 < 10 or y2 - y1 < 10:
            return
        cropped = self.full_img.crop((x1, y1, x2, y2))
        self.on_capture(cropped)

    def _cancel(self):
        self.win.destroy()


class SnipOCRApp:
    def __init__(self):
        self.engine = OCREngine()
        self.ui_queue: queue.Queue = queue.Queue()
        self.busy = False
        self.overlay_open = False
        self.hotkey_thread_id = None
        self.last_output_dir: Path | None = None
        self._job_start: float | None = None
        self._job_base_status: str = ""

        self.watch_clipboard = True
        self._last_clip_seq = ctypes.windll.user32.GetClipboardSequenceNumber()
        self._pending_payload = None
        self._thumb_tk = None

        self.root = TkinterDnD.Tk()
        self.root.title("Unlimited Snip OCR")
        self.root.geometry("640x520")
        self.root.minsize(560, 440)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._quit)

        self._icon_tk = ImageTk.PhotoImage(make_app_icon())
        self.root.iconphoto(True, self._icon_tk)
        self._snip_preview_tk = None
        self._boxes_preview_tk = None
        self._last_input_image: Image.Image | None = None

        self.root.drop_target_register(DND_FILES, DND_TEXT)
        self.root.dnd_bind("<<Drop>>", self._on_drop)

        self._configure_styles()
        self._build_ui()

    def _configure_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "OCR.Horizontal.TProgressbar",
            troughcolor=SURFACE_ALT,
            background=ACCENT,
            bordercolor=SURFACE,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=5,
        )
        style.configure(
            "OCR.Vertical.TScrollbar",
            gripcount=0,
            background=BORDER,
            darkcolor=SURFACE,
            lightcolor=SURFACE,
            troughcolor=SURFACE,
            bordercolor=SURFACE,
            arrowcolor=MUTED,
        )
        style.configure("OCR.TNotebook", background=BG, borderwidth=0, tabmargins=[0, 0, 0, 0])
        style.configure(
            "OCR.TNotebook.Tab",
            background=SURFACE,
            foreground=MUTED,
            padding=[12, 5],
            borderwidth=0,
            font=("Segoe UI", 8, "bold"),
        )
        style.map(
            "OCR.TNotebook.Tab",
            background=[("selected", SURFACE_ALT)],
            foreground=[("selected", TEXT)],
        )

    def _build_ui(self):
        # Top App Header
        hdr = tk.Frame(self.root, bg=BG)
        hdr.pack(fill=tk.X, padx=16, pady=(14, 8))

        title_col = tk.Frame(hdr, bg=BG)
        title_col.pack(side=tk.LEFT)
        tk.Label(
            title_col, text="Unlimited Snip OCR", bg=BG, fg=TEXT,
            font=("Segoe UI", 13, "bold")
        ).pack(anchor=tk.W)
        tk.Label(
            title_col, text="Unlimited-OCR-2  •  Local GPU Document & Layout Parser",
            bg=BG, fg=MUTED, font=("Segoe UI", 8)
        ).pack(anchor=tk.W)

        # VRAM Pill Badge
        self.vram_pill = tk.Frame(hdr, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        self.vram_pill.pack(side=tk.RIGHT, anchor=tk.CENTER)
        self.vram_dot = tk.Canvas(self.vram_pill, width=8, height=8, bg=SURFACE, highlightthickness=0)
        self.vram_dot_id = self.vram_dot.create_oval(1, 1, 7, 7, fill=MUTED, outline="")
        self.vram_dot.pack(side=tk.LEFT, padx=(9, 5), pady=6)
        self.model_var = tk.StringVar(value="VRAM: Idle")
        tk.Label(
            self.vram_pill, textvariable=self.model_var, bg=SURFACE, fg=MUTED,
            font=("Segoe UI", 8, "bold"), padx=6
        ).pack(side=tk.LEFT, padx=(0, 4))

        # Status + Progress Card
        self.status_card = tk.Frame(self.root, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        self.status_card.pack(fill=tk.X, padx=16, pady=(0, 10))

        status_inner = tk.Frame(self.status_card, bg=SURFACE)
        status_inner.pack(fill=tk.X, padx=12, pady=9)

        self.dot = tk.Canvas(status_inner, width=10, height=10, bg=SURFACE, highlightthickness=0)
        self.dot_id = self.dot.create_oval(1, 1, 9, 9, fill=GREEN, outline="")
        self.dot.pack(side=tk.LEFT, padx=(0, 8))

        self.status_var = tk.StringVar(value="Ready — Press Win+Shift+O or copy/drop an image")
        tk.Label(
            status_inner, textvariable=self.status_var, bg=SURFACE, fg=TEXT,
            font=("Segoe UI", 9, "bold"), anchor=tk.W
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.pct_var = tk.StringVar(value="")
        tk.Label(
            status_inner, textvariable=self.pct_var, bg=SURFACE, fg=ACCENT,
            font=("Segoe UI", 9, "bold")
        ).pack(side=tk.RIGHT, padx=(8, 0))

        self.progress = ttk.Progressbar(
            self.status_card, mode="determinate", maximum=100, style="OCR.Horizontal.TProgressbar"
        )

        # Action Buttons Row
        btn_row = tk.Frame(self.root, bg=BG)
        btn_row.pack(fill=tk.X, padx=16, pady=(0, 10))

        self.snip_btn = tk.Button(
            btn_row, text="Snip (Win+Shift+O)", command=self._open_snip_overlay,
            bg=ACCENT, fg=TEXT, activebackground=ACCENT_HOVER, activeforeground=TEXT,
            relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=14, pady=7, cursor="hand2"
        )
        self.snip_btn.pack(side=tk.LEFT, padx=(0, 6))

        for label, cmd in [
            ("Clipboard", self._ocr_clipboard),
            ("File / PDF", self._ocr_file),
            ("Output", self._open_output),
        ]:
            tk.Button(
                btn_row, text=label, command=cmd,
                bg=SURFACE, fg=TEXT, activebackground=SURFACE_ALT, activeforeground=TEXT,
                relief=tk.FLAT, font=("Segoe UI", 9), padx=11, pady=7, cursor="hand2"
            ).pack(side=tk.LEFT, padx=(0, 6))

        self.vram_btn = tk.Button(
            btn_row, text="Load Model", command=self._toggle_model,
            bg=SURFACE, fg=TEXT, activebackground=SURFACE_ALT, activeforeground=TEXT,
            relief=tk.FLAT, font=("Segoe UI", 9), padx=11, pady=7, cursor="hand2"
        )
        self.vram_btn.pack(side=tk.RIGHT)

        # Inline Clipboard Detection Banner (hidden until an image/file is detected)
        self.banner = tk.Frame(
            self.root, bg=BANNER_BG, highlightbackground=BANNER_BORDER, highlightthickness=1
        )
        self.banner_thumb = tk.Label(self.banner, bg=BANNER_BG)
        self.banner_thumb.pack(side=tk.LEFT, padx=(10, 8), pady=8)

        self.banner_text_var = tk.StringVar(value="New image detected on clipboard — Extract?")
        tk.Label(
            self.banner, textvariable=self.banner_text_var, bg=BANNER_BG, fg=TEXT,
            font=("Segoe UI", 9, "bold"), anchor=tk.W
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, pady=8)

        tk.Button(
            self.banner, text="Ignore", command=self._dismiss_banner,
            bg=SURFACE, fg=MUTED, activebackground=SURFACE_ALT, activeforeground=TEXT,
            relief=tk.FLAT, font=("Segoe UI", 8), padx=10, pady=5, cursor="hand2"
        ).pack(side=tk.RIGHT, padx=(6, 10), pady=8)

        tk.Button(
            self.banner, text="Extract", command=self._accept_banner,
            bg=ACCENT, fg=TEXT, activebackground=ACCENT_HOVER, activeforeground=TEXT,
            relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=12, pady=5, cursor="hand2"
        ).pack(side=tk.RIGHT, pady=8)

        # Output Preview Card
        self.preview_hdr = tk.Frame(self.root, bg=BG)
        self.preview_hdr.pack(fill=tk.X, padx=16, pady=(0, 4))
        tk.Label(
            self.preview_hdr, text="Extracted Markdown (auto-copied to clipboard)",
            bg=BG, fg=MUTED, font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)

        self.boxes_btn = tk.Button(
            self.preview_hdr, text="View Layout Boxes", command=self._open_boxes,
            bg=SURFACE, fg=MUTED, activebackground=SURFACE_ALT, activeforeground=TEXT,
            relief=tk.FLAT, font=("Segoe UI", 8), padx=9, pady=3, cursor="hand2",
            state=tk.DISABLED,
        )
        self.boxes_btn.pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            self.preview_hdr, text="Copy", command=self._copy_preview,
            bg=SURFACE, fg=TEXT, activebackground=SURFACE_ALT, activeforeground=TEXT,
            relief=tk.FLAT, font=("Segoe UI", 8), padx=10, pady=3, cursor="hand2"
        ).pack(side=tk.RIGHT)

        # Tabbed Output + Image Viewer
        self.notebook = ttk.Notebook(self.root, style="OCR.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 10))

        # Tab 1: Extracted Markdown
        md_tab = tk.Frame(self.notebook, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        self.notebook.add(md_tab, text="Markdown (Copied)")

        scrollbar = ttk.Scrollbar(md_tab, orient=tk.VERTICAL, style="OCR.Vertical.TScrollbar")
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.output_box = tk.Text(
            md_tab, wrap=tk.WORD, bg=SURFACE, fg=TEXT, insertbackground=TEXT,
            relief=tk.FLAT, font=("Consolas", 9), padx=12, pady=10,
            yscrollcommand=scrollbar.set,
        )
        self.output_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.output_box.yview)

        self.output_box.insert(
            "1.0",
            "Waiting for your first snip, copied image, or dropped file...\n\n"
            "• Press Win+Shift+O to snip any screen region.\n"
            "• Right-click → Copy image anywhere (browser, Discord, Explorer) to get an Extract prompt.\n"
            "• Drag & drop any image, PDF, or browser image directly onto this window.\n"
            "• Note: The very first extraction compiles GPU kernels once; follow-up snips are faster."
        )

        # Tab 2: Captured / Snipped Image
        img_tab = tk.Frame(self.notebook, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        self.notebook.add(img_tab, text="Snip Image")
        self.snip_img_label = tk.Label(
            img_tab, text="No image captured yet.", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)
        )
        self.snip_img_label.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Tab 3: Layout Boxes Image
        boxes_tab = tk.Frame(self.notebook, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        self.notebook.add(boxes_tab, text="Layout Boxes")
        self.boxes_img_label = tk.Label(
            boxes_tab, text="No layout boxes generated yet.", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)
        )
        self.boxes_img_label.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Bottom Footer Bar
        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill=tk.X, padx=16, pady=(0, 12))

        self.watch_btn = tk.Button(
            footer, text="Watch Clipboard: ON", command=self._toggle_watch,
            bg=SURFACE, fg=GREEN, activebackground=SURFACE_ALT, activeforeground=GREEN,
            relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=9, pady=3, cursor="hand2"
        )
        self.watch_btn.pack(side=tk.LEFT)

        tk.Label(
            footer, text="  •  Drag & drop files or web images anywhere on window",
            bg=BG, fg=MUTED, font=("Segoe UI", 8)
        ).pack(side=tk.LEFT)

        self.time_var = tk.StringVar(value="")
        tk.Label(
            footer, textvariable=self.time_var, bg=BG, fg=MUTED, font=("Segoe UI", 8)
        ).pack(side=tk.RIGHT)

    def _toggle_watch(self):
        self.watch_clipboard = not self.watch_clipboard
        self._last_clip_seq = ctypes.windll.user32.GetClipboardSequenceNumber()
        if self.watch_clipboard:
            self.watch_btn.config(text="Watch Clipboard: ON", fg=GREEN, activeforeground=GREEN)
        else:
            self.watch_btn.config(text="Watch Clipboard: OFF", fg=MUTED, activeforeground=TEXT)
            self._dismiss_banner()

    def _show_banner(self, text: str, payload, thumb_img: Image.Image | None = None):
        self._pending_payload = payload
        self.banner_text_var.set(text)
        if thumb_img is not None:
            thumb = thumb_img.copy()
            thumb.thumbnail((48, 48))
            self._thumb_tk = ImageTk.PhotoImage(thumb)
            self.banner_thumb.config(image=self._thumb_tk, text="")
        else:
            self._thumb_tk = None
            self.banner_thumb.config(image="", text="📄", fg=TEXT, font=("Segoe UI", 16))
        if not self.banner.winfo_ismapped():
            self.banner.pack(fill=tk.X, padx=16, pady=(0, 10), before=self.preview_hdr)
        if self.root.state() == "iconic":
            self.root.deiconify()

    def _dismiss_banner(self):
        self._pending_payload = None
        if self.banner.winfo_ismapped():
            self.banner.pack_forget()

    def _accept_banner(self):
        payload = self._pending_payload
        self._dismiss_banner()
        if not payload:
            return
        kind, value = payload
        if kind == "image":
            self._run_image_ocr(value, label="clipboard")
        elif kind == "file":
            self._run_file_ocr(value)

    def _poll_clipboard(self):
        if self.watch_clipboard and not self.busy and not self.overlay_open:
            seq = ctypes.windll.user32.GetClipboardSequenceNumber()
            if seq != self._last_clip_seq:
                self._last_clip_seq = seq
                try:
                    clip = ImageGrab.grabclipboard()
                except Exception:
                    clip = None
                if isinstance(clip, Image.Image):
                    w, h = clip.size
                    self._show_banner(
                        f"New image detected ({w}×{h}) — Extract?",
                        ("image", clip),
                        thumb_img=clip,
                    )
                elif isinstance(clip, list) and clip:
                    p = Path(clip[0])
                    if p.is_file() and (p.suffix.lower() in IMAGE_EXTS or p.suffix.lower() == ".pdf"):
                        thumb = None
                        if p.suffix.lower() in IMAGE_EXTS:
                            try:
                                thumb = Image.open(p)
                            except Exception:
                                thumb = None
                        self._show_banner(
                            f"Copied file: {p.name} — Extract?",
                            ("file", p),
                            thumb_img=thumb,
                        )
        self.root.after(400, self._poll_clipboard)

    def _on_drop(self, event):
        if self.busy:
            self._set_status("Already processing — please wait...", AMBER)
            return
        raw_data = (event.data or "").strip()
        if not raw_data:
            return

        try:
            items = list(self.root.tk.splitlist(raw_data))
        except Exception:
            items = [raw_data]

        for item in items:
            p = Path(item)
            if p.is_file() and (p.suffix.lower() in IMAGE_EXTS or p.suffix.lower() == ".pdf"):
                self._dismiss_banner()
                self._run_file_ocr(p)
                return

        first = items[0].strip()
        if first.startswith(("http://", "https://")):
            self._dismiss_banner()
            self._run_url_ocr(first)
            return

        self._set_status("Unsupported drop item (drop an image, PDF, or image URL)", AMBER)

    def _run_url_ocr(self, url: str):
        def worker():
            self.busy = True
            self._start_job("Downloading dropped image...", None)
            try:
                resp = requests.get(url, timeout=15)
                resp.raise_for_status()
                img = Image.open(BytesIO(resp.content)).convert("RGB")
                self.busy = False
                self._run_image_ocr(img, label="web")
            except Exception as exc:
                self._end_job(f"Could not load dropped URL: {str(exc)[:60]}", RED)
                self.busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _update_progress(self, pct: int | None, msg: str):
        def _do():
            self._job_base_status = msg
            self.status_var.set(msg)
            self.dot.itemconfig(self.dot_id, fill=ACCENT if pct is None else AMBER)
            if not self.progress.winfo_ismapped():
                self.progress.pack(fill=tk.X)
            if pct is None:
                if str(self.progress.cget("mode")) != "indeterminate":
                    self.progress.stop()
                    self.progress.config(mode="indeterminate")
                    self.progress.start(12)
            else:
                self.progress.stop()
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.config(mode="determinate")
                self.progress["value"] = pct
                self.pct_var.set(f"{pct}%")
            self._refresh_vram_badge()
        self.ui_queue.put(_do)

    def _start_job(self, msg: str, pct: int | None = 0):
        self._job_start = time.time()
        self._update_progress(pct, msg)

    def _end_job(self, msg: str, color: str = GREEN):
        elapsed = time.time() - self._job_start if self._job_start else None
        self._job_start = None

        def _do():
            self.progress.stop()
            if self.progress.winfo_ismapped():
                self.progress.pack_forget()
            self.pct_var.set("")
            self.status_var.set(msg)
            self.dot.itemconfig(self.dot_id, fill=color)
            if elapsed is not None and color == GREEN:
                self.time_var.set(f"Last run: {elapsed:.1f}s")
            self._refresh_vram_badge()
        self.ui_queue.put(_do)

    def _refresh_vram_badge(self):
        if self.engine.is_loaded:
            self.model_var.set("VRAM: Loaded")
            self.vram_dot.itemconfig(self.vram_dot_id, fill=GREEN)
            self.vram_btn.config(text="Unload VRAM")
        else:
            self.model_var.set("VRAM: Idle")
            self.vram_dot.itemconfig(self.vram_dot_id, fill=MUTED)
            self.vram_btn.config(text="Load Model")

    def _set_status(self, text: str, color: str = GREEN):
        def _do():
            self.status_var.set(text)
            self.dot.itemconfig(self.dot_id, fill=color)
            self._refresh_vram_badge()
        self.ui_queue.put(_do)

    def _fit_image(self, img: Image.Image, max_w: int = 580, max_h: int = 240) -> ImageTk.PhotoImage:
        copy = img.copy()
        copy.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(copy)

    def _set_input_image_preview(self, img: Image.Image):
        def _do():
            self._last_input_image = img
            self._snip_preview_tk = self._fit_image(img)
            self.snip_img_label.config(image=self._snip_preview_tk, text="")
        self.ui_queue.put(_do)

    def _set_preview(self, text: str, output_dir: Path | None = None):
        def _do():
            self.output_box.delete("1.0", tk.END)
            self.output_box.insert("1.0", text)
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            self._last_clip_seq = ctypes.windll.user32.GetClipboardSequenceNumber()
            self.last_output_dir = output_dir
            boxes = sorted(output_dir.glob("result_with_boxes_*.jpg")) if output_dir else []
            has_boxes = bool(boxes)
            self.boxes_btn.config(
                state=tk.NORMAL if has_boxes else tk.DISABLED,
                fg=TEXT if has_boxes else MUTED,
            )
            if has_boxes:
                try:
                    box_img = Image.open(boxes[0])
                    self._boxes_preview_tk = self._fit_image(box_img)
                    self.boxes_img_label.config(image=self._boxes_preview_tk, text="")
                except Exception:
                    pass
            else:
                self._boxes_preview_tk = None
                self.boxes_img_label.config(image="", text="No layout boxes generated.")
        self.ui_queue.put(_do)

    def _copy_preview(self):
        text = self.output_box.get("1.0", tk.END).strip()
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            self._last_clip_seq = ctypes.windll.user32.GetClipboardSequenceNumber()
            self._set_status("Copied text to clipboard", GREEN)

    def _open_boxes(self):
        if not self.last_output_dir:
            return
        boxes = sorted(self.last_output_dir.glob("result_with_boxes_*.jpg"))
        if boxes:
            os.startfile(str(boxes[0]))

    def _run_image_ocr(self, image: Image.Image, label: str = "snip"):
        if self.busy:
            self._set_status("Already processing — please wait...", AMBER)
            return

        def worker():
            self.busy = True
            self._start_job("Preparing image...", 0)
            self._set_input_image_preview(image)
            try:
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                out_dir = SNIPS_DIR / f"{label}_{ts}"
                out_dir.mkdir(parents=True, exist_ok=True)
                img_path = out_dir / "input.png"
                image.save(str(img_path))

                markdown, _raw = self.engine.infer_images(
                    [str(img_path)], out_dir, on_progress=self._update_progress
                )
                if markdown:
                    (out_dir / "result.md").write_text(markdown, encoding="utf-8")
                    self._set_preview(markdown, out_dir)
                    if markdown.strip().startswith("![](") and markdown.strip().endswith(")"):
                        self._end_job("Detected as figure/image (no document text) — snip closer to text", AMBER)
                    else:
                        self._end_job("Done — Copied to clipboard! (Win+Shift+O for next)", GREEN)
                else:
                    self._end_job("No text detected in selection", AMBER)
            except Exception as exc:
                self._end_job(f"Error: {str(exc)[:80]}", RED)
            finally:
                self.busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _run_file_ocr(self, file_path: Path):
        if self.busy:
            self._set_status("Already processing — please wait...", AMBER)
            return

        def worker():
            self.busy = True
            self._start_job(f"Preparing {file_path.name}...", 0)
            try:
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                out_dir = REPO_ROOT / "output" / f"{file_path.stem}_{ts}"
                out_dir.mkdir(parents=True, exist_ok=True)

                if file_path.suffix.lower() == ".pdf":
                    with tempfile.TemporaryDirectory(prefix="uocr_gui_") as tmp:
                        pages = pdf_to_images(file_path, Path(tmp), dpi=200)
                        if pages:
                            try:
                                self._set_input_image_preview(Image.open(pages[0]))
                            except Exception:
                                pass
                        markdown, _raw = self.engine.infer_images(
                            pages, out_dir, on_progress=self._update_progress
                        )
                else:
                    try:
                        self._set_input_image_preview(Image.open(file_path))
                    except Exception:
                        pass
                    markdown, _raw = self.engine.infer_images(
                        [str(file_path)], out_dir, on_progress=self._update_progress
                    )

                if markdown:
                    md_path = out_dir / f"{file_path.stem}.md"
                    md_path.write_text(markdown, encoding="utf-8")
                    self._set_preview(markdown, out_dir)
                    self._end_job(f"Done — Saved & copied ({md_path.name})", GREEN)
                else:
                    self._end_job("No text detected in file", AMBER)
            except Exception as exc:
                self._end_job(f"Error: {str(exc)[:80]}", RED)
            finally:
                self.busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _open_snip_overlay(self):
        if self.overlay_open or self.busy:
            return
        self.overlay_open = True

        def on_capture(img: Image.Image):
            self.overlay_open = False
            self._run_image_ocr(img, label="snip")

        overlay = SnipOverlay(self.root, on_capture)
        overlay.win.bind("<Destroy>", lambda _e: setattr(self, "overlay_open", False), add="+")

    def _ocr_clipboard(self):
        clip = ImageGrab.grabclipboard()
        if isinstance(clip, Image.Image):
            self._run_image_ocr(clip, label="clipboard")
        elif isinstance(clip, list) and clip and Path(clip[0]).suffix.lower() in IMAGE_EXTS:
            self._run_file_ocr(Path(clip[0]))
        else:
            self._set_status("Clipboard does not contain an image", AMBER)

    def _ocr_file(self):
        path = filedialog.askopenfilename(
            title="Select Image or PDF for OCR",
            filetypes=[
                ("Documents & Images", "*.pdf *.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
                ("PDF files", "*.pdf"),
                ("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
            ],
        )
        if path:
            self._run_file_ocr(Path(path))

    def _toggle_model(self):
        if self.busy:
            return
        if self.engine.is_loaded:
            self.engine.unload()
            self._set_status("Model unloaded — VRAM freed", GREEN)
        else:
            def worker():
                self.busy = True
                self._start_job("Starting model load...", 5)
                try:
                    self.engine.load(on_progress=self._update_progress)
                    self._end_job("Model loaded and ready (Win+Shift+O)", GREEN)
                except Exception as exc:
                    self._end_job(f"Error: {str(exc)[:80]}", RED)
                finally:
                    self.busy = False
            threading.Thread(target=worker, daemon=True).start()

    def _open_output(self):
        out = REPO_ROOT / "output"
        out.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(out)])

    def _quit(self):
        if self.hotkey_thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.hotkey_thread_id, WM_QUIT, 0, 0)
        self.root.destroy()

    def _hotkey_loop(self):
        user32 = ctypes.windll.user32
        self.hotkey_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_WIN | MOD_SHIFT | MOD_NOREPEAT, VK_O):
            self._set_status("Hotkey Win+Shift+O in use — use Snip button", AMBER)
            return
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self.ui_queue.put(self._open_snip_overlay)
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)

    def _poll_ui_queue(self):
        while True:
            try:
                fn = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                pass
        if self.busy and self._job_start and str(self.progress.cget("mode")) == "indeterminate":
            elapsed = time.time() - self._job_start
            self.pct_var.set(f"{elapsed:.1f}s")
        self.root.after(100, self._poll_ui_queue)

    def run(self):
        threading.Thread(target=self._hotkey_loop, daemon=True).start()
        self.root.after(100, self._poll_ui_queue)
        self.root.after(400, self._poll_clipboard)
        self.root.mainloop()


if __name__ == "__main__":
    SnipOCRApp().run()
