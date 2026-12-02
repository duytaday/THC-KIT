# Workflow đã khóa — THC QTC Finance V6 0.2.0

Mục tiêu: tái sử dụng ngôn ngữ dựng V6 cho talking head tài chính. Đầu vào mỗi tập là recording, script/transcript, dữ liệu được kiểm chứng hoặc ví dụ được ghi rõ, ảnh/B-roll và logo nếu có. `workflow.json` là contract để THC thực thi; tự đặt file vào thư mục không làm các hooks chạy. `index.cjs` là renderer component đã chạy được độc lập.

## 1. Introduction — nhận diện creator

Mặc định dùng `brand_intro` khoảng 5 giây, tối thiểu 4 giây để đọc đủ thông tin. Giọng thật bắt đầu ngay từ đầu recording, không chèn khoảng chờ im lặng. Đây là yêu cầu intro đầy đủ hiện tại, không ép mọi thông tin vào 3 giây.

- DƯƠNG QUANTECHCAP.
- CEO QUỸ QUANTECHCAP.
- ĐẦU TƯ · QUANT TRADING · QUANT FINANCE.
- Icon đường giá, nến và mô hình mạng; các thẻ xuất hiện lần lượt trên nền presenter.
- SFX identity, specialty_one/two/three lấy từ `eventsFor`; không phát mọi SFX cùng lúc.
- Danh xưng là thông tin user cung cấp. Không tự bổ sung thành tích, tài sản quản lý, chứng chỉ hoặc lợi nhuận.
- Nếu lời gốc không giới thiệu tên/chức danh, hiển thị bằng chữ và giữ lời gốc. Không tạo lời nói giả.
- Nếu cần logo, THC compositing logo thật do user cấp; không tự dựng một logo khác.

Header lấy hook của từng tập, giữ trong vùng an toàn xuyên suốt video. Header mẫu của preview chỉ kiểm bố cục. Cần kiểm trên giao diện nền tảng mục tiêu; bố cục 720×1280 không tự đảm bảo mọi overlay TikTok đều tránh được chữ.

## 2. Demo — cho người xem nhìn thấy cơ chế

Mỗi demo xuất phát từ một câu/đoạn có timestamp nguồn thật. Ghi `sourceClipId`, khoảng nguồn, lần xuất hiện của câu, nội dung cần minh họa và kết quả người xem cần hiểu.

- `chart_demo`: đường giá/trị số chạy theo đúng tập dữ liệu nhập; có trục, đơn vị, nhãn thời gian và kết quả. Ảnh bổ trợ đổi theo danh sách `imageKeys`, có zoom rất nhẹ. Đây là chart đường đơn giản; candles, heatmap, order book hoặc mô phỏng backtest phải có component riêng đã kiểm, không gắn nhãn đã hỗ trợ.
- `cash`, `inflation`, `purchasing_power`, `real_return`: chỉ chọn khi phù hợp với nội dung. Không dùng lạm phát để giải thích drawdown, slippage hoặc chiến lược giao dịch.
- `fact`: số liệu thật có nguồn, kỳ đo, cách so sánh và hồ sơ kiểm chứng. Field evidenceId tồn tại không có nghĩa dữ liệu đã đúng.
- Demo không được chỉ là một card tiêu đề. Cần thấy đầu vào → sự thay đổi → kết quả, đồng bộ với lời nói, có thời gian dừng để đọc.
- Hình minh họa hỗ trợ cơ chế; ảnh AI không dùng làm bằng chứng giao dịch hoặc màn hình lợi nhuận thật. Không tạo chữ/số của chart bằng image generation.
- Phép tính giả định phải ghi “VÍ DỤ GIẢ ĐỊNH”. Dữ liệu lịch sử phải có nguồn kiểm được. Không nội suy thành lợi nhuận thực tế của quỹ.
- Template yêu cầu chart và ảnh ở khối demo; thiếu dữ liệu/ảnh cần thiết thì xuất draft có ghi thiếu trong review report, chưa duyệt master. Không điền số ngẫu nhiên để lấp slot.

Các ví dụ 100/115/105/125 và 80 triệu/6%/7 năm trong package là fixture, tuyệt đối không tự mang sang tập mới.

## 3. Explain — hiểu điều vừa được demo

Dùng ba bước có quan hệ: đầu vào → cơ chế → hệ quả/giới hạn. `explain` hiển thị ba card có mũi tên và reveal theo lời. Mỗi card dùng tiêu đề ngắn và một câu giải thích; nếu câu quá dài, viết lại ngắn nhưng giữ nghĩa, hoặc tách scene. Không thu chữ đến mức khó đọc.

Có thể lặp khối demo → explain cho nhiều luận điểm. Không ép recording theo timeline mẫu; chọn câu nguồn đúng ngữ nghĩa. Nếu lời gốc chưa giải thích được hệ quả, ghi rõ phần thiếu, không tự thêm kết luận tài chính.

## 4. CTA — kết thúc bằng hành động rõ

Hiện câu hỏi phù hợp nội dung tập, presenter và animation bình luận/theo dõi. Doorbell đi cùng sự kiện follow; không lặp chuông trên mọi text reveal. Không bịa ưu đãi hoặc khẳng định chắc chắn có lời. Nếu thiếu CTA nói trong recording, có thể dùng CTA on-screen được user duyệt; contract mặc định yêu cầu kiểm anchor giọng, vì vậy adapter phải ghi rõ ngoại lệ này để user duyệt trước master.

