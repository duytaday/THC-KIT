# Prompt triển khai cho Codex

Bạn đang làm trong repo THC-KIT. Hãy tích hợp package `thc-qtc-finance-v6@0.2.0` thành một template chạy được cho talking head tài chính của Dương QuantechCap. Đọc README.md, workflow.json, WORKFLOW.md và index.cjs trong package trước khi sửa code. Thực thi tích hợp, không dừng ở viết tài liệu.

## Kết quả cần đạt

User đưa recording + script/transcript + dữ liệu/ảnh/B-roll/logo của tập. Chọn template QTC Finance V6. THC tạo video theo workflow đã khóa: introduction nhận diện creator → demo chart và ảnh động → explanation → CTA, B-roll đúng ngữ nghĩa và góc máy/reframe ở các điểm phù hợp. Giữ voice thật và style navy. Model chọn nội dung và điền props; renderer thực thi component đã đóng gói.

## 1. Kiểm tra repo và tích hợp tối thiểu

Đọc AGENTS.md, git status. Xác định entrypoint CLI/chat, template registry, transcript/alignment, scene planner, renderer, audio mixer, QC và output/version store đang hoạt động. Ghi bằng chứng file:dòng. Không dựng pipeline hoặc dashboard thứ hai. Không đổi model đang được user chọn, không thêm RAG/LoRA làm điều kiện để template render được.

Đặt package theo quy ước repo, ví dụ templates/qtc-navy-v6. Đăng ký ID/version từ template.json, sử dụng package manager hiện có và pin dependency. Bổ sung adapter nhỏ để gọi `drawScene`, `drawTransition`, `drawHeader`, `eventsFor`, `resolveCameraCrop`. Không chỉ copy file rồi báo hoàn thành. Nếu có màn hình quản lý preset hiện tại, thêm một lựa chọn template vào đó; thao tác chính vẫn qua CLI/chat.

## 2. Tạo edit plan có schema và provenance

Episode plan phải có: template ID/version, recording hashes, transcript revision, assets manifest, facts/evidence, scenes, transitions, audio cues, review status. Scene phải có ID, role, component, headline, durationFrames, source clip/range/occurrence, output startFrame, props, timeMap và lý do chọn. Tất cả paths của user giữ local, không commit raw recordings hoặc credentials.

Tách style bất biến khỏi nội dung tập. Không lấy headline, số tiền, 4%, 10 năm, CPI hoặc footage của tập trước làm default factual content. Chỉ branding được giữ mặc định đúng user đã chốt.

## 3. Dựng đủ bốn khối

A. `brand_intro`: DƯƠNG QUANTECHCAP / CEO QUỸ QUANTECHCAP / ĐẦU TƯ / QUANT TRADING / QUANT FINANCE. Identity do user cung cấp. Giọng gốc bắt đầu ngay, tên/vai trò có thể chỉ hiện trên màn hình. Dùng icon và cue hiện có, khoảng 5 giây mặc định; không ép intro đầy đủ xuống 3 giây. Logo chỉ lấy asset user đưa.

B. Demo: chọn component theo luận điểm. Cần chart đúng dữ liệu và hình/footage giải thích, có reveal đầu vào → biến đổi → kết quả. Hỗ trợ chart_demo + ảnh, cash/inflation/purchasing_power/real_return/fact như package. Mỗi component chỉ dùng đúng chủ đề hỗ trợ. Khi chưa có component phù hợp, báo khoảng trống và tạo draft hợp lý; không tự sửa component thành một demo giả đã đúng. Dữ liệu lịch sử phải kiểm nguồn; ví dụ phải dán nhãn giả định.

C. Explanation: dựng ba bước nguyên nhân/cơ chế/kết quả từ ý nghĩa lời nói. Dùng explain hoặc demo tài chính liên quan, bổ sung thời gian hold đủ đọc. Lặp demo/explain nếu nội dung có nhiều luận điểm.

D. CTA: câu hỏi phù hợp tập, animation bình luận/theo dõi và doorbell theo cue. Không tạo lời nói hay offer giả. Nếu muốn CTA chỉ bằng chữ vì lời gốc không có, ghi rõ để user duyệt ngoại lệ.

