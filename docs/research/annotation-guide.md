# Hướng dẫn gán nhãn tập gold (bản nháp v0.2)

Tài liệu này quy định cách gán nhãn PII cho `data/gold/`. Mục tiêu: hai người gán nhãn độc lập
trên cùng một câu cho ra cùng các span. Định dạng và loại thực thể xem `docs/entities.md`;
quyết định về tập gold xem `docs/adr/0005-hand-labeled-gold-set.md`.

Các quyết định đánh dấu **(chờ giảng viên xác nhận)** đã được chốt tạm để gán nhãn thử; chúng có
thể đổi trước v1.0. Mọi giá trị trong ví dụ đều là giá trị giả do `SyntheticGenerator` sinh ra.

## 0. Nguyên tắc ra quyết định

Mọi quy tắc bên dưới, và mọi ca khó gặp sau này, được quyết định theo ba nguyên tắc:

1. **Theo định nghĩa của luật.** Dữ liệu cá nhân là thông tin gắn với một người cụ thể hoặc giúp
   xác định một người cụ thể (Luật Bảo vệ dữ liệu cá nhân, số 91/2025/QH15). Thông tin của doanh
   nghiệp không phải dữ liệu cá nhân.
2. **Nhất quán.** Hai chuỗi mang cùng lượng thông tin được xử lý như nhau, và quy tắc phải khớp
   với taxonomy trong `docs/entities.md` để các số đo so sánh được.
3. **Gán nhãn theo sự thật, không theo khả năng của hệ thống.** Thứ gì đáng che thì gán nhãn, kể
   cả khi biết rule sẽ bỏ sót. Tập gold tồn tại để đo đúng những chỗ đó.

## 1. Nguyên tắc chung

1. **Gán nhãn theo câu thực tế, không theo thẻ.** Thẻ tình huống chỉ là gợi ý cho người viết.
   Nếu người viết đổi cách viết (thêm dấu cách, bỏ dấu, viết tắt), gán nhãn đúng chuỗi xuất
   hiện trong câu.
2. **Câu hỏi quyết định:** "Nếu chuỗi này lọt đến LLM, nó có giúp nhận ra hoặc liên hệ một người
   cụ thể không?" Có thì gán nhãn; thông tin của doanh nghiệp, sản phẩm, địa danh chung thì không.
3. **Gán nhãn cả giá trị sai định dạng.** Số điện thoại thiếu một chữ số, CCCD sai mã tỉnh, số thẻ
   sai Luhn vẫn được gán nhãn theo loại mà người đọc hiểu. Tập gold đo khả năng che dữ liệu thật
   ngoài đời, kể cả khi người dùng gõ sai; việc rule từ chối giá trị không hợp lệ là thứ cần đo,
   không phải thứ cần né.
4. **Không lồng nhãn, không chồng nhãn.** Mỗi ký tự thuộc nhiều nhất một span. Khi một chuỗi
   chứa chuỗi khác, chỉ gán nhãn chuỗi ngoài cùng (xem mục 4).
5. **Không đoán ý người viết khi câu mơ hồ.** Ghi vào mục 6 (sổ ca khó) và hỏi lại thay vì tự
   quyết.

## 2. Ranh giới span

Quy ước dưới đây khớp với cách `SyntheticGenerator` và các rule đang gán nhãn, để điểm
exact-match giữa tập tổng hợp và tập gold so sánh được với nhau.

- Không gồm khoảng trắng, dấu câu hay dấu ngoặc ở đầu và cuối span.
- Gồm dấu câu **bên trong** giá trị: `0783.961.627`, `32LD-171.51`, `5498624767-288`.
- Không gồm từ dẫn và nhãn trường: `SĐT:`, `số căn cước`, `địa chỉ:`, `MST`, `STK`, `email`.
- Không gồm danh xưng và chức danh: `chị`, `anh`, `ông`, `bà`, `bác sĩ`, `giám đốc`.
- Gõ hoa, gõ thường, có dấu hay không dấu đều gán nhãn như nhau.

## 3. Từng loại thực thể

### PERSON

| Câu | Span | Ghi chú |
|---|---|---|
| `Em là Lâm Phương Duyên ạ` | `Lâm Phương Duyên` | |
| `nhờ chị Duyên gọi lại` | `Duyên` | Không gồm `chị` |
| `toi ten truong hoang thuan` | `truong hoang thuan` | Không dấu, viết thường vẫn là tên |
| `Người nhận: THUẬN` | `THUẬN` | |
| `gửi a Khang nhé` | `Khang` | `a` là viết tắt của `anh` |
| `đường Lê Lợi`, `TP. Hồ Chí Minh` | không gán PERSON | Tên người trong tên đường, địa danh |

- Gán nhãn họ tên đầy đủ, tên riêng đứng một mình, tên viết tắt (`T.H. Thuận`) và tên tài khoản
  mạng xã hội trùng tên người (`zalo Duyên Lâm`).