## Các lớp chạy xuyên suốt

### B-roll và hình ảnh

Tìm theo cả keyword và ý nghĩa. Mỗi lựa chọn ghi lại keyword, transcriptSpan, concept, assetId, provenance và semanticFitReason. Điểm phù hợp 1–5:

1. Sai chủ đề hoặc mâu thuẫn lời nói.
2. Chỉ cùng ngành tài chính nhưng không giải thích ý đang nói.
3. Đúng chủ đề, còn mang tính trang trí chung chung.
4. Minh họa trực tiếp hành động/cơ chế, đúng bối cảnh.
5. Minh họa trực tiếp và giúp người xem hiểu thêm một chi tiết cần thiết.

Chỉ chọn 4–5 cho B-roll chính. Ví dụ lời về sức mua: giỏ hàng/hóa đơn phù hợp hơn màn hình crypto. Lời về backtest: đồ thị/kết quả đúng dữ liệu phù hợp hơn cảnh người cầm tiền. Không chèn B-roll che một chart đang giải thích. Cho presenter trở lại ở kết luận/chuyển ý. Nhãn “footage minh họa” không xuất hiện mặc định; nhãn dữ liệu giả định vẫn phải giữ khi cần phân biệt với thực tế.

Package có slot renderer, không chứa kho footage và không có crawler tìm video tự động. THC nối kho và công cụ tìm kiếm hiện có vào slot này.

### Camera và transition

Nhiều camera thật: đồng bộ cùng câu nói, đổi góc ở điểm kết câu/chuyển luận điểm, giữ audio chính. Một camera: crop/reframe/zoom 1.00–1.15× qua helper `resolveCameraCrop`; không tạo góc nghiêng giả hoặc biến dạng mặt. Không zoom nếu nguồn thiếu độ phân giải; ưu tiên ảnh rõ. Kiểm mắt, trán, cằm, khoảng nhìn và vùng header.

Transition `panel` dùng khi chuyển ý; `focus` khi chuyển presenter ↔ demo. Điểm nối nhẹ có thể dùng cut, không buộc mọi cảnh có whoosh. Đặt transition ngoài khoảng chữ/số quan trọng, vẽ header sau transition. Không đảo trật tự giải thích chỉ để chạy hiệu ứng.

### SFX, nhạc và giọng

Lấy cue từ cùng timeMap của animation; không nhập timestamp cũ. Tiếng paper/tick/landing nhấn reveal; lock/basket cho demo tương ứng; panel/focus cho transition; doorbell cho CTA. Source SFX có peak −18 dBFS nhưng mixer phải cân lại theo recording.

Ưu tiên giọng. Nhạc là tùy chọn, dùng asset tương thích do user/kho cung cấp, giảm dưới lời. Mục tiêu ban đầu của template: khoảng −16 LUFS integrated và true peak không vượt −1.8 dBTP; đây là house target có thể chỉnh theo đầu ra, không bảo đảm tự động nghe hay. Đo file xuất thật, nghe toàn bộ ở 1× để xác nhận rõ giọng, không giật âm, không bỏ sót cue, không pumping khó chịu.

## Hooks, eval và nghiệm thu

Các hooks trong workflow.json là contract tích hợp, chưa tự đăng ký vào THC. Adapter phải chạy thực tế, trả pass/fail kèm evidence path và timecode, không chỉ ghi tên hook vào báo cáo.

- Preflight: input, font tiếng Việt, runtime, assets/provenance.
- Semantic: đủ intro → demo → explain → CTA; B-roll và component đúng câu nguồn.
- Facts: đúng phép tính, đơn vị, nguồn, không lẫn dữ liệu giả định với lịch sử.
- Timeline: cùng timeMap cho motion và SFX, anchor đúng lần xuất hiện, đủ thời gian đọc.
- Render QC: font không lỗi/thiếu dấu, không tràn/chồng, không che mặt/chart, output decode được, voice sync, mix đo được.
- Review: người thật xem và nghe 1× đúng hash file cuối; không được coi một LLM tự báo pass là human review.

Critical fail gồm dữ liệu sai, sai câu anchor, dùng nhầm footage, mất giọng, thiếu demo bắt buộc, chữ không đọc được hoặc chưa nghe master. Bất kỳ critical fail nào cũng chặn master. Điểm editorial 1–5 cho đúng nội dung, dễ hiểu, bố cục, chuyển động, B-roll/camera và âm thanh; mỗi mục cần ≥4 theo người review. Điểm này không phải xác suất chất lượng.

Development tests không dùng final split. Đánh giá tập mới với recording và nội dung khác; giữ tập cuối sealed, không sửa template bằng cách đọc đáp án của tập cuối. So sánh đúng style bằng geometry, typography, pacing và ngôn ngữ chuyển động, không yêu cầu pixel giống hệt khi nội dung khác.

Mỗi export tạo hash. Đổi demo: dựng lại scene phụ thuộc, transition sát cạnh, audio/mix và QC file cuối; nếu duration đổi thì tính lại toàn bộ timeline phía sau. Xuất file mới thì review cũ không còn duyệt cho file mới. Luôn bảo toàn bản master đã duyệt trước đó.
