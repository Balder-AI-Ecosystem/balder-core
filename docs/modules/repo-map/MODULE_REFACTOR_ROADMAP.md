# Lộ Trình Tái Cấu Trúc Module

## Mục đích

Lộ trình này chuyển kết quả kiểm toán kiến trúc thành thứ tự triển khai nhằm giảm thiểu rủi ro phá vỡ hệ thống.

Mục tiêu là một hệ thống theo mô-đun, nơi module mới có thể được gắn vào kernel điều phối (`orchestrator`) thông qua cơ chế đăng ký, thay vì phải nối lại thủ công.

## Các module mục tiêu

1. `orchestrator-kernel`
2. `chat-interface`
3. `execution-lab`
4. `browser-automation`
5. `memory-knowledge`
6. `connectors`
7. `research-self-evolution`
8. `control-plane`

## Quy tắc refactor

1. Tách contract trước khi di chuyển các file lớn.
2. Giữ nguyên hành vi runtime trước khi cải thiện cấu trúc.
3. Giữ workflow và vòng đời task ở trạng thái tập trung.
4. Không tách module chỉ dựa trên thư mục.
5. Không cho phép thêm import ngang mới giữa các module.

## Giai đoạn 1: Đóng băng contract

Mục tiêu:

- định nghĩa contract của kernel và module trước khi di chuyển cấu trúc

Kết quả bàn giao:

- `TaskRequest` dùng chung
- `TaskResult` dùng chung
- `ModuleManifest` dùng chung
- phân loại lỗi dùng chung
- schema sức khỏe module dùng chung

Tác động chính:

- ít di chuyển code
- độ rõ ràng kiến trúc cao

## Giai đoạn 2: Làm mỏng kernel

Mục tiêu:

- giảm `ecosystem/runtime/orchestrator.py` về đúng vai trò lớp điều phối

Di chuyển ra ngoài:

- các phần đặc thù render chat
- các helper định tuyến ad hoc
- logic định hình thực thi theo từng lane

Giữ lại trong kernel:

- chuẩn hóa request
- định tuyến
- vòng đời
- policy
- cập nhật workflow

## Giai đoạn 3: Chuẩn hóa execution-lab

Mục tiêu:

- biến lane tool và LAB hiện tại thành một ranh giới module chính thức

Hạng mục chính:

- `ecosystem/execution/software_tools.py`
- các helper sandbox và LAB
- các eval runner phụ thuộc vào execution contract

Hoàn thành khi:

- kernel gọi execution qua giao diện ổn định
- execution có thể công bố năng lực thông qua manifest

Tiến độ hiện tại (2026-04-12):

- `ecosystem/execution/module.py` hiện cung cấp `ExecutionLabModule`
- luồng điều hướng kernel, desktop auto-action và thực thi LAB gọi qua bề mặt module này
- hiện có thể truy vấn manifest và health snapshot của execution-lab mà không cần truy cập trực tiếp vào `ToolActionManager`
- bước tách tiếp theo hữu ích là Giai đoạn 4: tách browser-automation thành execution submodule được đăng ký riêng

## Giai đoạn 4: Tách browser-automation khỏi execution-lab

Mục tiêu:

- giữ automation cho browser và desktop như một execution submodule chuyên biệt

Hạng mục chính:

- `browser_extension.py`
- `browser_debug.py`
- `gui_broker.py`
- `vision_inspector.py`

Hoàn thành khi:

- năng lực browser được đăng ký độc lập
- có thể truy vấn health của browser độc lập
- hành vi reconnect và watchdog được giữ bên trong module

Tiến độ hiện tại (2026-04-12):

- `ecosystem/execution/browser_module.py` hiện cung cấp `BrowserAutomationModule`
- browser extension, browser debug và GUI broker health được tổng hợp qua một bề mặt browser module
- các route snapshot API/runtime hiện đọc browser health từ module này thay vì đi qua `ToolActionManager`
- `ToolActionManager` hiện cũng tái sử dụng các dependency browser extension/debug/gui broker do module sở hữu cho phần execution
- bước tách tiếp theo hữu ích là đẩy logic định hình execution đặc thù browser ra khỏi `software_tools.py` vào chính ranh giới browser module

## Giai đoạn 5: Chuẩn hóa memory-knowledge

Mục tiêu:

- công bố retrieval và memory qua các giao diện đọc/ghi gọn, rõ ràng

Hạng mục chính:

- `knowledge.py`
- `router.py`
- `hybrid.py`
- `history.py`
- navigation và strategy memory

Hoàn thành khi:

- kernel phụ thuộc vào memory contract, không phụ thuộc hàm retrieval nội bộ
- thao tác ghi memory có quy tắc ownership

Tiến độ hiện tại (2026-04-12):

- `ecosystem/memory/module.py` hiện cung cấp `MemoryKnowledgeModule`
- luồng orchestrator đang hoạt động tạo chat history, knowledge base và navigation memory thông qua module này
- module đã cung cấp manifest và health snapshot cho ranh giới memory-knowledge
- các luồng preflight, retrieval, grounding và ghi/đọc history trong kernel đang hoạt động hiện gọi qua bề mặt module
- các luồng navigation save/read/interaction/workflow parsing và upsert delegation hiện cũng đi qua bề mặt module
- bước tách tiếp theo hữu ích là chuẩn hóa quy tắc ownership cho thao tác ghi memory, sau đó mở Giai đoạn 6 cho connectors

