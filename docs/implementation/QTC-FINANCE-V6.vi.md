# Dựng một tập bằng QTC Finance V6

Template CLI là `thc-qtc-finance-v6@0.2.0`. Library → Công cụ nâng cao → QTC Navy Editorial cho chọn template và tạo lệnh ingest. Dựng tập mới trong một thư mục riêng. Giữ recording, SRT, brief, tài sản có quyền dùng và hồ sơ nguồn ở máy.

## Điểm nối trong THC

| Bước | Điểm vào | Dữ liệu được kiểm |
|---|---|---|
| CLI và registry | `app/cli.py:28`, `app/navy_cli.py:43`, `app/ui/library.js:119` | ID và hash bộ package |
| Nội dung tập | `app/navy_plan.py:83`, `app/navy_plan.py:98`, `app/finance_v6.py:68` | Recording, revision của SRT, câu nguồn, frame đầu–cuối, lý do chọn |
| Planner | `app/finance_v6_planner.py`, `app/navy_assets/finance-v6-brief.schema.json` | Model đề xuất scenes. Host giữ quyền gắn asset, facts, nguồn và quyết định duyệt |
| Hình | `app/finance_v6_bridge.cjs:38`, `app/finance_v6_render.py:98` | Canvas thật từ recording và B-roll, header vẽ lại sau transition, cảnh có cache theo dependency |
| Âm thanh | `app/finance_v6_render.py:21`, `app/navy_render.py:255` | PCM từ recording, cue package trên cùng đồng hồ 30 fps / 48 kHz, gain theo giọng ở cue |
| QC, review và Outputs | `app/navy_render.py:325`, `app/navy_review.py:56`, `app/navy_workspace.py:12` | Giải mã MP4, loudness, peak, quyết định theo hash, đăng ký đúng file |

## Các lệnh trong ca nghiệm thu

Chạy PowerShell từ checkout. Máy này dùng Python kèm Pillow của THC, Node 22 và FFmpeg trên PATH. Khi cài template lần đầu ở máy khác, chạy `npm ci --ignore-scripts` trong `app/navy_assets/finance-v6-0.2.0` để khôi phục bản Canvas đã pin. `inspect` thử nạp native binding và đăng ký font.

```powershell
$base = 'output/finance-v6-acceptance'
$project = "$base/vid1"
$style = 'thc-qtc-finance-v6@0.2.0'
$source = 'D:/Video editing/Talking head video editing skills/quantechcap/input/vid1.mp4'
.\THC.cmd navy ingest $project --episode vid1 --style $style --recording $source --srt "$base/vid1.srt"
.\THC.cmd navy request $project --context "$base/brief.json"
.\THC.cmd navy plan $project --brief "$base/brief.json" --out "$project/plan.json"
.\THC.cmd navy compile $project
.\THC.cmd navy render $project
$artifact = "$project/outputs/6a7e43ec8e935284d70e58daa04adc15c2a29b0972633e7e1f269dc5448cea5d"
.\THC.cmd navy qa $artifact
.\THC.cmd navy attach $artifact --workspace output/benchmark-r68/packaged-ws
```

`ingest` yêu cầu thư mục tập mới. Với tập đã nhập, sửa brief rồi chạy lại từ `plan`. Mỗi bản render có thư mục định danh riêng. Để dùng managed planner với model đã chọn, đưa `--context manifest.json --model TÊN_MODEL --send-transcript` vào lệnh `plan` thay cho `--brief`. Phương án này cần credential của nhà cung cấp. Ca vid1 dùng brief cục bộ. SRT được khôi phục từ 19 đoạn đã căn thời gian trong packet vid1 hiện hữu.

## Kết quả vid1

- Intro nhận diện creator từ 00:00. Biểu đồ bắt đầu 00:05, hiện sức mua khoảng 614 triệu đồng ở 00:12,5. Đây là phép tính giả định 1.000 / 1,05¹⁰ triệu đồng.
- Từ 00:19,6 là footage chọn rau ở siêu thị, sau đó ba ý phân bổ vốn, đoạn kết của người nói và CTA từ khoảng 00:52,1. Footage minh họa lấy từ asset Mike Jones đã có nguồn trong thư viện của tập. Điểm fit 4 là đánh giá biên tập đề xuất, đang chờ người duyệt.
- `edit.mp4` có 1.848 frame, 720 × 1280, 30 fps, giọng gốc và phụ đề tiếng Việt chọn bật/tắt. `captions.srt` nằm cạnh MP4. 15 cue gồm các điểm chuyển cảnh. Hai phép đo trên file cuối là −16,01 LUFS và −4,22 dBTP. Hash của file phát qua HTTP trùng hash QC.
- `hooks.json` lưu preflight, semantic, facts, timeline, visual_audio và review. Bốn hook đầu ghi đầu vào, mốc và blocker. Hook visual_audio ghi kết quả máy đo và những mục cần xem/nghe. Hook review còn NOT_RUN. Sáu ảnh lấy từ MP4 dùng đối chiếu nhanh. Người duyệt cần xem và nghe toàn bộ tiếng Việt ở 1×, chấm sáu tiêu chí từ 4/5 và xác nhận không có lỗi nghiêm trọng trước khi phát hành.
- 11 test package, hai lệnh preview, 7 test adapter và 22 test hồi quy Navy đã chạy. Managed planner được test bằng transport giả lập. Lần render này dùng duy nhất recording vid1, không thử chuyển giữa hai camera thật. Phần đăng ký module của bộ đóng gói đã kiểm tra, chưa thử cài trên một Windows mới.

## Khi thiếu dữ liệu hoặc cần sửa

Thiếu ảnh, footage, số liệu hoặc hồ sơ nguồn cần thiết sẽ tạo blocker cho cảnh và giữ người nói trong draft nếu timeline hợp lệ. Sai file nguồn hoặc dùng span sai vị trí thì sửa đầu vào trước khi dựng. Mỗi lần xuất cần kiểm đúng hash mới. Quyết định cũ vẫn đi với artifact cũ. `release` sao chép chính file được duyệt và kiểm lại SHA-256.
