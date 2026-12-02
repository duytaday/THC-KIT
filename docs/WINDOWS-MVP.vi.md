# THC Windows MVP · Checkpoint cài đặt

Checkout dùng remote `duytaday/THC-KIT`. Gói Windows x64 hiện là bản thử nội bộ,
tạo từ cây đang làm việc. Phần đóng gói, CLI và quyền thương mại có thể nghiệm thu riêng.

## Luồng hiện tại

```text
Cutroom EXE -> app.py -> Workspace -> engine/edit.py -> QC -> Outputs / posting ZIP
thc.cmd     -> cli.py -> headless_cli.py -> Session hoặc local API -> headless.py
Playhead    -> playhead.py -> export SHA, revision, profile, frame -> creator_editor
Storage     -> project_storage.py -> chỉ dọn intermediate sau QC theo đúng bundle
```

`workspace_session.py` giữ một writer. CLI forward vào local API khi UI giữ lease.
`headless.py` có run ID, checkpoints và export ID từng tỷ lệ. Queue web và bộ
duyệt dùng các route phục vụ dự án local. Khi thêm worker, cần phân biệt chúng
với công việc thật đã được nhận và còn tiếp tục được sau khi host đóng.

## Cài nội bộ trên Windows

1. Giải nén ZIP vào thư mục riêng trên D. Gói gồm EXE nội bộ, Python 3.12.10 x64,
   source Cutroom, font, audio kit và ví dụ kỹ thuật.
2. Chuẩn bị FFmpeg và FFprobe bên ngoài gói. Nếu cần chọn đúng binary, đặt
   `CUTROOM_FFMPEG_BIN` thành thư mục có cả hai file. Một đường dẫn đã chỉ định
   sai trả lỗi. Dùng `CUTROOM_PYTHON` chỉ để trỏ tới Python 3.12 riêng khi cần.
3. Mở **Talking Head Cutroom.exe**. Để kiểm trước, mở PowerShell ngay tại thư
   mục đã giải nén và chạy lệnh sau với workspace đã tạo.

```powershell
& .\thc.cmd doctor --workspace 'D:\Dự án của tôi' --json
```

Doctor thử ghi và đọc lại một file tạm rồi dọn nó. Doctor không mở, tạo
hay nâng cấp dữ liệu dự án. Có TXT/SRT hợp lệ thì ASR là tùy chọn. Dùng
setup ASR local của app khi cần chép lời. Kết quả `local_edit_with_timed_script`
chỉ xác nhận kiểm tra workspace và renderer, khác với `mvp_acceptance`.

## Biên giới cần giữ khi thêm quyền và MCP

| Thao tác | Điểm kiểm quyền cần phủ |
|---|---|
| Đọc trạng thái, review và tải file đã tạo | Quyền truy cập đúng project/asset và exact export |
| Plan và nhận job Pro | Service chung, kiểm entitlement trước khi ghi job; cùng request ID và payload trả job đã nhận |
| Tạo revision, queue dựng, direct CLI render | Mỗi entry point dùng cùng entitlement, expected revision và profile |
| Resume job đã nhận | Kiểm job receipt và chính sách quyền đã đóng băng ở thời điểm nhận; giữ lịch sử và output |
| Gửi transcript, frame hay media | Chỉ export nội dung đã được người dùng chọn; metadata trả mặc định ở mức tối thiểu |

Kiến trúc đích đề xuất transport stdio mỏng. MCP giải quyết ID của workspace
được cấp, gọi service local, stdout dành cho protocol và stderr dành cho log.
Worker sở hữu queue và trạng thái bền trên D. Không đọc từ đường dẫn do model
tự chọn. Xác định revision bằng master SHA, profile và frame trước khi sửa.

Entitlement thuộc account và device của THC. Trial 7 ngày, Creator Pro và cửa
sổ offline tối đa 7 ngày là **chính sách đề xuất**, chưa hoạt động trong bản
này. Issuer dùng private key ở sandbox/service, client xác minh chữ ký bằng
public key theo key ID. Mã thiết bị do app sinh. Lưu secret cục bộ qua kho
Windows. Codex, Claude Code và Antigravity là ba client của cùng service,
không phải ba hệ cấp quyền. Hết hạn vẫn cho đọc dự án và tải kết quả cũ.
Webhook, thu hồi, gia hạn, đổi máy, mất mạng và policy job đã duyệt cần
nghiệm thu riêng. Quyền kiểm cục bộ trong máy do khách quản lý có giới hạn.

## Bằng chứng của checkpoint cài đặt

- Checkout doctor và ca đường dẫn encoder sai tại `output/windows-mvp-v001`.
- Harness 10 ca dùng fixture tổng hợp, báo cáo `output/windows-mvp-v001/feature-baseline/report.json`.
- Bản đóng gói v002 tách workspace với tên tiếng Việt có khoảng trắng. Biên bản
  `output/windows-mvp-v002/install-isolated.json`. Đây là test trên Windows
  đang dùng với dữ liệu cô lập. Clean Windows hoặc VM sạch vẫn `NOT_RUN`.
- Ở thời điểm checkpoint cài đặt, Codex MCP, Claude Code, Antigravity, license activation và
  footage thật qua MCP vẫn `NOT_RUN`.

## Quyền phân phối

