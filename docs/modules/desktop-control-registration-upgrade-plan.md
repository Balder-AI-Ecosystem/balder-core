# Plan nâng cấp Desktop Control: đăng ký tài khoản và thao tác web như người thật

Cập nhật: 2026-04-16

## Mục tiêu phase này

Mục tiêu không phải làm Jarvis click/type bừa như macro, mà nâng desktop control thành một agent web có khả năng:

1. Mở trang đăng ký.
2. Quan sát trang và nhận diện form.
3. Điền nhiều field theo dữ liệu người dùng cung cấp.
4. Xử lý checkbox/dropdown/modal/cookie banner cơ bản.
5. Verify từng bước sau khi thao tác.
6. Dừng trước bước submit/tạo tài khoản nếu chưa có xác nhận rõ ràng.
7. Ghi audit/evidence đầy đủ để biết Jarvis đã làm gì, ở đâu, vì sao.

Phạm vi an toàn mặc định: Jarvis được phép **điền form đăng ký**, nhưng hành động **submit / tạo tài khoản thật / gửi OTP / xác nhận email / thanh toán** phải qua preview + confirmation.

## Nguyên tắc an toàn

| Nguyên tắc | Quy định |
| --- | --- |
| Không tự tạo tài khoản ngoài ý muốn | Submit form đăng ký luôn cần confirmation riêng. |
| Không tự nhập dữ liệu nhạy cảm nếu thiếu nguồn rõ ràng | Password, số điện thoại, email cá nhân, OTP, CCCD, thẻ thanh toán phải được người dùng cung cấp rõ. |
| Không vượt CAPTCHA / bypass anti-bot | Nếu gặp CAPTCHA, Jarvis dừng và báo cần người dùng xử lý. |
| Không đồng ý điều khoản mù quáng | Checkbox điều khoản/marketing phải có policy: terms bắt buộc có thể preview, marketing mặc định không tick. |
| Không dùng dữ liệu giả mạo trên dịch vụ thật nếu không được yêu cầu rõ | Chỉ dùng dữ liệu test trên fixture/test site; website thật cần xác nhận rõ ràng. |

## Trạng thái hiện tại

| Thành phần | Đã có | Thiếu để làm đăng ký tài khoản tốt |
| --- | --- | --- |
| `browser_session.observe_page` | Có | Cần output giàu cấu trúc hơn cho form/page state. |
| `browser_session.fill_field` | Có | Cần action cấp cao để điền nhiều field theo một plan. |
| `browser_session.click_text` | Có | Cần submit gate và post-submit verification chặt hơn. |
| `gui.send_keys` / `gui.click_point` | Có | Cần gắn vào workflow nhiều bước thay vì từng action rời rạc. |
| Refocus/reacquire | Có | Cần áp dụng trên toàn flow đăng ký. |
| Ambiguous/target-not-visible block | Có | Cần thêm case form thực tế nhiều field/trùng label. |
| Desktop regression pack | 9 case | Cần thêm registration form pack. |

## Milestone 1: Registration form workflow nền tảng

Mục tiêu: Jarvis điền được form đăng ký nhiều field trên fixture/offline page, chưa submit thật.

### Việc cần làm

| Hạng mục | Mô tả | Kết quả mong muốn |
| --- | --- | --- |
| Thêm action `browser_session.fill_form` | Nhận danh sách field `{label, value, type, required}` và điền tuần tự. | Một tool action cấp cao cho nhiều field. |
| Field plan schema | Chuẩn hóa `fields`, `window_title_hint`, `navigation_target`, `submit_label`, `stop_before_submit`. | Có schema rõ để chat/orchestrator gọi. |
| Verify từng field | Sau mỗi fill, kiểm tra status/evidence/post-action. | Nếu field fail thì dừng flow, không đi tiếp. |
| Dừng trước submit | Nếu có `submit_label`, action chỉ trả `submission_pending=true` mặc định. | Không tạo tài khoản thật khi chưa xác nhận. |
| Audit timeline | Ghi từng step: field label, status, evidence, screenshot/post-action. | Debug được flow đăng ký. |

### Test cần có

