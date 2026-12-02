
# THC-KIT · Sửa cảnh từ Outputs và khôi phục bản xuất

Windows pilot, source `0.14.0-dev23`, base Git `bc17ef0` trên main của
`duytaday/THC-KIT`. Package mang manifest với hash cây source để phân biệt
các ZIP cùng version. Checkout có sẵn thay đổi chưa commit của các luồng khác.
Các lượt dựng và dữ liệu kiểm thử nằm trong workspace riêng trên D.

## Luồng sửa cảnh

Mở Outputs, tìm đúng revision và tỷ lệ, mở Review rồi chọn mốc hoặc khoanh
vùng. Xem đề xuất trước khi bấm Apply. Lệnh giữ export ID, SHA-256, frame
nguyên ở 30 fps, annotation ID nếu có và một patch có cấu trúc. Service kiểm
thêm SHA của bytes trên D, xác định passage và source time qua EDL của bản
xuất, đối chiếu vùng đã lưu và gắn cả hai vào receipt. Tua sau khi chọn chỉ
đổi vị trí xem. Bấm lại sau timeout dùng cùng request ID.

`caption` sửa đúng cue nhìn thấy, `broll` dùng asset có sẵn đã gán,
`presenter` trả shot về người nói và `region_emphasis` thêm viền chuyển động
quanh vùng đã khoanh. Demo cần bằng chứng vẫn đi theo nhánh pickup của kit.
Sửa hiện tại dựng lại tỷ lệ đã chọn bằng renderer hiện có, giữ master cũ và
giữ các tỷ lệ khác trong lịch sử. Tối ưu caption theo segment chỉ dùng khi
cache hiện có đủ điều kiện. Viền quanh một chi tiết hỗ trợ chỉ dẫn vị trí.
Đổi artwork gắn vĩnh viễn trong MP4, sửa độ dài và dời transition chưa thuộc
contract này.

Các client dùng chung `POST /api/mvp` với action `scene-preview` hoặc
`scene-apply`. MCP giữ tool cũ và bổ sung
`thc_scene_preview_v1`, `thc_scene_apply_v1`; tra job bằng `thc_job_status`.
Luồng xác nhận dùng cùng lệnh đã preview và gửi lại `preview_sha256` do service trả.
Digest gắn patch với export, frame, cue hoặc vùng và SHA của B-roll đã chọn.
Áp dụng patch khác trả 409 trước khi tạo revision. Gửi lại đúng yêu cầu trả
receipt cũ. Client v1 cũ vẫn có thể gửi lệnh typed trực tiếp. Preview chỉ ghi
nhận đề xuất đã hiển thị. Bản dựng mới vẫn cần review ở tốc độ 1×.
CLI đọc JSON dưới đây từ D. Đổi các ID mẫu thành ID trong workspace đang mở.

```json
{
  "recording": "<recording-id>",
  "export": "<export-id>",
  "sha256": "<exact-master-sha256>",
  "frame": 150,
  "decision": {"action": "caption", "cue": 3, "text": "Câu phụ đề đã xác nhận."},
  "request_id": "episode01-cue3-001"
}
```

```powershell
$command = Get-Content -LiteralPath 'D:/THC-Pilot/scene.json' -Raw | ConvertFrom-Json -AsHashtable
$requestId = $command.request_id
$command.Remove('request_id')
$command | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath 'D:/THC-Pilot/preview.json' -Encoding utf8
$preview = & './thc.cmd' pilot scene-preview --workspace 'D:/THC-Pilot' --recording $command.recording --command 'D:/THC-Pilot/preview.json' | ConvertFrom-Json
$preview
# Sau khi xác nhận đề xuất, dùng nguyên patch và digest đã nhận.
$command.request_id = $requestId
$command.preview_sha256 = $preview.preview_sha256
$command | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath 'D:/THC-Pilot/apply.json' -Encoding utf8
& './thc.cmd' pilot scene-apply --workspace 'D:/THC-Pilot' --recording $command.recording --command 'D:/THC-Pilot/apply.json'
```

Khi audit, lấy `source_frame`, `source_seconds`, `scene`,
`source_export`, `source_revision` và `source_sha256` từ receipt.
`scene` hiện là passage ID, ổn định trong phạm vi bản đã neo.
Thay đổi cấu trúc cảnh bằng split/merge sẽ cần lineage bền riêng.

## Ranh giới ghi và phục hồi

Ứng dụng Windows giữ một OS lock trên workspace và service loopback.
Worker sở hữu lượt dựng sau ACK. Đóng browser, CLI hoặc Codex không kết thúc
worker đã chạy từ ứng dụng. SQLite chưa được bật vì chưa di chuyển quyền ghi
head cùng projection của các thao tác cũ. `workspace.json` vẫn là sổ có thẩm
quyền. Một lần save nguyên tử lưu head, receipt, profiles và ID artifact được
đặt trước. Revision cũ và bản xuất có QC giữ nguyên.

Khi service được mở lại, lượt pilot đang chạy có đúng revision và receipt
được đưa lại vào hàng chờ, tối đa ba attempt. Bản xuất đã chốt được kiểm hash
và dùng lại. Với crash sau khi chuyển thư mục nhưng trước khi commit registry,
service kiểm manifest, profile, revision, job, hash MP4 và hash QC rồi nhận
lại đúng artifact. Mỗi lần thử ghi staging riêng. Nếu master hay QC đã chốt
bị sửa, service báo lỗi để giữ nguyên bằng chứng. Sổ cũ không có receipt pilot
vẫn dùng trạng thái Interrupted. Lượt mới vẫn phải thỏa sandbox entitlement.

Cùng ID và payload trả receipt cũ. Cùng ID với nội dung khác trả HTTP 409.
Typed patch cùng intent và cùng anchor được dùng lại trong cùng recording,
dù ID mới. Patch trùng giá trị hiện tại có receipt UNCHANGED và không tạo
revision. Hiện chưa có UI retry cho job đã Failed hoặc tự khởi động nền sau
đăng nhập. Recovery chạy sau khi khởi động lại service.

## Kiểm lại

Từ checkout trên D, nạp `talking-head-qc/tools/use_d_storage.ps1` và chạy
`python app/scene_sprint_harness.py --out output/scene-sprint-next --source '<fixture>' --codex '<codex.exe trên D>'`.
Harness này dùng synthetic fixture. Biên bản khác trong output gồm ca browser
với planner fixture, ca gọi tool từ Codex thật, đoạn 40 giây từ vlog thật,
ca kill ngoài service và ca ép exit giữa rename/registry. Video thử giữ
NEEDS_REVIEW. Quy trình xem/nghe của người duyệt vẫn theo QC của đúng bản.

Các hạng mục ngoài pilot hiện tại gồm SQLite và migration, runner nền cấp
người dùng, heartbeat/lease nhiều generation, kiểm riêng process FFmpeg mồ
côi, reboot Windows, macOS, đổi duration/transition có retime cue và duyệt
clip khách. Không dùng một biên bản khởi động lại service để xác nhận reboot.