- Không gán nhãn tên doanh nghiệp, cửa hàng, thương hiệu, nhân vật công chúng được nhắc tới như
  chủ đề chung, tên đường, tên địa danh.
- Biệt danh dùng để gọi một người cụ thể trong câu (`bé Na`, `Mèo`): **gán nhãn PERSON**, vì vẫn
  giúp nhận ra người đó (nguyên tắc 1, 3). Không gồm danh xưng: `bé Na` → `Na`.
- Tên cửa hàng, doanh nghiệp chứa tên người (`shop Duyên Lâm`): **không gán nhãn**. Đây là tên tổ
  chức; buộc che thương hiệu làm câu trả lời của LLM kém đi.

### ADDRESS

| Câu | Span |
|---|---|
| `địa chỉ: 18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội.` | `18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội` |
| `giao tới số 62 Bà Triệu, p. Cầu Giấy, HN nha` | `số 62 Bà Triệu, p. Cầu Giấy, HN` |

- Span bắt đầu từ thành phần đầu tiên của địa chỉ (số nhà, `số`, `hẻm`, `ngõ`, tên đường) và
  kết thúc ở thành phần hành chính cuối cùng (tỉnh/thành phố nếu có).
- Gồm các từ `số`, `đường`, `hẻm`, `ngõ`, `phường`, `xã`, `quận` và các viết tắt `p.`, `q.`,
  `TP.`. Không gồm `địa chỉ`, `giao tới`, `ở`, `tại`.
- Một địa chỉ liền mạch là một span, kể cả khi có dấu phẩy bên trong.
- Không gán nhãn khi chỉ có tỉnh hoặc thành phố (`Shop có giao ra Đà Nẵng không?`).
- Có phường/xã (kèm hoặc không kèm tỉnh) nhưng không có số nhà và tên đường, gắn với một người
  (`nhà em ở phường Cái Khế, Cần Thơ`): **gán nhãn ADDRESS** từ `phường` đến hết tỉnh, ví dụ
  `phường Cái Khế, Cần Thơ`. Nơi ở cấp phường/xã đã thu hẹp đáng kể phạm vi nhận dạng và vẫn
  khớp taxonomy (có từ khóa hành chính). Dữ liệu tổng hợp luôn có tên đường, nên loại này sẽ lộ
  điểm yếu của model; đó là điều tập gold cần đo. **(chờ giảng viên xác nhận)**
- Quyết định theo **mục đích của địa chỉ**, không theo chủ sở hữu: địa chỉ dùng để tìm hoặc giao
  hàng cho một người thì **gán nhãn**, kể cả khi đó là công ty nơi người đó làm việc (`giao tới
  công ty em ở 62 Bà Triệu, p. Cầu Giấy`). Địa chỉ chi nhánh, cửa hàng của bên đang trả lời
  (`chi nhánh bên em ở 12 Duy Tân`) thì **không gán nhãn**.

### PHONE

- Gồm mã quốc gia và mọi dấu cách, dấu chấm bên trong: `+84 526 905 929`, `0783.961.627`.
- Số máy bàn cá nhân cũng là PHONE.
- Không gán nhãn hotline và tổng đài doanh nghiệp (`1900 xxxx`, `1800 xxxx`, số tổng đài in
  trong chữ ký công ty).
- Số bị che một phần (`0988****72`): **không gán nhãn**, vì không còn dùng để liên lạc được.

### EMAIL

- Gán nhãn toàn bộ địa chỉ: `quynhho703@example.vn`. Tên người nằm trong email không được gán
  nhãn PERSON riêng.
- Hộp thư theo vai trò của doanh nghiệp (`cskh@...`, `hotro@...`, `info@...`): **không gán nhãn**.
  Email trông như của một cá nhân thì gán nhãn, kể cả khi dùng tên miền công ty.

### NATIONAL_ID

- CCCD/số định danh 12 chữ số và CMND 9 chữ số: `068190898090`.
- Mã số thuế cá nhân dạng 12 chữ số (sau 01/07/2025) gán nhãn **NATIONAL_ID**, không phải
  TAX_CODE, theo `docs/entities.md`.

### TAX_CODE

- Mã số thuế 10 chữ số, có thể kèm hậu tố chi nhánh: span gồm cả hậu tố, ví dụ `5498624767-288`.
- **Gán nhãn mọi mã số thuế 10 chữ số**, kể cả khi có vẻ là của doanh nghiệp. Trước 01/07/2025,
  mã số thuế cá nhân và hộ kinh doanh cũng có 10 chữ số, và trong câu thường không phân biệt được
  mã của người hay của công ty. Kết quả TAX_CODE được báo cáo riêng trong luận văn, kèm ghi chú
  rằng một phần nhãn có thể không phải dữ liệu cá nhân. **(chờ giảng viên xác nhận)**

### BANK_ACCOUNT

- Chỉ số tài khoản: `STK 3921947968600 Vietcombank` → `3921947968600`. Không gồm tên ngân hàng.

### CARD_NUMBER

