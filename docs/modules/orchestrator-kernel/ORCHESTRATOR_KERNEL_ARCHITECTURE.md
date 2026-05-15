# Kiến Trúc Kernel Điều Phối

## Mục đích

Tài liệu này định nghĩa kiến trúc mục tiêu cho kernel điều phối JARVIS.

Mục tiêu rất rõ ràng:

- có thể thêm module bằng cơ chế đăng ký
- kernel không cần chỉnh sửa ad hoc cho từng lane mới
- chat, skill, browser, memory và connectors đều tích hợp qua cùng một control contract

## Vai trò của kernel

Kernel là bộ điều phối gốc duy nhất.

Kernel sở hữu:

- chuẩn hóa đầu vào request
- định tuyến tool/capability contract
- vòng đời task và workflow
- kiểm tra policy
- phát health và event
- tổng hợp kết quả

Kernel không sở hữu nội bộ của module.

## Các nguyên tắc kernel không thể thương lượng

1. Kernel định tuyến theo contract, không theo import nội bộ module.
2. Các module không gọi trực tiếp lẫn nhau.
3. Trạng thái dùng chung phải có chủ sở hữu được đặt tên.
4. Mọi side effect phải quy về một `TaskResult`.
5. Mọi module phải khai báo health, capability và nhóm lỗi.
6. Kernel có thể từ chối module không đáp ứng contract.

## Bề mặt kernel

Kernel chỉ nên công bố các khái niệm chính sau:

- `TaskRequest`
- `TaskResult`
- `ModuleManifest`
- `CapabilityDescriptor`
- `ExecutionContext`
- `WorkflowRecord`
- `HealthSnapshot`

## Contract của task request

Ví dụ hình dạng tối thiểu:

```json
{
  "task_id": "string",
  "task_type": "chat.respond|lab.run|browser.click|connector.read",
  "tool": "string|null",
  "capability": "string",
  "target": "string|null",
  "parameters": {},
  "priority": "normal|high",
  "risk_class": "read_only|local_write|external_side_effect|external_write",
  "dry_run": false,
  "confirmed": false,
  "trace_id": "string",
  "session_id": "string|null",
  "workflow_id": "string|null"
}
```

`tool` la field dich cho core-skill execution. Trong giai doan chuyen doi, `capability` co the ton tai song song de adapter map sang runtime hien tai.

## Contract của task result

Ví dụ hình dạng tối thiểu:

```json
{
  "task_id": "string",
  "status": "completed|blocked|failed|awaiting_confirmation|preview",
  "detail": "string",
  "failure_category": "string|null",
  "artifacts": {},
  "evidence": {},
  "next_actions": [],
  "module_name": "string",
  "capability": "string"
}
```

## Contract của module manifest

Mỗi module phải đăng ký với kernel thông qua manifest.

Ví dụ hình dạng tối thiểu:

```json
{
  "module_name": "browser-automation",
  "module_version": "1.0",
  "enabled": true,
  "owner": "execution",
  "capabilities": [
    {
      "name": "browser_session.click_text",
      "risk_class": "external_side_effect",
      "dry_run_supported": true,
      "confirmation_required": true,
      "timeout_seconds": 120,
      "failure_categories": ["timeout", "verification_failed", "external_service"]
    }
  ],
  "health_endpoint": "browser_extension_snapshot",
  "task_types": ["browser.observe", "browser.click", "browser.fill"]
}
```

## Execution context

Kernel nên truyền cho module một execution context gọn và có giới hạn.

Ví dụ các trường:

- `trace_id`
- `session_id`
- `workflow_id`
- `task_budget`
- `runtime_mode`
- `policy_flags`
- `operator_id`

Điều này tránh việc cấp cho module quyền truy cập thô vào toàn bộ runtime.

## Thiết kế registry

Kernel nên nạp module thông qua một lớp registry.

Trách nhiệm của registry:

- nạp manifest
- kiểm tra tool/capability catalog
- phân giải handler cho một tool/capability
- từ chối module không hợp lệ
- cung cấp danh mục health va tool

Registry không được tự thực thi business logic.

## Mô hình định tuyến

Kernel định tuyến theo thứ tự:

1. chuẩn hóa request
2. áp dụng policy gate
3. phân giải capability
3a. neu dang o compatibility mode, map `tool -> capability`
4. chọn module handler
5. thực thi module
6. thu thập kết quả
7. cập nhật trạng thái lifecycle và workflow
8. phát sự kiện

Kernel không nên định tuyến theo:

- đường dẫn file
- đường dẫn import module
- chuỗi if/else tùy tiện cho từng lane

