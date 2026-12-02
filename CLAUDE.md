# THC trong Claude Code

Mở Claude Code tại thư mục gốc của checkout. Dùng skill dự án `/thc-edit` để bắt đầu. THC chạy CLI cục bộ và cung cấp JSON cho agent. Chuẩn bị Python 3.12, FFmpeg/ffprobe trên PATH và recording cùng SRT hoặc script của từng tập. Với QC cuối, cài bộ FFmpeg skill theo README hoặc trỏ CUTROOM_QC_SKILL tới thư mục chứa scripts/check.py.

## Luồng dựng

1. Xác nhận workspace, recording, transcript, tỷ lệ và preset. Kiểm tra quyền sử dụng B-roll và nhạc. Đọc `.agents/skills/talking-head-edit/SKILL.md` khi lập shot plan và `.agents/skills/cutroom-master-review/SKILL.md` khi xem master.
2. Chạy kế hoạch qua CLI rồi đọc mapping và các cảnh thiếu đầu vào. Các lệnh dưới đây chạy từ repo root, thay đường dẫn bằng dữ liệu của người dùng.

~~~sh
python app/cli.py auto-edit --workspace "/path/to/project" --inputs "/path/to/recordings" --scripts "/path/to/scripts" --preset examples/headless/tutorial-calm.json --out "/path/to/exports" --plan-only --json
~~~

3. Khi plan đúng, chạy lại lệnh trên và bỏ `--plan-only`. Lưu run ID trả về. Dùng `python app/cli.py status --workspace "/path/to/project" --run RUN_ID --json` và `resume` với cùng run ID khi bị ngắt. Xem tệp đã xuất, QC và SHA. Mở UI bằng `python app/app.py --data "/path/to/project"` rồi vào Outputs.
4. Khi có feedback, ghi export, SHA, timecode và phần cần sửa. Dùng `revise --help` để gửi patch cùng revision và request ID. Kiểm lại crop, khớp lời với hình, SFX, caption và nguồn. Ghi quyết định sau khi xem và nghe trọn đúng master.
5. Giữ đầu ra, giấy phép kích hoạt, transcript và media của từng khách trong workspace của họ. Mỗi lần dựng báo rõ lệnh thực, đường dẫn output, phiên bản, hash và phần còn chờ kiểm.

## Kết nối MCP tùy chọn

CLI ở trên có thể chạy trực tiếp qua terminal Claude Code. Để dùng MCP trên workspace pilot, chạy dịch vụ Cutroom cho workspace đó, cấu hình pilot/license theo docs/WINDOWS-MVP.vi.md và lấy đúng ID recording từ workspace. Chạy lệnh dưới đây một lần từ repo, thay cả ba tham số đường dẫn/ID trước khi dùng.

~~~sh
claude mcp add --scope local --transport stdio thc -- python "/absolute/path/to/THC-KIT/app/cli.py" mcp serve --workspace "/absolute/path/to/project" --recording RECORDING_ID
~~~

Mở /mcp để kiểm kết nối. Khi sửa một vùng, dùng preview của đúng frame rồi submit/apply với cùng request ID khi retry. Dựng V11 và AutoCheck đối chiếu mẫu có trong [nhánh V11](https://github.com/duytaday/THC-KIT/tree/feature/claude-v11-workflow). Có thể mở nhánh đó trong thư mục song song bằng `git fetch origin` rồi `git worktree add ../THC-V11 origin/feature/claude-v11-workflow`. Dùng workspace thử riêng cho mỗi nhánh.


Chạy [harness và eval AutoCheck](docs/EDITING-AUTOCHECK.vi.md) trước khi bàn giao bản sửa.
