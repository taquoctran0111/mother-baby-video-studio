# Manual test cases — Giai đoạn 2: Multi-Channel Management

## 1. Mục đích và quy ước

Kiểm tra yêu cầu quản lý nhiều channel độc lập, gồm giao diện, API, phân quyền,
khởi tạo dữ liệu và chống lẫn dữ liệu. Đây là **kịch bản để thực hiện**, không phải
kết quả đã chạy. Ghi `Pass`, `Fail`, `Blocked` hoặc `Not Run`, kèm bằng chứng cho
từng case. Khi kết quả khác mong đợi, lưu ảnh/response đã che thông tin nhạy cảm.

- **P0**: bắt buộc cho nghiệm thu; **P1**: quan trọng, chạy trước khi phát hành.
- **UI**: thao tác trên web; **API**: dùng DevTools/REST client; **DB**: cần người có
  quyền trên database thử nghiệm. URL mặc định xem [README](../README.md).
- Các thao tác xóa, downgrade migration và kiểm thử quyền chỉ thực hiện trên môi
  trường test riêng, có thể bỏ toàn bộ dữ liệu; không chạy trên database thật.
- Không sao chép token, mật khẩu hoặc giá trị trong `.env` vào báo cáo. Dùng dữ liệu
  giả; các chuỗi token trong case validation chỉ là placeholder, không phải secret thật.
- Trạng thái `archived` hiện là thuộc tính channel, chưa có quy tắc khóa thao tác
  được mô tả trong yêu cầu; không tự kết luận nó phải ẩn hoặc không thể chỉnh sửa.

## 2. Chuẩn bị

