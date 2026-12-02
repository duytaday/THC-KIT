# AutoCheck cho bản dựng THC

Từ thư mục gốc, chạy harness chính sách và regression của cổng dựng bằng Python 3.12. Cổng crop cần NumPy, Pillow, ONNX Runtime và FFmpeg/ffprobe.

~~~sh
python -m pip install numpy Pillow onnxruntime
python -m unittest discover -s app -p test_editing_quality.py -v
python app/cli.py automarketing autocheck-eval --help
python app/cli.py editing-check "/path/to/edit.mp4" "/path/to/presenter-layout.json"
~~~

Đặt presenter-layout.json cạnh MP4 khi bàn giao. File chứa SHA-256 của MP4 và danh sách khoảng theo frame đầu ra, nửa mở [start,end). Mỗi khoảng mang vai trò intro, body, avatar, cta hoặc cutaway. Xác định hình chữ nhật x, y, rộng, cao từ tọa độ panel của renderer. Dùng cutaway cho cảnh thực sự không có người nói. Dưới đây là cấu trúc cho một clip 60 frame, khung 720 × 1280.

~~~json
{"sha256":"<SHA-256 của MP4>","windows":[{"role":"intro","start":0,"end":30,"rect":[0,204,720,620]},{"role":"cta","start":30,"end":60,"rect":[124,402,448,448]}]}
~~~

AutoCheck kiểm hash và độ phủ trước khi giải mã đúng vùng trên master. Bộ đo lấy mỗi 5 frame và frame cuối của từng khoảng. Ngưỡng tối thiểu của panel là 7% phía trên, 5,5% cho cằm và mỗi bên, 16% dưới miệng, confidence 0,72. Lỗi ghi frame và giây đầu tiên cần xem lại. SHA sai, thiếu detector, thiếu layout bắt buộc hoặc sai kích thước tạo phiếu trả sửa. Khi bàn giao campaign, hệ thống ghim hash của layout vào version. Các bản V11 cần khai reference_profile trong spec hoặc có tag THC reference-review V11; có thể yêu cầu kiểm bất kỳ recipe nào bằng presenter_layout_required. CLI trả exit code 0 khi đạt. Thời gian chạy được ghi riêng để theo dõi chi phí kiểm trên cùng máy.

## Thiết kế eval

| Điều cần đánh giá | Bằng chứng và quyết định |
|---|---|
| Hình và tiếng | Kiểm full decode, format, thời lượng và mã master. Kiểm crop trên khung thật. Nghe trọn bản xuất khi xét thoại gốc, tiếng bị che và khớp khẩu hình. |
| Intro, demo, B-roll và CTA | Dùng so sánh theo từng style, từng cảnh và reference được phép. Với V11 kiểm nhịp, SFX, số trên chart và hành động thật ở cảnh cần chứng minh. Ghi checkpoint còn chờ nếu dữ liệu thiếu. |
| Caption và tương tác | Đối chiếu phụ đề với lời thực, mốc cue, vùng mặt và vùng UI nền tảng. Ca visual check và phiếu xem/nghe áp dụng cho đúng bản. |
| Hồi quy | Dùng cả control tốt và lỗi đã gắn nhãn. Ba ca crop thực từng gặp là CTA của vid04, nhiều panel vid06 và khung 173 vid11 cần xem lại. Giữ MP4 và nhãn nội bộ theo quyền sử dụng tại máy chủ sở hữu. |
| So ứng viên | Chạy cùng input, pack, máy, version và seed nếu có. Ghi false accept nghiêm trọng, false reject, thời gian render/QC, số vòng sửa. Cải thiện tốc độ chỉ được ghi khi các bài kiểm chất lượng vẫn đạt. |
| Holdout và phát hành | Giữ final split ngoài Git. Tách theo recording để các lần render cùng đoạn không lọt sang hai tập. Kiểm ứng viên trên development trước, rồi mới đánh giá kín. Ràng buộc quyết định cuối với SHA của đúng MP4 và đúng đích. |

Mỗi finding có team, rule, vị trí, quan sát, cách sửa và điều kiện đạt. Lưu log trước/sau, chạy lại đúng gate sau khi sửa. Các ca kiểm bằng mẫu định kỳ vẫn có thể bỏ sót lỗi giữa hai frame lấy mẫu. Chi tiết các cổng chung nằm trong [hướng dẫn QC](../talking-head-qc/FINAL-QC-HOOKS.md).


## Kiểm chứng trong lần bàn giao

Trên Windows, lệnh auto-edit dựng từ fixture bốn giây ra MP4 H.264 dọc 1080 × 1920 với audio AAC. FFmpeg giải mã đến hết cả hai stream. Eval của team THC AutoEdit đạt 10/10 ca công khai, trong đó có control crop tốt, CTA bị cắt và detector thiếu mẫu. Sáu ca unittest riêng kiểm cả sai hash, thiếu layout, khoảng frame và vị trí lỗi. Bộ cuối giữ kín chưa được chấm.

Bộ kiểm crop được chạy lại trên MP4 QuanTechCap thật với layout theo timeline. Vid04 cần xem lại CTA từ 62,200 giây, vid05 đạt phép kiểm crop, vid06 trả về năm khoảng cần xem từ 0,000, 4,767, 15,367, 26,467 và 28,833 giây. Phiếu này chỉ kết luận về framing ở những khung đã đo, mỗi lần phát hành còn có các kiểm tra khác.
