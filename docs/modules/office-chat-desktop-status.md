# Trạng thái Office, Chat và Desktop Control

Cập nhật: 2026-04-16

## Tóm tắt

| Khu vực | Hiện trạng | Mức sẵn sàng | Ghi chú |
| --- | --- | --- | --- |
| Office assistant | MVP core đã có thêm một số flow phase 2 | Tốt | Đã có email, lịch, Drive/tóm tắt báo cáo, reminder, meeting notes, soạn nháp tài liệu, audit/evidence và regression pack. |
| Chat orchestration | Ổn định cho routing office/chat/desktop | Tốt | Office được xử lý trước chat thường; navigation và desktop control được nối sau office. |
| Desktop control | MVP ưu tiên an toàn | Tốt, nhưng còn giới hạn | Hỗ trợ thao tác GUI/browser có xác nhận, refocus/reacquire, evidence và safety block. Chưa phải trình điều khiển web tương đương người thật 100%. |

## Office Assistant

### Chức năng đã có

| Chức năng | Workflow / action | Mức rủi ro | Cần xác nhận | Trạng thái |
| --- | --- | --- | --- | --- |
| Trạng thái / health | `office_assistant.status` | read-only | Không | Sẵn sàng |
| Phân loại / tóm tắt inbox | `office_assistant.email_triage` | read-only | Không | Sẵn sàng |
| Thống kê email trong ngày | `office_assistant.email_stats_today` | read-only | Không | Sẵn sàng |
| Soạn nháp trả lời email | `office_assistant.draft_reply` | read-only | Không | Sẵn sàng |
| Preview / xác nhận gửi email | `office_assistant.send_email` | external write | Có | Sẵn sàng |
| Gửi test email | `office_assistant.send_test_email` | external write | Có | Sẵn sàng |
| Tóm tắt Drive / báo cáo | `office_assistant.drive_summary` | read-only | Không | Sẵn sàng |
| Lịch / agenda | `office_assistant.calendar_agenda` | read-only | Không | Sẵn sàng |
| Tạo sự kiện lịch | `office_assistant.create_calendar_event` | external write | Có | Sẵn sàng |
| Tạo reminder / deadline | `office_assistant.create_reminder` | local write | Có | Sẵn sàng |
| Chuẩn bị họp | `office_assistant.meeting_prep` | read-only | Không | Sẵn sàng |
| Tóm tắt biên bản họp | `office_assistant.meeting_notes_summary` | read-only | Không | Sẵn sàng |
| Soạn nháp văn bản / proposal / thông báo | `office_assistant.compose_document` | read-only | Không | Sẵn sàng |
| Daily brief | `office_assistant.daily_brief` | read-only | Không | Sẵn sàng |

### Cụm chat đang route vào Office

| Ý định người dùng | Ví dụ / hint | Kết quả |
| --- | --- | --- |
| Kiểm tra inbox / phân loại email | `kiem tra email`, `tom tat inbox`, `phan loai email` | Triage email theo category và mục cần chú ý |
| Thống kê email hôm nay | `thong ke email`, `bao nhieu email`, `email hom nay` | Số lượng, unread, important, attachment, top sender |
| Soạn nháp trả lời | `soan tra loi mail msg-1`, `draft reply` | Nháp trả lời và pending action gửi email |
| Gửi email | `gui mail den ... tieu de ... noi dung ...` | Preview trước, sau đó xác nhận/hủy |
| Xem agenda lịch | `lich hom nay`, `xem lich ngay mai` | Sự kiện sắp tới |
| Tạo sự kiện lịch | `tao lich`, `dat lich`, `schedule meeting` | Preview trước, sau đó xác nhận/hủy |
| Reminder/deadline | `nhac toi`, `reminder`, `deadline`, `han chot` | Preview trước, sau đó xác nhận/hủy |
| Chuẩn bị họp | `chuan bi hop`, `meeting prep` | Context cuộc họp và checklist |
| Tóm tắt biên bản họp | `tom tat bien ban hop`, `meeting minutes` | Summary, decisions, action items, risks |
| Soạn văn bản | `soan van ban`, `soan thong bao`, `soan proposal`, `viet tai lieu` | Artifact bản nháp có cấu trúc |
| Tóm tắt Drive/báo cáo | `tom tat bao cao`, `tai lieu`, `drive`, `document`, `file` | File liên quan, loại file, highlight |
| Hỏi chi tiết follow-up | `chi tiet`, `xem ky`, `more detail` | Chi tiết từ kết quả office trước đó |
| Trả lời follow-up | `soan tra loi nguoi do`, `reply that` | Soạn nháp trả lời dựa trên email trước đó |

### Observability / Regression

| Coverage | Trạng thái |
| --- | --- |
| Action audit trail | Có cho các workflow office |
| Context/evidence propagation | Có qua artifact và `context_pack` |
| Audit xác nhận gửi email | Có |
| Audit xác nhận tạo lịch | Có |
| Audit xác nhận tạo reminder | Có |
| Artifact meeting notes | Có |
| Artifact document draft | Có |
| Office regression pack | 14 case |

Các case hiện có trong office regression:

| Case | Workflow |
| --- | --- |
| `draft_reply` | `draft_reply` |
| `send_preview` | `send_email` |
| `confirm_send` | `send_email` |
| `email_stats_today` | `email_stats_today` |
| `drive_report_summary` | `drive_summary` |
| `calendar_agenda` | `calendar_agenda` |
| `create_calendar_event_preview` | `create_calendar_event` |
| `create_calendar_event_confirm` | `create_calendar_event` |
| `create_reminder_preview` | `create_reminder` |
| `create_reminder_confirm` | `create_reminder` |
| `meeting_notes_summary` | `meeting_notes_summary` |
| `compose_document` | `compose_document` |
| `meeting_prep` | `meeting_prep` |
| `context_evidence_propagation` | `send_email` |

### Phần Office còn thiếu / nên cải thiện

| Ưu tiên | Khoảng trống | Bước tiếp theo đề xuất |
| --- | --- | --- |
| P1 | Rewrite/proofread/tone cho văn bản có sẵn | Thêm `office_assistant.rewrite_document`, read-only, có draft artifact và test. |
| P1 | Privacy/data classification cho nội dung office | Thêm bộ phân loại dữ liệu nhạy cảm deterministic trước khi mở RAG/memory sâu. |
| P2 | Tạo/export Google Docs thật | Chỉ thêm write flow sau khi có confirmation và privacy gate. |
| P2 | Phân tích spreadsheet/Excel | Làm local CSV/table summarizer trước khi mở Google Sheets write action. |
| P2 | Office memory/RAG foundation | Lưu preference/cách làm việc sau khi boundary dữ liệu riêng tư rõ ràng. |
| P3 | Project management Slack/Trello/Asana | Nên chờ channel-gateway hardening. |
| P3 | Web sourcing/SWOT trong office flow | Nên tách riêng hoặc đợi policy attribution nguồn chặt hơn. |

## Chat Module / Orchestration

### Hành vi đã có

| Hành vi | Trạng thái | Ghi chú |
| --- | --- | --- |
| Office short-circuit routing | Sẵn sàng | Request office được xử lý trước chat thường. |
| Xác nhận pending action | Sẵn sàng | Hỗ trợ gửi email, tạo lịch, reminder và desktop confirmation. |
| Hủy pending action | Sẵn sàng | Hỗ trợ hủy pending office và desktop. |
| Follow-up từ kết quả office trước | Sẵn sàng | Hỗ trợ hỏi chi tiết và soạn trả lời từ email trước. |
| Fallback chat thường | Sẵn sàng | Message không thuộc office/desktop đi tiếp pipeline chat bình thường. |
| Self-model / query codebase | Sẵn sàng | Có đường self-query trong orchestrator. |
| Navigation memory route | Sẵn sàng | Navigation memory được thử trước desktop execution. |
| Desktop action routing | Sẵn sàng | Desktop plan được tạo sau office/navigation. |
| Grounding contract metadata | Sẵn sàng | Finalization lưu grounding/confidence metadata. |

### Safety / Routing của Chat

| Khu vực | Hành vi hiện tại |
| --- | --- |
| Message chỉ mang nghĩa xác nhận | Dùng để xác nhận pending office/desktop, không tự biến thành execution tùy tiện. |
| Benchmark message | Office handler bỏ qua `BENCHMARK_MODE:`. |
| Email stats vs triage | Request có từ phân loại sẽ route vào triage thay vì stats. |
| Identity của pending desktop action | Pending desktop confirmation có metadata và confirmation token. |
| Lưu memory/history | User và assistant turns được lưu kèm action metadata. |

### Phần Chat còn thiếu / nên cải thiện

| Ưu tiên | Khoảng trống | Bước tiếp theo đề xuất |
| --- | --- | --- |
| P1 | Test xung đột intent cho các cụm office gần nghĩa | Thêm regression cho `email stats` vs `triage`, `document` vs `drive summary`, `meeting prep` vs `meeting notes`. |
| P1 | Schema delivery chung cho channel | Chuẩn hóa metadata giao nhận cho Telegram/Zalo/chat. |
| P2 | Parser tiếng Việt tự nhiên hơn | Thêm biến thể có dấu/encoding cho compose, reminder, calendar creation. |
| P2 | Multi-turn office context tốt hơn | Cho document composer dùng meeting notes/report summary trước đó làm evidence mặc định. |
| P3 | Dashboard/live monitoring | Đang hoãn theo định hướng hiện tại. |

## Desktop Control

### Chức năng đã có

