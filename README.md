<p align="center">
  <img src="icon.png" alt="Logo Công cụ tải Đa nền tảng HD" width="120" />
</p>

<h1 align="center">Công cụ tải Đa nền tảng HD (Không Logo)</h1>

<p align="center">
  Ứng dụng Desktop cho Windows hỗ trợ tải Video, Audio và Bộ ảnh Slideshow chất lượng cao từ <b>TikTok, Douyin, YouTube, Facebook</b> và nhiều nền tảng khác — không dính logo, không cần đăng nhập hay cookie cá nhân.
</p>

---

## Tính năng nổi bật

* **Hỗ trợ đa nền tảng:** Tải nhanh video/âm thanh từ TikTok, Douyin, YouTube, Facebook (video công khai) và hàng trăm trang web được `yt-dlp` hỗ trợ.
* **Không logo & Bảo mật thông tin:**
  * Tự động lấy luồng video không watermark cho TikTok và Douyin.
  * Douyin được xử lý trực tiếp qua cổng di động (`curl-cffi`), **không sử dụng hay lưu trữ `cookies.txt`**, đảm bảo an toàn tài khoản khi chia sẻ phần mềm sang máy khác.
* **Tùy chọn chất lượng Video linh hoạt:** `Cao nhất (Gốc)`, `1080p (Full HD)`, `720p (HD)`, `540p (Nhẹ)`.
* **Tùy chọn định dạng Audio tối ưu dung lượng:**
  * `M4A (Gốc)`: Tách thẳng luồng âm thanh nguyên bản (`stream copy`), giữ 100% chất lượng gốc, tốc độ tức thì và nhẹ dung lượng.
  * `MP3 192kbps` / `MP3 128kbps`: Tiện lợi khi cần chia sẻ nhanh hoặc chèn vào trình chiếu/phần mềm chỉnh sửa.
* **Tải trọn bộ Hình ảnh & Slideshow:** Tự động nhận diện bài đăng dạng bộ ảnh (`/photo/` trên TikTok hoặc Slideshow trên Douyin) để tải toàn bộ ảnh `.jpg` chất lượng gốc kèm nhạc nền, hoặc tải ảnh bìa (thumbnail) của video.
* **Kiểm tra thông số thật sau khi tải:** Tự động đọc và hiển thị độ phân giải thực tế, codec, bitrate và dung lượng (MB) ngay trên khung nhật ký qua `ffprobe`.
* **Giao diện gọn nhẹ, chạy ngầm không hiện cửa sổ CMD:** Thiết kế trực quan bằng Tkinter (`.pyw`), hỗ trợ đóng gói thành bản Portable `.exe` độc lập.

---

## Tải bản chạy ngay (Portable cho Windows)

Nếu bạn không muốn cài Python, hãy vào mục **[Releases](https://github.com/tungever/download-da-nen-tang/releases)**, tải file `.zip` mới nhất về giải nén và nhấp đúp **`TaiVideo_DaNenTang.exe`** để sử dụng ngay (đã tích hợp sẵn toàn bộ môi trường và FFmpeg).

---

## Cấu trúc dự án

```text
download-da-nen-tang/
├── downloader_gui.pyw   # Mã nguồn chính (giao diện & lõi tải đa nền tảng)
├── app.ico              # Biểu tượng đa kích thước (16px - 256px) cho cửa sổ & file .exe
├── icon.png             # Ảnh logo gốc
├── requirements.txt     # Danh sách thư viện Python cần thiết
├── .gitignore           # Loại trừ thư mục build, dist, downloads và tệp nhạy cảm
└── README.md            # Tài liệu hướng dẫn
```

---

## Cài đặt & Chạy từ mã nguồn

### 1. Yêu cầu hệ thống
* Hệ điều hành **Windows 10 / 11**
* **Python 3.10+** (khi cài nhớ tích chọn *Add Python to PATH*)
* **FFmpeg** (`ffmpeg.exe` và `ffprobe.exe` đã thêm vào `PATH` hệ thống hoặc đặt cùng thư mục dự án)

### 2. Cài đặt thư viện và khởi chạy

Mở **PowerShell** và chạy lần lượt các lệnh sau:

```powershell
git clone [https://github.com/tungever/download-da-nen-tang.git](https://github.com/tungever/download-da-nen-tang.git)
cd download-da-nen-tang
python -m pip install -r requirements.txt
```

Khởi chạy phần mềm (nhấp đúp trực tiếp file `downloader_gui.pyw` hoặc chạy lệnh):

```powershell
pythonw downloader_gui.pyw
```

---

## Đóng gói bản Portable (.exe) chạy trên máy không có Python

Để tạo thư mục phần mềm độc lập mang sang máy Windows khác dùng ngay mà không cần cài Python hay thư viện:

```powershell
python -m PyInstaller --noconfirm --onedir --windowed --icon="app.ico" --add-data="app.ico;." --name "TaiVideo_DaNenTang" --collect-all curl_cffi --collect-all certifi downloader_gui.pyw
```

Sau khi đóng gói xong, sao chép thêm 2 file **`ffmpeg.exe`** và **`ffprobe.exe`** vào trong thư mục `dist\TaiVideo_DaNenTang\`. Cấu trúc bản Portable hoàn chỉnh sẽ gồm:

```text
TaiVideo_DaNenTang/
├── _internal/
├── TaiVideo_DaNenTang.exe
├── ffmpeg.exe
└── ffprobe.exe
```

---

## Lưu ý sử dụng

* Công cụ chỉ phục vụ mục đích lưu trữ cá nhân, học tập và biên tập hợp pháp. Vui lòng tôn trọng bản quyền của tác giả nội dung trên các nền tảng.
* Nếu sau một thời gian một số nền tảng thay đổi thuật toán gây lỗi tải, hãy cập nhật lại thư viện lõi bằng lệnh:
  ```powershell
  python -m pip install -U yt-dlp curl-cffi
  ```