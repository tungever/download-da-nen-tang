import json
import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

try:
    import yt_dlp
except ImportError:
    root_err = tk.Tk()
    root_err.withdraw()
    messagebox.showerror(
        "Thiếu thư viện",
        "Chưa cài đặt yt-dlp.\nHãy mở PowerShell và chạy lệnh:\npip install -U yt-dlp curl-cffi"
    )
    sys.exit(1)

try:
    from curl_cffi import requests as cffi_requests
    from yt_dlp.networking.impersonate import ImpersonateTarget
    HAS_CFFI = True
except Exception:
    cffi_requests = None
    ImpersonateTarget = None
    HAS_CFFI = False

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)

# Ưu tiên dùng ffmpeg.exe và ffprobe.exe đặt cùng thư mục với phần mềm
os.environ["PATH"] = RESOURCE_DIR + os.pathsep + BASE_DIR + os.pathsep + os.environ.get("PATH", "")

DEFAULT_OUTPUT = os.path.join(BASE_DIR, "downloads")


def resource_path(relative_path: str) -> str:
    """Tìm file tài nguyên (app.ico) khi chạy .pyw hoặc sau khi đóng gói .exe."""
    for base in (RESOURCE_DIR, BASE_DIR):
        if base:
            full = os.path.join(base, relative_path)
            if os.path.exists(full):
                return full
    return os.path.join(BASE_DIR, relative_path)


QUALITY_OPTIONS = [
    ("best", "Cao nhất (Gốc)"),
    ("1080", "1080p (Full HD)"),
    ("720", "720p (HD)"),
    ("540", "540p (Nhẹ)"),
]

AUDIO_OPTIONS = [
    ("m4a", "M4A (Gốc)"),
    ("mp3_192", "MP3 192kbps"),
    ("mp3_128", "MP3 128kbps"),
]

MOBILE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 "
        "Mobile/15E148 Safari/604.1"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

DESKTOP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}


class GuiLogger:
    """Chuyển toàn bộ thông báo của yt-dlp vào khung nhật ký trên giao diện."""
    def __init__(self, log_callback):
        self.log_callback = log_callback

    def debug(self, msg):
        if not msg.startswith("[debug] "):
            self.log_callback(msg)

    def info(self, msg):
        self.log_callback(msg)

    def warning(self, msg):
        self.log_callback(f"[Cảnh báo] {msg}")

    def error(self, msg):
        self.log_callback(f"[Lỗi] {msg}")


class DownloaderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Công cụ tải Đa nền tảng HD (Không Logo)")
        self.root.geometry("760x710")
        self.root.minsize(680, 640)

        # Gắn icon cho thanh tiêu đề cửa sổ & Taskbar
        icon_file = resource_path("app.ico")
        if os.path.exists(icon_file):
            try:
                self.root.iconbitmap(icon_file)
            except Exception:
                pass

        self.is_downloading = False
        self.is_fetching_name = False
        self.is_editing_name = False
        self._fetch_seq = 0
        self._url_debounce_id = None
        self._last_fetched_url = ""
        self._original_fetched_name = ""

        self.url_var = tk.StringVar()
        self.filename_var = tk.StringVar()
        self.name_hint_var = tk.StringVar(
            value="Dán link để tự động lấy tên • Nhấp đúp vào ô tên để sửa tùy ý"
        )
        self.opt_quality_suffix = tk.BooleanVar(value=False)

        self.opt_video = tk.BooleanVar(value=True)
        self.opt_audio = tk.BooleanVar(value=False)
        self.opt_image = tk.BooleanVar(value=False)

        self.selected_quality = "best"
        self.quality_vars = {
            key: tk.BooleanVar(value=(key == "best")) for key, _ in QUALITY_OPTIONS
        }
        self.quality_checks = {}

        self.selected_audio_format = "m4a"
        self.audio_vars = {
            key: tk.BooleanVar(value=(key == "m4a")) for key, _ in AUDIO_OPTIONS
        }
        self.audio_checks = {}

        self.output_dir_var = tk.StringVar(value=DEFAULT_OUTPUT)
        self.status_var = tk.StringVar(value="Sẵn sàng.")

        self._build_ui()
        self.url_var.trace_add("write", self._on_url_changed)

    def _build_ui(self):
        main_frame = ttk.Frame(self.root, padding=14)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # --- KHU VỰC 1: DÁN LINK & XEM / SỬA TÊN FILE ---
        link_frame = ttk.LabelFrame(
            main_frame, text=" 1. Link Video / Ảnh & Tên file tải về ", padding=10
        )
        link_frame.pack(fill=tk.X, pady=(0, 10))

        link_row = ttk.Frame(link_frame)
        link_row.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(link_row, text="Đường dẫn:", width=11).pack(side=tk.LEFT)
        self.url_entry = ttk.Entry(link_row, textvariable=self.url_var, font=("Segoe UI", 10))
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self.url_entry.bind("<Return>", lambda _e: self.fetch_filename())

        ttk.Button(link_row, text="Dán link", width=9, command=self.paste_clipboard).pack(side=tk.LEFT, padx=(0, 4))
        self.fetch_btn = ttk.Button(link_row, text="Lấy tên", width=9, command=self.fetch_filename)
        self.fetch_btn.pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(link_row, text="Xóa", width=6, command=self.clear_inputs).pack(side=tk.LEFT)

        # Dòng hiển thị & nhấp đúp sửa tên file
        name_row = ttk.Frame(link_frame)
        name_row.pack(fill=tk.X, pady=(0, 4))

        ttk.Label(name_row, text="Tên file lưu:", width=11).pack(side=tk.LEFT)
        self.filename_entry = ttk.Entry(
            name_row,
            textvariable=self.filename_var,
            font=("Segoe UI", 10),
            state="readonly",
        )
        self.filename_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self.filename_entry.bind("<Double-Button-1>", self._start_edit_filename)
        self.filename_entry.bind("<Return>", self._finish_edit_filename)
        self.filename_entry.bind("<Escape>", self._cancel_edit_filename)
        self.filename_entry.bind("<FocusOut>", self._on_filename_focus_out)

        self.edit_name_btn = ttk.Button(
            name_row, text="Sửa tên", width=11, command=self._toggle_edit_filename
        )
        self.edit_name_btn.pack(side=tk.LEFT)

        # Dòng gợi ý & tùy chọn hậu tố
        name_meta_row = ttk.Frame(link_frame)
        name_meta_row.pack(fill=tk.X)

        ttk.Label(name_meta_row, text="", width=11).pack(side=tk.LEFT)
        ttk.Label(
            name_meta_row,
            textvariable=self.name_hint_var,
            font=("Segoe UI", 8),
            foreground="#4B5563",
        ).pack(side=tk.LEFT)
        ttk.Checkbutton(
            name_meta_row,
            text="Thêm hậu tố chất lượng (_Goc, _1080p, _192k)",
            variable=self.opt_quality_suffix,
        ).pack(side=tk.RIGHT)

        # --- KHU VỰC 2: TÙY CHỌN NỘI DUNG, CHẤT LƯỢNG VIDEO & ÂM THANH ---
        opt_frame = ttk.LabelFrame(main_frame, text=" 2. Tùy chọn nội dung & Chất lượng tải về ", padding=10)
        opt_frame.pack(fill=tk.X, pady=(0, 10))

        type_row = ttk.Frame(opt_frame)
        type_row.pack(fill=tk.X, pady=(0, 8))

        ttk.Checkbutton(
            type_row,
            text="Video (MP4 không logo)",
            variable=self.opt_video,
            command=self._on_toggle_video,
        ).pack(side=tk.LEFT, padx=(0, 20))
        ttk.Checkbutton(
            type_row,
            text="Audio (Âm thanh)",
            variable=self.opt_audio,
            command=self._on_toggle_audio,
        ).pack(side=tk.LEFT, padx=(0, 20))
        ttk.Checkbutton(
            type_row, text="Hình ảnh (Ảnh bìa / Bộ ảnh JPG)", variable=self.opt_image
        ).pack(side=tk.LEFT)

        ttk.Separator(opt_frame, orient="horizontal").pack(fill=tk.X, pady=(0, 8))

        quality_row = ttk.Frame(opt_frame)
        quality_row.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(quality_row, text="Chất lượng Video:", width=17, font=("Segoe UI", 9, "bold")).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        for key, label in QUALITY_OPTIONS:
            cb = ttk.Checkbutton(
                quality_row,
                text=label,
                variable=self.quality_vars[key],
                command=lambda k=key: self._on_select_quality(k),
            )
            cb.pack(side=tk.LEFT, padx=(0, 14))
            self.quality_checks[key] = cb

        audio_row = ttk.Frame(opt_frame)
        audio_row.pack(fill=tk.X)

        ttk.Label(audio_row, text="Định dạng Audio:", width=17, font=("Segoe UI", 9, "bold")).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        for key, label in AUDIO_OPTIONS:
            cb = ttk.Checkbutton(
                audio_row,
                text=label,
                variable=self.audio_vars[key],
                command=lambda k=key: self._on_select_audio(k),
            )
            cb.pack(side=tk.LEFT, padx=(0, 18))
            self.audio_checks[key] = cb

        self._on_toggle_video()
        self._on_toggle_audio()

        # --- KHU VỰC 3: THƯ MỤC LƯU TRỮ ---
        path_frame = ttk.LabelFrame(main_frame, text=" 3. Thư mục lưu trữ ", padding=10)
        path_frame.pack(fill=tk.X, pady=(0, 10))

        out_row = ttk.Frame(path_frame)
        out_row.pack(fill=tk.X)
        ttk.Label(out_row, text="Thư mục lưu:", width=13).pack(side=tk.LEFT)
        ttk.Entry(out_row, textvariable=self.output_dir_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        ttk.Button(out_row, text="Chọn...", width=9, command=self.choose_output_dir).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(out_row, text="Mở thư mục", width=12, command=self.open_output_dir).pack(side=tk.LEFT)

        # --- KHU VỰC 4: NÚT TẢI & THANH TIẾN TRÌNH ---
        ctrl_frame = ttk.Frame(main_frame)
        ctrl_frame.pack(fill=tk.X, pady=(0, 10))

        self.download_btn = ttk.Button(
            ctrl_frame, text="BẮT ĐẦU TẢI", command=self.start_download
        )
        self.download_btn.pack(side=tk.LEFT, ipadx=18, ipady=6, padx=(0, 12))

        prog_box = ttk.Frame(ctrl_frame)
        prog_box.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.progress_bar = ttk.Progressbar(prog_box, mode="determinate", maximum=100)
        self.progress_bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(prog_box, textvariable=self.status_var, font=("Segoe UI", 9)).pack(anchor=tk.W)

        # --- KHU VỰC 5: NHẬT KÝ HOẠT ĐỘNG ---
        log_frame = ttk.LabelFrame(main_frame, text=" Nhật ký tải xuống ", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True)

        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=10, state="disabled", font=("Consolas", 9), wrap=tk.WORD
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)

        if HAS_CFFI:
            self.log("[Sẵn sàng] Hỗ trợ tải Video HD, Audio (M4A/MP3) & Bộ ảnh đa nền tảng (TikTok, Douyin, YouTube, Facebook...).")
        else:
            self.log("[Lưu ý] Chưa cài curl-cffi. Hãy chạy: pip install -U curl-cffi")

    # --- QUẢN LÝ TÊN FILE TRƯỚC KHI TẢI ---
    def _set_filename_display(self, text: str, keep_readonly: bool = True):
        """Ghi trực tiếp tên file lên ô Entry (kể cả khi đang readonly) và cuộn về đầu dòng."""
        self.filename_entry.configure(state="normal")
        self.filename_entry.delete(0, tk.END)
        if text:
            self.filename_entry.insert(0, text)
            self.filename_entry.xview_moveto(0)
        self.filename_var.set(text)
        if keep_readonly and not self.is_editing_name:
            self.filename_entry.configure(state="readonly")

    def _cancel_debounce(self):
        if self._url_debounce_id is not None:
            try:
                self.root.after_cancel(self._url_debounce_id)
            except Exception:
                pass
            self._url_debounce_id = None

    def _on_url_changed(self, *_args):
        current = self.extract_clean_url(self.url_var.get().strip())
        if current and current == self._last_fetched_url:
            return

        self._cancel_debounce()
        self._fetch_seq += 1
        self.is_fetching_name = False
        if not self.is_downloading:
            self.fetch_btn.configure(state="normal")

        self._last_fetched_url = ""
        self._original_fetched_name = ""
        if self.is_editing_name:
            self._lock_filename_entry()

        if not current:
            self._set_filename_display("")
            self.name_hint_var.set(
                "Dán link để tự động lấy tên • Nhấp đúp vào ô tên để sửa tùy ý"
            )
            return

        self._set_filename_display("")
        self.name_hint_var.set("Đã nhận link mới, đang tự động lấy tên...")
        self._url_debounce_id = self.root.after(450, self.fetch_filename)

    def clear_inputs(self):
        self._cancel_debounce()
        self._fetch_seq += 1
        self.is_fetching_name = False
        if not self.is_downloading:
            self.fetch_btn.configure(state="normal")
        self._last_fetched_url = ""
        self._original_fetched_name = ""
        self._lock_filename_entry()
        self.url_var.set("")
        self._set_filename_display("")
        self.name_hint_var.set("Dán link để tự động lấy tên • Nhấp đúp vào ô tên để sửa tùy ý")

    def _start_edit_filename(self, _event=None):
        if self.is_downloading:
            return
        self.is_editing_name = True
        self.filename_entry.configure(state="normal")
        if self.filename_entry.get().strip() == "Đang lấy tên file...":
            self.filename_entry.delete(0, tk.END)
        self.filename_entry.focus_set()
        self.filename_entry.select_range(0, tk.END)
        self.filename_entry.icursor(tk.END)
        self.edit_name_btn.configure(text="Xác nhận")
        self.name_hint_var.set("Đang sửa tên • Nhấn Enter để lưu hoặc Esc để hoàn tác")

    def _lock_filename_entry(self):
        self.is_editing_name = False
        self.filename_entry.configure(state="readonly")
        self.edit_name_btn.configure(text="Sửa tên")

    def _finish_edit_filename(self, _event=None):
        if not self.is_editing_name:
            return
        cleaned = self.safe_filename(self.filename_entry.get())
        self._lock_filename_entry()
        self._set_filename_display(cleaned)
        if cleaned:
            self.name_hint_var.set("Đã lưu tên tùy chỉnh • Nhấp đúp vào ô tên nếu muốn sửa lại")
        else:
            self.name_hint_var.set("Tên trống (sẽ tự dùng tiêu đề gốc khi tải)")

    def _cancel_edit_filename(self, _event=None):
        if not self.is_editing_name:
            return
        self._lock_filename_entry()
        self._set_filename_display(self._original_fetched_name)
        self.name_hint_var.set("Đã khôi phục tên gốc • Nhấp đúp vào ô tên để sửa tùy ý")

    def _on_filename_focus_out(self, _event=None):
        if self.is_editing_name:
            self._finish_edit_filename()

    def _toggle_edit_filename(self):
        if self.is_editing_name:
            self._finish_edit_filename()
        else:
            self._start_edit_filename()

    def fetch_filename(self):
        if self.is_downloading:
            return
        self._cancel_debounce()
        url = self.extract_clean_url(self.url_var.get().strip())
        if not url:
            return

        self._fetch_seq += 1
        seq = self._fetch_seq
        self.is_fetching_name = True
        self.fetch_btn.configure(state="disabled")
        self._lock_filename_entry()
        self._set_filename_display("Đang lấy tên file...")
        self.name_hint_var.set("Đang đọc tiêu đề từ liên kết...")

        thread = threading.Thread(
            target=self._fetch_filename_worker, args=(url, seq), daemon=True
        )
        thread.start()

    def _fetch_filename_worker(self, url: str, seq: int):
        title = ""
        err_msg = ""
        try:
            title = self._extract_title_from_url(url)
        except Exception as e:
            err_msg = str(e)

        def _apply():
            if seq != self._fetch_seq:
                return
            self.is_fetching_name = False
            if not self.is_downloading:
                self.fetch_btn.configure(state="normal")

            clean_title = self.safe_filename(title)
            if clean_title:
                self._last_fetched_url = url
                self._original_fetched_name = clean_title
                self._set_filename_display(clean_title)
                self.name_hint_var.set("Nhấp đúp vào ô tên để sửa tùy ý trước khi tải")
                self.log(f"[Tên file dự kiến] {clean_title}")
            else:
                self._set_filename_display("")
                self.name_hint_var.set("Không tự lấy được tên • Bạn vẫn có thể nhấp đúp để tự đặt tên")
                if err_msg:
                    self.log(f"[Cảnh báo lấy tên] {err_msg}")

        self.root.after(0, _apply)

    def _extract_title_from_url(self, url: str) -> str:
        url_lower = url.lower()
        is_douyin = ("douyin.com" in url_lower) or ("iesdouyin.com" in url_lower)
        is_tiktok = "tiktok.com" in url_lower

        # 1. Douyin: lấy tiêu đề (desc) từ trang di động
        if is_douyin and HAS_CFFI and cffi_requests is not None:
            aweme_id = self.extract_douyin_id(url)
            if not aweme_id:
                r_redir = cffi_requests.get(
                    url, headers=MOBILE_HEADERS, impersonate="chrome", allow_redirects=True, timeout=15
                )
                aweme_id = self.extract_douyin_id(str(r_redir.url))
            if aweme_id:
                for share_type in ("video", "note"):
                    share_url = f"https://www.iesdouyin.com/share/{share_type}/{aweme_id}/"
                    resp = cffi_requests.get(
                        share_url, headers=MOBILE_HEADERS, impersonate="chrome", allow_redirects=True, timeout=15
                    )
                    m = re.search(
                        r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*;?\s*</script>",
                        resp.text,
                        re.DOTALL,
                    )
                    if m:
                        item = self.find_first_item(json.loads(m.group(1)))
                        if item:
                            desc = (item.get("desc") or "").strip()
                            if desc:
                                return desc
                            author = (item.get("author") or {}).get("nickname") or "douyin"
                            return f"{author}_{aweme_id}"

        # 2. TikTok Photo (/photo/): đọc desc từ JSON trang web
        resolved_url = url
        if is_tiktok and HAS_CFFI and cffi_requests is not None:
            if any(k in url_lower for k in ("vt.tiktok.com", "vm.tiktok.com", "/t/")):
                try:
                    r_tk = cffi_requests.get(
                        url, headers=DESKTOP_HEADERS, impersonate="chrome", allow_redirects=True, timeout=15
                    )
                    resolved_url = str(r_tk.url)
                except Exception:
                    pass
            if "/photo/" in resolved_url.lower():
                resp = cffi_requests.get(
                    resolved_url, headers=DESKTOP_HEADERS, impersonate="chrome", allow_redirects=True, timeout=15
                )
                m = re.search(
                    r'<script[^>]*id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
                    resp.text,
                    re.DOTALL,
                )
                if m:
                    item = self.find_tiktok_item_struct(json.loads(m.group(1)))
                    if item:
                        desc = (item.get("desc") or "").strip()
                        if desc:
                            return desc
                        author = (
                            (item.get("author") or {}).get("uniqueId")
                            or (item.get("author") or {}).get("nickname")
                            or "tiktok"
                        )
                        return f"{author}_{item.get('id') or 'photo'}"

        # 3. YouTube, TikTok Video, Facebook & các nền tảng khác qua yt-dlp
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "extract_flat": False,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(resolved_url, download=False)
            if isinstance(info, dict):
                return (
                    info.get("title")
                    or info.get("fulltitle")
                    or info.get("description")
                    or info.get("id")
                    or ""
                )
        return ""

    # --- HÀM TIỆN ÍCH GIAO DIỆN ---
    def _on_select_quality(self, chosen_key: str):
        self.selected_quality = chosen_key
        for key, var in self.quality_vars.items():
            var.set(key == chosen_key)

    def _on_toggle_video(self):
        state = "normal" if self.opt_video.get() else "disabled"
        for cb in self.quality_checks.values():
            cb.configure(state=state)

    def _on_select_audio(self, chosen_key: str):
        self.selected_audio_format = chosen_key
        for key, var in self.audio_vars.items():
            var.set(key == chosen_key)

    def _on_toggle_audio(self):
        state = "normal" if self.opt_audio.get() else "disabled"
        for cb in self.audio_checks.values():
            cb.configure(state=state)

    def paste_clipboard(self):
        try:
            text = self.root.clipboard_get().strip()
            self.url_var.set(text)
            self.fetch_filename()
        except tk.TclError:
            pass

    def choose_output_dir(self):
        folder = filedialog.askdirectory(initialdir=self.output_dir_var.get() or BASE_DIR)
        if folder:
            self.output_dir_var.set(folder)

    def open_output_dir(self):
        folder = self.output_dir_var.get().strip() or DEFAULT_OUTPUT
        os.makedirs(folder, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)

    def log(self, message: str):
        safe_msg = "".join(ch for ch in str(message) if ord(ch) <= 0xFFFF)

        def _append():
            self.log_text.configure(state="normal")
            self.log_text.insert(tk.END, safe_msg + "\n")
            self.log_text.see(tk.END)
            self.log_text.configure(state="disabled")

        self.root.after(0, _append)

    def set_status(self, text: str, percent: float = None):
        def _update():
            self.status_var.set(text)
            if percent is not None:
                self.progress_bar["value"] = max(0, min(100, percent))
        self.root.after(0, _update)

    @staticmethod
    def extract_clean_url(raw_text: str) -> str:
        match = re.search(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", raw_text)
        return match.group(0) if match else ""

    @staticmethod
    def safe_filename(name: str, max_len: int = 140) -> str:
        """Làm sạch tên file chuẩn Windows, giữ tiếng Việt và loại bỏ ký tự gây lỗi Tkinter."""
        if not name:
            return ""
        cleaned = "".join(ch for ch in name if ord(ch) <= 0xFFFF)
        cleaned = re.sub(r'[\\/*?:"<>|]+', " - ", cleaned)
        cleaned = re.sub(r"[\r\n\t]+", " ", cleaned)
        cleaned = re.sub(r"(\s*-\s*){2,}", " - ", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ._-")
        if len(cleaned) > max_len:
            cleaned = cleaned[:max_len].rstrip(" ._-")
        return cleaned

    @staticmethod
    def extract_douyin_id(url: str) -> str:
        for pattern in (r"/(?:video|note)/(\d+)", r"modal_id=(\d+)"):
            m = re.search(pattern, url)
            if m:
                return m.group(1)
        return ""

    @staticmethod
    def find_first_item(obj):
        """Tìm đệ quy item_list đầu tiên trong JSON _ROUTER_DATA của Douyin."""
        if isinstance(obj, dict):
            if "item_list" in obj and isinstance(obj["item_list"], list) and obj["item_list"]:
                return obj["item_list"][0]
            for val in obj.values():
                found = DownloaderApp.find_first_item(val)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for el in obj:
                found = DownloaderApp.find_first_item(el)
                if found is not None:
                    return found
        return None

    @staticmethod
    def find_tiktok_item_struct(obj):
        """Tìm đệ quy itemStruct trong JSON __UNIVERSAL_DATA_FOR_REHYDRATION__ của TikTok."""
        if isinstance(obj, dict):
            if "itemStruct" in obj and isinstance(obj["itemStruct"], dict):
                return obj["itemStruct"]
            for val in obj.values():
                found = DownloaderApp.find_tiktok_item_struct(val)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for el in obj:
                found = DownloaderApp.find_tiktok_item_struct(el)
                if found is not None:
                    return found
        return None

    @staticmethod
    def get_audio_meta(audio_format: str) -> tuple:
        mapping = {
            "m4a": ("m4a", "0", "m4a", "Goc", "M4A Gốc"),
            "mp3_192": ("mp3", "192", "mp3", "192k", "MP3 192kbps"),
            "mp3_128": ("mp3", "128", "mp3", "128k", "MP3 128kbps"),
        }
        return mapping.get(audio_format, mapping["m4a"])

    # --- DÒ LUỒNG THEO CHẤT LƯỢNG & KIỂM TRA THÔNG SỐ FILE ---
    def _probe_media_size(self, media_url: str) -> int:
        resp = None
        try:
            headers = {
                "User-Agent": MOBILE_HEADERS["User-Agent"],
                "Range": "bytes=0-1",
            }
            resp = cffi_requests.get(
                media_url,
                headers=headers,
                impersonate="chrome",
                allow_redirects=True,
                stream=True,
                timeout=12,
            )
            if resp.status_code not in (200, 206):
                return -1
            ctype = (resp.headers.get("content-type") or "").lower()
            if "text/html" in ctype:
                return -1

            content_range = resp.headers.get("content-range") or ""
            m = re.search(r"/(\d+)$", content_range)
            if m:
                return int(m.group(1))
            cl = resp.headers.get("content-length")
            return int(cl) if cl and cl.isdigit() else 0
        except Exception:
            return -1
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass

    def _pick_douyin_video_url(self, video_info: dict, quality: str) -> str:
        candidates = []

        def add_candidate(u: str, tag: str):
            if u and all(u != existing[0] for existing in candidates):
                candidates.append((u, tag))

        bit_rates = video_info.get("bit_rate") or []
        sorted_br = sorted(
            bit_rates if isinstance(bit_rates, list) else [],
            key=lambda b: (b.get("bit_rate") or 0),
            reverse=True,
        )
        play_addr = video_info.get("play_addr") or {}
        uri = play_addr.get("uri")
        url_list = play_addr.get("url_list") or []
        raw_url = url_list[0].replace("playwm", "play") if url_list else ""

        if quality == "best":
            for b in sorted_br[:3]:
                urls = ((b.get("play_addr") or {}).get("url_list")) or []
                if urls:
                    gear = b.get("gear_name") or "HD"
                    add_candidate(urls[0].replace("playwm", "play"), f"bit_rate:{gear}")
            if uri:
                add_candidate(
                    f"https://aweme.snssdk.com/aweme/v1/play/?video_id={uri}&ratio=1080p&line=0",
                    "1080p",
                )
                add_candidate(
                    f"https://aweme.snssdk.com/aweme/v1/play/?video_id={uri}&line=0",
                    "gốc",
                )
            if raw_url:
                if "ratio=" in raw_url:
                    add_candidate(re.sub(r"ratio=[^&]+", "ratio=1080p", raw_url), "url_list_1080p")
                add_candidate(raw_url, "mặc định")
        else:
            target_num = int(quality)
            for b in sorted_br:
                b_addr = b.get("play_addr") or {}
                urls = b_addr.get("url_list") or []
                if not urls:
                    continue
                gear = str(b.get("gear_name") or "")
                w = b_addr.get("width") or b.get("width") or 0
                h = b_addr.get("height") or b.get("height") or 0
                short_side = min(w, h) if (w and h) else 0
                if (short_side and abs(short_side - target_num) <= 20) or (quality in gear):
                    add_candidate(urls[0].replace("playwm", "play"), f"bit_rate:{gear or quality + 'p'}")

            if uri:
                add_candidate(
                    f"https://aweme.snssdk.com/aweme/v1/play/?video_id={uri}&ratio={quality}p&line=0",
                    f"ratio={quality}p",
                )
            if raw_url:
                if "ratio=" in raw_url:
                    add_candidate(
                        re.sub(r"ratio=[^&]+", f"ratio={quality}p", raw_url),
                        f"url_list_{quality}p",
                    )
                else:
                    sep = "&" if "?" in raw_url else "?"
                    add_candidate(f"{raw_url}{sep}ratio={quality}p", f"url_list_{quality}p")

        if not candidates:
            return raw_url

        q_label = "Cao nhất" if quality == "best" else f"{quality}p"
        self.log(f"[Douyin] Đang kiểm tra {len(candidates)} nguồn cho mức '{q_label}'...")

        best_url, best_tag = candidates[0]
        best_size = -1

        for u, tag in candidates:
            size = self._probe_media_size(u)
            if size > best_size:
                best_size = size
                best_url = u
                best_tag = tag

        if best_size < 0 and raw_url and raw_url != best_url:
            self.log(f"[Cảnh báo] Không truy cập được nguồn {q_label}, chuyển sang nguồn mặc định.")
            return raw_url

        if best_size > 0:
            mb = best_size / (1024 * 1024)
            self.log(f"[Douyin] Đã chọn nguồn '{best_tag}' (~{mb:.2f} MB).")
        else:
            self.log(f"[Douyin] Dùng nguồn '{best_tag}'.")
        return best_url

    @staticmethod
    def _inspect_video_file(filepath: str) -> str:
        if not os.path.exists(filepath):
            return ""
        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        res_text = ""
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [
                    "ffprobe", "-v", "error",
                    "-select_streams", "v:0",
                    "-show_entries", "stream=width,height",
                    "-of", "csv=s=x:p=0",
                    filepath,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=creationflags,
                timeout=8,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                res_text = f"Độ phân giải thật: {proc.stdout.strip()} | "
        except Exception:
            pass
        return f"{res_text}Dung lượng: {size_mb:.2f} MB"

    @staticmethod
    def _inspect_audio_file(filepath: str) -> str:
        if not os.path.exists(filepath):
            return ""
        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        details = []
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [
                    "ffprobe", "-v", "error",
                    "-select_streams", "a:0",
                    "-show_entries", "stream=codec_name,bit_rate:format=bit_rate",
                    "-of", "json",
                    filepath,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=creationflags,
                timeout=8,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                streams = data.get("streams") or []
                codec = streams[0].get("codec_name") if streams else ""
                br = (streams[0].get("bit_rate") if streams else None) or (data.get("format") or {}).get("bit_rate")
                if codec:
                    details.append(f"Codec: {codec.upper()}")
                if br and str(br).isdigit():
                    details.append(f"Bitrate: {round(int(br) / 1000)} kbps")
        except Exception:
            pass
        details.append(f"Dung lượng: {size_mb:.2f} MB")
        return " | ".join(details)

    # --- GHI THẺ METADATA TITLE BẰNG FFMPEG (KHÔNG MÃ HÓA LẠI) ---
    def _embed_title_metadata(self, filepath: str, title: str):
        """Ghi thẻ Title vào metadata của file MP4 / M4A / MP3 (hiện chuẩn trong cột Title của Windows)."""
        clean_title = (title or "").strip()
        if not clean_title or not os.path.exists(filepath):
            return

        root, ext = os.path.splitext(filepath)
        ext_lower = ext.lower()
        if ext_lower not in (".mp4", ".m4a", ".mp3", ".mkv", ".webm", ".mov"):
            return

        temp_path = f"{root}._meta_tmp{ext}"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cmd = [
            "ffmpeg", "-y", "-i", filepath,
            "-map", "0", "-map_metadata", "0",
            "-c", "copy",
            "-metadata", f"title={clean_title}",
        ]
        if ext_lower == ".mp3":
            # Chuẩn ID3v2.3 giúp Windows Explorer & máy nghe nhạc đọc tiếng Việt ổn định nhất
            cmd.extend(["-id3v2_version", "3"])
        elif ext_lower in (".mp4", ".m4a", ".mov"):
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(temp_path)

        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
                timeout=60,
            )
            if proc.returncode == 0 and os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                os.replace(temp_path, filepath)
                self.log(f"[Metadata] Đã ghi thẻ Title: {clean_title}")
            else:
                self.log("[Cảnh báo] Không thể cập nhật thẻ Title metadata (file gốc vẫn an toàn).")
        except FileNotFoundError:
            self.log("[Cảnh báo] Không tìm thấy ffmpeg để ghi thẻ Title metadata.")
        except Exception as e:
            self.log(f"[Cảnh báo] Lỗi ghi thẻ Title metadata: {e}")
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass

    # --- TẢI FILE TRỰC TIẾP & TÁCH ÂM THANH BẰNG FFMPEG ---
    def _stream_download(self, media_url: str, filepath: str, label: str, referer: str = "", use_desktop: bool = False):
        headers = {
            "User-Agent": DESKTOP_HEADERS["User-Agent"] if use_desktop else MOBILE_HEADERS["User-Agent"]
        }
        if referer:
            headers["Referer"] = referer

        resp = cffi_requests.get(
            media_url,
            headers=headers,
            impersonate="chrome",
            allow_redirects=True,
            stream=True,
            timeout=30,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Máy chủ trả về mã lỗi HTTP {resp.status_code}")

        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError("Link trả về trang HTML thay vì file media (bị chặn truy cập).")

        total = int(resp.headers.get("content-length") or 0)
        downloaded = 0
        with open(filepath, "wb") as f:
            for chunk in resp.iter_content():
                if not chunk:
                    continue
                f.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = (downloaded / total) * 100
                    self.set_status(f"Đang tải {label}... {pct:.1f}%", pct)

    def _extract_audio_ffmpeg(self, input_path: str, output_path: str, audio_format: str, title: str = ""):
        _, bitrate_num, _, _, label = self.get_audio_meta(audio_format)
        self.set_status(f"Đang tách âm thanh ({label})...", 95)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        clean_title = (title or "").strip()
        meta_args = ["-metadata", f"title={clean_title}"] if clean_title else []

        try:
            if audio_format == "m4a":
                cmd_copy = [
                    "ffmpeg", "-y", "-i", input_path,
                    "-vn", "-c:a", "copy", *meta_args, "-movflags", "+faststart",
                    output_path,
                ]
                proc = subprocess.run(
                    cmd_copy, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creationflags
                )
                if proc.returncode != 0:
                    cmd_aac = [
                        "ffmpeg", "-y", "-i", input_path,
                        "-vn", "-c:a", "aac", "-b:a", "192k", *meta_args, "-movflags", "+faststart",
                        output_path,
                    ]
                    proc = subprocess.run(
                        cmd_aac, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creationflags
                    )
            else:
                cmd_mp3 = [
                    "ffmpeg", "-y", "-i", input_path,
                    "-vn", "-c:a", "libmp3lame", "-b:a", f"{bitrate_num}k",
                    "-id3v2_version", "3", *meta_args,
                    output_path,
                ]
                proc = subprocess.run(
                    cmd_mp3, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creationflags
                )
        except FileNotFoundError:
            raise RuntimeError("Không tìm thấy lệnh ffmpeg. Hãy kiểm tra lại FFmpeg đi kèm phần mềm.")

        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg không thể tách âm thanh sang {label} từ file này.")
        if clean_title:
            self.log(f"[Metadata] Đã ghi thẻ Title: {clean_title}")

    # --- BỘ TÁCH BỘ ẢNH TIKTOK (/photo/ SLIDESHOW) ---
    def _download_tiktok_photo(
        self, url, want_video, want_audio, want_image, audio_format, output_dir, custom_name, add_suffix
    ):
        os.makedirs(output_dir, exist_ok=True)
        success_list = []

        if want_video:
            self.log("[TikTok Photo] Bài đăng này là bộ ảnh (Slideshow), không có Video MP4 — bỏ qua mục Video.")

        if not (want_image or want_audio):
            raise RuntimeError("Bài đăng dạng bộ ảnh không có video. Hãy tích chọn Hình ảnh hoặc Audio.")

        item = None
        if HAS_CFFI and cffi_requests is not None:
            try:
                self.set_status("Đang phân tích bộ ảnh TikTok...", 10)
                resp = cffi_requests.get(
                    url, headers=DESKTOP_HEADERS, impersonate="chrome", allow_redirects=True, timeout=20
                )
                m = re.search(
                    r'<script[^>]*id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
                    resp.text,
                    re.DOTALL,
                )
                if m:
                    data = json.loads(m.group(1))
                    item = self.find_tiktok_item_struct(data)
            except Exception as e:
                self.log(f"[Cảnh báo] Không đọc trực tiếp được dữ liệu bộ ảnh TikTok: {e}")

        base_name = custom_name
        if not base_name and item:
            desc = self.safe_filename(item.get("desc") or "")
            author = self.safe_filename(
                (item.get("author") or {}).get("uniqueId")
                or (item.get("author") or {}).get("nickname")
                or "tiktok"
            )
            item_id = str(item.get("id") or "photo")
            base_name = desc or f"{author}_{item_id}"
            self.root.after(0, lambda n=base_name: self._set_filename_display(n))
        base_name = base_name or "tiktok_photo"

        # 1. Tải toàn bộ bộ ảnh Slideshow (JPG)
        images_downloaded = False
        if want_image and item:
            images = (item.get("imagePost") or {}).get("images") or []
            if images:
                img_count = 0
                for idx, img_obj in enumerate(images, start=1):
                    urls = ((img_obj.get("imageURL") or {}).get("urlList")) or []
                    if not urls:
                        continue
                    chosen = next(
                        (u for u in urls if (".jpeg" in u.lower() or ".jpg" in u.lower()) and ".heic" not in u.lower()),
                        urls[0],
                    )
                    img_path = os.path.join(output_dir, f"{base_name}_img{idx:02d}.jpg")
                    self.log(f"[TikTok Photo] Đang tải ảnh {idx}/{len(images)}...")
                    self._stream_download(
                        chosen, img_path, f"Ảnh {idx}/{len(images)}",
                        referer="https://www.tiktok.com/", use_desktop=True
                    )
                    img_count += 1
                if img_count > 0:
                    images_downloaded = True
                    success_list.append(f"{img_count} ảnh Slideshow")

        # 2. Tải nhạc nền (ưu tiên lấy link trực tiếp, lỗi thì dự phòng yt-dlp)
        audio_downloaded = False
        if want_audio and item and HAS_CFFI and cffi_requests is not None:
            music_url = (item.get("music") or {}).get("playUrl") or ""
            if music_url:
                _, _, a_ext, a_suffix, a_label = self.get_audio_meta(audio_format)
                sfx = f"_{a_suffix}" if add_suffix else ""
                audio_path = os.path.join(output_dir, f"{base_name}{sfx}.{a_ext}")
                temp_music = os.path.join(output_dir, f"{base_name}_tmp_audio")
                try:
                    self.log(f"[TikTok Photo] Đang tải nhạc nền ({a_label})...")
                    self._stream_download(
                        music_url, temp_music, f"Audio ({a_label})",
                        referer="https://www.tiktok.com/", use_desktop=True
                    )
                    self._extract_audio_ffmpeg(temp_music, audio_path, audio_format, title=base_name)
                    info_str = self._inspect_audio_file(audio_path)
                    if info_str:
                        self.log(f"[Thông tin Audio] {info_str}")
                    audio_downloaded = True
                    success_list.append(f"Audio ({a_label})")
                except Exception as e:
                    self.log(f"[Cảnh báo] Tải nhạc nền trực tiếp thất bại ({e}), chuyển sang yt-dlp...")
                finally:
                    if os.path.exists(temp_music):
                        os.remove(temp_music)

        need_audio_fb = want_audio and not audio_downloaded
        need_image_fb = want_image and not images_downloaded
        if need_audio_fb or need_image_fb:
            fb_list = self._download_with_ytdlp(
                url, False, need_audio_fb, need_image_fb, "best", audio_format,
                output_dir, False, base_name, add_suffix
            )
            success_list.extend(fb_list)

        if not success_list:
            raise RuntimeError("Không tải được ảnh hay âm thanh nào từ bài đăng TikTok này.")
        return success_list

    # --- BỘ TÁCH DOUYIN QUA TRANG DI ĐỘNG (KHÔNG CẦN COOKIE) ---
    def _download_douyin_mobile(
        self, url, want_video, want_audio, want_image, quality, audio_format, output_dir, custom_name, add_suffix
    ):
        if not HAS_CFFI or cffi_requests is None:
            raise RuntimeError("Chưa cài thư viện curl-cffi.")

        os.makedirs(output_dir, exist_ok=True)
        self.set_status("Đang phân tích link Douyin...", 10)

        aweme_id = self.extract_douyin_id(url)
        if not aweme_id:
            self.log("[Douyin] Đang giải mã link rút gọn...")
            r_redir = cffi_requests.get(
                url, headers=MOBILE_HEADERS, impersonate="chrome", allow_redirects=True, timeout=20
            )
            aweme_id = self.extract_douyin_id(str(r_redir.url))
            if not aweme_id:
                raise RuntimeError(f"Không tìm thấy ID video trong link chuyển hướng: {r_redir.url}")

        self.log(f"[Douyin] Đã lấy được ID: {aweme_id}")

        item = None
        for share_type in ("video", "note"):
            share_url = f"https://www.iesdouyin.com/share/{share_type}/{aweme_id}/"
            resp = cffi_requests.get(
                share_url, headers=MOBILE_HEADERS, impersonate="chrome", allow_redirects=True, timeout=20
            )
            match = re.search(
                r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*;?\s*</script>",
                resp.text,
                re.DOTALL,
            )
            if match:
                router_data = json.loads(match.group(1))
                item = self.find_first_item(router_data)
                if item:
                    break

        if not item:
            raise RuntimeError("Không đọc được dữ liệu _ROUTER_DATA từ trang di động Douyin.")

        if custom_name:
            base_name = custom_name
        else:
            desc = self.safe_filename(item.get("desc") or "")
            author = self.safe_filename((item.get("author") or {}).get("nickname") or "douyin")
            base_name = desc or f"{author}_{aweme_id}"
            self.root.after(0, lambda n=base_name: self._set_filename_display(n))

        q_tag = "Goc" if quality == "best" else f"{quality}p"
        v_sfx = f"_{q_tag}" if add_suffix else ""
        success_list = []

        images_data = item.get("images") or []
        is_slideshow = len(images_data) > 0

        video_info = item.get("video") or {}
        video_url = ""
        if (want_video or want_audio) and not is_slideshow:
            target_q = quality if want_video else "best"
            video_url = self._pick_douyin_video_url(video_info, target_q)

        saved_video_path = ""

        # 1. Tải Video MP4 theo chất lượng đã chọn
        if want_video:
            if is_slideshow and not video_url:
                self.log("[Douyin] Bài đăng này là bộ ảnh (Slideshow), không có video MP4.")
            elif video_url:
                saved_video_path = os.path.join(output_dir, f"{base_name}{v_sfx}.mp4")
                self.log(f"[Douyin] Đang tải Video MP4 ({q_tag}) -> {os.path.basename(saved_video_path)}")
                self._stream_download(video_url, saved_video_path, f"Video {q_tag}")
                self._embed_title_metadata(saved_video_path, base_name)
                info_str = self._inspect_video_file(saved_video_path)
                if info_str:
                    self.log(f"[Thông tin Video] {info_str}")
                success_list.append(f"Video MP4 ({q_tag})")
            else:
                self.log("[Cảnh báo] Không tìm thấy đường dẫn video MP4.")

        # 2. Tải & tách Audio theo định dạng đã chọn
        if want_audio:
            _, _, a_ext, a_suffix, a_label = self.get_audio_meta(audio_format)
            a_sfx = f"_{a_suffix}" if add_suffix else ""
            audio_path = os.path.join(output_dir, f"{base_name}{a_sfx}.{a_ext}")

            if saved_video_path and os.path.exists(saved_video_path):
                self._extract_audio_ffmpeg(saved_video_path, audio_path, audio_format, title=base_name)
                info_str = self._inspect_audio_file(audio_path)
                if info_str:
                    self.log(f"[Thông tin Audio] {info_str}")
                success_list.append(f"Audio ({a_label})")
            elif video_url and not is_slideshow:
                temp_video = os.path.join(output_dir, f"{base_name}_tmp.mp4")
                try:
                    self.log(f"[Douyin] Đang tải luồng âm thanh để xuất {a_label}...")
                    self._stream_download(video_url, temp_video, "Audio")
                    self._extract_audio_ffmpeg(temp_video, audio_path, audio_format, title=base_name)
                    info_str = self._inspect_audio_file(audio_path)
                    if info_str:
                        self.log(f"[Thông tin Audio] {info_str}")
                    success_list.append(f"Audio ({a_label})")
                finally:
                    if os.path.exists(temp_video):
                        os.remove(temp_video)
            else:
                music_urls = ((item.get("music") or {}).get("play_url") or {}).get("url_list") or []
                if music_urls:
                    temp_music = os.path.join(output_dir, f"{base_name}_tmp_music")
                    try:
                        self.log(f"[Douyin] Đang tải nhạc nền để xuất {a_label}...")
                        self._stream_download(music_urls[0], temp_music, f"Audio ({a_label})")
                        self._extract_audio_ffmpeg(temp_music, audio_path, audio_format, title=base_name)
                        info_str = self._inspect_audio_file(audio_path)
                        if info_str:
                            self.log(f"[Thông tin Audio] {info_str}")
                        success_list.append(f"Audio ({a_label})")
                    finally:
                        if os.path.exists(temp_music):
                            os.remove(temp_music)
                else:
                    self.log("[Cảnh báo] Không tìm thấy đường dẫn âm thanh.")

        # 3. Tải Hình ảnh (toàn bộ ảnh Slideshow hoặc ảnh bìa Video)
        if want_image:
            if is_slideshow:
                img_count = 0
                for idx, img_obj in enumerate(images_data, start=1):
                    img_urls = img_obj.get("url_list") or []
                    if img_urls:
                        chosen_img = next(
                            (u for u in img_urls if ".jpeg" in u.lower() or ".jpg" in u.lower()),
                            img_urls[0],
                        )
                        img_path = os.path.join(output_dir, f"{base_name}_img{idx:02d}.jpg")
                        self._stream_download(chosen_img, img_path, f"Ảnh {idx}/{len(images_data)}")
                        img_count += 1
                if img_count:
                    success_list.append(f"{img_count} ảnh Slideshow")
            else:
                cover_urls = (
                    ((video_info.get("origin_cover") or {}).get("url_list"))
                    or ((video_info.get("cover") or {}).get("url_list"))
                    or []
                )
                if cover_urls:
                    cover_path = os.path.join(output_dir, f"{base_name}.jpg")
                    self.log("[Douyin] Đang tải ảnh bìa chất lượng gốc...")
                    self._stream_download(cover_urls[0], cover_path, "Ảnh bìa")
                    success_list.append("Ảnh bìa JPG")

        if not success_list:
            raise RuntimeError("Không tải được định dạng nào từ bài đăng này.")
        return success_list

    # --- BỘ TẢI ĐA NỀN TẢNG YT-DLP (TIKTOK, YOUTUBE, FACEBOOK...) ---
    def _progress_hook(self, d: dict):
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > 0:
                pct = (downloaded / total) * 100
                self.set_status(f"Đang tải... {pct:.1f}%", pct)
            else:
                self.set_status("Đang tải dữ liệu...")
        elif status == "finished":
            self.set_status("Đã tải xong dữ liệu, đang xử lý file...", 100)

    def _base_opts(
        self, output_dir: str, is_douyin: bool, name_suffix: str = "", custom_name: str = ""
    ) -> dict:
        os.makedirs(output_dir, exist_ok=True)
        suffix = f"_{name_suffix}" if name_suffix else ""

        if custom_name:
            escaped_name = custom_name.replace("%", "%%")
            tmpl = f"{escaped_name}{suffix}.%(ext)s"
        else:
            tmpl = f"%(title,id).140s{suffix}.%(ext)s"

        opts = {
            "outtmpl": os.path.join(output_dir, tmpl),
            "windowsfilenames": True,
            "noplaylist": True,
            "quiet": True,
            "no_color": True,
            "logger": GuiLogger(self.log),
            "progress_hooks": [self._progress_hook],
        }
        if os.path.exists(os.path.join(BASE_DIR, "ffmpeg.exe")):
            opts["ffmpeg_location"] = BASE_DIR

        if is_douyin and HAS_CFFI and ImpersonateTarget is not None:
            try:
                opts["impersonate"] = ImpersonateTarget.from_str("chrome")
            except Exception:
                pass
        return opts

    def _download_with_ytdlp(
        self, url, want_video, want_audio, want_image, quality, audio_format,
        output_dir, is_douyin, custom_name, add_suffix
    ):
        success_list = []
        q_tag = "Goc" if quality == "best" else f"{quality}p"
        image_done_with_video = False

        # Nếu người dùng chưa kịp lấy tên trước khi bấm tải, tự động lấy tiêu đề chuẩn ngay tại đây
        resolved_name = custom_name
        if not resolved_name:
            try:
                self.set_status("Đang lấy tiêu đề video...", 5)
                fetched_title = self._extract_title_from_url(url)
                if fetched_title:
                    resolved_name = self.safe_filename(fetched_title)
                    self.root.after(0, lambda n=resolved_name: self._set_filename_display(n))
                    self.log(f"[Tên file] {resolved_name}")
            except Exception:
                pass

        if want_video:
            self.set_status(f"Đang tải Video ({q_tag})...", 0)
            v_suffix = q_tag if add_suffix else ""
            opts = self._base_opts(
                output_dir, is_douyin, name_suffix=v_suffix, custom_name=resolved_name
            )
            if quality == "best":
                fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
            else:
                fmt = (
                    f"bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]/best"
                )
            opts.update({
                "format": fmt,
                "merge_output_format": "mp4",
            })
            if want_image:
                opts["writethumbnail"] = True
                opts["postprocessors"] = [{
                    "key": "FFmpegThumbnailsConvertor",
                    "format": "jpg",
                }]

            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    raw_path = ydl.prepare_filename(info)
                    mp4_path = os.path.splitext(raw_path)[0] + ".mp4"
                    final_path = mp4_path if os.path.exists(mp4_path) else raw_path
                    meta_title = resolved_name or os.path.splitext(os.path.basename(final_path))[0]
                    self._embed_title_metadata(final_path, meta_title)
                    self.log(f"[Đã lưu Video] {os.path.basename(final_path)}")
                    info_str = self._inspect_video_file(final_path)
                    if info_str:
                        self.log(f"[Thông tin Video] {info_str}")
                success_list.append(f"Video MP4 ({q_tag})")
                if want_image:
                    image_done_with_video = True
                    success_list.append("Hình ảnh JPG")
            except yt_dlp.utils.DownloadError as video_err:
                if want_audio or want_image:
                    self.log(f"[Cảnh báo] Không tải được Video ({video_err}), tiếp tục xử lý Audio/Hình ảnh...")
                else:
                    raise

        if want_audio:
            a_codec, a_bitrate, a_ext, a_suffix, a_label = self.get_audio_meta(audio_format)
            self.set_status(f"Đang tải & tách Audio ({a_label})...", 0)
            sfx = a_suffix if add_suffix else ""
            opts = self._base_opts(
                output_dir, is_douyin, name_suffix=sfx, custom_name=resolved_name
            )
            opts.update({
                "format": "bestaudio[ext=m4a]/bestaudio/best" if a_codec == "m4a" else "bestaudio/best",
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": a_codec,
                    "preferredquality": a_bitrate,
                }],
            })
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                raw_path = ydl.prepare_filename(info)
                final_audio = os.path.splitext(raw_path)[0] + f".{a_ext}"
                meta_title = resolved_name or os.path.splitext(os.path.basename(final_audio))[0]
                self._embed_title_metadata(final_audio, meta_title)
                self.log(f"[Đã lưu Audio] {os.path.basename(final_audio)}")
                info_str = self._inspect_audio_file(final_audio)
                if info_str:
                    self.log(f"[Thông tin Audio] {info_str}")
            success_list.append(f"Audio ({a_label})")

        if want_image and not image_done_with_video:
            self.set_status("Đang tải Hình ảnh (JPG)...", 0)
            opts = self._base_opts(output_dir, is_douyin, custom_name=resolved_name)
            opts.update({
                "skip_download": True,
                "writethumbnail": True,
                "postprocessors": [{
                    "key": "FFmpegThumbnailsConvertor",
                    "format": "jpg",
                }],
            })
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(url, download=True)
            success_list.append("Hình ảnh JPG")

        if not success_list:
            raise RuntimeError("Không tải được định dạng nào từ liên kết này.")
        return success_list

    # --- LUỒNG ĐIỀU PHỐI CHÍNH ---
    def start_download(self):
        if self.is_downloading:
            return

        url = self.extract_clean_url(self.url_var.get().strip())
        if not url:
            messagebox.showwarning("Chưa có link", "Vui lòng dán đường dẫn Video / Ảnh hợp lệ.")
            return

        self._cancel_debounce()
        if self.is_editing_name:
            self._finish_edit_filename()

        raw_custom_name = self.filename_entry.get().strip()
        if raw_custom_name == "Đang lấy tên file...":
            raw_custom_name = ""
        custom_name = self.safe_filename(raw_custom_name)
        if custom_name:
            self._set_filename_display(custom_name)

        want_video = self.opt_video.get()
        want_audio = self.opt_audio.get()
        want_image = self.opt_image.get()
        quality = self.selected_quality
        audio_format = self.selected_audio_format
        add_suffix = self.opt_quality_suffix.get()

        if not (want_video or want_audio or want_image):
            messagebox.showwarning("Chưa chọn định dạng", "Hãy tích chọn ít nhất 1 mục: Video, Audio hoặc Hình ảnh.")
            return

        output_dir = self.output_dir_var.get().strip() or DEFAULT_OUTPUT

        self.is_downloading = True
        self.download_btn.configure(state="disabled")
        self.fetch_btn.configure(state="disabled")
        self.edit_name_btn.configure(state="disabled")
        self.progress_bar["value"] = 0
        self.log("=" * 55)
        self.log(f"Bắt đầu xử lý link: {url}")
        if custom_name:
            self.log(f"Tên file sẽ lưu: {custom_name}")
        if want_video:
            self.log(f"Chất lượng Video: {dict(QUALITY_OPTIONS).get(quality, quality)}")
        if want_audio:
            self.log(f"Định dạng Audio: {dict(AUDIO_OPTIONS).get(audio_format, audio_format)}")

        thread = threading.Thread(
            target=self._download_worker,
            args=(
                url, want_video, want_audio, want_image, quality,
                audio_format, output_dir, custom_name, add_suffix,
            ),
            daemon=True,
        )
        thread.start()

    def _download_worker(
        self, url, want_video, want_audio, want_image, quality,
        audio_format, output_dir, custom_name, add_suffix
    ):
        url_lower = url.lower()
        is_douyin = ("douyin.com" in url_lower) or ("iesdouyin.com" in url_lower)
        is_tiktok = "tiktok.com" in url_lower

        try:
            # Giải mã link rút gọn TikTok để nhận diện sớm bài đăng dạng bộ ảnh (/photo/)
            resolved_url = url
            if is_tiktok and "/photo/" not in url_lower and HAS_CFFI and cffi_requests is not None:
                if any(k in url_lower for k in ("vt.tiktok.com", "vm.tiktok.com", "/t/")):
                    try:
                        r_tk = cffi_requests.get(
                            url, headers=DESKTOP_HEADERS, impersonate="chrome", allow_redirects=True, timeout=15
                        )
                        resolved_url = str(r_tk.url)
                    except Exception:
                        pass

            if is_douyin:
                try:
                    success_list = self._download_douyin_mobile(
                        url, want_video, want_audio, want_image, quality,
                        audio_format, output_dir, custom_name, add_suffix
                    )
                except Exception as mobile_err:
                    self.log(f"[Douyin Mobile thất bại] {mobile_err}")
                    self.log("Đang thử phương án dự phòng bằng yt-dlp...")
                    success_list = self._download_with_ytdlp(
                        url, want_video, want_audio, want_image, quality,
                        audio_format, output_dir, True, custom_name, add_suffix
                    )
            elif is_tiktok and "/photo/" in resolved_url.lower():
                success_list = self._download_tiktok_photo(
                    resolved_url, want_video, want_audio, want_image,
                    audio_format, output_dir, custom_name, add_suffix
                )
            else:
                success_list = self._download_with_ytdlp(
                    resolved_url, want_video, want_audio, want_image, quality,
                    audio_format, output_dir, False, custom_name, add_suffix
                )

            summary = ", ".join(success_list)
            self.set_status(f"Hoàn tất: {summary}", 100)
            self.log(f"[THÀNH CÔNG] Đã lưu {summary} vào: {output_dir}")

        except yt_dlp.utils.DownloadError as e:
            self.set_status("Tải thất bại (xem lỗi trong nhật ký).", 0)
            self.log(f"[LỖI TẢI XUỐNG] {e}")
        except Exception as e:
            self.set_status("Có lỗi xảy ra (xem nhật ký).", 0)
            self.log(f"[LỖI HỆ THỐNG] {e}")
        finally:
            self.is_downloading = False

            def _restore_buttons():
                self.download_btn.configure(state="normal")
                self.fetch_btn.configure(state="normal")
                self.edit_name_btn.configure(state="normal")

            self.root.after(0, _restore_buttons)


if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "TaiVideo.DaNenTang.Downloader.1.0"
            )
        except Exception:
            pass
    root = tk.Tk()
    app = DownloaderApp(root)
    root.mainloop()