- Gồm dấu cách hoặc gạch ngang bên trong: `5587 2251 4446 2895`.
- Bốn số cuối đứng một mình (`thẻ đuôi 2895`) không gán nhãn.

### LICENSE_PLATE

- Toàn bộ biển số, gồm gạch ngang, dấu chấm và dấu cách bên trong: `32LD-171.51`.

### PASSPORT

- Một chữ cái và bảy chữ số: `C5226754`.

### DATE_OF_BIRTH

- Chỉ ngày sinh của một người, không gán nhãn ngày hẹn, ngày giao hàng, hạn sử dụng.
- Dạng số: chỉ phần ngày, `sinh ngày 03/08/1963` → `03/08/1963`.
- Dạng chữ: gồm chữ `ngày`, `sinh ngày 3 tháng 8 năm 1963` → `ngày 3 tháng 8 năm 1963`.
  Đây là cách rule và generator đang làm.
- Tuổi (`35 tuổi`) không gán nhãn.
- Chỉ có năm sinh (`sinh năm 1990`, `9x`): **không gán nhãn**. Năm sinh và tuổi mang cùng lượng
  thông tin (nguyên tắc 2); gán nhãn năm sinh thì cũng phải gán nhãn tuổi, và LLM sẽ mất thông tin
  cần thiết (ví dụ khi tư vấn y tế). Luận văn ghi năm sinh là thông tin bán định danh chưa được
  che, trong phần hạn chế.

## 4. Trường hợp chồng lấn

| Tình huống | Gán nhãn |
|---|---|
| Email chứa tên người | Chỉ EMAIL |
| Địa chỉ chứa tên người (tên đường) | Chỉ ADDRESS |
| Số 12 chữ số vừa là CCCD vừa là mã số thuế cá nhân | NATIONAL_ID |
| Số 10 chữ số, ngữ cảnh không rõ là điện thoại hay mã số thuế | Theo ngữ cảnh; không có ngữ cảnh thì ghi vào sổ ca khó |

## 5. Quy trình

1. **Gán nhãn sơ bộ và nhập tập gold:** chạy `make scenarios`; người viết điền worksheet ở
   `data/scenarios/<writer>.md`; chạy `make prelabel`; sửa các nhãn trong `data/annotation/*.txt`;
   sau khi đã xem lại, xóa từng dòng `# check` / `# missing`; thêm `# drop` để loại một thẻ;
   chạy `make import-gold`, rồi `make validate-gold`. Nhãn sơ bộ chỉ dựa trên giá trị của thẻ,
   không bao giờ dựa trên detector của hệ thống.
2. **Câu chứa giá trị không có trên thẻ:** người viết có thể tự thêm tên hoặc số. Nếu giá trị đó
   có khả năng là thông tin thật (số điện thoại, tên người quen), **loại bỏ câu** và báo người
   viết; không sửa giá trị thay họ.
3. **Metadata bắt buộc:** `domain`, `writer`, `style`, `card_id` lấy từ thẻ. `writer` chỉ dùng mã
   `w01`, `w02`, không ghi tên thật.
4. **Kiểm tra:** `uv run python scripts/validate_gold.py data/gold/*.jsonl` phải chạy không có lỗi.
   Xem lại mọi cảnh báo "boundary is inside a word".
5. **Độ đồng thuận:** người gán nhãn thứ hai gán độc lập khoảng 20% số câu, chọn ngẫu nhiên trong
   cả dev và test. Báo cáo span F1 giữa hai người (exact và overlap) trong luận văn. Bất đồng được
   thảo luận rồi ghi vào sổ ca khó; nếu dẫn tới quy tắc mới thì cập nhật tài liệu này và gán nhãn
   lại các câu bị ảnh hưởng.
6. **Phiên bản:** đóng băng `test.jsonl` bằng tag `gold-vX.Y` và ghi SHA-256 vào
   `data/gold/README.md`. Sửa nhãn sau khi đóng băng thì tạo phiên bản mới.

## 6. Sổ ca khó

Ghi mọi trường hợp chưa có trong hướng dẫn. Không ghi nội dung câu, chỉ ghi id và mô tả.

| Ngày | id câu | Tình huống | Quyết định | Áp dụng từ phiên bản |
|---|---|---|---|---|
| | | | | |

## Lịch sử

- v0.1 (2026-12-17): bản nháp đầu tiên.
- v0.2 (2026-12-18): thêm nguyên tắc ra quyết định; chốt tạm 8 ca biên (biệt danh, tên cửa hàng,
  địa chỉ cấp phường/xã, địa chỉ theo mục đích, số bị che, email theo vai trò, mã số thuế, năm
  sinh). Địa chỉ cấp phường/xã và mã số thuế chờ giảng viên xác nhận.
- v0.3 (2026-12-18): thêm các lệnh cụ thể cho quy trình gán nhãn.
- Kế hoạch v1.0: chốt sau buổi gặp giảng viên và sau khi gán nhãn thử 20 câu.
