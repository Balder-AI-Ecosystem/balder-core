# Kịch bản Kiểm thử JAVIS qua Dashboard (Từ Dễ đến Khó)

Kịch bản này được thiết kế để kiểm tra toàn diện các luồng điều phối (router) và các tính năng cốt lõi của JAVIS trực tiếp trên giao diện Dashboard. Các bài test được sắp xếp theo mức độ phức tạp tăng dần, từ việc chat đơn giản cho đến việc kích hoạt các vòng lặp tự hành siêu việt của hệ thống.

---

## 🟢 Cấp độ 1: Tương tác cơ bản (Basic Interactions)

### 1. Luồng Chat thông thường (Fast Responder)
- **Mục tiêu:** Kiểm tra khả năng phản hồi tức thì của hệ thống mà không gọi các model "reasoning" nặng nề.
- **Input trên UI:** *"Chào Javis, hôm nay bạn đã sẵn sàng làm việc chưa?"*
- **Kỳ vọng Routing:** `mode: chat`, `intent: general_chat`, `complexity: low`, gọi model: `fast`.
- **Kết quả hiển thị UI:** Javis phản hồi tức thì, ngắn gọn, tự nhiên. Không có dấu hiệu hệ thống kích hoạt tool tra cứu.

### 2. Ép buộc luồng & Tác vụ File (Forced Mode & Workspace Action)
- **Mục tiêu:** Kiểm tra khả năng hiểu tiền tố ép buộc (forced mode) và thực thi hành động trong hệ thống workspace.
- **Input trên UI:** *"execute: Hãy tạo cho tôi một file tên là `hello_world.md` với nội dung chào mừng trong thư mục gốc."*
- **Kỳ vọng Routing:** Bắt được prefix `execute:`, hệ thống ép `mode: execute`, `intent: workspace_action`, `needs_execution: true`.
- **Kết quả hiển thị UI:** Hệ thống phản hồi đã khởi tạo file thành công trong workspace. (Có thể dùng lệnh "Mở file" ở turn sau để xác minh hệ thống có file này thật).

### 3. Cập nhật thông tin thực tế (Live Web Research)
- **Mục tiêu:** Kiểm tra việc phát hiện các câu hỏi mang tính thời sự, tự động chuyển sang luồng tra cứu mạng.
- **Input trên UI:** *"Hôm nay có tin tức gì mới về các AI framework mã nguồn mở không?"*
- **Kỳ vọng Routing:** Nhận diện từ khóa thời gian "hôm nay/tin tức", định tuyến `mode: research`, `intent: search_ai_news_today`, sử dụng model `reasoning`.
- **Kết quả hiển thị UI:** Giao diện hiển thị trạng thái chuyển sang Web Research. Phản hồi cuối cùng kèm theo trích dẫn nguồn (grounding contract) trực tiếp từ các trang web đọc được.

---

## 🟡 Cấp độ 2: Tự nhận thức và Chẩn đoán (Self-Awareness)

### 4. Tự nhận thức kiến trúc (Self-Model Query)
- **Mục tiêu:** Chứng minh JAVIS đã tự lập chỉ mục (index) và hiểu kiến trúc mã nguồn của chính mình.
- **Input trên UI:** *"Module IntentRouter nằm ở đâu? File cấu hình router chính xác nằm ở đường dẫn nào và xử lý bao nhiêu mode?"*
- **Kỳ vọng Routing:** `mode: research` hoặc `plan`, `intent: architecture_planning` hoặc `knowledge_lookup`, `needs_knowledge: true`.
- **Kết quả hiển thị UI:** Javis gọi vào `SelfQueryRouter`, trả về chính xác đường dẫn (ví dụ: `ecosystem/kernel/intent/routing.py`) và liệt kê số lượng mode hợp lệ mà không cần mở trình duyệt tìm web.