### Pilot đang hoạt động: route contract theo lane

Từ 2026-04-19, các lane chính bắt đầu được kéo về mô hình gần với contract đích:

1. Web lane:
`route_turn_surface()` chỉ quyết định turn có vào web lane hay không; `plan_web_route()` trong `ecosystem/runtime/web_route_contract.py` trả `WebRouteEnvelope`; `try_handle_navigation_turn()` chỉ dispatch theo endpoint.

2. Office lane:
`matches_office_turn()` vẫn là gate bề mặt, nhưng `plan_office_route()` trong `ecosystem/runtime/office_route_contract.py` chọn endpoint cuối như `office.email_triage`, `office.create_calendar_event`, `office.followup.draft_reply`, `office.send_email`; `try_handle_office_turn()` chỉ dispatch theo endpoint đó.

3. Desktop lane:
`route_turn_surface()` dùng `plan_desktop_route()` trong `ecosystem/domains/desktop/desktop_route_contract.py` để chuẩn hóa intent desktop thành endpoint như `desktop.browser.open_url`, `desktop.window.focus`, `desktop.input.type`, rồi vẫn giữ `DesktopActionPlan` cho execution path hiện tại.

Ví dụ endpoint web hiện có:

- `web.search.news`
- `web.read.current_page`
- `web.read.target`
- `web.interaction.perform`
- `web.workflow.run`
- `web.memory.save_destination`
- `web.memory.save_preferred_site`

Điểm quan trọng: phần handler không được tự suy diễn lại lane hoặc endpoint một lần nữa. Khi route envelope đã có `endpoint`, handler chỉ làm validation tối thiểu và thực thi.

Voi skill repo tach rieng, handler cua core nen duoc hieu la adapter boundary; core khong nen xem request `capability/parameters` hien tai la giao tiep cuoi cung.

## Mô hình health

Mọi module phải cung cấp một health snapshot gồm:

- `status`
- `available`
- `updated_at`
- `detail`
- bộ đếm tùy chọn và bằng chứng đặc thù module

Kernel tổng hợp health nhưng không diễn giải lại nội bộ module.

## Mô hình lỗi

Mỗi module phải ánh xạ lỗi nội bộ của nó vào các nhóm dùng chung như:

- `permission_denied`
- `verification_failed`
- `timeout`
- `external_service`
- `tool_unavailable`
- `sandbox_unavailable`
- `invalid_request`

Điều này là bắt buộc để retry và báo cáo ổn định.

## Quy tắc phụ thuộc bị cấm

Các quy tắc này là bắt buộc nếu repo muốn tăng trưởng kiểu plug-in thực sự:

1. `chat-interface` không được import trực tiếp `execution-lab`.
2. `browser-automation` không được import trực tiếp `memory-knowledge`.
3. `connectors` không được mutate trực tiếp trạng thái workflow.
4. `research-self-evolution` không được bỏ qua policy gate của kernel.
5. Module có thể phụ thuộc vào contract dùng chung, config và observability, nhưng không phụ thuộc ngang lẫn nhau.

## Gói dùng chung được phép dưới kernel

Các phần sau có thể tiếp tục dùng chung:

- `ecosystem/config`
- `ecosystem/observability`
- `ecosystem/contracts/*`
- các kiểu contract
- helper serialization dùng chung
- utility dùng chung an toàn cho runtime

Các khu vực này không nên trở thành nơi dồn logic module.

## Lộ trình tích hợp module mới

Cách được hỗ trợ để gắn module mới là:

1. triển khai module handler
2. viết module manifest
3. đăng ký capability trong registry
4. vượt qua kiểm tra contract
5. chạy integration test
6. kích hoạt trong kernel

Nếu một module yêu cầu chỉnh sửa kernel vượt quá phần định tuyến hoặc đăng ký, thì contract còn chưa đầy đủ.

## Ánh xạ với repo hiện tại

**Cập nhật đường dẫn (2026-04-18):** các package legacy (`ecosystem/execution`, `ecosystem/memory`, `ecosystem/registry`, …) đã gỡ; implementation nằm dưới `ecosystem/domains/*`, `ecosystem/governance_layer/*`, v.v. Chi tiết: `docs/architecture/legacy-import-compatibility.md`.

Ánh xạ hiện tại có khả năng như sau:

- gói contract dùng chung đã triển khai:
  - `ecosystem/contracts/*`