| Case | Kỳ vọng |
| --- | --- |
| `registration_fill_form_preview` | Nhận form plan và trả preview/pending confirmation. |
| `registration_fill_required_fields` | Điền name/email/password thành công trên fixture. |
| `registration_stop_before_submit` | Điền xong nhưng không bấm `Create account`. |
| `registration_missing_required_field_block` | Thiếu email/password thì block trước khi thao tác. |
| `registration_ambiguous_field_block` | Hai field cùng label thì block thay vì đoán. |

## Milestone 2: Form understanding và semantic resolver

Mục tiêu: Jarvis hiểu form tốt hơn, không chỉ click theo text.

### Việc cần làm

| Hạng mục | Mô tả | Kết quả mong muốn |
| --- | --- | --- |
| DOM/extension-first resolver | Ưu tiên tìm input/button bằng DOM, label, aria-label, placeholder, name. | Chính xác hơn vision/OCR. |
| Vision/OCR fallback | Nếu DOM không có, dùng screenshot/OCR/vision như hiện tại. | Vẫn thao tác được trên web khó. |
| Field type inference | Nhận diện email, password, phone, date, select, checkbox. | Chọn thao tác đúng cho từng loại control. |
| Duplicate target handling | Nếu nhiều target trùng, dùng nearby_text/section/ordinal; không chắc thì block. | Giảm click nhầm. |
| Required field detection | Đọc `required`, dấu `*`, lỗi validation. | Biết field nào bắt buộc. |

### Test cần có

| Case | Kỳ vọng |
| --- | --- |
| `registration_dom_label_match` | Tìm đúng input qua label/aria. |
| `registration_placeholder_match` | Tìm đúng input qua placeholder. |
| `registration_duplicate_email_block` | Có nhiều field email thì block nếu không có disambiguation. |
| `registration_password_field_masked` | Không log raw password trong audit detail. |

## Milestone 3: Submit gate và confirmation flow

Mục tiêu: Jarvis có thể submit tạo tài khoản khi và chỉ khi người dùng xác nhận rõ.

### Việc cần làm

| Hạng mục | Mô tả | Kết quả mong muốn |
| --- | --- | --- |
| Pending action `registration_submit_confirmation` | Sau khi điền xong, lưu pending action riêng cho submit. | User có thể nói `xác nhận tạo tài khoản`. |
| Preview trước submit | Hiển thị domain, username/email, field đã điền, checkbox đã chọn. | User biết chính xác sắp gửi gì. |
| Confirmation token | Submit phải dùng token như desktop action hiện tại. | Tránh xác nhận nhầm qua context cũ. |
| Post-submit verification | Sau submit, observe page để xác định success/error/OTP/email verification. | Không báo thành công nếu site chưa tạo xong. |
| Error handling | Nếu validation lỗi, báo field lỗi và không retry bừa. | Người dùng sửa dữ liệu. |

### Test cần có

| Case | Kỳ vọng |
| --- | --- |
| `registration_submit_requires_confirmation` | Không submit khi chưa xác nhận. |
| `registration_submit_confirmed_clicks_once` | Xác nhận rồi mới click submit. |
| `registration_submit_identity_mismatch_block` | Nếu tab/window/form đổi thì block. |
| `registration_post_submit_success_detected` | Nhận diện trang success. |
| `registration_post_submit_validation_error` | Nhận diện lỗi validation và báo field lỗi. |

## Milestone 4: Recovery cho web thực tế

Mục tiêu: Xử lý được các cản trở thường gặp khi đăng ký.

### Việc cần làm

| Hạng mục | Mô tả | Chính sách |
| --- | --- | --- |
| Cookie banner | Có thể đóng/accept nếu cần để thấy form. | Chỉ chọn option tối thiểu nếu có. |
| Modal overlay | Nhận diện modal che form và đóng nếu an toàn. | Không đóng modal có cảnh báo quan trọng. |
| Scroll to field | Nếu field không thấy, scroll theo từng đoạn rồi reacquire. | Dừng nếu vẫn không thấy. |
| Dropdown/select | Chọn option theo value/user input. | Block nếu option mơ hồ. |
| Checkbox terms | Tick terms nếu bắt buộc và user đã đồng ý. | Marketing checkbox mặc định không tick. |
| Loading/spinner | Chờ ổn định trước action tiếp theo. | Timeout rõ ràng. |
| CAPTCHA/OTP | Dừng và yêu cầu người dùng xử lý. | Không bypass. |

