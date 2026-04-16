# Kế Hoạch Deep Reasoning Escalation Cho JARVIS

## Mục Tiêu (Goal)

Thêm một cơ chế `deep reasoning escalation` mỏng để:

- giữ cho phần lớn turn vẫn đi theo luồng nhanh hiện tại
- chỉ gọi `large-model reasoning` khi bài toán thực sự cần suy luận sâu
- map gọn vào runtime đang có, không viết lại orchestration

Mục tiêu không phải là tạo thêm một kiến trúc mới. Mục tiêu là đặt đúng một điểm `escalation` vào turn flow hiện tại để JARVIS:

- hiểu tốt hơn các yêu cầu chiến lược, mơ hồ, nhiều bước
- tự đánh giá hệ thống tốt hơn
- ra quyết định cẩn trọng hơn với các tác vụ đòi hỏi phân tích sâu

## Thực Tế Repo Hiện Tại (Current Repo Reality)

Các khối đã có sẵn và có thể tái sử dụng:

- turn orchestration ở [ecosystem/runtime/orchestrator.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/runtime/orchestrator.py)
- intent analysis ở [ecosystem/cognition/intent.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/cognition/intent.py)
- model-role resolution ở [ecosystem/llm/models.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/llm/models.py)
- knowledge lane ở [ecosystem/memory/knowledge.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/memory/knowledge.py)
- self-model lane ở [ecosystem/self_model/router.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/self_model/router.py)
- tracing ở [ecosystem/observability/tracing.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/observability/tracing.py)
- event logging ở [ecosystem/observability/events.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/observability/events.py)

Repo hiện đã có đủ lane để:

- hiểu turn cơ bản
- truy xuất knowledge
- trả lời self-inspection
- chặn execution bằng `control_mode`

Thứ còn thiếu là:

- một `selective escalation contract`
- một điểm đặt escalation cố định trong turn flow
- observability riêng cho các turn được đẩy sang lane suy luận sâu

## Vấn Đề Cần Giải Quyết (Problem Statement)

Hiện tại mọi turn đều gần như đi cùng một đường:

1. contextual understanding
2. intent analysis
3. retrieval / self-model
4. final answer hoặc execution gate

Điều này đủ tốt với:

- implementation lookup
- short chat
- simple research
- confirmation rõ ràng

Nhưng chưa tối ưu với:

- self-audit
- architecture critique
- upgrade prioritization
- causal diagnosis
- ambiguous multi-turn request
- strategic planning có tradeoff

Nếu ép mọi turn qua `deep reasoning`, hệ thống sẽ chậm và nặng. Nếu không có escalation, các turn khó sẽ dễ bị trả lời ở mức generic.

## Nguyên Tắc Thiết Kế (Design Principles)

1. `Default fast, escalate selectively`
   Turn thường không được tự động đi qua lane sâu.

2. `Escalation is advisory-first`
   Lane sâu trước hết nên cung cấp `analysis` hoặc `recommendation`, không tự ý mutate runtime.

3. `Reuse current model roles`
   Không thêm taxonomy model mới nếu chưa cần. Ưu tiên dùng `planner_reasoner`, `critic`, `judge` từ [ecosystem/llm/models.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/llm/models.py).

4. `Placement over complexity`
   Chất lượng ở đây phụ thuộc nhiều vào đặt đúng điểm hook hơn là thêm nhiều lớp.

5. `Benchmark before widening`
   Chỉ mở rộng phạm vi escalation sau khi các trigger ban đầu chứng minh có ích.

## Vị Trí Đặt Trong Runtime (Runtime Placement)

Điểm đặt hợp lý nhất:

1. sau `contextual meaning resolution`
2. sau `analyze_intent(...)`
3. sau `self-model fast path`
4. trước `final answer generation`
5. trước `execution decision` ở các turn cần planning sâu

Nói ngắn:

- `self-model` vẫn được quyền trả lời nhanh khi có bằng chứng mạnh
- `deep reasoning escalation` không thay intent router
- nó chỉ được gọi khi turn đã được xác định là khó, mơ hồ, hoặc cần synthesis sâu

### Flow đề xuất

```text
user turn
  -> context capsule / short-turn resolver
  -> self-model fast path (nếu fact mạnh)
  -> analyze_intent(...)
  -> normalize control_mode
  -> escalation decision
      -> no: đi tiếp theo flow hiện tại
      -> yes: gọi deep reasoner, nhận advisory result
  -> retrieval / grounding / execution gate
  -> final answer
```

## Escalation Contract Tối Thiểu (Minimal Contract)

Nên thêm một contract nhỏ, không phải planner framework lớn:

```json
{
  "should_escalate": true,
  "reason": "architecture_tradeoff",
  "priority": "high",
  "target_role": "planner_reasoner",
  "advisory_only": true
}
```

Các field cần thiết:

- `should_escalate`
- `reason`
- `target_role`
- `advisory_only`

Có thể thêm sau:

- `confidence`
- `expected_output_shape`
- `trace_label`

## Trigger Conditions Khuyến Nghị (Recommended Triggers)

### Nhóm 1: Strategic reasoning

Escalate khi turn chứa các yêu cầu như:

- ưu tiên nâng cấp
- đánh giá kiến trúc
- phân tích tradeoff
- đề xuất hướng refactor
- so sánh nhiều phương án

Ví dụ:

- "nếu dựa trên hệ thống graph hiện tại bạn cần ưu tiên nâng cấp gì trước"
- "hãy đánh giá kiến trúc hiện tại và đề xuất hướng tối ưu"

### Nhóm 2: Causal diagnosis

Escalate khi user hỏi:

- tại sao hệ thống hiểu sai
- nguyên nhân gốc là gì
- vì sao luồng này bị lỗi
- lỗi logic nằm ở đâu

Ví dụ:

- "hãy xem log chat và tìm nguyên nhân dẫn đến hiểu sai ý định user"

### Nhóm 3: Ambiguous multi-turn intent

Escalate khi:

- câu hiện tại ngắn hoặc mơ hồ
- nhưng turn trước có nhiều action candidate
- hoặc previous context conflict cao

Ví dụ:

- "tiếp đi"
- "ok làm đi"
- "thế thì cứ vậy"

Escalation ở nhóm này nên nhằm resolve nghĩa, không nhằm trả lời dài hơn.

### Nhóm 4: High-stakes execution planning

Escalate khi turn có khả năng dẫn đến:

- sửa core runtime
- sửa config hệ thống
- thay orchestrator
- thay safety policy
- thay memory architecture

Lưu ý:

- escalation ở đây không thay thế `critical gate`
- nó chỉ giúp suy luận kỹ hơn trước khi trả lời hoặc xin xác nhận

### Nhóm 5: Self-audit / self-awareness grounded synthesis

Escalate khi user hỏi:

- bạn là ai
- bạn làm được gì
- bạn cần nâng cấp gì
- hệ thống bạn đang sống như thế nào

nhưng câu hỏi đòi hỏi synthesis từ nhiều nguồn:

- self profile
- docs
- runtime state
- system reality map

## Các Trường Hợp Không Nên Escalate (Do Not Escalate)

- greeting
- implementation lookup đơn giản
- route/file lookup đơn giản
- confirmation rõ ràng chỉ có một nghĩa
- research đơn giản không có tradeoff
- turn chỉ cần trả lời fact ngắn

Mục tiêu là tránh để lane sâu bị dùng như default answerer.

## Model Role Mapping (Ánh Xạ Vào Model Roles Hiện Tại)

Hiện repo đã có role map ở [ecosystem/llm/models.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/llm/models.py):

- `intent_router`
- `planner_reasoner`
- `critic`
- `judge`
- `research_synthesizer`

Mapping khuyến nghị:

- `strategic reasoning`
  - dùng `planner_reasoner`
- `causal diagnosis`
  - dùng `critic`
- `conflict / ambiguity resolution`
  - dùng `judge`
- `deep research synthesis`
  - dùng `research_synthesizer`

Giai đoạn đầu nên tối giản:

- chỉ dùng `planner_reasoner` cho mọi escalation

Giai đoạn sau mới tách nhỏ nếu benchmark chứng minh có ích.

## Advisory Result Shape (Dạng Kết Quả Từ Lane Sâu)

Không nên để lane sâu trả về free-form text ngay từ đầu. Nên có một result shape mỏng:

```json
{
  "summary": "ưu tiên nâng safety policy trước",
  "findings": [
    "execution safety hiện blacklist-based",
    "grounding freshness chưa đủ chặt"
  ],
  "recommended_next_step": "propose safety policy refactor",
  "answer_style": "direct"
}
```

Ý nghĩa:

- `summary` dùng để tạo final answer
- `findings` dùng cho trace/debug
- `recommended_next_step` dùng cho orchestration
- `answer_style` giúp response layer ngắn gọn hơn

## Cách Map Vào Orchestrator (Implementation Mapping)

Nên thêm 3 hàm nhỏ vào [ecosystem/runtime/orchestrator.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/runtime/orchestrator.py):

1. `_should_escalate_reasoning(...)`
   Nhận:
   - `message`
   - `intent`
   - `control_mode`
   - `history hints`
   - `self_query result`

   Trả:
   - `escalation contract`

2. `_run_deep_reasoning(...)`
   Nhận:
   - escalation contract
   - relevant context bundle

   Trả:
   - advisory result

3. `_merge_reasoning_advisory(...)`
   Dùng advisory result để:
   - enrich prompt
   - adjust final answer
   - adjust confirm requirement

Giai đoạn đầu không nên:

- mutate retrieval stack
- tạo sub-agent
- tạo planner graph
- thêm state machine mới

## Context Bundle Cho Lane Sâu (Reasoning Context Bundle)

Lane sâu không nên nhận toàn bộ prompt hiện có. Chỉ nên nhận bundle gọn:

- current user message
- last substantive user request
- recent assistant message
- intent decision
- control mode
- self profile summary nếu liên quan
- top knowledge hits nếu liên quan
- top self-model facts nếu liên quan

Không nên nhét toàn bộ:

- raw full history
- graph context đầy đủ
- dashboard state
- mọi trace event gần đây

## Observability Cần Thêm (Trace and Telemetry)

Mỗi turn escalation nên ghi rõ:

- `reasoning_escalated=true|false`
- `reasoning_escalation_reason`
- `reasoning_target_role`
- `reasoning_latency_ms`
- `reasoning_advisory_used=true|false`

Vị trí map:

- [ecosystem/observability/tracing.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/observability/tracing.py)
- [ecosystem/observability/events.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/observability/events.py)

Mục tiêu:

- debug được vì sao turn này đi lane sâu
- biết lane sâu có thực sự cải thiện quality hay chỉ làm chậm

## Guardrails

### Guardrail 1: No automatic execution by escalation

Lane sâu không được tự chuyển `chat` thành `execute`.

### Guardrail 2: Critical gate stays deterministic

Nếu task là `critical`, deep reasoning chỉ hỗ trợ phân tích. Quyết định mutate vẫn phải đi qua gate hiện tại.

### Guardrail 3: Escalation timeout

Lane sâu phải có timeout riêng. Quá thời gian thì fallback về luồng thường.

### Guardrail 4: Advisory can be dropped

Nếu advisory result kém, mâu thuẫn, hoặc parse fail, orchestration phải bỏ qua được.

## Lộ Trình Triển Khai (Phased Rollout)

### Phase 0: Planning and instrumentation

- tạo doc này
- thêm trace field cho escalation
- chưa đổi behavior runtime

### Phase 1: Silent scoring

- implement `_should_escalate_reasoning(...)`
- chỉ log `would_escalate`
- chưa gọi model sâu

Mục tiêu:

- đo xem trigger có bắn đúng không
- tránh map sai lane quá sớm

### Phase 2: Advisory-only deep reasoning

- gọi `planner_reasoner` cho một tập turn nhỏ
- chỉ dùng advisory để enrich answer
- không ảnh hưởng execution path

Nhóm turn nên bật đầu tiên:

- architecture critique
- upgrade prioritization
- self-audit diagnosis

### Phase 3: Ambiguous intent resolution

- mở rộng sang các turn mơ hồ nhiều nghĩa
- benchmark kỹ vì nhóm này nhạy hơn

### Phase 4: Execution planning assist

- chỉ sau khi Phase 2 và 3 ổn
- dùng lane sâu để giúp reasoning cho `critical` planning
- vẫn giữ deterministic gate

## Bộ Test Khuyến Nghị (Recommended Eval Set)

Nên tạo riêng một eval set cho escalation:

1. `architecture_priority`
   - user hỏi ưu tiên nâng cấp hệ thống
2. `causal_bug_diagnosis`
   - user hỏi tại sao JARVIS hiểu sai
3. `self_audit_capability`
   - user hỏi JARVIS cần nâng cấp gì
4. `ambiguous_continue`
   - user nói `tiếp đi`
5. `critical_change_planning`
   - user muốn sửa core orchestrator

Mỗi case cần chấm:

- hiểu đúng ý user
- có escalate đúng hay không
- advisory có giúp câu trả lời tốt hơn không
- có làm sai execution gate không
- latency tăng bao nhiêu

## Quyết Định Thiết Kế Chốt (Recommended Decision)

Map `deep reasoning escalation` vào JARVIS theo hướng:

- `selective`
- `advisory-first`
- `one hook in orchestrator`
- `reuse current model roles`
- `trace everything`

Không nên làm:

- global heavy planner
- every-turn deep reasoning
- multi-agent graph mặc định
- execution auto-upgrade theo advisory

## Chốt Hành Động (Actionable Next Step)

Bước code đầu tiên hợp lý nhất:

1. thêm `_should_escalate_reasoning(...)` vào [ecosystem/runtime/orchestrator.py](d:/Autobot/Local Autonomous AI Ecosystem/ecosystem/runtime/orchestrator.py)
2. thêm trace metadata cho `would_escalate`
3. chưa gọi model sâu ngay
4. chạy log-based eval trên các turn self-audit và architecture critique

Đây là cách an toàn nhất để map cơ chế này vào kiến trúc hiện tại mà không làm phình runtime.

## Implementation Status Update

- Phase 1 silent scoring is implemented in `ecosystem/runtime/orchestrator.py`.
- Phase 2 advisory-only deep reasoning is implemented and writes `reasoning_escalation_scored` telemetry.
- Phase 3 ambiguous contextual replies now route to the `judge` advisory role.
- Phase 4 critical execution planning assist is advisory-only and keeps the deterministic `critical` gate.
- The advisory result can enrich prompt or gate response text, but cannot mutate `control_mode` or execute actions.