| Chức năng | Adapter / action | Trạng thái | Ghi chú |
| --- | --- | --- | --- |
| Preview mở local path | `gui.open_path` | Sẵn sàng | Preview kiểm tra path trước khi mở. |
| Launch process | `gui.launch_process` | Sẵn sàng | Có policy control. |
| List windows | `gui.list_windows` | Sẵn sàng | Dùng để định vị foreground/browser window. |
| Activate/focus window | `gui.activate_window` | Sẵn sàng | Có verify target match. |
| Send keys/type text | `gui.send_keys`, `browser_session.type_text` | Sẵn sàng | Có refocus recovery. |
| Click theo tọa độ | `gui.click_point` | Sẵn sàng | Có thể yêu cầu target match; có refocus recovery. |
| Chụp màn hình | `gui.capture_screen` | Sẵn sàng | Dùng cho evidence và visual inspection. |
| OCR ảnh/screenshot | `gui.ocr_image` | Sẵn sàng | Dùng Windows OCR nếu có. |
| Quan sát browser page | `browser_session.observe_page` | Sẵn sàng | Ưu tiên extension/CDP; fallback GUI screenshot/OCR. |
| Click text nhìn thấy trên browser | `browser_session.click_text` | Sẵn sàng | Dùng extension/CDP/vision fallback và target reacquire. |
| Fill field nhìn thấy trên browser | `browser_session.fill_field` | Sẵn sàng | Dùng semantic label, value và target reacquire. |
| Open URL/fetch | `web_browser.open_url`, `web_browser.fetch` | Sẵn sàng | Dùng bởi browser adapter và desktop route. |

### Safety / Control của Desktop

| Cơ chế an toàn | Trạng thái | Ghi chú |
| --- | --- | --- |
| Policy approval gate | Có | Tool action cần approval/confirmation tùy risk. |
| Dry-run preview | Có | Hỗ trợ trong tool request flow. |
| Pending desktop confirmation | Có | Lưu dưới dạng `desktop_tool_confirmation`. |
| Confirmation token | Có | Dùng khi chạy pending action đã xác nhận. |
| Refocus recovery | Có | Có test cho typing và coordinate click. |
| Target reacquire | Có | Có test cho text click và field fill. |
| Block target mơ hồ | Có | Block thay vì đoán. |
| Block target không thấy | Có | Retry một lần rồi block. |
| Block desktop session detached | Có | Phát hiện không có visible window/session attachment. |
| Evidence capture | Có | Gắn screenshot, OCR, active window và action evidence. |
| Audit trail | Có | Tool action ghi audit record. |

### Desktop Regression Pack

Các case hiện có trong desktop control regression:

| Case | Workflow | Kỳ vọng |
| --- | --- | --- |
| `open_path_preview` | `gui.open_path` | Trả preview cho path tồn tại |
| `focus_window` | `gui.activate_window` | Activate và verify đúng target window |
| `type_refocus` | `gui.send_keys` | Tự phục hồi khi active window sai |
| `click_refocus` | `gui.click_point` | Refocus rồi click |
| `click_text_reacquire` | `browser_session.click_text` | Reacquire text target nhìn thấy |
| `fill_field_reacquire` | `browser_session.fill_field` | Reacquire input field rồi type |
| `ambiguous_target_block` | `browser_session.click_text` | Block target mơ hồ |
| `target_not_visible_block` | `browser_session.click_text` | Block khi không thấy target |
| `desktop_session_detached_block` | `browser_session.observe_page` | Block khi desktop session detached |

### Giới hạn của Desktop

| Giới hạn | Ảnh hưởng |
| --- | --- |
| Chưa tương đương người thật khi duyệt web | Đã làm được các flow GUI/browser có giới hạn, nhưng chưa đáng tin cho mọi website phức tạp nếu thiếu planning, state tracking và recovery sâu hơn. |
| Visual grounding phụ thuộc bridge/OCR/vision | Nếu extension/CDP/OCR không khả dụng, action có thể block an toàn. |
| Multi-step web workflow chưa là first-class plan | Mạnh nhất ở các bước đơn: observe/click/fill/type/open. |
| Chưa cần dashboard | Ops visibility hiện qua audit/eval report, không phải live UI. |

### Phần Desktop còn thiếu / nên cải thiện

| Ưu tiên | Khoảng trống | Bước tiếp theo đề xuất |
| --- | --- | --- |
| P1 | Plan/eval cho browser workflow nhiều bước | Thêm regression cho form kiểu login, search result click và post-action verification. |
| P1 | Surfacing `identity_mismatch` rõ hơn | Giữ `identity_mismatch` hiển thị trong audit/ops regression summary. |
| P2 | Hardening DOM/extension bridge | Ưu tiên DOM action deterministic nếu có, fallback vision/OCR. |
| P2 | Fixture web thực tế hơn | Thêm static HTML fixtures cho form, modal, duplicate buttons và dynamic content. |
| P3 | Live dashboard | Tạm hoãn. |

## Thứ tự đề xuất tiếp theo

1. Thêm workflow `rewrite/proofread/tone` cho office vì nối trực tiếp sau document composer và vẫn read-only.
2. Thêm privacy/data classification cho office vì nó nên gate document export, RAG và memory.
3. Mở rộng chat regression cho các cụm office dễ nhầm route.
4. Thêm desktop multi-step browser workflow regression trước khi nâng đánh giá tương tác web như người thật.
5. Sau các bước trên mới cân nhắc Google Docs write/export hoặc office RAG foundation.

## Test đã xác minh gần nhất trong phiên này

| Bộ test | Kết quả |
| --- | --- |
| Office module + office turns + office flow regression | `33 passed` |
| Product readiness + runtime API + office chat bridge + office flow regression | `115 passed, 2 warnings, 10 subtests passed` |
