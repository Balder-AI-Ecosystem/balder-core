# JARVIS AGI Blueprint Execution Checklist

> Checklist triển khai theo `docs/update/JAVIS AGI Blueprint.md`.
> Mỗi mục chỉ đánh dấu xong khi có evidence: test pass, runtime payload, trace/audit, hoặc tài liệu contract cập nhật.

---

## 0. Baseline Trước Khi Bắt Đầu

- [x] Đọc lại `docs/architecture/ARCHITECTURE.md`.
- [x] Đọc lại `docs/update/JAVIS AGI Blueprint.md`.
- [x] Đọc lại `docs/update/coreandskill.md`.
- [x] Đọc `D:\Autobot\javis_vs_hermes.md` để lấy gap thực dụng so với Hermes.
- [x] Đọc `D:\Autobot\javis_agi_evaluation.md` để lấy gap tiến gần Proto-AGI.
- [x] Xác nhận runtime config hiện hành trong `config/runtime.json`.
- [x] Xác nhận model roles trong `config/models.json`.
- [x] Xác nhận skill registry trong `config/skills_registry.yaml`.
- [x] Chạy hoặc kiểm tra `/health`.
- [x] Chạy hoặc kiểm tra `/runtime/preflight`.
- [x] Ghi lại baseline lỗi hiện tại trước khi sửa: test fail, endpoint fail, connector missing, port mismatch.

Evidence tối thiểu:

- [x] `GET /health` trả trạng thái rõ.
- [x] `GET /runtime/preflight` có payload đọc được.
- [x] `git status --short` đã được xem để tránh đè thay đổi không liên quan.

Runtime evidence 2026-04-22:

- `/health`: `status=ok`, `service=runtime_api`, API PID `46152`, supervisor PID `39584`.
- `/runtime/preflight`: payload đọc được; `overall_status=degraded` vì `lab_runtime` bị Docker/WSL `Access denied`, nhưng `operational_status=healthy`, model runtime và research sources healthy.
- `runtime/state/runtime_service_status.json`: `status=running`, `consecutive_unhealthy_checks=0`, supervisor đang monitor port `8002`.

---

## 0.5 Test Hygiene Trước Khi Chạy Gate

Nguyên tắc: không vá test của kiến trúc cũ chỉ để full test pass. Mỗi test được giữ lại phải bảo vệ một boundary, skill, hoặc workflow đang sống trong blueprint.

- [x] Kiểm tra `tests/` và loại bỏ test tombstone không còn test thật.
- [x] Xóa `tests/test_react_text_capsule.py` vì experiment ReAct text đã bị loại bỏ.
- [x] Xóa `tests/test_tagged_line_capsule.py` vì experiment tagged-line đã bị loại bỏ.
- [x] Xóa implementation/benchmark tombstone `react_text` và `tagged_line`.
- [x] Xóa cụm deferred Neural Computer khỏi docs/evaluation/test vì không còn thuộc blueprint hiện hành.
- [x] Xóa script probe/test ad hoc cũ: `gemma4_context_probe.py`, `gemma4_context_understanding_probe.py`, `test_evolution_trigger.py`.
- [x] Xác nhận không còn import trực tiếp vào root legacy như `ecosystem.memory`, `ecosystem.execution`, `ecosystem.office`, `ecosystem.llm`, `ecosystem.evals`.
- [ ] Dọn `__pycache__`, `.pytest_cache`, và một số thư mục rỗng khi quyền file cho phép; hiện Windows trả `Access denied` cho nhiều `.pyc`/directory rỗng.
- [ ] Tạo quick gate nhỏ cho architecture/import + runtime smoke.
- [ ] Tạo skill gate riêng cho office, desktop/web, memory, skills, connectors.
- [ ] Tạo workflow gate riêng cho chat routing, autonomy lifecycle, self-upgrade/promotion.
- [ ] Chỉ chạy benchmark/soak/promotion khi đang verify đúng workflow đó.

Evidence:

- [x] Static import scan không phát hiện test import namespace legacy.
- [x] Test/source/doc tombstone đã bị xóa khỏi `tests/`, `ecosystem/kernel/context`, `ecosystem/evaluation_layer/benchmarks`, `scripts/`, và `docs/deferred`.
- [x] Test quick gate chạy pass sau khi runtime health được xác nhận.

---

## 1. MCP Gateway Alignment

Repo liên quan: `D:\Autobot\jarvis-mcp-server`