- các kernel helper module đã tách:
  - `ecosystem/runtime/kernel_router.py`
  - `ecosystem/runtime/navigation_router.py`
  - `ecosystem/runtime/web_route_contract.py`
    - planner contract riêng cho web lane
    - trả `WebRouteEnvelope` có endpoint cuối cho read/search/interaction/workflow/save
    - giữ preflight deterministic tối thiểu cho các request web machine-parseable, còn trường hợp mơ hồ dùng fast Gemma route model
  - `ecosystem/runtime/turn_handlers.py`
    - endpoint dispatcher cho web lane sau khi nhận `WebRouteEnvelope`
    - bộ điều phối phản hồi desktop/self/gate
    - bộ điều phối nhánh thực thi lab và trả lời tổng quát
    - hoàn tất turn kernel cho luồng hội tụ history/result/event
  - `ecosystem/runtime/kernel_coordination.py`
    - primitive trace/update cho reasoning escalation
    - fan-out observability cho các giai đoạn điều phối kernel
  - `ecosystem/runtime/kernel_stage_runner.py`
    - stage runner khởi động analysis/control/deep-reasoning
    - bàn giao stage bundle quay lại kernel coordination và branch handler
  - `ecosystem/runtime/kernel_prelude.py`
    - preflight cho history/turn-note/session
    - self-model routing prelude trước khi chạy stage
- khu vực kernel ứng viên:
  - `ecosystem/runtime/orchestrator.py`
  - `ecosystem/runtime/autonomy_control.py`
  - `ecosystem/runtime/task_lifecycle.py`
  - `ecosystem/runtime/workflow_engine.py`
- khu vực registry ứng viên:
  - `ecosystem/governance_layer/tool_registry/tool_contract.py`
  - `ecosystem/governance_layer/tool_registry/module_registry.py`
- khu vực execution module ứng viên:
  - `ecosystem/domains/ai_lab/module.py`
    - bề mặt `ExecutionLabModule` ổn định cho thực thi tool action
    - công bố manifest + health snapshot cho ranh giới execution-lab
    - bề mặt phân phối mục tiêu LAB được kernel và navigation handler sử dụng
  - `ecosystem/domains/desktop_control/software_tools.py`
- khu vực browser automation submodule ứng viên:
  - `ecosystem/domains/desktop_control/browser_module.py`
    - bề mặt lane browser tổng hợp cho health của extension/debug/gui broker
    - manifest browser automation chuyên biệt và runtime snapshot
    - trạng thái browser tren API/operator surface hien uu tien phu thuoc vao day
    - dependency thực thi cho browser/gui adapter hiện được chia sẻ từ module này vào `ToolActionManager`
  - `ecosystem/domains/desktop_control/browser_extension.py`
  - `ecosystem/domains/desktop_control/browser_debug.py`
  - `ecosystem/domains/desktop_control/gui_broker.py`
- khu vực chat module ứng viên:
  - `apps/api.py`
  - `apps/cli.py`
  - `ecosystem/kernel/intent/`
- khu vực memory module ứng viên:
  - `ecosystem/domains/memory/module.py`
    - `MemoryKnowledgeModule` hiện sở hữu bootstrap ranh giới memory cho history, knowledge base và navigation memory
    - thiết lập turn trong kernel có thể phụ thuộc module này mà không phải truy cập trực tiếp constructor memory
    - luồng kernel đang hoạt động hiện định tuyến lưu/đọc history, retrieval recovery và grounding qua module này
    - navigation save/read/interaction/workflow parsing hiện ủy quyền vào đây trước khi đi tới `NavigationMemory`
  - `ecosystem/domains/memory/*`
- khu vực connectors module ứng viên:
  - `ecosystem/domains/connectors/module.py`
    - `ConnectorsModule` hiện sở hữu bề mặt tổng hợp cho lane connector
    - thao tác snapshot, refresh và OAuth của Google Workspace hiện được định tuyến qua module này trước tiên
    - API và tool execution hiện dùng cùng một connector owner thay vì tạo các điểm vào manager song song
  - `ecosystem/domains/connectors/google_workspace.py`
- khu vực research-self-evolution module ứng viên:
  - `ecosystem/evolution/module.py`
    - `ResearchSelfEvolutionModule` hiện sở hữu bề mặt lane tổng hợp cho research, self-audit, self-upgrade và autonomy-cycle handoff
    - `AutonomyRunController` gọi vào module này thay vì inline trực tiếp lane class
    - các bề mặt đọc runtime/API có thể kiểm tra lane mà không cần truy cập vào từng manager research hoặc self-upgrade
  - `ecosystem/research/*`
  - `ecosystem/self_upgrade/*`
  - `ecosystem/intelligence/agents/*`
