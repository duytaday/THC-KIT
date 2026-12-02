# THC học style theo ngành và chủ đề

## Prompt triển khai đã chốt

> Xây dựng luồng học gu dựng theo creator, ngành, chủ đề và tỷ lệ xuất. Mỗi ngành
> có preset v1 cho lần dựng đầu. CLI dùng preset theo ngành khi không chỉ định
> preset riêng. Với mỗi chỉnh sửa theo mốc hoặc vùng, giữ đúng bản xuất và ngữ cảnh,
> tạo ứng viên học khi thay đổi được áp dụng. Chỉ đưa phản hồi vào RAG khi người
> dùng đã xem bản render đúng phiên bản và cho phép dùng lại. Tách quyền xuất
> dữ liệu huấn luyện. Preset đã khóa, yêu cầu hiện tại và bằng chứng demo được ưu tiên.
> Chạy eval tách theo creator và nhóm bản quay. Báo rõ rule, RAG và model nào đã chạy.

## Từ lần dựng đầu tới mẫu đã duyệt

1. Chọn creator, ngành và chủ đề khi chạy batch. Kho mặc định có Tài chính,
   Khóa học AI, Bất động sản, Bảo hiểm, Logistics, Chia sẻ kiến thức và Phát triển
   bản thân. Preset v1 dùng tham số renderer đã kiểm tra. Nguồn gốc là quy tắc
   dựng được biên soạn, hiện chưa gắn trọng số fine-tune.
2. Dừng đúng mốc trong Outputs để sửa phụ đề hoặc B-roll, hoặc khoanh vùng để ghi
   nhận một lựa chọn đồ họa. THC gắn yêu cầu với phiên bản lấy làm gốc. Prompt
   thường trong **Sửa đoạn này** và CLI theo mốc ghi ứng viên khi bản dựng có thay đổi
   và đã xác định ngành. **Gợi ý AI** chỉ tạo đề xuất.
3. Xem đúng bản render mới. **Lưu làm mẫu style** xác nhận kết quả và cấp quyền
   dùng quy tắc trong RAG. Quyền xuất để fine-tune là một lựa chọn riêng.
4. Lần dựng sau tra mẫu theo creator, ngành, chủ đề, loại chi tiết, mục tiêu và
   tỷ lệ. Ưu tiên đúng chủ đề, rồi đến mẫu chung cùng ngành. Auto Edit hiện dùng
   lựa chọn giữ người nói cho cảnh giải thích có B-roll tùy chọn. Demo bắt buộc,
   cảnh được chỉ định và cảnh đã gán thủ công có đường xử lý riêng. Batch đã
   bắt đầu giữ quyết định đã chụp lúc lập kế hoạch để chạy tiếp.
5. Xuất bộ dữ liệu đã cấp quyền theo creator và holdout. Dữ liệu huấn luyện có
   scope, action, treatment và màu được hỗ trợ. Lineage ghi hash nguồn, before/after
   và nhóm bản quay. Prompt thô và câu phụ đề riêng nằm trong workspace. Lượt
   huấn luyện trọng số, chấm giữ lại và đổi model là các bước riêng.

Mỗi creator dùng workspace riêng để cách ly dữ liệu local. Trong một workspace,
tham số `--creator` chọn kho logic phục vụ truy xuất. Hồ sơ hiển thị trong
trình duyệt chỉ đổi thông tin trình bày. Mẫu cũ chưa mang creator ID được đọc trong
kho mặc định `local-creator`.

## Lệnh chạy

```powershell
python app/cli.py style catalog
python app/cli.py auto-edit --workspace "./workspace" --inputs "./recordings" --scripts "./scripts" --out "./delivery" --domain logistics --topic "giao nhận" --creator ali --profile 9:16 --plan-only --json
python app/cli.py style status --workspace "./workspace" --creator ali --domain logistics
python app/cli.py style eval --domain logistics
python app/cli.py style approve --workspace "./workspace" --annotation ID --after EXPORT_ID --sha256 HASH --reviewed
python app/cli.py style export --workspace "./workspace" --creator ali --domain logistics --holdout holdout.json --out style-train.json
```

Bỏ `--plan-only` khi bắt đầu dựng. Thêm `--preset` nếu có preset riêng và muốn giữ
phạm vi ngành, chủ đề và creator. Chỉ thêm `--training` khi đã xem đúng bản
render và muốn bật quyền xuất dữ liệu huấn luyện. `style export` cần holdout có hai
mảng `families` và `source_sha256`. Tập đánh giá phải khóa cả họ bản quay cùng các phiên
bản dẫn xuất.

## Mô hình học quyết định dựng

```powershell
python app/cli.py style fit --workspace "./workspace" --creator ali --domain finance --split style-split.json --out candidate.json
python app/cli.py style predict --model candidate.json --creator ali --domain finance --topic "lạm phát" --profile 9:16 --family NEW_FAMILY --source-sha256 NEW_SHA256
```

Manifest `style-split.json` có `validation_families`, `sealed_families` và
`sealed_source_sha256`. Chọn nhóm bản quay trước khi chạy. Model học trên
các quyết định đã duyệt cho huấn luyện, so sánh rules, RAG và dự đoán model trên
các nhóm xác thực riêng. Cần tối thiểu 4 nhóm huấn luyện và 2 nhóm xác thực,
mỗi tập có ví dụ giữ người nói và giữ B-roll. Ngưỡng này kiểm khả năng chạy
thử; phát hành cần dữ liệu lớn hơn và kiểm tập thật riêng.

Model học trọng số theo chủ đề và tỷ lệ xuất, giới hạn ở quyết định cho B-roll
tùy chọn. Điểm thiếu bằng chứng hoặc scope mới trả về không có gợi ý. `style
predict` chỉ chạy đối chiếu và ghi thông tin model. Batch production dùng
quy tắc đã duyệt trong RAG. Với LoRA của model ngôn ngữ, repo có pipeline
thử nghiệm riêng ở `app/train_planner.py`; dữ liệu style này dùng schema
khác và cần thêm lớp chuyển dữ liệu cùng eval trước khi train LoRA.

## Kiểm chứng đề xuất

| Quyết định | Trường hợp phân biệt | Kiểm chứng |
|---|---|---|
| Áp một preset theo ngành | Logistics với chủ đề giao nhận và chưa có mẫu, so với preset file được chỉ định rõ | Kết quả plan ghi preset v1 hoặc đúng preset file và giữ phạm vi retrieval |
| Học từ prompt | Bản vừa sửa chưa duyệt, sau đó duyệt chỉ cho RAG | Harness xác minh ứng viên chờ, rồi tra được quy tắc và dataset training vẫn rỗng |
| Phạm vi và bằng chứng | Hai creator, cùng ngành và chủ đề, cùng một họ bản quay, hoặc thiếu mẫu ở 16:9 | Eval loại mẫu ngoài phạm vi, giữ mặc định và phiên bản gốc |
| Hiệu quả biên tập | Gợi ý RAG và bản baseline trên tập thật độc lập | Người duyệt xem/nghe ở 1×. Model và chất lượng xuất cần được đo riêng |