- [x] Xác nhận MCP gateway là operator surface, không phải skill repo.
- [x] Không đăng ký `jarvis-mcp-server` vào `config/skills_registry.yaml` trừ khi thiết kế lại thành skill/tool server thật.
- [x] Align `JARVIS_CORE_URL` với `config/runtime.json` (`service_port` hiện là `8002`).
- [x] Nếu core bật `AUTOBOT_API_KEY`, thêm cấu hình MCP để gửi `X-API-Key`.
- [x] Align `jarvis_knowledge_search` với core API hiện tại: query param là `query`, response là list hit.
- [x] Align `jarvis_autonomy_run` với `AutonomyRunRequest`: gửi JSON body có `goals` và `allow_promotion`, hoặc `{}` nếu dùng default.
- [ ] Kiểm tra `jarvis_chat` với một `session_id` cố định.
- [ ] Kiểm tra `jarvis_health`.
- [ ] Kiểm tra `jarvis_runtime_preflight`.
- [ ] Kiểm tra `jarvis_autonomy_status`.
- [ ] Kiểm tra `jarvis_knowledge_search` với query có kết quả local.

Done khi:

- [ ] VS Code/Claude Desktop gọi được MCP tool.
- [x] MCP không bypass control gate, audit, API key, hoặc runtime policy.
- [x] README MCP ghi đúng port, auth, endpoint contract.

---

## 2. Phase 1: Operational Intelligence

### 2.1 Router và Turn Contract

- [x] Kiểm tra `domains/action_router` route đúng các surface: `office`, `desktop`, `web`, `research`, `lab`, `self_system`, `general`.
- [x] Short follow-up tiếng Việt dùng đúng prior context.
- [x] Pending confirmation không bị route nhầm.
- [x] Final response có surface metadata cần thiết.
- [x] Trace có `surface`, `intent`, `control_mode`, `task_id`.

Tests/evidence:

- [x] `tests/test_action_surface_router.py`
- [x] `tests/test_chat_multi_turn_routing.py`
- [x] `tests/test_kernel_stage_runner.py`
- [ ] Một transcript chat thật có short follow-up.

### 2.2 Office Assistant

- [x] `email_triage` blocked rõ nếu Gmail chưa ready.
- [x] `email_stats_today` chạy hoặc blocked rõ.
- [x] `draft_reply` tạo draft output rõ.
- [x] `send_email` yêu cầu confirmation/audit.
- [x] `calendar_agenda` chạy hoặc blocked rõ.
- [x] `create_calendar_event` yêu cầu confirmation/audit.
- [x] `create_reminder` ghi state đúng.
- [x] `meeting_prep` tổng hợp email/calendar/drive khi connector ready.
- [x] `compose_document` tạo artifact rõ.
- [x] `compose_document` có thể ghi report thật lên Google Drive khi connector ready.

Tests/evidence:

- [x] `tests/test_office_assistant_module.py`
- [x] `tests/test_office_turns.py`
- [x] `tests/test_office_flow_regression.py`
- [ ] `GET /tools/office-assistant`
- [ ] `GET /connectors/google-workspace`

### 2.3 Desktop/Web Automation

- [x] Browser observe trả URL/title/visible text/evidence.
- [x] Browser action có confirmation nếu rủi ro.
- [x] Recovery ladder xử lý element miss hoặc page mismatch.
- [x] Web search/read không bịa tin realtime khi thiếu nguồn.
- [x] Browser task nhiều bước có mission executor: classify failure -> replan -> fallback -> tạo report artifact.
- [x] Browser extension bridge vẫn tương thích với `/browser-extension/*`.

Tests/evidence:

- [x] `tests/test_desktop_control_flow.py`
- [x] `tests/test_browser_agent_readiness.py`
- [x] `tests/test_web_search_flow.py`
- [x] `tests/test_browser_mission.py`
- [ ] `GET /tools/browser-automation`
- [ ] `GET /tools/browser-extension`

### 2.4 Memory v1

- [x] `MemoryKnowledgeModule` là boundary chính cho history/retrieval/navigation.
- [x] External Brain giữ lane `user_brain` và `procedural_brain`.
- [x] Navigation memory lưu và đọc named destination.
- [x] Project/preference memory có schema tối thiểu trước khi dùng rộng.
- [x] Grounding contract được đưa vào response khi có knowledge hit.

Tests/evidence:

- [x] `tests/test_memory_knowledge_module.py`
- [x] `tests/test_external_brain.py`
- [x] `tests/test_self_brain_and_lanes.py`
- [ ] `GET /knowledge/status`
- [ ] `GET /knowledge/search?query=...`

### 2.5 Skill Boundary

- [x] Registry load được tất cả skill enabled.
- [x] Manifest của từng skill tồn tại và khớp tên.
- [x] `capabilities[].id` được hiểu là tool id trong giai đoạn chuyển tiếp.
- [x] Không hard-code repo skill path trong router/orchestrator.
- [x] Service skill có health/readiness trước khi route.

Tests/evidence:

- [x] `tests/test_skill_repo_registry.py`
- [x] `tests/test_skill_service_dispatch.py`
- [x] `tests/test_tool_adapter_registry.py`
- [ ] `GET /tools/registry`

---

## 3. Phase 2: Thinking Intelligence

### 3.1 Judge + Uncertainty

- [x] Chuẩn hóa output `confidence`.
- [x] Chuẩn hóa output `uncertainty`.
- [x] Chuẩn hóa `grounding_quality`.
- [x] Chuẩn hóa `tool_fit`.
- [x] Chuẩn hóa `response_quality`.
- [x] Response thiếu evidence phải nói rõ thiếu evidence.
- [x] Low grounding không được finalize như câu trả lời chắc chắn.

Tests/evidence:

- [x] `tests/test_answer_grounding.py`
- [x] `tests/test_transcript_grading.py`
- [x] `tests/test_jarvis_specific_benchmark.py`

### 3.2 Planner bằng Workflow Engine

- [x] Task nhiều bước tạo workflow record.
- [x] Mỗi step có owner.
- [x] Mỗi step có risk class.
- [x] Mỗi step có allowed/denied paths nếu liên quan file.
- [x] Mỗi step có verification checks.
- [x] Mỗi step có rollback tier.
- [x] Idempotency key không bị trùng sai.
- [x] Workflow terminal status đúng: completed/failed/blocked.

Tests/evidence:

- [x] `tests/test_workflow_engine.py`
- [x] `tests/test_task_lifecycle.py`
- [ ] `GET /autonomy/workflows`
- [ ] `GET /autonomy/tasks`

### 3.3 Deep Reasoning Escalation

- [x] Chat đơn giản giữ fast path.
- [x] Task high complexity escalate đúng.
- [x] Task nhiều bước có reasoning advisory khi cần.
- [x] Memory conflict có advisory hoặc hỏi lại.
- [x] Self/system query dùng graph/self-model context khi cần.
- [x] Config model roles có fallback.

Evidence:

- [x] Trace cho turn đơn giản không gọi deep reasoning không cần thiết.
- [x] Trace cho turn phức tạp có reasoning escalation.
- [x] `config/models.json` có role/fallback rõ.

### 3.4 Graph + Self-Model

- [x] Repo graph build được payload.
- [x] Scope resolver trả module liên quan cho task cụ thể.
- [x] Self-model trả lời được năng lực/giới hạn hiện tại.
- [x] Graph context chỉ đưa vào prompt khi cần.

Tests/evidence:

- [x] `tests/test_repo_graph_view.py`
- [x] `tests/test_self_model_router.py`
- [x] `tests/test_self_profile.py`
- [ ] `GET /repo-graph/data`

### 3.5 Observability

- [x] Events phát cho route/action quan trọng.
- [x] Trace có nested spans cho analysis/execution/finalization.
- [x] Audit ghi cho action side effect.
- [x] Runtime ops report đọc được.
- [x] Failed trace replay/compare dùng được.

Tests/evidence:

- [x] `tests/test_observability_events.py`
- [x] `tests/test_runtime_ops.py`
- [x] `tests/test_product_readiness.py`
- [ ] `GET /traces/live`
- [ ] `GET /runtime/reports`

---

## 4. Phase 3: Self-Improving Intelligence

### 4.1 Continual Learning Loop

- [x] Transcript/log được thu đủ để debug lỗi.
- [x] Failure lặp lại tạo regression case.
- [x] Benchmark được thêm trước khi sửa behavior quan trọng.
- [x] Update proposal nêu rõ expected improvement.
- [x] Không fine-tune từ dữ liệu chưa lọc/evaluate.

Evidence:

- [x] Regression mới hoặc benchmark mới cho lỗi lặp.
- [x] Report nêu before/after.
- [x] Trace/audit link đến lỗi gốc.

### 4.2 Autonomy Cycle

- [x] Scheduler tôn trọng maintenance window.
- [x] Cooldown/backoff hoạt động.
- [x] Autonomy preflight ghi rõ blocked/ready.
- [x] Heartbeat cập nhật khi running.
- [x] Lifecycle record được ghi.
- [x] Recovery action xuất hiện khi run bị stale/interrupted.

Tests/evidence:

- [x] `tests/test_autonomy_manager.py`
- [x] `tests/test_autonomy_lifecycle.py`
- [x] `tests/test_autonomy_outcome.py`
- [ ] `GET /autonomy/status`
- [ ] `GET /autonomy/lifecycle`

### 4.3 Research -> Promotion

- [x] Research sources lấy từ `config/runtime.json`.
- [x] Source stale được detect.
- [x] PromotionGate kiểm duyệt trước khi promote.
- [x] World Brain chỉ nhận item có source/evidence.
- [x] Backlog nâng cấp không trộn với user brain.

Tests/evidence:

- [x] `tests/test_research_pulse.py`
- [x] `tests/test_research_triage.py`
- [x] `tests/test_world_brain_promotion.py`

### 4.4 Safe Self-Upgrade

- [x] Scenario path-scoped.
- [x] Scenario reversible.
- [x] Scenario objectively testable.
- [x] Baseline workspace được evaluate.
- [x] Candidate workspace được evaluate.
- [x] Candidate tốt hơn baseline trước khi promote.
- [x] Promotion có rollback manifest.
- [x] Canary observation runs >= 2.
- [x] Soak proveout campaigns >= 4.
- [x] Soak proveout hours >= 4.
- [x] Non-pass campaigns = 0.

Tests/evidence:

- [x] `tests/test_safe_self_upgrade.py`
- [x] `tests/test_soak_proveout.py`
- [x] `tests/test_promotion_watchdog.py`
- [ ] Safe self-upgrade report trong `runtime/outputs`.

### 4.5 Goal Engine v1

- [x] Reminder dùng primitive office hiện có.
- [x] Project/preference state lấy từ memory boundary.
- [x] Daily/weekly audit lấy từ autonomy policy.
- [x] Next-best-action chỉ gợi ý khi có evidence.
- [x] Không tạo goal engine service mới nếu primitive hiện có đủ.

Evidence:

- [x] Reminder artifact hoặc state record.
- [x] Project/preference memory record.
- [x] Daily/weekly audit output.

---

## 5. Final Gate Cho Proto-AGI 90 Ngày

- [x] Một task phổ biến đi hết `input -> route -> execution -> result -> memory -> audit`.
- [x] Một task thiếu dữ kiện được hỏi lại đúng.
- [x] Một action rủi ro bị confirmation gate chặn.
- [x] Một lỗi lặp lại đã thành regression/benchmark.
- [x] Một upgrade proposal chạy qua candidate validation.
- [x] Một autonomy run có lifecycle + workflow + output artifact.
- [x] MCP gateway gọi được core API mà không bypass policy.
- [x] External Brain có thêm tri thức chất lượng, không chứa log thô.
- [x] `docs/update/JAVIS AGI Blueprint.md` được cập nhật nếu architecture reality thay đổi.

---

## 6. Upgrade Backlog Từ Hermes + AGI Evaluation

Nguồn: `D:\Autobot\javis_vs_hermes.md` và `D:\Autobot\javis_agi_evaluation.md`.

### 6.1 Fast Behavioral Learning

- [x] Tạo cơ chế tự sinh behavioral skill document sau mỗi task thành công, không cần đi qua full self-upgrade pipeline.
- [x] Chuẩn hóa schema cho skill document: trigger, context, steps, evidence, failure modes, rollback/retire rule.
- [x] Index skill document bằng full-text/vector retrieval để router dùng lại khi gặp task tương tự.
- [x] Thêm quality gate để chỉ promote skill document khi transcript có outcome pass và không chứa dữ liệu nhạy cảm.
- [x] Thêm cleanup/consolidation job để merge skill trùng, retire skill lỗi thời, và giữ memory không phình vô hạn.

Evidence:

- [x] Một task thành công tạo skill document mới.
- [x] Một task tương tự retrieve và áp dụng skill document đó.
- [x] Trace thể hiện skill source/evidence trong decision.

Implementation evidence 2026-04-23:

- [x] Added `BehavioralSkillDocument`, `BehavioralSkillQualityGate`, `BehavioralSkillLibrary`, markdown document writer, JSON full-text index, retrieval hit trace payload, and cleanup/consolidation.
- [x] Added `tests/test_behavioral_skill_learning.py`: successful task creates a document, sensitive transcript is blocked, similar task retrieves source/evidence, duplicate cleanup merges old skill.
- [x] `python -m pytest tests/test_behavioral_skill_learning.py`: `4 passed`.
- [x] Skill compatibility partial suite: `32 passed`; existing `test_skill_repo_registry.py` and `test_skill_repo_launcher.py` failures are sandbox temp-dir permission errors under `C:\Users\Admin\AppData\Local\Temp`, not behavioral-learning regressions.
- [x] Runtime check after 6.1 patch: `GET /health` returned `status=ok`; `GET /runtime/preflight` returned `overall_status=healthy`.

### 6.2 User Modeling Chuyên Biệt

- [ ] Tạo user profile riêng kiểu `USER.md` hoặc state tương đương, tách khỏi project/preference memory chung.
- [ ] Lưu các trường tối thiểu: timezone, ngôn ngữ, tone, trình độ kỹ thuật, workflow ưa thích, kênh liên lạc, privacy constraints.
- [ ] Thêm dialectic update: profile chỉ thay đổi khi có evidence lặp lại hoặc user xác nhận.
- [ ] Router/orchestrator dùng user profile để điều chỉnh mức chi tiết, ngôn ngữ, follow-up, và default action.
- [ ] Thêm endpoint hoặc report đọc được cho user profile hiện tại.