### 5. Chẩn đoán sự cố (Causal Analysis & Diagnosis)
- **Mục tiêu:** Đánh giá khả năng tự chẩn đoán trạng thái (Self-Audit) dựa trên logs nội bộ.
- **Input trên UI:** *"Hệ thống dường như đang định tuyến sai một số câu hỏi. Hãy tự chẩn đoán nguyên nhân và xem có sự cố nào gần đây trong Failure Registry không."*
- **Kỳ vọng Routing:** Phân loại `mode: causal` hoặc `research`, `intent: causal_analysis`, `complexity: high`.
- **Kết quả hiển thị UI:** Javis kích hoạt chức năng Self-Audit, phân tích các tệp như `incidents.jsonl` hoặc `failure_registry.json` và trả về báo cáo chẩn đoán sự cố cho người dùng, thay vì chỉ xin lỗi suông.

---

## 🔴 Cấp độ 3: Tự hành và Tiến hóa (Autonomy & Evolution)

### 6. Vòng lặp Phòng thí nghiệm (Multi-Agent Lab Loop)
- **Mục tiêu:** Chứng minh sự phối hợp độc lập của 6 tác tử (Scientist, Critic, Coder, Reviewer, Judge, FailureAnalyzer) để giải quyết một bài toán.
- **Input trên UI:** *"execute: Khởi động một Multi-Agent Lab Loop để tìm và tối ưu hóa logic trong module knowledge retrieval. Hãy sinh ra giả thuyết, viết code và thử nghiệm trong sandbox."*
- **Kỳ vọng Routing:** Điều hướng toàn bộ yêu cầu tới Lab Domain.
- **Kết quả hiển thị UI:** Javis tường thuật lại (hoặc cập nhật stream) diễn biến của vòng lặp:
  - `ScientistAgent` lập giả thuyết
  - `CriticAgent` phản biện
  - `CoderAgent` viết code
  - `CodeReviewer` kiểm tra
  - Chạy thử trong Sandbox
  - `JudgeAgent` chấm điểm
  Quá trình dừng lại khi có kết quả thử nghiệm thành công (hoặc thất bại 3 lần liên tiếp).

### 7. Quy trình tự sửa mã nguồn (Self-Upgrade Pipeline)
- **Mục tiêu:** Thể hiện tính năng độc nhất vô nhị của JAVIS - Pipeline nâng cấp code an toàn (Safe Self-Upgrade).
- **Input trên UI:** *"Tiến hành quy trình self-upgrade: Tôi muốn sửa lại câu thông báo lỗi của router cho thân thiện hơn. Hãy tạo snapshot, viết logic mới trên candidate workspace, test so sánh với baseline và tự động promote nếu an toàn."*
- **Kỳ vọng Routing:** Nhận diện được từ khóa tiến hóa, ép `mode: research`, `intent: internal_evolution`, độ phức tạp `high`.
- **Kết quả hiển thị UI:** Javis hiển thị chi tiết tiến trình 7 bước cực kỳ phức tạp:
  1. Phát hiện kịch bản (scenario detected)
  2. Tạo 3 workspaces (snapshot, baseline, candidate)
  3. LLM planning + Review
  4. Áp dụng thay đổi vào candidate
  5. Chạy test song song Baseline vs Candidate
  6. Decision qua Promotion Gate
  7. Promote (cập nhật file thật) hoặc Rollback an toàn nếu lỗi.

### 8. Vòng lặp Tự hành toàn diện (Autonomy Cycle End-to-End)
- **Mục tiêu:** Kích hoạt hệ thống tự hoạt động ngầm (background) không cần operator.
- **Input trên UI:** *"execute: Hãy trigger một Autonomy Cycle ngay bây giờ và báo cáo chi tiết từng phase cho tôi."*
- **Kỳ vọng Routing:** Route thẳng tới `AutonomyRunController` và bỏ qua các module hội thoại thông thường.
- **Kết quả hiển thị UI:** Javis in ra lần lượt 5 phase của vòng lặp:
  1. `runtime_compute`: Kiểm tra sức khỏe, heartbeat, preflight.
  2. `research_intake`: Xử lý hàng đợi.
  3. `self_audit`: Phát hiện Drift và Failure.
  4. `upgrade_or_research`: Quyết định tự nâng cấp hay đi thu thập thêm kiến thức.
  5. `finalize_state`: Đóng gói.
  Phản hồi cuối cùng hiển thị nội dung của `autonomy_state.json` và trạng thái Watchdog đang xanh (healthy).

