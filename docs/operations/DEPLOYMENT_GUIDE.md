# Vận hành AutoMarketing

Chạy từ thư mục chứa `AutoMarketing.cmd` trên Windows, với Python, FFmpeg và FFprobe của THC. Để dùng AutoContent và AutoPost, chọn checkout có `src/autocontent.mjs`, `src/posting-calendar.mjs` và Node tương thích. Chọn một thư mục dữ liệu riêng cho chiến dịch.

## Chạy workflow cho một video

```powershell
$state = '.\output\qtc-release'
$brief = '.\examples\automarketing\qtc-brief.json'
$companion = 'D:\.codex\visualizations\2026\11\24\01a20dea-104e-7f70-80eb-da857c78de83\tiktok-autoposting'
.\AutoMarketing.cmd --workspace $state workflow --brief $brief --companion $companion
.\AutoMarketing.cmd --workspace $state community-target --campaign qtc-time-split --definition total --note 'Chủ chiến dịch xác nhận tổng thành viên cuối kỳ'
```

Workflow chuẩn bị nội dung, dựng bản còn thiếu và chuyển từng đích đạt AutoCheck vào lịch AutoPost. Dashboard cho biết phiên bản, tài khoản được nhận và mục cần sửa. Dùng `feedback --campaign qtc-time-split --team AutoContent` để mở phiếu. Người vận hành có thể dừng phiên bản bằng `CHANGES_REQUESTED`. Để chạy với worker vận hành hoặc đánh giá skill trước và sau khi sửa, xem [hướng dẫn AutoCheck](AUTOCHECK.md).

Một video được chuẩn bị cho ba đích vẫn là một video và một đợt phân phối. Đối chiếu riêng trạng thái công khai và ID bài của Facebook, YouTube hoặc TikTok khi báo đã lên sóng.

**Diễn tập độc lập.** Trong một workspace thử riêng, `demo --brief … --companion …` đi hết nhánh mô phỏng có biên nhận, kể cả khi chưa có người duyệt. `week --campaign qtc-time-split --start 2026-11-30` lập kế hoạch tuần. `report --campaign qtc-time-split` tạo lại dashboard từ sổ. Brief mẫu lưu nguyên quy ước tại lúc tiếp nhận. Lệnh community-target ghi quyết định mới của chủ chiến dịch vào sổ.

Để nhập một đoạn talking head đã dựng, dùng `adopt-thc --help` với export ID, hash đầy đủ và tệp nội dung theo kênh. Chạy lại cùng đầu vào sẽ nhận cùng version. Khi QTC chạy trên máy khác, đổi đường dẫn companion thành checkout tại máy đó.

## Đồng bộ workspace video

Dùng `thc workspace show` để xem workspace mặc định. Dùng `thc sync-outputs --workspace <workspace-THC> --manifest <biên-bản.csv> --series <tên-series>` để xem kết quả đối chiếu, thêm `--apply` khi muốn ghi. Trong THC, tab Outputs làm mới khi quay lại cửa sổ và khi mở tab ở tiền cảnh. File bàn giao cần có SHA trùng một asset trong đúng workspace.

Để chuyển máy, sao lưu cả workspace media và sổ campaign khi tiến trình đã đóng hoặc bằng API backup của SQLite. Biên bản tham chiếu nguồn chỉ hợp lệ khi file tương ứng vẫn truy cập được. [Xử lý lỗi](INCIDENT_RUNBOOK.md)