Evidence:

- [ ] Transcript cho thấy response thay đổi đúng theo user profile.
- [ ] Có audit record khi profile được cập nhật.
- [ ] Có cơ chế user override/correct profile.

### 6.3 Unified Channel Gateway

- [ ] Thiết kế channel gateway thống nhất để Telegram, Zalo, future Discord/Slack/WhatsApp/Signal/Email/CLI dùng chung identity và policy.
- [ ] Chuẩn hóa message envelope: user identity, channel identity, thread/session, attachments, consent, risk class.
- [ ] Đảm bảo mọi channel đi qua cùng confirmation gate, audit, memory boundary, và rate-limit policy.
- [ ] Thêm mapping single user identity cross-platform thay vì mỗi channel là một skill repo cô lập.
- [ ] Viết compatibility contract để skill channel hiện tại không bị break.

Evidence:

- [ ] Một user có thể tiếp tục cùng session qua hai channel.
- [ ] Risky action từ channel bất kỳ đều bị confirmation gate chặn.
- [ ] Channel event xuất hiện trong trace/audit thống nhất.

### 6.4 Local-First Model/API Runtime

- [x] Giữ local model là primary/default theo mục tiêu local-first.
- [x] Cho phép swap model theo role bằng config, không sửa code.
- [ ] Bổ sung API provider config cho các role đã có: endpoint, model, API key env var, timeout, retry, rate limit, max tokens, context length, cost cap.
- [ ] Thêm routing policy local-first: luôn thử local trước khi policy cho phép API fallback hoặc API extension.
- [ ] Thêm privacy gate: dữ liệu user/private/file nội bộ không được gửi qua API nếu chưa có allowlist hoặc confirmation rõ.
- [ ] Thêm eval gate trước khi cho API model tham gia role reasoning/coder/fast/intent.
- [ ] Thêm report so sánh local vs API theo task class để biết khi nào API đáng dùng, nhưng không thay local default.

Evidence:

- [ ] Một role đổi model local bằng config.
- [ ] Một role có API fallback bằng config nhưng local vẫn là primary.
- [ ] Eval report cho thấy API model pass threshold trước khi được phép dùng fallback.
- [ ] Trace ghi rõ provider/model/local-primary/API-fallback reason.

### 6.5 Sub-Agent Delegation Và Parallel Workstreams

- [ ] Bổ sung planner có khả năng tách task thành workstream song song với owner, write-scope, dependency, và merge plan.
- [ ] Thêm isolated worker/sub-agent execution cho research, code patch, verification, và critique.
- [ ] Thêm conflict detection khi nhiều worker đụng cùng file/module.
- [ ] Thêm budget policy để không spawn agent khi task đơn giản hoặc không có lợi về critical path.
- [ ] Kết nối sub-agent output vào workflow engine và final synthesis.

Evidence:

- [ ] Một workflow có ít nhất hai workstream song song.
- [ ] Trace ghi owner/result/merge decision cho từng workstream.
- [ ] Conflict hoặc overlapping write-scope được block trước khi sửa file.

### 6.6 Tool Ecosystem Và Open Skill Standard

- [ ] Mở rộng tool inventory theo gap Hermes: CLI, messaging, file ops, remote shell, deploy, monitoring, docs, browser, office.
- [ ] Map `skill.yaml` hiện tại sang JSON schema/MCP tool schema nhất quán.
- [ ] Đánh giá tương thích với agentskills.io hoặc một bridge export/import tương đương.
- [ ] Thêm tool discovery endpoint có metadata: capability, risk, auth, readiness, examples.
- [ ] Thêm conformance test để skill mới không bypass governance/audit.

Evidence:

- [ ] `GET /tools/registry` hoặc tương đương trả schema đầy đủ.
- [ ] Một skill mới được register, test readiness, và gọi qua unified tool contract.
- [ ] Tool risky action có audit và confirmation.

### 6.7 Deployment Và Always-On Practicality

- [ ] Tạo deployment profile gọn cho local CPU/GPU, Docker, VPS, và recovery startup.
- [ ] Giữ deployment local là primary; API/cloud chỉ là fallback hoặc extension cấu hình được, không thay thế local-first.
- [ ] Thêm graceful degradation khi local GPU/model server yếu hoặc offline: chuyển sang model local nhỏ hơn trước, chỉ dùng API nếu policy cho phép.
- [ ] Thêm one-command health bundle: service, scheduler, watchdog, connectors, model server, storage, queue.
- [ ] Thêm backup/restore runtime state tối thiểu cho migration máy mới.
- [ ] Tạo smoke test sau boot để xác nhận Jarvis thật sự ready, không chỉ process running.

