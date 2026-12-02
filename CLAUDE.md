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

## Dựng theo reference và kiểm V11

Dùng terminal của Claude Code trên nhánh này. Đọc app/navy_assets/qtc-v11-flow-1.0.0/WORKFLOW.md trước khi lập plan. Cần Pillow, numpy và onnxruntime cho kiểm hình. Runtime cho các component template cài bằng `npm ci --prefix src/templates` và `npm ci --prefix app/navy_assets/finance-v6-0.2.0`. Biên dịch Library bằng `npm run build --prefix src/templates`. Chrome có thể đặt qua THC_CHROME.

~~~sh
python app/cli.py navy inspect
python app/cli.py reference-edit render "/path/to/fresh-revision/episode.json"
python app/cli.py reference-edit recheck "/path/to/fresh-revision"
~~~

Dựng reference cần đúng episode plan, recording, assets và bản mẫu có quyền dùng trên máy khách. Một số study cũ ghim SHA, đường dẫn và footage của chính tập đó. Dùng các study này để đối chiếu khi có đủ dữ liệu. Với tập mới, dùng headless hoặc navy ingest/compile/render theo `python app/cli.py navy --help`. Workflow MCP, scene editing và pilot license nằm ở [nhánh CLI/MCP](https://github.com/duytaday/THC-KIT/tree/feature/claude-editing-workflow).


Chạy [harness và eval AutoCheck](docs/EDITING-AUTOCHECK.vi.md) trước khi bàn giao bản sửa.