B-roll chèn giữa các nhịp, tìm theo keyword + concept + transcriptSpan; điểm semantic fit ≥4/5 theo WORKFLOW.md. Đổi source angle chỉ từ take thật đồng bộ; một recording thì crop/zoom tối đa 1.15×, không tạo camera angle giả. Không che số liệu đang giải thích. Không thêm nhãn footage minh họa mặc định.

## 4. Timeline, âm thanh và render

Canvas 720×1280@30fps. Decode frame đúng source time; assets truyền vào drawScene là Image/Canvas, không phải chuỗi đường dẫn. `referencePhase` trong catalog chỉ là tọa độ motion nội bộ, không phải timestamp recording. Dựa vào transcript để đặt timeMap đúng lần xuất hiện của câu; không giãn giọng theo animation. Ngắn hơn minimumFrames thì đổi kế hoạch, không ép renderer hoặc cắt mất ý.

Âm thanh lấy `eventsFor(scene)` rồi cộng sceneStartFrame. Transition SFX dùng đúng event của transition. Giữ cùng clock cho âm thanh và animation. Mixer cân gain/duck theo voice thật; đo loudness và true peak file xuất. Nhạc tùy chọn, không tái dùng master audio của V6. Vẽ header sau transition để header không bị cuốn khỏi màn hình. Subtitle nếu repo có thì dùng cơ chế hiện có; package không có ASR/subtitle engine.

## 5. Hooks thực sự và trạng thái

Đăng ký sáu hook trong workflow.json vào những lifecycle thật: preflight, semantic, facts, timeline, visual_audio, review. Mỗi check ghi evidence/timecode hoặc NOT_RUN, không mặc định PASS. Tạo report cho thiếu asset/demo/câu nói, vẫn cho draft nhưng không master khi thiếu yêu cầu bắt buộc.

DRAFT → TECHNICAL_QC_PASS → NEEDS_REVIEW → APPROVED_MASTER. Human review phải gắn với export hash và gồm xem/nghe toàn bộ 1×. Mỗi re-export làm mất hiệu lực approval cũ. Thay demo chỉ invalidates dependencies liên quan; nếu duration thay đổi, tính lại các scene/cue phía sau. Không xóa master đã duyệt.

## 6. Kiểm thử development và nghiệm thu

Chạy tests và hai preview của package. Thêm integration tests ở tầng adapter cho:
1. Một episode mới dùng brand_intro → chart_demo → explain → CTA với B-roll đúng câu; dữ liệu khác vẫn giữ style.
2. Thay số liệu thì chart/nhãn/kết quả đồng bộ, không sót fixture cũ.
3. Thay duration/timeMap thì animation và cue SFX cùng đổi đúng anchor.
4. Thiếu ảnh hoặc dữ liệu có nguồn thì draft được ghi thiếu, master bị chặn.
5. Thay demo/re-export làm review cũ mất hiệu lực.
6. Chỉ một source camera thì không sinh nhãn “góc máy thật thứ hai”.

Dùng development fixtures, không mở final eval split. Render một recording mới thực sự bằng entrypoint THC nếu có input. Nếu chỉ có source V6 thì ghi là baseline replay, chưa chứng minh cross-episode. Không nói đã nghe hoặc đã đẹp hơn khi chưa có bằng chứng.

## Báo cáo cuối

Trả file đã thay đổi, lệnh đã chạy, output MP4/preview thật, kiểm thử pass/fail, hook nào đã đăng ký/chưa chạy, thiếu input nào và cách gọi template bằng CLI thực tế. Không bịa tên lệnh trước khi kiểm repo. Không tuyên bố bảo đảm chất lượng 100%; báo cụ thể đạt gì theo acceptance gates. Giữ model và renderer tách biệt để model nhỏ chỉ điền plan đã validate.

Làm ngay phần local đã được cho phép; không public repo, upload recording hoặc xóa dữ liệu gốc trong nhiệm vụ này.