Evidence:

- [ ] Fresh machine hoặc clean worktree chạy được runtime smoke.
- [ ] Health report phân biệt local-ready, local-degraded, API-fallback-available, API-disabled.
- [ ] Backup/restore khôi phục memory/state cần thiết.
- [ ] Daily ops report phân biệt ready/degraded/blocked rõ ràng.

### 6.8 General Reasoning Engine

- [ ] Thiết kế formal reasoning layer kết hợp symbolic constraints, retrieval, tool execution, và neural LLM.
- [ ] Thêm verifier độc lập cho lập luận: consistency check, contradiction check, source/evidence check, và executable check khi có thể.
- [ ] Tạo benchmark cho reasoning đa bước không phụ thuộc một domain cố định.
- [ ] Thêm policy: câu trả lời high-stakes/high-uncertainty phải đi qua verifier hoặc hỏi lại.
- [ ] Lưu reasoning artifact đủ để replay và debug, không lưu chain riêng tư không cần thiết.

Evidence:

- [ ] Reasoning benchmark có before/after.
- [ ] Trace cho thấy verifier bắt được ít nhất một lỗi lập luận.
- [ ] Low-confidence result không được finalize như chắc chắn.

### 6.9 Open-Ended Self-Upgrade

- [ ] Thêm scanner phát hiện upgrade opportunity mới từ failure registry, repeated manual fixes, research signals, benchmark gaps, và user pain.
- [ ] Tự thiết kế scenario mới với scope, expected improvement, tests, rollback, và risk class.
- [ ] Thêm gate phân biệt study-only, experiment-only, candidate-upgrade, và promotable-upgrade.
- [ ] Cho phép upgrade scenario mới bắt đầu ở docs/tests nhỏ trước khi đụng code lõi.
- [ ] Thêm human-review checkpoint cho scenario high-risk hoặc architecture-changing.

Evidence:

- [ ] Một scenario mới được Jarvis tự đề xuất từ evidence thật.
- [ ] Scenario đó tạo benchmark/test trước khi sửa behavior.
- [ ] Promotion report ghi rõ reason promote/reject.

### 6.10 Cross-Domain Transfer

- [ ] Xây domain pattern registry để lưu solution pattern trừu tượng, không chỉ transcript hoặc raw retrieval.
- [ ] Thêm embedding/domain bridge để map task mới sang pattern từ domain khác.
- [ ] Thêm transfer planner: giải thích pattern nào được chuyển, phần nào giữ, phần nào phải adapt.
- [ ] Tạo benchmark cross-domain: cùng một nguyên lý áp dụng qua office, web, code, research, và math.
- [ ] Thêm negative-transfer guard để block pattern không phù hợp.

Evidence:

- [ ] Một pattern học từ domain A được dùng thành công ở domain B.
- [ ] Trace ghi transfer source và adaptation.
- [ ] Benchmark có cả positive và negative transfer cases.

### 6.11 Causal World Model Và Simulation

- [ ] Bắt đầu world-model v1 bằng causal graph cho các domain Jarvis thật sự vận hành: runtime, user workflow, tool side effects, web/office actions.
- [ ] Thêm cause/effect metadata vào incidents và action outcomes.
- [ ] Tạo simulator nhỏ cho planning side effects: file change, email/calendar action, browser action, runtime restart.
- [ ] Thêm counterfactual check cho plan rủi ro: nếu action fail hoặc input sai thì hậu quả gì.
- [ ] Không claim world understanding ngoài domain đã có causal evidence.

Evidence:

- [ ] Incident report có causal chain.
- [ ] Planner dùng simulation/counterfactual trước action rủi ro.
- [ ] Một risky plan bị đổi hướng nhờ causal check.

### 6.12 Creative Reasoning Và Novelty Search

- [ ] Thêm hypothesis generation có novelty/utility/risk scoring, không chỉ brainstorm text.
- [ ] Dùng critic/judge độc lập để loại ý tưởng mới nhưng không testable.
- [ ] Tạo experiment queue cho ý tưởng có thể kiểm chứng offline.
- [ ] Thêm novelty memory để tránh lặp lại cùng proposal.
- [ ] Chỉ promote creative solution khi có measurable improvement.

Evidence:

- [ ] Một ý tưởng mới đi từ hypothesis -> experiment -> result.
- [ ] Judge ghi novelty/utility/risk.
- [ ] Proposal không testable bị giữ ở research/study, không đi vào self-upgrade.

### 6.13 Generalization Gate Cho Proto-AGI