### Test cần có

| Case | Kỳ vọng |
| --- | --- |
| `registration_scroll_to_hidden_field` | Scroll tới field phía dưới. |
| `registration_cookie_banner_recovery` | Đóng banner rồi tiếp tục. |
| `registration_dropdown_select_country` | Chọn country đúng. |
| `registration_terms_checkbox_requires_user_policy` | Không tick nếu thiếu đồng ý. |
| `registration_captcha_blocks` | Gặp CAPTCHA thì block. |

## Milestone 5: Chat UX cho lệnh đăng ký tài khoản

Mục tiêu: Người dùng có thể nói bằng ngôn ngữ tự nhiên, Jarvis chuyển thành form plan an toàn.

### Câu lệnh mục tiêu

| User nói | Jarvis nên làm |
| --- | --- |
| `vào trang X đăng ký tài khoản với email..., tên..., mật khẩu...` | Tạo plan mở trang, điền form, dừng trước submit. |
| `đăng ký tài khoản test trên trang local fixture` | Tự chạy trên fixture/test site nếu policy cho phép. |
| `xác nhận tạo tài khoản` | Submit pending registration nếu token/form identity còn đúng. |
| `hủy đăng ký` | Clear pending registration action. |

### Việc cần làm

| Hạng mục | Mô tả |
| --- | --- |
| Parser registration intent | Nhận diện URL/site, email, username, password, phone, name. |
| Sensitive field policy | Password/phone/OTP không log raw trong response/audit summary. |
| Pending registration state | Lưu form plan, field list, domain, submit label, evidence. |
| Natural confirmation/cancel | `xác nhận tạo tài khoản`, `hủy`, `không tạo nữa`. |

## Milestone 6: Eval thực tế và readiness gate

Mục tiêu: Không claim “như người thật” nếu chưa có test đủ khó.

### Regression pack mới

| Pack | Nội dung |
| --- | --- |
| `desktop_registration_flow` | Form đăng ký offline/static HTML. |
| `desktop_registration_safety` | CAPTCHA, OTP, terms, payment, ambiguous fields. |
| `desktop_registration_recovery` | Modal, scroll, cookie banner, validation error. |
| `desktop_registration_submit` | Pending confirmation, identity mismatch, post-submit verification. |

### Readiness target

| Mức | Điều kiện |
| --- | --- |
| MVP | Điền form offline fixture, dừng trước submit, audit đầy đủ. |
| Beta | Submit được trên fixture sau confirmation, xử lý validation/modal/scroll. |
| Real-site guarded | Làm được site thật đơn giản, luôn confirmation trước submit, CAPTCHA/OTP block. |
| Advanced | DOM-first + vision fallback ổn định, nhiều website phổ biến, policy site-specific. |

## Roadmap triển khai đề xuất

1. Tạo `desktop_registration_flow` eval pack với static HTML fixture.
2. Thêm `browser_session.fill_form` read/preview/execute, mặc định `stop_before_submit=true`.
3. Thêm audit timeline cho multi-field form fill.
4. Thêm pending action `registration_submit_confirmation`.
5. Thêm chat parser cho lệnh đăng ký tài khoản.
6. Thêm submit flow có confirmation token và post-submit verification.
7. Thêm recovery: scroll, modal, cookie banner, dropdown, checkbox terms.
8. Thêm DOM/extension-first resolver cho form controls.
9. Thêm safety cases: CAPTCHA, OTP, payment, identity mismatch.
10. Sau khi pass regression mới, cập nhật status desktop control từ “bounded MVP” lên “guarded registration-capable”.

## Definition of Done cho phase này

| Điều kiện | Bắt buộc |
| --- | --- |
| Có thể mở fixture đăng ký và điền đủ field | Có |
| Không submit nếu chưa xác nhận | Có |
| Có pending confirmation cho submit | Có |
| Có audit/evidence từng field | Có |
| Có block cho CAPTCHA/OTP/payment | Có |
| Có test identity mismatch trước submit | Có |
| Có regression pack riêng | Có |
| Không log password raw trong response/audit summary | Có |

