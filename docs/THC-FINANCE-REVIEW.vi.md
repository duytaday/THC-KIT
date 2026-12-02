# THC · Hợp đồng dựng và đánh giá finance

## Luồng hiện hành

Thêm recording hoặc dùng job đã có. Đọc script và timed words của take đó. Với tập finance mới, khóa style trong job, xác định scope và lập claim ledger trước khi chạy renderer. Kiểm chứng phép tính và giữ đúng từ phủ định, đơn vị, timeframe và dữ kiện trong caption. Lập scene theo nghĩa. Mỗi visual cần vai trò, lý do chọn, điểm vào–ra và nguy cơ hiểu nhầm. Các nhãn và ghi chú biên tập thuộc hồ sơ.

Dùng schema `specs/thc-finance-contract.schema.json` để soạn hợp đồng. Validator Python bổ sung ràng buộc nguồn, đối tượng, số học, khung và đồng hồ. Tư liệu thực phải có hash, target, trước–thao tác–sau. Khi thiếu chứng cứ, giữ cảnh người nói trong draft, ghi pickup và để trạng thái chưa duyệt.

### Cách gọi

```powershell
python app/headless_cli.py finance --workspace <workspace> --request <file.json>
python -m unittest discover -s app -p test_finance_contract.py -v
```

Mỗi file request là một trong các thao tác sau.

| operation | Trường | Kết quả |
| --- | --- | --- |
| plan | job, revision, contract | Gắn với nguồn hiện tại, khóa chữ ký style, tăng revision, liệt kê cảnh phải rà lại |
| packet | job, episode_data tùy chọn | Prefix ổn định gồm policy và style. Episode, lời và retrieval là dữ liệu. Không gọi provider |
| variants | job, revision, alternatives A/B hoặc A/B/C | Cùng nguồn, facts và phạm vi cảnh. Lưu hash lựa chọn để review |
| choose | job, revision, audition, option, reviewer | Ghi lựa chọn gắn với revision. Trả contract đã chọn để dùng lệnh plan |
| assessment | job, export, assessment | Ghi quan sát riêng của model hoặc người thật, gắn với exact SHA của MP4 |
| status | job, export | Đọc kết quả finance của đúng export và revision |

Sau `plan`, render job qua nút dựng hoặc luồng queue hiện có. Kiểm tra đi trước cache reuse. Kết quả hậu render nằm ở `finance-evaluation.json`. Mỗi finding ghi scene/claim, source giây, frame đầu ra, master SHA/revision, bằng chứng và cách kiểm lại. Lỗi cấu trúc trả lỗi validation rõ ràng. Lỗi chắc chắn đã biết chặn render hợp đồng đó. Thiếu bằng chứng vẫn cho phép draft có `NEEDS_REVIEW`.

### Review và số điểm

Assessment cần `origin`, `reviewer`, `revision`, `master_sha256`. Các bảng `gates`, `semantic_fit[scene_id]` và `cues[cue_id]` lấy từng mục với `status`, `frame`, `evidence`. Mỗi rating dùng `score` 0–4, `frame`, `evidence`. Tùy chọn `layout_samples` dùng `scene_id`, `frame`, `visual`, `protected`; tọa độ chuẩn hóa theo canvas. Frame phải nằm trong master mới. Đính kèm ROI hoặc frame đã quan sát trong evidence nếu có thể. Bảng human review phải do người đã xem cung cấp. Nhận định của model được lưu riêng để hỗ trợ tìm lỗi.

Trọng số 100 điểm gồm tài chính 15, quant/backtest 15, rủi ro 10, chart 10, demo 15, hook/nhịp 10, motion/brand/B-roll 10, caption 5, audio 7 và CTA 3. Cho phép scope `explainer` loại duy nhất nhóm quant từ khi gắn hợp đồng; đánh dấu performance bắt buộc scope `strategy`. Missing evidence vẫn nằm trong mẫu số. Các ngưỡng 85/100 và ≥3 ở mọi nhóm applicable là đề xuất, chưa hiệu chỉnh. Native review UI thực hiện bước cuối. Full watch/listen 1×, master hash, revision và reviewer phải hợp lệ. Re-render cần review mới.

Kế thừa split theo family và trial budget của `app/editing_evals.py`. Chạy thử trên fixtures dev, tách sealed khỏi RAG, training và tuning. So cặp cùng phạm vi, có lỗi trọng yếu thì giữ baseline. Chưa có bằng chứng độc lập để promote LoRA.

### Phạm vi và giới hạn

Tích hợp opt-in cho job có contract, không sửa ngược các MP4 đã nhập. Planning variants không tự dựng ba master. Không tự dò mắt, crop hay khẳng định đã nghe; quan sát layout/voice do reviewer ghi trên master. Không có model grader mặc định. Prefix hash xác nhận serialization, không xác nhận cache hit. Native cache có thể reuse trước đó nhưng master vẫn chạy QA và review hiện hành. Khóa scope/style gắn revision, asset change yêu cầu bind lại. Việc chọn evidence và đánh giá kiến thức thị trường cần creator hoặc reviewer tài chính.

## Lập điểm nhấn sáng tạo

Dùng nhóm creative khi cảnh có một thay đổi người xem cần nhận ra. Từ transcript hoặc các cảnh đã chọn, gửi operation `candidates` với job để lấy gợi ý giữ nguyên câu và khung thời gian nguồn. Gợi ý vẫn cần editor chọn. Tiếp theo lập `attention_plan` theo thứ tự của mọi cảnh, kể cả đoạn thở. Mỗi moment ghi câu nói, hash và range nguồn, anchor, trọng tâm, setup → reveal → hold → thoát, cảnh trả lời, phần thoại cần bảo vệ và fallback.

Packet giữ 12 treatment cùng rubric trong phần prefix. Cảnh, claim, attention plan và moment của từng tập nằm trong phần động. Bảng `assessment.moments[id]` gồm `fit`, `contrast`, `clarity`, `recall`, `polish`, `branding`, mỗi mục có score, frame và evidence của master. Các mục dùng chung trọng số hiện hành. Quan sát `hold_readable` và `overshoots` giúp khoanh lỗi tới đúng cảnh. Hỏi người xem họ hiểu và nhớ gì, ngay sau khi xem, bằng câu hỏi trung lập.

Nếu muốn reveal sau lời, thêm `creative.reveal_after_source_pts` và `creative.reveal_output_frame`. Preflight đổi timestamp sang frame master theo các đoạn thật sự được giữ lại. Cue của moment đồng bộ với reveal. Khi thay take, cut, crop hoặc cue, dựng lại phần liên quan và kiểm lại master.

Lưu treatment bằng `save_treatment` cùng job, export và moment_id sau khi bản hiện hành có review người thật và trạng thái READY. Recipe lưu treatment, intensity và thứ tự các pha. Khi tái sử dụng, chọn lại câu, số liệu, chứng cứ và mốc của tập mới.

Các lựa chọn A/B/C lập theo cùng take, phạm vi và facts. Render từng lựa chọn bằng pipeline sẵn có để tạo clip review đồng hồ chung. Lệnh variants lập và giữ lựa chọn, còn mỗi preview phải thực sự dựng và giải mã trước khi đánh giá.