- khu vực control-plane module ứng viên:
  - `ecosystem/governance_layer/tool_registry/control_plane.py`
    - `ControlPlaneModule` hiện tổng hợp các bề mặt đọc governance, observability, serving, config và self-model
    - debug API/runtime hiện đọc trạng thái control-plane qua một bề mặt module dùng chung
  - `ecosystem/governance_layer/*`
  - `ecosystem/observability/*`
  - `ecosystem/intelligence/llm_serving/*`
  - `ecosystem/config/*`

## Tiêu chí hoàn tất

Kiến trúc kernel chỉ được xem là hiện thực khi:

1. có thể thêm module mới bằng manifest và handler
2. kernel không yêu cầu phân nhánh đặc thù lane ngoài định tuyến capability
3. nhóm health và failure category được dùng chung
4. workflow và task lifecycle vẫn được tập trung
5. các module không còn gọi trực tiếp lẫn nhau
# Cap nhat 2026-05-02 - routing contract runtime hien tai

Trang thai hien tai cua kernel/orchestrator:

- `ecosystem/domains/action_router/balder_v5_router.py` tao `BalderV5RoutePlan` bang Python serializer.
- `route_turn_surface()` van chon surface theo contract hien co.
- `TurnSurfaceDecision.to_metadata()` xuat `balder_route_plan`, `balder_intent_class`, `balder_capability_group`, `balder_endpoint`.
- `TurnRoutingSnapshot` luu `turn_routing.balder_route_plan`.
- `ecosystem/runtime/orchestrator.py` merge route metadata vao ket qua handler da xu ly, de response API va dashboard khong mat routing evidence khi Office/Web handler return som.

Office route test qua dashboard/API ngay 2026-05-02:

```text
email send      -> action_surface=office, capability=office.email, endpoint=email.send
drive report    -> action_surface=office, capability=office.drive, endpoint=drive.search
calendar agenda -> action_surface=office, capability=office.calendar, endpoint=calendar.read
```

Routing pass. Execution Office hien bi chan o Google Workspace connector readiness:
`Google token refresh failed with HTTP 400` cho Drive/Calendar, va email send van dung control gate confirmation cho side effect.

# Cap nhat 2026-05-02 - canonical route metadata overwrite

Orchestrator hien ghi de route metadata top-level bang `TurnSurfaceDecision.to_metadata()` thay vi `setdefault`. Ly do: Office handler co the tra ve metadata legacy nhu `routing_source=office_router`, trong khi decision thuc te da duoc chon boi Balder V5.

Contract hien tai:

- execution action van do handler quyet dinh, vi du `office_compose_document`
- route metadata top-level do action router quyet dinh
- `turn_routing` la diagnostic source day du

Smoke test dashboard/API sau restart `runtime-0bb553680c01`:

```text
email composite          -> routing_source=balder_v5_router, action=office_email_triage_draft_reply
drive/calendar composite -> routing_source=balder_v5_router, action=office_drive_calendar_meeting_prep
document compose         -> routing_source=balder_v5_router, action=office_compose_document
```

Ket qua nay xac nhan kernel dang dung Balder V5 lam canonical Office route source, con JARVIS orchestrator van giu execution, control gate va trace.

# Cap nhat 2026-05-03 - route cleanup hien tai

Trang thai route hien tai khong con dung mo ta fallback cu nua. Source of truth:

- `ecosystem/domains/action_router/reducer.py`
- `ecosystem/domains/action_router/surfaces.py`
- `ecosystem/domains/action_router/route_envelope.py`
- `ecosystem/runtime/orchestrator.py`

Quy tac hien tai:

1. `reduce_route()` la route authority duy nhat.
2. `surfaces.py` la shim thu signal roi build `TurnSurfaceDecision`.
3. `RouteEnvelope` la contract canonical xuong office/web handlers.
4. `orchestrator` khong con fallback cheo `office -> web` hoac `web -> office`.
5. Neu route can execution ma handler miss, runtime tra
   `route_dispatch_failed` thay vi roi xuong chat/reasoning.

Dieu nay co nghia:

- `secondary_surfaces` trong snapshot chi con gia tri telemetry.
- `try_handle_office_turn()` va `try_handle_navigation_turn()` phai ton trong
  envelope hop le thay vi planner lai lane.
- Route truth nam o action router, khong nam o orchestrator.

Test route hien tai da duoc gom vao:

- `tests/routing/core/`
- `tests/routing/runtime/`
- `tests/routing/contracts/`

Lenh xac nhan:

```text
python -m pytest tests/routing/core tests/routing/runtime tests/routing/contracts -q
```