# Cap nhat kiem thu dashboard 2026-05-02 - Office route

Runtime duoc goi tai:

- Dashboard: `http://127.0.0.1:8002/dashboard`
- Health: `http://127.0.0.1:8002/health`
- Chat API: `POST http://127.0.0.1:8002/chat`

Ket qua kiem thu route Office sau khi gan Balder V5 route plan:

| Input | Expected route | Actual route | Balder plan | Ket qua thuc thi |
| --- | --- | --- | --- | --- |
| `gui email den client@example.com tieu de demo route office` | Office email send | `action_surface=office`, `handler_family=office_email`, `routing_source=office_router` | `PERFORM_ACTION / office.email / email.send` | Pass route; control gate yeu cau xac nhan vi co side effect |
| `phan tich bao cao q2 tren drive giup toi` | Office drive | `action_surface=office`, `handler_family=office_assistant`, `routing_source=office_router` | `PERFORM_ACTION / office.drive / drive.search` | Pass route; Google token refresh HTTP 400 |
| `xem lich hop hom nay cua toi` | Office calendar | `action_surface=office`, `handler_family=office_assistant`, `routing_source=office_router` | `PERFORM_ACTION / office.calendar / calendar.read` | Pass route; Google token refresh HTTP 400 |

Ket luan: dashboard/API hien xac nhan router Office da dung surface va Balder capability/endpoint. Cac loi Drive/Calendar la loi connector token, can refresh OAuth Google Workspace truoc khi danh gia execution.

Ghi chu test regression: `tests/routing/runtime/test_office_turns.py` hien con mot nhom fail o handler composite Office noi bo, trong do mot so prompt phuc hop bi dispatch thanh `office_email_triage` hoac `office_email_stats_today` thay vi action composite mong doi. Day la gap handler Office, khong phai gap `route_turn_surface`.

# Cap nhat kiem thu dashboard 2026-05-02 - sau refactor Balder canonical

Runtime test:

- Health: `status=ok`
- Build: `runtime-0bb553680c01`
- API PID: `46740`
- Dashboard: `GET /dashboard` tra `200`

Ket qua smoke test `POST /chat`:

| Case | Actual action | Routing source | Balder plan | Handler status | Ket qua |
| --- | --- | --- | --- | --- | --- |
| `doc inbox hom nay... soan mot email tra loi...` | `office_email_triage_draft_reply` | `balder_v5_router` | `office.email / office.composite.email_triage_draft_reply` | `handled` | route pass; Gmail token refresh refused |
| `tom tat cac file Drive... xem lich ngay mai... chuan bi brief...` | `office_drive_calendar_meeting_prep` | `balder_v5_router` | `office.workflow / office.composite.drive_calendar_meeting_prep` | `handled` | route pass; Drive/Calendar token refresh refused |
| `viet giup toi mot tai lieu Word hoac Google Docs...` | `office_compose_document` | `balder_v5_router` | `office.document / office.compose_document` | `handled` | route pass; draft generated |

Regression test update:

```text
88 passed
```

Covered files:

- `tests/routing/runtime/test_office_turns.py`
- `tests/routing/contracts/test_office_route_contract.py`
- `tests/routing/core/test_balder_v5_router_mapping.py`
- `tests/routing/core/test_action_surface_router.py`
- `tests/routing/runtime/test_turn_routing_snapshot.py`
- route/web/semantic/router self-repair tests

Trang thai moi: gap composite Office da duoc fix. Loi runtime con lai la Google Workspace connector/OAuth, khong phai route.
