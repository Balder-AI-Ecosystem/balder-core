# Tiêu Chuẩn Quan Sát Hệ Thống

## Mục tiêu

Khả năng quan sát phải cho phép tái dựng chính xác những gì runtime đã thực sự thực hiện qua các vòng core turn, retrieval, research, autonomy, self-audit và eval loop.

## Nguồn observability chuẩn

- Sự kiện có cấu trúc trong `runtime/logs/events.jsonl`
- Trạng thái runtime trong `runtime/state/*.json`
- Báo cáo dễ đọc cho con người trong `runtime/outputs/*.md`
- Metadata trace được phát ra qua `ecosystem/observability/tracing.py`

Tài liệu và các bề mặt UI là bên tiêu thụ telemetry, không phải nguồn telemetry.

## Các loại sự kiện

- `progress`
  - thay đổi giai đoạn, checkpoint và các bước workflow chính
- `error`
  - lỗi runtime và trạng thái suy giảm
- `turn_completed`
  - tóm tắt request/turn đã hoàn tất
- `reasoning_escalation_scored`
  - quyết định nâng cấp deep-reasoning và kết quả advisory
- `benchmark_started`
  - job kiểm định hoặc benchmark chạy dài

## Phân loại bước chuẩn

Core và knowledge:

- `ANALYSIS`
- `RECOVERY`
- `REASONING`

Các trường telemetry cho deep reasoning:

- `reasoning_would_escalate`
- `reasoning_escalation_reason`
- `reasoning_target_role`
- `reasoning_latency_ms`
- `reasoning_advisory_used`
- `reasoning_model`
- `reasoning_error`
- `turn_note_last_mode`
- `turn_note_open_loop`

Autonomy và self-upgrade:

- `RUNTIME_COMPUTE_PROFILE`
- `RUNTIME_PREFLIGHT`
- `WATCHDOG_ALERT`
- `LAB_RUNTIME_STATUS`
- `SELF_AUDIT`
- `AUTONOMY_SELF_UPGRADE`
- `AUTONOMY_RESEARCH_MODE`
- `SELF_UPGRADE_START`

Research và tiếp nhận phương pháp:

- `METHOD_REGISTRY`
- `RESEARCH_PULSE`

Evaluation và governance:

- `SELF_UPGRADE_TEST`
- `SELF_UPGRADE_COMPARE`
- `SELF_UPGRADE_PROMOTION`
- `EVALUATION`
- `EVAL_GOVERNANCE`

Nếu một bước mới trở thành chuẩn, bước đó phải được phát ra trong code runtime và được ghi tài liệu tại đây.

## Ánh xạ lane

- `core`
  - điều phối turn và reasoning
- `knowledge`
  - retrieval, rerank, grounding
- `research`
  - intake, pulse và world-brain promotion
- `autonomy`
  - scheduler, preflight, watchdog, self-audit, thay đổi chế độ self-upgrade
- `evaluation`
  - gating, compare, benchmark, governance
- `system`
  - lane dự phòng cho các sự kiện runtime chưa phân loại

## Các góc nhìn vận hành bắt buộc

Mọi bên tiêu thụ observability phải có thể khôi phục tối thiểu:

- sức khỏe dịch vụ runtime
- trạng thái preflight và watchdog
- chế độ autonomy và phần việc trì hoãn
- sức khỏe intake của research/source
- các sự kiện lỗi gần đây
- báo cáo vận hành ngày/tuần mới nhất
- trạng thái canary và eval gate
- định danh trace và span cho các luồng có thể replay

## Quy tắc nút thắt cổ chai

Một nút thắt vận hành tồn tại khi một hoặc nhiều điều kiện sau là đúng:

- mutation lab có khả năng ghi không khả dụng
- runtime preflight ở trạng thái `blocked` hoặc `degraded`
- runtime watchdog ở trạng thái `blocked` hoặc `degraded`
- dịch vụ runtime không khỏe mạnh
- capability matrix bị suy giảm
- bằng chứng soak gần đây bị thiếu hoặc suy giảm
- quan sát canary vẫn còn đang hoạt động
- intake nguồn knowledge có lỗi gần đây
- các bản ghi event log gần đây có chứa `error`

## Quy tắc bên tiêu thụ

- Live API là bề mặt observability được hỗ trợ.
- `ecosystem/runtime/ops_reporter.py` là bộ sinh báo cáo chuẩn.
- Test và eval có thể đọc trực tiếp các telemetry artifact.
- `/dashboard` là bên tiêu thụ observability theo thời gian thực và phải giữ vai trò trình đọc mỏng từ cùng các nguồn nêu trên.
- `/chat` có thể tạo telemetry mới vì nó chạy turn orchestrator, nhưng bản thân nó không phải là nguồn telemetry.

## Quy tắc vệ sinh

- Bỏ qua `__pycache__/`, `.pyc` và `runtime/tmp/`.
- Không suy luận capability từ docs, nhãn hoặc nội dung UI.
- Khi thiếu file trạng thái, hệ thống phải suy giảm một cách graceful.
- Các đường dẫn tạm từ `runtime/tmp/` không được trở thành dependency telemetry ổn định.
