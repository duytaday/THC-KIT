# Phụ đề tiếng Việt với OpenAI Whisper

Trong thư mục kit, chạy PowerShell với đường dẫn bản quay của tập.

```powershell
.\thc.cmd whisper ".\input\vid2.mp4" --language vi --workspace ".\workspace"
```

Kết quả JSON trên terminal ghi đường dẫn `captions.srt` và `transcript.json`. JSON chứa từng từ, xác suất nhận dạng, mốc giây tính từ đầu recording, ngôn ngữ và SHA-256 nguồn. Bạn có thể dùng SRT trong bước nhập phụ đề của THC. `--language auto` bật nhận diện ngôn ngữ. Dùng `--term "QuanTechCap"` cho tên riêng. Khi recording, ngôn ngữ, danh sách thuật ngữ, model và cấu hình nhận dạng trùng khớp, lần chạy tiếp theo dùng cache.

Để luồng dựng tự động hoặc giao diện cũng dùng engine này, đặt biến môi trường sau **trước khi** mở THC từ cùng terminal.

```powershell
$env:CUTROOM_ASR_ENGINE = "openai-whisper"
```

Các dự án đang dùng cấu hình mặc định tiếp tục chạy faster-whisper. `thc whisper` luôn chọn engine của OpenAI. Cả hai trả cùng dạng word timing cho planner. Phụ đề máy tạo chờ nghe duyệt. Đặc biệt với nội dung tài chính, nghe lại đúng đoạn có số, đơn vị hoặc từ phủ định rồi đối chiếu kịch bản.

## Cài trên máy mới

Cài FFmpeg và thêm thư mục chứa `ffmpeg` vào PATH. Trên Windows, ví dụ sau chuẩn bị runtime tách riêng và tải một lần checkpoint `base` đa ngôn ngữ. Khi dùng CUDA hãy cài PyTorch tương thích với GPU vào venv. Trên macOS/Linux, dùng `bin/python` của venv.

```powershell
py -3.12 -m venv .whisper-venv
$env:CUTROOM_OPENAI_WHISPER_PYTHON = (Resolve-Path .whisper-venv\Scripts\python.exe).Path
& $env:CUTROOM_OPENAI_WHISPER_PYTHON -m pip install openai-whisper==20250625
& $env:CUTROOM_OPENAI_WHISPER_PYTHON -c "import whisper; whisper.load_model('base', device='cpu', download_root='whisper-models')"
$env:CUTROOM_OPENAI_WHISPER_MODEL = (Resolve-Path whisper-models\base.pt).Path
```

Máy này đã có runtime trong `$env:CODEX_HOME\tools\openai-whisper\venv` và checkpoint `models\base.pt` trong cùng thư mục công cụ. Worker đọc checkpoint chính thức từ đĩa và kiểm SHA-256. Model CTranslate2 của faster-whisper dùng định dạng khác. Có thể chọn checkpoint chính thức khác qua `CUTROOM_OPENAI_WHISPER_MODEL`. Để chạy CPU, đặt `CUTROOM_ASR_DEVICE=cpu`. Chế độ `auto` ưu tiên CUDA khi khả dụng.

[Mã và giấy phép OpenAI Whisper](https://github.com/openai/whisper/tree/v20250625)
