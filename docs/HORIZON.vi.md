# Horizon trong Talking Head Cutroom

Dùng Horizon khi creator cần tìm đề tài hoặc kiểm tra nguồn để chuẩn bị kịch bản. Mỗi mục trong brief có tiêu đề, ngày xuất bản, liên kết gốc và trạng thái `NEEDS_SOURCE_REVIEW`.

## Lấy tin trực tiếp

Từ thư mục kit, chạy lệnh sau trong PowerShell. Thay đường dẫn đầu ra bằng thư mục dự án cần dùng.

```powershell
.\thc.cmd horizon rss https://www.federalreserve.gov/feeds/press_all.xml --days 30 --limit 5 --out .\research\finance-brief.json
```

Lệnh này chạy RSSScraper của Horizon trong môi trường Python riêng. Chỉ feed được chỉ định mới được yêu cầu. Bước lấy RSS dùng tiêu đề, ngày và URL. Trình thu thập không gọi mô hình chấm điểm. Nếu chưa có môi trường Horizon, tạo venv bằng Python 3.12 và cài bản đã thử như sau. Giá trị CUTROOM_HORIZON_PYTHON trỏ đến python của venv. Launcher THC cũng hỗ trợ CUTROOM_PYTHON cho Python chạy kit.

```powershell
py -3.12 -m venv .horizon-venv
.\.horizon-venv\Scripts\python.exe -m pip install "git+https://github.com/Thysrael/Horizon.git@e7e7632f3d3801b706922a6a75ce9ed45db2b6ec"
$env:CUTROOM_HORIZON_PYTHON = (Resolve-Path .\.horizon-venv\Scripts\python.exe).Path
```

## Dùng tin đã được Horizon chọn

Trong một phiên Horizon đã cấu hình, lấy `filtered_items.json` hoặc `enriched_items.json` trong `data/mcp-runs/<run_id>/`. Cũng có thể lưu kết quả JSON của `hz_get_run_stage` vào file. THC đọc được cả hai, kể cả khi máy ngoại tuyến.

```powershell
.\thc.cmd horizon import .\filtered_items.json --limit 5 --out .\research\finance-brief.json
```

THC ưu tiên điểm Horizon rồi đến ngày mới nhất, gộp mục trùng ID hoặc URL trong brief. Mở nguồn và kiểm số liệu, kỳ báo cáo, đơn vị trước khi chọn đề tài. Trong chat THC có thể yêu cầu “Đọc research/finance-brief.json, đề xuất ba góc cho video 60 giây, dẫn link từng nguồn và chờ tôi chọn trước khi viết kịch bản”. Sau khi chốt kịch bản, thu lời và dùng luồng dựng hiện có của dự án. Đồ họa minh họa cần số liệu đã kiểm. Demo thao tác vẫn cần recording thể hiện hành động và kết quả.

Bỏ `--out` để lấy JSON trên stdout. Khi chỉ có một phần kết quả MCP, xem `source.truncated` và `source.count`. Khi feed đọc thành công nhưng rỗng, `leads` là danh sách rỗng. Lỗi đọc file hoặc kết nối trả mã lỗi và giữ brief đã có.

[Nguồn và giấy phép Horizon](https://github.com/Thysrael/Horizon/tree/e7e7632f3d3801b706922a6a75ce9ed45db2b6ec) · [Các bước và định dạng MCP](https://github.com/Thysrael/Horizon/blob/e7e7632f3d3801b706922a6a75ce9ed45db2b6ec/src/mcp/README.md)