1. Tạo database PostgreSQL và Redis **riêng cho test**; chạy migration và bootstrap
   owner theo [hướng dẫn khởi tạo](../README.md#khởi-tạo-multi-channel-lần-đầu).
   Bootstrap chỉ chạy trên database trống. Đảm bảo frontend/API/Redis hoạt động,
   `JWT_SECRET`, cookie và `CORS_ORIGINS` được cấu hình phù hợp môi trường test.
2. Đăng nhập bằng owner test. Ghi lại ID channel A (Mother & Baby Health), tạo thêm
   channel B và ghi ID từ URL `/c/{channelId}`. Với API, ID còn lấy được từ
   `GET /api/v1/channels`. Không sử dụng các ID mẫu như ID thật.
3. Dùng dữ liệu phân biệt: A = `A-tone`, `A-category`, `A-voice`, `A-template`,
   `A-account`; B = `B-tone`, `B-category`, `B-voice`, `B-template`, `B-account`.
   Với slug dùng chữ thường, ví dụ `a-category`, `b-category`.
4. Với API: gửi `Authorization: Bearer <accessToken>` lấy từ phiên đăng nhập test,
   `Content-Type: application/json` khi có body. Dùng Network DevTools hoặc REST
   client để kiểm tra status/body; không công khai access token. Với auth cookie,
   dùng cùng trình duyệt/origin đã cấu hình; client ngoài trình duyệt phải thiết lập
   `Origin`, cookie và CSRF tương ứng.
5. Test nhiều role cần **user test thứ hai đã tồn tại** và token của từng user. Bản
   hiện tại chỉ hỗ trợ bootstrap một user, không có API/UI tạo user bổ sung. Nếu
   không có fixture user thứ hai được cấp riêng trên môi trường test, đánh dấu các
   case `AUTHZ-02`–`AUTHZ-06` và phần liên quan của `MEM-01`–`MEM-04` là **Blocked**;
   không coi một owner ở hai channel là đủ để kiểm thử non-member.
6. Các màn hình hiện tại: **Tất cả kênh**, selector **Kênh**, **Tổng quan**,
   **Thương hiệu**, **Nội dung** (gồm danh mục), **Giọng đọc**, **Mẫu video**,
   **Nền tảng**. Members hiện thao tác qua API, không có màn hình quản lý user.

Mọi API dưới đây nằm dưới `/api/v1`. Ký hiệu `{A}`, `{B}` là UUID channel, `{idA}`
là UUID tài nguyên thuộc A; `{user2}` là UUID user thử nghiệm khác owner.

### Body mẫu cho các case API

Dùng URL `/channels/{channelId}/{kind}` cho POST/list và
`/channels/{channelId}/{kind}/{itemId}` cho GET/PATCH/DELETE. POST trả `201`,
PATCH/GET trả `200`, DELETE trả `204` khi thành công. Thay slug để không trùng khi
chạy lại; PATCH chỉ cần gửi trường muốn thay đổi.

| `{kind}` | Body POST hợp lệ | Body PATCH mẫu |
|---|---|---|
| `categories` | `{"name":"A-category","slug":"a-category","parentId":null,"description":"","isActive":true}` | `{"name":"Đã sửa"}` |
| `voice-profiles` | `{"name":"A-voice","provider":"example","providerVoiceId":"voice-a","language":"vi","settings":{},"isDefault":false}` | `{"name":"Đã sửa"}` |
| `templates` | `{"name":"A-template","engineTemplateKey":"example","version":"1","defaultSpec":{},"isActive":true}` | `{"name":"Đã sửa"}` |
| `social-accounts` | `{"platform":"youtube","handle":"A-account","externalId":null,"status":"manual"}` | `{"handle":"Đã sửa"}` |

Body PUT brand mẫu: `{"colors":{},"fonts":{},"tone":"A-tone","audience":"","disclaimerText":""}`.
Body PUT settings mẫu: `{"content":{"topic":"A"},"video":{},"publishing":{},"ai":{}}`.
Với auth role, gửi **body hợp lệ** tương ứng để phân biệt từ chối quyền với lỗi
validation. Khi thử DELETE, ghi lại giá trị trước/sau để chứng minh không thay đổi.

## 3. Khởi tạo và xác thực

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| INIT-01 / P0 | Database test trống; chạy migration, chạy bootstrap một lần, đăng nhập và mở danh sách. | Có đúng một channel ban đầu tên **Mother & Baby Health**; owner đăng nhập được và có role `owner`. |
| INIT-02 / P0 | Trên database đã bootstrap, chạy lại bootstrap với thông tin khác. | Lệnh từ chối; không tạo thêm user/channel và dữ liệu cũ không đổi. |
| INIT-03 / P1 | Trên database test sạch, kiểm tra migration `upgrade head`, `downgrade base`, rồi `upgrade head`. | Cả ba lệnh thành công; các bảng và ràng buộc được tạo lại. **Không downgrade database có dữ liệu cần giữ.** |
| LOGIN-01 / P0 | Nhập đúng email/mật khẩu owner, nhấn **Đăng nhập**. | Hiện danh sách channel và tên user; không hiển thị mật khẩu. |
| LOGIN-02 / P0 | Đăng nhập sai mật khẩu; thử email không tồn tại. | Đăng nhập bị từ chối, không vào được dữ liệu channel; API trả `401`. |
| LOGIN-03 / P1 | Trên môi trường test, từ cùng IP/email gửi 11 lần đăng nhập liên tiếp trong cửa sổ giới hạn. | Từ lần vượt ngưỡng, API trả `429`. Thực hiện cuối nhóm auth để không khóa chính tài khoản test đang dùng; giới hạn cũng tính lần thành công. |
| LOGIN-04 / P1 | Sau đăng nhập, tải lại trang; sau đó **Đăng xuất** và tải lại. | Reload khôi phục phiên hợp lệ; đăng xuất đưa về màn hình đăng nhập và reload không tự khôi phục phiên đã thu hồi. Access token đã cấp có thể còn hiệu lực đến khi hết hạn (15 phút). |
| LOGIN-05 / P1 | Gửi `POST /auth/refresh` với refresh cookie hợp lệ nhưng thiếu hoặc sai `X-CSRF-Token`. Thử origin không thuộc allowlist. | API từ chối `403`; không cấp session mới. |
| LOGIN-06 / P1 | Trong client test, refresh hợp lệ; lưu cookie refresh cũ, sau đó thử dùng lại cookie cũ cùng CSRF cũ. | Lần đầu trả `200` và xoay cookie; cookie cũ bị từ chối `401`. Không đưa cookie vào báo cáo. |
| LOGIN-07 / P0 | Không gửi bearer, hoặc gửi bearer không hợp lệ khi gọi `GET /channels` và `GET /channels/{A}/brand`. | `401`, không trả dữ liệu channel. |

## 4. Channel list, selector, dashboard và CRUD

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| CH-01 / P0 | Với A đã có, tạo B bằng **Tạo kênh**; chọn cấu hình **Mặc định**, nhập tên `Channel B`, slug `channel-b`, lưu. | Lưu thành công, mở dashboard B; danh sách và selector có A, B; mỗi channel có UUID khác nhau. |
| CH-02 / P0 | Từ B dùng selector chọn A rồi B; quan sát URL, tên dashboard, điều hướng. | URL đổi theo ID đã chọn; thông tin dashboard/đường dẫn thuộc channel đang chọn, không giữ dữ liệu channel cũ. |
| CH-03 / P0 | Trên B chọn **Chỉnh sửa**, đổi tên, mô tả, ngôn ngữ, múi giờ hợp lệ và tiền tệ `USD`; lưu, reload. | B hiển thị và giữ đúng giá trị mới; A không đổi. |
| CH-04 / P1 | Tạo/sửa channel với tên trống hoặc chỉ dấu cách; slug `Invalid Slug`, `-abc`, `abc-`, `a--b`; timezone sai; currency `usd` hoặc `US`. | Từng trường hợp bị chặn bởi UI hoặc API (`422`); không tạo/cập nhật dữ liệu. |
| CH-05 / P1 | Tạo channel mới với slug trùng A; sau đó thử sửa B thành slug của A. | API báo conflict `409`, UI báo lỗi; không tạo bản ghi trùng hoặc đổi B. |
| CH-06 / P1 | Dùng channel C chỉ phục vụ test, đổi trạng thái sang `archived`, lưu và reload. | Giá trị trạng thái được lưu đúng; các channel khác không đổi. Không giả định archived bị ẩn hoặc bị khóa. |
| CH-07 / P1 | Với C, nhấn **Xóa kênh**, chọn hủy ở hộp xác nhận; sau đó xóa lại và xác nhận. | Hủy: C vẫn tồn tại. Xác nhận: C biến mất khỏi danh sách/selector, API lấy C trả `404`; A/B không đổi. Xóa là vĩnh viễn. |
| CH-08 / P1 | Trên C, đổi tên thành nội dung khác chủ đề mẹ/bé; tạo category, voice và social phù hợp chủ đề khác. | Toàn bộ thao tác hợp lệ, không bị ép nội dung/tên Mother & Baby Health. Đây là kiểm tra hành vi, **không chứng minh toàn bộ mã không hard-code**. |
| CH-09 / P1 | Tạo B mặc định; mở từng màn hình của B trước khi thêm dữ liệu. | Brand/settings có giá trị mặc định; danh sách category/voice/template/social rỗng, không tự hiện dữ liệu A. |

## 5. Brand và content settings

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| BRAND-01 / P0 | Trong A → **Thương hiệu**, nhập tone `A-tone`, audience, disclaimer, màu `{"primary":"#123456"}`, font `{"body":"Arial"}`; lưu và reload. | Thông báo lưu thành công; tất cả giá trị được giữ đúng. |
| BRAND-02 / P0 | Trên B lưu tone `B-tone`; chuyển A → B → A, reload từng trang brand. | Mỗi channel chỉ hiện tone và cấu hình riêng; đổi B không thay đổi A. |
| BRAND-03 / P1 | Nhập màu/font JSON sai cú pháp, dạng array hoặc object có giá trị không phải chuỗi; nhấn lưu. | UI báo lỗi, không ghi thay đổi; reload vẫn giữ cấu hình hợp lệ trước đó. |
| SET-01 / P0 | Trong A → **Nội dung**, đặt `content` là `{"topic":"A"}`, `video` là `{"fps":30}`, lưu và reload. Đặt B với topic `B`. | Các object lưu/đọc đúng; A và B không bị ghi đè lẫn nhau. |
| SET-02 / P1 | Nhập JSON sai cú pháp, array `[]` hoặc giá trị đơn thay vì object; lưu. | UI báo lỗi, cấu hình cũ không thay đổi. |
| SET-03 / P1 | Gửi `PUT /channels/{A}/settings` với `{"ai":{"apiKey":"placeholder-test"}}`; thử key lồng `password` trong array/object. | `422`; chuỗi placeholder không bị phản chiếu trong response; cấu hình không lưu secret đó. Không thử bằng key/token thật. |
| SET-04 / P1 | Đưa trường không thuộc schema vào body brand/settings hoặc sai kiểu dữ liệu. | API trả `422`; dữ liệu hợp lệ đã lưu không bị thay đổi. |

## 6. Categories, voice, video templates, social accounts

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| CAT-01 / P0 | A → **Nội dung**: tạo category `A-category`, slug `a-category`; sửa tên/mô tả/trạng thái; reload; xóa và xác nhận. | Tạo/sửa/xóa hiển thị đúng, reload giữ thay đổi; chỉ A bị ảnh hưởng. |
| CAT-02 / P1 | Tạo category cha và con trong A; chọn cha khi tạo con; reload. | Con lưu đúng cha; danh sách và API A trả đúng quan hệ. |
| CAT-03 / P0 | Dùng API tạo/sửa category B với `parentId` là ID category A. | `404`; không tạo hoặc cập nhật quan hệ chéo. |
| CAT-04 / P1 | Tạo cha → con trong A; qua API/sửa form đặt cha của cha thành con; thử parent bằng chính ID category. | Bị từ chối `422`; quan hệ cũ không đổi, không tạo chu trình. |
| CAT-05 / P1 | Tạo hai category cùng slug trong A; sau đó tạo cùng slug đó trong B. | Trùng trong A bị từ chối `409`; cùng slug ở channel khác được phép. |
| VOICE-01 / P0 | A → **Giọng đọc**: tạo `A-voice`, provider `example`, mã `voice-a`, ngôn ngữ `vi`, settings `{}`; sửa rồi xóa. | CRUD thành công, dữ liệu chỉ thuộc A. Không yêu cầu gọi provider/TTS thật. |
| VOICE-02 / P1 | Trong A đặt voice 1 mặc định, sau đó đặt voice 2 mặc định; quan sát cả hai và voice mặc định của B. | A chỉ còn voice 2 là mặc định; B không bị thay đổi. |
| VOICE-03 / P1 | Tạo voice thiếu provider/mã, hoặc settings là JSON sai/array; thử gửi settings có `accessToken` giả. | Bị chặn bởi UI hoặc `422`; không tạo voice, không phản chiếu secret giả trong response. |
| TMPL-01 / P0 | A → **Mẫu video**: tạo `A-template`, engine key `example`, version `1`, spec `{}`; sửa tên/spec/trạng thái; reload và xóa. | CRUD hoạt động theo A; không yêu cầu render hoặc tồn tại template system dùng chung. |
| TMPL-02 / P1 | Nhập spec sai JSON hoặc không phải object; gửi API với `defaultSpec` chứa `apiKey` giả. | Từ chối, dữ liệu cũ không đổi; token giả không xuất hiện trong response lỗi. |
| SOC-01 / P0 | A → **Nền tảng**: tạo tài khoản YouTube `A-account`; sửa handle/external ID, reload rồi xóa. | CRUD metadata thành công và chỉ thuộc A; màn hình nêu rõ chưa kết nối/tự đăng. |
| SOC-02 / P1 | Qua API thử platform khác `youtube`, `facebook`, `tiktok`; thử gửi `accessToken` hoặc `refreshToken` giả. | `422`, không lưu hoặc trả token giả; không kỳ vọng OAuth hay tự đăng bài ở giai đoạn này. |
| SOC-03 / P1 | Tạo B-account cùng platform với A-account, đổi/xóa B-account. | A-account không thay đổi; chỉ B có thay đổi. |

## 7. Sao chép cấu hình khi tạo channel

Chuẩn bị A có brand, settings, category cha/con, ít nhất một voice mặc định,
template và social account. Nếu có fixture user thứ hai, thêm member thứ hai vào A.

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| COPY-01 / P0 | Tạo C, tại **Cấu hình ban đầu** chọn **Sao chép Mother & Baby Health**. | C được tạo; brand/settings, categories, voice profiles và video templates có nội dung tương ứng A. |
| COPY-02 / P0 | So sánh ID category cha/con ở A và C; mở API của C. | ID ở C khác A; con C tham chiếu cha C, không tham chiếu ID ở A; các bản ghi có `channelId` là C. |
| COPY-03 / P0 | Xem social accounts và members của C qua UI/API. | Không có social account sao chép từ A; chỉ creator là owner C, không sao chép member khác của A. |
| COPY-04 / P0 | Sau COPY-01, đổi brand/category/voice/template ở C, xóa một mục trong C rồi xem lại A. | A không đổi; C là bản sao độc lập. |
| COPY-05 / P0 | User2 không là member A gửi `POST /channels` với `sourceChannelId` = A. Cần fixture user2. | `404`; channel mới không được tạo, không lộ cấu hình A. Nếu không có user2: **Blocked**. |
| COPY-06 / P1 | Gửi `PATCH /channels/{B}` với `sourceChannelId` là A. | `422`; không thay đổi template/cấu hình B vì sao chép chỉ được chọn khi tạo. |

## 8. Isolation và authorization API

Quyền hiện tại: viewer/reviewer chỉ đọc; editor đọc và ghi categories, voice,
templates, social; owner có thêm quyền sửa/xóa channel, brand/settings và members.
Không phải member → `404`; là member nhưng thiếu role → `403`.

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| ISO-01 / P0 | Owner có quyền cả A/B: tạo các bản ghi đánh dấu A/B ở từng module; đọc lần lượt brand, settings, categories, voice-profiles, templates, social-accounts của A rồi B. | Mỗi response chỉ có dữ liệu channel tương ứng. Danh sách tài nguyên có `channelId` đúng với channel trong URL. |
| ISO-02 / P0 | Với từng `{kind}` là `categories`, `voice-profiles`, `templates`, `social-accounts`, lấy `{idA}` rồi thử `GET`, `PATCH`, `DELETE /channels/{B}/{kind}/{idA}` bằng owner có quyền cả hai. | Từng request trả `404`; bản ghi A vẫn tồn tại và không đổi; B không nhận bản ghi A. |
| ISO-03 / P0 | Khi đang ở trang brand/content/voice/platform của A, dùng selector đổi B rồi quay A; reload và xem cả dashboard/count. | Không thấy dữ liệu hoặc số lượng của channel trước đó sau khi dữ liệu mới tải xong; mỗi trang/URL tương ứng channel đã chọn. |
| ISO-04 / P1 | Mở đồng thời A và B ở hai tab; sửa brand A trong tab A, reload cả hai. | A hiện giá trị mới; B giữ nguyên giá trị B. |
| AUTHZ-01 / P0 | Gửi bearer hợp lệ nhưng UUID channel không tồn tại; thử URL có UUID sai định dạng. | UUID không tồn tại: `404`; UUID sai định dạng: `422`; không lộ dữ liệu. |
| AUTHZ-02 / P0 | User2 không phải member A: gọi GET chi tiết A, brand, settings, members và từng danh sách `{kind}`. | Mỗi request `404`; `GET /channels` không liệt kê A. Nếu thiếu user2: **Blocked**. |
| AUTHZ-03 / P0 | User2 không phải member A: gọi POST/PATCH/DELETE vào A và các `{kind}` với body hợp lệ. | Mỗi thao tác bị từ chối `404`; dữ liệu A không đổi. Nếu thiếu user2: **Blocked**. |
| AUTHZ-04 / P0 | Owner thêm user2 làm `viewer` của B; user2 đọc B, sau đó thử sửa channel, brand/settings, members và tạo/sửa/xóa từng `{kind}`. | Đọc được B; các thao tác ghi bị từ chối `403`, dữ liệu không đổi. Nếu thiếu user2: **Blocked**. |
| AUTHZ-05 / P1 | Owner đổi user2 sang `reviewer`, lặp lại AUTHZ-04; sau đó đổi sang `editor`. | Reviewer chỉ đọc. Editor đọc và tạo/sửa/xóa `{kind}` được, nhưng sửa/xóa channel, sửa brand/settings và thay đổi members bị `403`. Nếu thiếu user2: **Blocked**. |
| AUTHZ-06 / P0 | Owner xóa user2 khỏi B; user2 thử đọc/ghi B bằng token vẫn còn hạn. | Request tiếp theo bị từ chối `404`; danh sách channel không còn B. Nếu thiếu user2: **Blocked**. |

## 9. Channel members và audit

Các API members yêu cầu UUID của user đã tồn tại. Ngoại trừ case owner cuối cùng,
cần fixture user thứ hai; hiện chưa có UI/API đăng ký user.

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| MEM-01 / P1 | Owner gọi `POST /channels/{B}/members` với `{"userId":"{user2}","role":"viewer"}`, rồi GET danh sách và GET chi tiết. | Tạo trả `201`, danh sách/chi tiết trả đúng user và role; thêm lại cùng user trả `409`. Thiếu user2: **Blocked**. |
| MEM-02 / P1 | Owner PATCH role user2 thành `editor`, đọc lại, rồi DELETE member và đọc lại. | PATCH `200`, DELETE `204`; user2 biến mất khỏi B; member ở A không bị ảnh hưởng. Thiếu user2: **Blocked**. |
| MEM-03 / P0 | B chỉ có một owner active. Thử DELETE owner đó hoặc PATCH role owner thành viewer. | `409`; channel vẫn còn ít nhất một owner active. |
| MEM-04 / P1 | User2 không phải owner thử thêm/sửa/xóa member; owner thêm user không tồn tại/inactive. | User2 nhận `403` nếu là member thiếu quyền; user không tồn tại/inactive nhận `404`. Thiếu user2: **Blocked**. |
| AUDIT-01 / P1 | Trên database test, tạo/sửa/xóa C, sửa brand/settings, thêm/sửa/xóa resource và member; kiểm tra bảng `audit_logs` bằng quyền đọc. | Có bản ghi tương ứng với `actor_id`, `channel_id`, action/entity và thời gian; không ghi mật khẩu/token vào audit. Member case cần user2. |
| AUDIT-02 / P1 | Đăng nhập thành công và thất bại; kiểm tra audit đăng nhập theo yêu cầu trong tài liệu bảo mật. | Kỳ vọng có log đăng nhập/thất bại. **Đã biết chưa triển khai theo trạng thái dự án**: ghi `Fail` nếu không có; không coi là đã nghiệm thu. |

## 10. Trạng thái UI, độ bền và lỗi

| ID / Ưu tiên | Tiền điều kiện và bước thực hiện | Kết quả mong đợi |
|---|---|---|
| UI-01 / P1 | Dùng channel chưa có resources, lần lượt mở dashboard/category/voice/template/platform. | Có trạng thái rỗng rõ ràng, không hiện dữ liệu channel khác. |
| UI-02 / P1 | Với công cụ network của trình duyệt, giả lập API chậm khi mở danh sách channel và từng trang dữ liệu. | Hiện trạng thái đang tải; không hiển thị dữ liệu cũ như dữ liệu mới. |
| UI-03 / P1 | Trên môi trường test, giả lập API trả lỗi/mất kết nối khi tải và khi lưu. | Hiện thông báo lỗi; không thông báo lưu thành công; cấu hình đã lưu trước đó không bị thay đổi. |
| UI-04 / P1 | Trên màn hình hẹp/mobile, đăng nhập, chọn A/B, tạo/sửa dữ liệu và dùng bàn phím. | Form và menu sử dụng được, không mất nút lưu; label/focus đủ để thao tác. |
| UI-05 / P1 | Tạo dữ liệu A/B, reload trình duyệt hoặc restart API test, rồi đăng nhập/xem lại. | Dữ liệu đã lưu vẫn tồn tại và đúng channel. Không xóa database/volume khi restart. |
| CONTRACT-01 / P1 | Đối chiếu API contract trong tài liệu với OpenAPI và shared types được sinh tự động. | Contract nhất quán và có quy trình sinh/kiểm tra. **Đã biết chưa có quy trình sinh tự động theo trạng thái dự án**: đánh dấu `Fail`/`Blocked` phù hợp, không tự coi là đạt. |

## 11. Ma trận nghiệm thu yêu cầu

| Yêu cầu | Case chính |
|---|---|
| Kênh đầu tiên Mother & Baby Health | INIT-01, INIT-02 |
| Tạo nhiều channel, CRUD, selector/dashboard | CH-01–CH-07 |
| Không hard-code nghiệp vụ Mother & Baby Health | CH-08; bổ sung review code vì manual không chứng minh được toàn bộ |
| Brand, content, category, voice, template, social | BRAND-01–03, SET-01–04, CAT-01–05, VOICE-01–03, TMPL-01–02, SOC-01–03 |
| Channel mới mặc định hoặc template | CH-09, COPY-01–06 |
| Mọi dữ liệu dùng channel context, không trộn A/B | ISO-01–04, CAT-03, BRAND-02, SET-01, SOC-03 |
| Authentication, authorization, members | LOGIN-01–07, AUTHZ-01–06, MEM-01–04 |
| Migration, validate, audit, bền dữ liệu | INIT-03, CH-04–05, SET-02–04, AUDIT-01–02, UI-05, CONTRACT-01 |

**Điều kiện đề nghị nghiệm thu:** tất cả case P0 `Pass`; các P1 lỗi/blocked có
quyết định xử lý và bằng chứng rõ ràng. Riêng các case quyền nhiều user không được
thay bằng việc kiểm thử hai channel chỉ với một owner. Không xác nhận hoàn thành
nếu còn `Blocked` đối với isolation/authorization hoặc các yêu cầu bắt buộc.