## Giai đoạn 6: Chuyển connectors thành module cắm-nối thực thụ

Mục tiêu:

- chuyển connectors từ dạng tích hợp đặc thù sang module điều khiển bằng manifest

Hạng mục chính:

- `ecosystem/connectors/*`
- `ecosystem/registry/tool_contract.py`
- các tool adapter dựa trên connector

Hoàn thành khi:

- thêm connector mới không cần sửa kernel kiểu ad hoc
- auth, health và cách công bố capability được chuẩn hóa

Tiến độ 2026-04-12:

- đã thêm `ecosystem/connectors/module.py` với `ConnectorsModule` là chủ sở hữu tổng hợp cho lane connector hiện tại
- `apps/api.py` hiện định tuyến connector status, refresh, OAuth bootstrap/exchange và `/tools/connectors` qua bề mặt module
- `ecosystem/execution/software_tools.py` hiện tái sử dụng `ConnectorsModule` được inject để các adapter dựa trên connector và refresh contract dùng cùng một owner
- `ecosystem/registry/tool_contract.py` hiện suy ra trạng thái sẵn sàng contract Google Workspace từ connectors module thay vì truy cập trực tiếp vào manager

Trạng thái hiện tại:

- giai đoạn 6 hiện là `in_progress`
- lane này đã có ranh giới module thực sự
- bước tách tiếp theo hữu ích là đưa các họ connector trong tương lai vào cùng mẫu aggregate/manifest thay vì thêm các đường quản lý one-off

## Giai đoạn 7: Tách research-self-evolution

Mục tiêu:

- cô lập hành vi nghiên cứu và tự nâng cấp khỏi kernel

Hạng mục chính:

- `ecosystem/research/*`
- `ecosystem/self_upgrade/*`
- `ecosystem/seaf/*`

Hoàn thành khi:

- các lần chạy autonomy được gọi qua module contract ổn định
- self-upgrade không thể vượt qua quy tắc lifecycle và policy

Tiến độ 2026-04-12:

- đã thêm `ecosystem/evolution/module.py` với `ResearchSelfEvolutionModule`
- `ecosystem/runtime/autonomy_control.py` hiện gọi các chu kỳ autonomy qua bề mặt module thay vì gọi trực tiếp lane class từ thân controller
- debug API/runtime hiện công bố lane qua `/tools/research-self-evolution`
- research, method-registry, self-audit, safe-self-upgrade và SEAF role inventory hiện có một bề mặt runtime/health tổng hợp

Trạng thái hiện tại:

- giai đoạn 7 là `completed` cho đợt audit/refactor hiện tại
- autonomy runtime hiện phụ thuộc vào một ranh giới aggregate ổn định cho lane này
- phần việc còn lại ở khu vực này là mở rộng tính năng, không phải tách ranh giới

## Giai đoạn 8: Siết chặt ranh giới control-plane

Mục tiêu:

- giữ governance, observability, self-model, serving và config là các dịch vụ control-plane dùng chung

Hoàn thành khi:

- các hệ thống này cung cấp dịch vụ dùng chung cho các module
- chúng không trở thành module business-logic ẩn

Tiến độ 2026-04-12:

- đã thêm `ecosystem/control_plane/module.py` với `ControlPlaneModule`
- governance, serving, observability, config và trạng thái self-model hiện có một bề mặt đọc tổng hợp
- debug API/runtime hiện công bố `/tools/control-plane`, và các lần đọc governance canary đi qua control-plane module

Trạng thái hiện tại:

- giai đoạn 8 là `completed` cho đợt audit/refactor hiện tại
- các dịch vụ control-plane hiện được gom nhóm như hạ tầng dùng chung thay vì các điểm đọc rải rác chỉ dành cho API
- phần việc còn lại ở đây là tăng chiều sâu control-plane và gia cố vận hành, không phải tách ranh giới module

## Các file nhiều khả năng thay đổi trước

- `ecosystem/runtime/orchestrator.py`
- `ecosystem/execution/software_tools.py`
- `ecosystem/registry/tool_contract.py`
- `apps/api.py`
- `ecosystem/memory/*`

## Các file cần thay đổi thận trọng

- `ecosystem/runtime/task_lifecycle.py`
- `ecosystem/runtime/workflow_engine.py`
- `ecosystem/runtime/autonomy_control.py`
- `ecosystem/self_upgrade/autonomy.py`

Đây là các bộ mang trạng thái trung tâm và không nên bị làm mất ổn định chỉ để dọn dẹp cấu trúc.

## Chính sách dọn dẹp tài liệu

Giữ lại:

- contract
- tiêu chuẩn
- runbook
- bản đồ thực trạng
- kế hoạch sản phẩm đang hoạt động

Xóa hoặc lưu trữ:

- ghi chú rỗng
- tài liệu lập kế hoạch trùng lặp khi vai trò đã bị thay thế hoàn toàn
- kế hoạch cũ có mã hóa lỗi hoặc ownership không rõ ràng

## Hành động tiếp theo ngay lập tức

1. coi tài liệu kernel contract là chuẩn tích hợp cho các module trong tương lai
2. dùng architecture audit như bản đồ hiện trạng cho quá trình tiến hóa của repo
3. giữ kế hoạch sản phẩm tập trung vào theo dõi milestone/tiến độ
4. ưu tiên mở rộng capability và làm cứng contract hơn là tách cấu trúc thêm, trừ khi có lane mới thật sự cần thiết