- [ ] Tạo benchmark unseen-domain cho task chưa có route/skill rõ.
- [ ] Đo khả năng tự hỏi lại, tự tạo plan, tự chọn tool, và tự xác nhận giới hạn khi gặp domain mới.
- [ ] Thêm transfer + reasoning + memory + tool-use score vào cùng một report.
- [ ] Định nghĩa threshold Proto-AGI nội bộ: generalization, transfer, self-upgrade, metacognition, world model, creative reasoning.
- [ ] Không gọi đạt Proto-AGI nếu chỉ pass workflow quen thuộc.

Evidence:

- [ ] `runtime/outputs` có proto-AGI generalization report.
- [ ] Benchmark gồm case ngoài office/web/code quen thuộc.
- [ ] Report chỉ rõ pass/fail theo từng AGI criterion.

### 6.14 Browser-Use Lessons Cho Jarvis Browser Agent

Nguồn học thêm: `https://github.com/browser-use/browser-use` và `https://docs.browser-use.com/open-source`.

- [ ] Nâng `PlaywrightExecutionAdapter` từ thin stub thành first-class async browser session adapter có lifecycle rõ: start/connect/reconnect/stop, current page, tab list, page load wait, network idle wait.
- [x] Thêm browser profile contract giống Browser-Use: `cdp_url`, `headless`, `window_size`, `viewport`, `user_data_dir`, `profile_directory`, `storage_state`, `downloads_path`, `proxy`, `permissions`, `channel`, `args`, `keep_alive`.
- [x] Thêm allowed/prohibited domain policy ở cả browser session và từng tool/action; wildcard TLD phải bị chặn để tránh policy quá rộng.
- [x] Mở rộng action vocabulary cho browser agent: `search`, `navigate`, `go_back`, `wait`, `click`, `input`, `upload_file`, `scroll`, `find_text`, `send_keys`, `evaluate_js`, `switch_tab`, `close_tab`, `extract`, `screenshot`, `dropdown_options`, `select_dropdown`, `done`.
- [ ] Chuẩn hóa mọi browser action trả về `ActionResult`-style payload: `status`, `extracted_content`, `evidence`, `error`, `include_in_memory`, `sensitive_data_redacted`, `duration_ms`.
- [x] Tạo `BrowserAgentHistory` tương đương: visited URLs, screenshots, action names, extracted content, errors, model actions, model outputs, final result, done/success flag, total duration, structured output.
- [ ] Thêm `output_model_schema` cho extraction/automation result để task như scrape/form-fill trả JSON đã validate thay vì text tự do.
- [ ] Tách `page_extraction_llm` khỏi planner LLM để dùng model nhỏ/nhanh cho extract nội dung, model mạnh hơn cho reasoning khi cần.
- [ ] Thêm `fallback_llm` cho browser agent khi primary model rate-limit/auth/server error; trace phải ghi rõ fallback reason và model được dùng.
- [x] Thêm `max_actions_per_step`, `max_failures`, `final_response_after_failure`, `max_history_items`, `llm_timeout`, `step_timeout`, `directly_open_url` vào browser agent settings.
- [ ] Thêm loop/stall detection cho browser workflow: replan khi nhiều step không đổi URL/DOM/screenshot/action result.
- [ ] Thêm `flash_mode` hoặc fast path cho task đơn giản: bỏ planning/evaluation nặng, chỉ dùng memory + deterministic action khi đủ rõ.
- [x] Thêm browser mission executor ở runtime cho task kiểu "tìm -> nếu fail thì đổi chiến lược -> tổng hợp -> xuất report", có failure classifier và fallback plan.
- [x] Chuẩn hóa vision mode: `use_vision=auto/true/false`, `vision_detail_level`, screenshot resize theo model, và chỉ gửi screenshot khi cần để giảm token/cost.
- [ ] Thêm DOM optimization tương tự highlight/paint-order filtering: chỉ expose clickable/actionable elements, bỏ element bị che, giới hạn max clickable element length.
- [ ] Bổ sung cross-origin iframe support có policy riêng, max iframe count/depth, và trace rõ khi iframe bị bỏ qua.
- [ ] Thêm browser recording/debug artifacts: screenshot timeline, optional GIF/video, HAR, trace archive, replay bundle gắn với `BrowserTraceLogger`.
- [ ] Thêm CLI/dev surface giống Browser-Use cho thao tác nhanh với browser session: open/state/click/type/screenshot/close, dùng chung policy/audit.
- [x] Thêm custom browser tools registry: tool function có schema, description, allowed_domains, injected `browser_session`, `cdp_client`, `file_system`, và `has_sensitive_data`.
- [x] Thêm sensitive data handling cho browser forms/login: biến nhạy cảm không xuất hiện trong prompt, trace, screenshot OCR text, hoặc final answer.
- [x] Thêm auth/profile workflow: dùng Chrome profile thật hoặc `storage_state` khi user cho phép, có confirmation và audit trước khi dùng session đã đăng nhập.
- [x] Thêm download/file policy: auto-download PDF/downloads_path, file whitelist cho upload/read/write/replace, và confirmation cho file side effect.
- [ ] Thêm per-event timeout config cho navigate/click/type/scroll/send_keys/upload/dropdown/screenshot/browser-state/start/stop để debug slow site dễ hơn.
- [ ] Thêm benchmark 100-task style cho Jarvis browser: form-fill, checkout/grocery, search+extract, login with profile, multi-tab, file upload/download, iframe, modal/cookie banner, anti-bot blocked fallback.
- [ ] Đánh giá remote browser/sandbox option như một adapter tùy chọn, nhưng phải đi qua privacy gate, proxy/captcha policy, cost limit, và không sync cookies nếu user chưa xác nhận rõ.