| Thành phần | Trạng thái hiện tại |
|---|---|
| `thc.cmd` | Launcher mới của kit. Có thể trỏ đến CPython cài riêng. |
| EXE và Python nội bộ | Lấy bootstrap distlib và CPython từ starter để test. License Python và notice distlib đi cùng ZIP. Quyền phân phối lại starter/chuyển thể vẫn chưa xác nhận. |
| FFmpeg, FFprobe, ASR và model | Cài riêng. Gói không chứa binary FFmpeg, model weights hay tài khoản. |
| Font và audio | DejaVu từ license đính kèm; font UI cần đối chiếu binary với notice trước khi public. Audio kho kit có catalog ghi nguồn và quyền; phần audio kế thừa vẫn cần xác nhận cùng starter. |
| QC và motion | QC checker MIT và Motion vendor có notice trong gói. Chưa có quyết định phát hành thương mại. |

Xem `THIRD_PARTY.txt`, `component-status.json` và `version-manifest.json` trong
ZIP. Không đưa media khách hàng, reference, secret hoặc khóa sandbox vào gói.


## Windows MVP · checkpoint 2

Bản cài nội bộ nằm tại `output/m4/Bản cài THC MCP.zip`. Giải nén vào D và mở
EXE với workspace trên D. Bản cài dùng chung service địa phương cho UI, CLI
và MCP. Tạo workspace riêng để thử. Các workspace cũ tiếp tục dùng chế độ
hiện hành cho tới khi được đăng ký sandbox bằng `license init`.

1. Từ thư mục bản cài, người quản trị chạy các lệnh bên dưới. Thay tên thư
   mục bằng đường dẫn thật. Khóa riêng chỉ có ở máy cấp license sandbox.
2. Đưa tệp license JSON đã ký cho người vận hành. Nút **Kết nối Codex** trong
   Cutroom có phần nhập license và lệnh đăng ký MCP cho các recording đã chọn.
   Giữ Cutroom mở, chạy lệnh được hiển thị, rồi mở phiên Codex mới.
3. Dùng `thc_preflight` để xác nhận recording và revision.
   Dùng `thc_submit_draft` để gửi job, và `thc_job_status` để đọc kết quả.
   `thc_edit_caption` dùng export ID, SHA-256 và frame để sửa cue đang hiện.

```powershell
.\thc.cmd license init --workspace 'D:\THC-Test' --openssl 'D:\Git\mingw64\bin\openssl.exe' --public-key 'D:\THC-Issuer\public.pem'
.\thc.cmd license challenge --workspace 'D:\THC-Test' | ForEach-Object { [IO.File]::WriteAllText('D:\THC-Test\challenge.json', [string], [Text.UTF8Encoding]::new(False)) }
.\thc.cmd license sandbox-issue --openssl 'D:\Git\mingw64\bin\openssl.exe' --private-key 'D:\THC-Issuer\private.pem' --challenge 'D:\THC-Test\challenge.json' --plan Trial | ForEach-Object { [IO.File]::WriteAllText('D:\THC-Test\license.json', [string], [Text.UTF8Encoding]::new(False)) }
.\thc.cmd license activate --workspace 'D:\THC-Test' --file 'D:\THC-Test\license.json'
.\thc.cmd license status --workspace 'D:\THC-Test'
```

Dùng `--plan 'Creator Pro'` để thử gói thứ hai. Cả hai gói sandbox cấp quyền
render và có hạn tối đa 7 ngày. Tệp ký gắn với định danh cài đặt của workspace.
Khi hết hạn, nhận lệnh dựng mới bị chặn. Việc đọc trạng thái, tải bản cũ, và
truy vấn lại một request đã nhận vẫn hoạt động.

Cùng request ID và payload trong cùng recording trả về job đã nhận, kể cả
khi phiên Codex đã kết thúc. Cùng ID với payload khác trả HTTP 409. Khi muốn
dựng lại có chủ đích, tạo ID mới. Worker tiếp tục khi Cutroom còn chạy. Có
thể đọc biên bản sau khi khởi động lại Cutroom. Render bị gián đoạn do ứng
dụng hoặc Windows tắt cần được xử lý theo trạng thái Interrupted.

Xem `output/m4/checkpoint2.json` cho kiểm thử UI, CLI, stdio và chỉnh caption.
Trong `output/m4/codex-approved.json`, Codex CLI 0.166.0-alpha.6 gọi MCP thật
bằng gpt-6.2-sol trên fixture tổng hợp. Hai model thử trước bị tài khoản từ
chối. Lượt chạy không tương tác chỉ cấp quyền trước cho một tool trong lần
test riêng. Khi sử dụng thông thường, để Codex hỏi trước thao tác ghi.

Windows x64 đã được kiểm trong bản cài cô lập trên máy hiện tại. Windows
sạch, media khách chạy qua MCP và macOS/Linux chưa được kiểm. Hướng đóng
gói macOS là thử Apple Silicon trước, dùng lại service và protocol, build
.app/.dmg và xác nhận ký Developer ID, notarization, quyền và vị trí dữ liệu
trên máy sạch. Giữ bản Windows ở phạm vi pilot nội bộ cho tới khi đối chiếu
quyền phân phối. Thanh toán, thu hồi và chuyển máy nằm ngoài sandbox này.

Phiên Codex mới gửi lại đúng request sau khi Creator Pro hết hạn và nhận lại
cùng job. CLI gửi ID mới nhận LICENSE_EXPIRED. Bộ đăng bài cũ vẫn tải được,
giữ nguyên hash ZIP và hash MP4 trong ZIP. Báo cáo
`output/m4/replay-release.json`.