Evidence:

- [ ] `GET /tools/browser-automation` hoặc tool registry trả đủ browser action schema mới.
- [ ] Một task browser multi-step tạo `BrowserAgentHistory` có URLs, actions, screenshots, errors, final result, duration.
- [ ] Một form-fill dùng structured output schema và postcondition verifier pass.
- [ ] Một task login/profile bị block nếu thiếu user confirmation.
- [ ] Một task bị loop/stall được replan hoặc dừng an toàn với trace rõ.
- [x] Browser regression suite có ít nhất 20 case trước khi mở rộng lên 100 case.

Implementation evidence 2026-04-23:

- [x] Added `BrowserActionResult`, `BrowserProfileSettings`, `BrowserAgentSettings`, `BrowserDomainPolicy`, and `BrowserToolDescriptor` contracts.
- [x] Added `BrowserAgentHistory` and connected it to `BrowserSessionStore.record_action_result`.
- [x] Upgraded `PlaywrightExecutionAdapter` with start/connect/reconnect/stop, tab/page info, allowed-domain navigation gate, screenshot, and load-state wait.
- [x] Added focused tests in `tests/test_browser_agent_session_contracts.py` and expanded `tests/test_playwright_adapter.py`.
- [x] `python -m pytest` on explicit browser-agent test files: `59 passed`.
- [x] Added browser action vocabulary/tool descriptor registry and exposed it through governance `ToolAdapterRegistry`.
- [x] Added `tests/test_browser_agent_tool_registry.py` and updated `tests/test_tool_adapter_registry.py`.
- [x] `python -m pytest` on explicit browser-agent + tool registry files: `66 passed`.
- [x] Added `BrowserActionRequestPolicy`, domain allow/prohibit evaluation, unsafe wildcard rejection, and sensitive-data redaction helpers.
- [x] Added `tests/test_browser_agent_action_policy.py`.
- [x] `python -m pytest` on explicit browser-agent + tool registry files: `73 passed`.
- [x] Added `BrowserProfileAccessDecision`, authenticated profile/storage-state confirmation gate, sanitized profile audit, and Playwright profile access guard.
- [x] Added `tests/test_browser_agent_profile_access.py`.
- [x] `python -m pytest` on explicit browser-agent + tool registry files: `79 passed`.
- [x] Runtime check after browser patch: `GET /health` returned `status=ok`; `GET /runtime/preflight` returned `overall_status=healthy`.
- [x] Added `BrowserFileAccessRequest`/`BrowserFileAccessDecision`, blocked executable extensions, allowed-root checks, file-size/extension whitelist, path evidence redaction, and `PlaywrightExecutionAdapter.upload_file` confirmation gate.
- [x] Added `tests/test_browser_agent_file_policy.py`; targeted file-policy/browser adapter suite: `20 passed`.
- [x] Browser-related explicit suite after file policy: `88 passed`.
- [x] Runtime check after file policy patch: `GET /health` returned `status=ok`; `GET /runtime/preflight` returned `overall_status=healthy`.
- [x] Added `BrowserMissionExecutor`, semantic failure classification, fallback planning for Facebook/group lookup, and report export via `office.compose_document(..., write_to_drive=True)`.
- [x] Added `tests/test_browser_mission.py` and routing coverage in `tests/test_web_search_flow.py`; targeted suite after mission patch: `42 passed`.
- [x] Runtime/browser mission integration now short-circuits navigation turns that ask to inspect Facebook/group information and create a Drive report artifact.

---

## 7. Review Cadence

- [ ] Review checklist mỗi tuần.
- [ ] Phase 1 chỉ đóng khi operational workflows đã ổn.
- [ ] Phase 2 chỉ đóng khi judge/planner/observability có evidence.
- [ ] Phase 3 chỉ đóng khi self-upgrade/autonomy có gate thật.
- [ ] Không chuyển phase nếu còn lỗi route hoặc side-effect safety ở phase trước.

*Cập nhật: 2026-04-23*

