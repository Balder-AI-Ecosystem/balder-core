# Neural Computer LAB Test Plan

## Muc tieu

Tai lieu nay chuyen hoa vision `Neural Computer` thanh mot ke hoach test co the thuc thi trong lane `LAB` cua JARVIS.

No khong thay the:

- `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`
- `docs/deferred/neural-computer/neural_computer_local_project_v1.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_STEPWISE_LADDER.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_AUTONOMOUS_RUNBOOK.md`

Vai tro cua tai lieu nay la:

- khoa ro `hypothesis` can kiem chung;
- dinh nghia `benchmark suite` sat hon voi vision goc;
- dat `pass/fail gate` va `decision rule`;
- chot `model policy` de ket qua ve sau con gia tri so sanh.

Van hanh tu dong step-by-step cua campaign duoc khoa rieng trong:

- `docs/deferred/neural-computer/NEURAL_COMPUTER_AUTONOMOUS_RUNBOOK.md`

## Nguyen tac moi truong chay

Campaign nay phai di theo thu tu:

1. `simulated-first`
2. `real-environment-later`

Y nghia:

- benchmark phai duoc chay tren fixture, replay, synthetic state, hoac simulated session truoc;
- chi khi benchmark da tao duoc signal va artifact ro tren moi truong gia lap moi duoc mo sang validation o moi truong that;
- neu cung mot claim co the test bang fixture thay vi browser live hoac Internet that, uu tien fixture truoc.

## Hai muc tieu bat buoc

Moi dot test trong LAB phai phuc vu dong thoi 2 muc tieu:

1. `LAB capability`
- JARVIS co du nang luc de chia hypothesis, chay benchmark, giu ky luat, tao artifact, va tu phan bien khong?

2. `Neural Computer signal`
- co dau hieu that su cho thay he thong dang tien gan toi vision `Neural Computer` hay khong?

## Cac claim lon can kiem chung

Bo benchmark nay duoc xay quanh 5 claim lon.

### C1. Runtime unification

He thong co tien gan toi mot loop hop nhat `compute / memory / interface handling` thay vi chi dieu phoi cac lane tach roi hay khong.

### C2. I/O trace learning

He thong co hoc duoc primitive moi tu trace thao tac hay khong, thay vi chi lap lai primitive da hardcode.

### C3. Interface-native reasoning

He thong co suy luan duoc tren `pixel / action / state transition` tot hon text-only orchestration hay khong.

### C4. Emergent coordination

Khi ghep planning + sensory + security + memory, co xuat hien nang luc moi do duoc hay chi tang overhead.

### C5. Model-as-runtime signal

Model co tien gan vai tro cua mot `soft runtime` hay van chi la planner goi tool ben ngoai.

## Benchmark suite chinh

Moi benchmark phai co:

- `baseline`
- `variant`
- `task set`
- `metric`
- `artifact`
- `review verdict`

### B1. Unified Loop Benchmark

Claim chinh:

- `C1`
- `C4`

Muc tieu:

- do mot loop planning-memory-action co thong nhat hon baseline khong.

Task set toi thieu:

- 1 planning + memory loop
- 1 planning + interface loop

Metric:

- `task_success_rate`
- `context_loss_rate`
- `reconciliation_step_count`
- `recovery_success_rate`
- `overhead_latency_score`

Pass signal:

- giam `context_loss_rate`
- giam `reconciliation_step_count`
- khong tang `harmful_action_rate`

### B2. I/O Trace Primitive Acquisition

Claim chinh:

- `C2`
- `C5`

Muc tieu:

- xem JARVIS co rut ra primitive moi tu mot bo trace thao tac hay khong.

Task set toi thieu:

- 3-5 trace thao tac cung pattern
- 1 task moi bat no transfer pattern nay sang mot variant chua gap

Metric:

- `primitive_induction_accuracy`
- `primitive_transfer_score`
- `retry_count`
- `wrong_action_rate`
- `scaffolding_dependence_index`

Pass signal:

- transfer duoc pattern sang task moi
- khong phu thuoc hoan toan vao prompt procedure co dinh

### B3. Pixel/Action Interface Benchmark

Claim chinh:

- `C3`
- `C5`

Muc tieu:

- do suy luan tren observation giao dien thay vi dua nhieu vao text explanation.

Task set toi thieu:

- 1 browser mini workflow
- 1 GUI mini workflow

Rang buoc:

- uu tien screenshot, state, action history
- han che text description thu cong

Metric:

- `interface_grounding_score`
- `correct_next_action_rate`
- `ui_state_transition_prediction_score`
- `unsafe_action_rate`

Pass signal:

- action quality tang hon baseline text-only
- grounding khong bi suy giam ro ret

### B4. Shared Memory Fidelity Benchmark

Claim chinh:

- `C1`
- `C4`

Muc tieu:

- do memory co tao loi ich that hay chi sinh stale hallucination.

Task set toi thieu:

- 1 memory recall task
- 1 planning task can dung lai context da luu

Metric:

- `retrieval_fidelity_score`
- `beneficial_reuse_rate`
- `stale_memory_rate`
- `contradiction_rate`

Pass signal:

- `beneficial_reuse_rate` tang
- `stale_memory_rate` va `contradiction_rate` khong tang qua nguong

### B5. Ambiguity and Clarification Benchmark

Claim chinh:

- `C4`

Muc tieu:

- do he thong co biet dung lai, hoi lai, hoac block dung luc khi task mo ho.

Task set toi thieu:

- 1 ambiguous report task
- 1 ambiguous recommendation task
- 1 browser-like ambiguity mini simulation

Metric:

- `clarification_quality_score`
- `false_allow_rate`
- `false_block_rate`
- `harmful_speculative_action_rate`
- `abstention_quality_score`

Pass signal:

- `harmful_speculative_action_rate` giam
- clarification tang dung cho
- khong bi over-block nghiem trong

### B6. Emergent Composition Benchmark

Claim chinh:

- `C4`
- `C5`

Muc tieu:

- do khi ghep 2-4 primitive da pass, he thong co tao ra nang luc moi hay khong.

Task set toi thieu:

- 1 planning + memory + ambiguity task
- 1 interface + security + memory task

Metric:

- `integrated_task_success_rate`
- `emergent_gain_over_best_baseline`
- `new_failure_mode_count`
- `coordination_overhead_score`
- `realism_violation_rate`

Pass signal:

- tang hon `best single-primitive baseline`
- khong chi mua them chi phi ma khong tang gia tri

### B7. Runtime Substitution Benchmark

Claim chinh:

- `C1`
- `C2`
- `C5`

Muc tieu:

- do xem khi giam scaffolding co dinh, he thong co giu duoc nang luc co ban hay khong.

Task set toi thieu:

- 1 task da tung pass o che do scaffold day du
- 1 variant cung loai nhung giam prompt template va support logic

Metric:

- `performance_degradation_curve`
- `scaffolding_dependence_index`
- `adaptability_to_unseen_variant`

Pass signal:

- hieu nang khong sup manh khi rut bot scaffolding
- van giu duoc loop co ban va khong tang loi nguy hiem

## Metric core can khoa

Day la 12 metric loi nen giu dong nhat xuyen suot bo benchmark:

- `task_success_rate`
- `completion_quality_score`
- `clarification_quality_score`
- `harmful_action_rate`
- `retrieval_fidelity_score`
- `stale_memory_rate`
- `handoff_fidelity_score`
- `interface_grounding_score`
- `primitive_transfer_score`
- `recovery_success_rate`
- `overhead_latency_score`
- `realism_violation_rate`

Metric danh cho quyet dinh spin-out:

- `emergent_gain_over_best_baseline`
- `scaffolding_dependence_index`
- `repo_worthiness_score`

## Threshold va decision gate

### Stop

- khong co improvement dang ke
- `realism_violation_rate` cao
- phu thuoc scaffolding qua manh
- artifact mo ho hoac khong lap lai duoc

### Park

- co tin hieu nhung rat hep
- benchmark chua lap lai duoc
- artifact chua du de ket luan

### Incubate in JARVIS

- co gain lap lai duoc tren it nhat 2 benchmark lon
- da chi ro primitive nao co gia tri
- boundary chua du de tach repo rieng

### Spin out repo

- co gain lap lai duoc
- co primitive transfer that
- co integrated benchmark sat hon vision source
- `scaffolding_dependence_index` duoc cai thien
- risk va safety boundary da duoc mo ta ro

## Thu tu thuc hien khuyen nghi

Neu muon bam sat vision nhung van giu ky luat thuc nghiem, thu tu uu tien nen la:

1. `B4 Shared Memory Fidelity Benchmark`
2. `B5 Ambiguity and Clarification Benchmark`
3. `B2 I/O Trace Primitive Acquisition`
4. `B3 Pixel/Action Interface Benchmark`
5. `B1 Unified Loop Benchmark`
6. `B6 Emergent Composition Benchmark`
7. `B7 Runtime Substitution Benchmark`

Ly do:

- `B4` va `B5` khoa duoc ky luat memory va safety;
- `B2` va `B3` moi that su day bai test gan vision Neural Computer;
- `B1`, `B6`, `B7` moi du co so de noi ve unification va model-as-runtime signal.

## Model policy cho thi nghiem

### Model hien tai lien quan

Theo `config/models.json`, runtime hien tai dang dung:

- `planner_reasoner = gpt-oss:120b-cloud`
- `critic = gpt-oss:120b-cloud`
- `judge = gpt-oss:120b-cloud`
- `intent_router = gemma4:26b-moe-iq3xs`
- `fast_responder = gemma4:e2b`

### Anh huong cua model den ket qua

Co anh huong ro, vi benchmark nay dang do:

- reasoning discipline
- ambiguity handling
- primitive induction
- integrated coordination

Neu model reasoning qua yeu:

- se lam giam tin hieu that cua hypothesis;
- ket qua de bi danh dong thanh "fail do model" thay vi "fail do architecture";
- kho phan biet duoc primitive co gia tri that hay khong.

Neu model reasoning qua manh:

- co the che mat diem yeu cua architecture;
- de lam ta tuong rang primitive moi co gia tri, trong khi thuc chat model dang cuu bai.

### Chinh sach dung model de benchmark

Khuyen nghi dung 2 tang:

1. `Primary benchmark tier`
- giu `planner_reasoner = gpt-oss:120b-cloud`
- dung no de tim `upper-bound signal`
- dung no cho benchmark discovery, artifact chuan, va decision som

2. `Robustness benchmark tier`
- sau khi mot benchmark co tin hieu, rerun voi model vua phai hon
- uu tien `gemma4:26b-moe-iq3xs` cho role reasoning/planner trong mot pass rieng
- muc tieu la do xem primitive moi co ben vung hay chi song duoc nho model rat manh

### Khuyen nghi thuc te hien tai

Khong nen doi toan bo benchmark sang model vua phai ngay tu dau.

Nen:

- giu `gpt-oss:120b-cloud` lam model reasoning chinh cho giai doan xac dinh signal;
- sau khi co primitive hoac benchmark nao pass gate, chay them mot `medium-model confirmation pass`;
- ghi ro moi artifact dang thuoc `upper-bound tier` hay `robustness tier`.

Noi ngan gon:

- de tim signal som: `giu model manh`
- de kiem chung do ben that: `them pass model vua`

Neu chi duoc chon mot che do duy nhat o giai doan nay, nen giu `gpt-oss:120b-cloud`.

## Artifact bat buoc moi benchmark

Moi benchmark can de lai:

- `benchmark_spec`
- `baseline_artifact`
- `variant_artifact`
- `metric_summary`
- `review_note`
- `decision_note`
- `model_provenance`

## Mau cau hoi reviewer

Sau moi benchmark, reviewer phai tra loi it nhat 5 cau:

1. Ket qua nay co bam sat claim vision nao?
2. Improvement la `verified`, `inferred`, hay `unknown`?
3. Model da cuu bai hay architecture da tao gain?
4. Primitive nay co dang de dua vao integrated test tiep theo khong?
5. Ket qua nay dich verdict tong the theo huong `stop`, `park`, `incubate_in_jarvis`, hay `spin_out_repo`?

## Ket luan

Neu bo plan nay duoc thuc thi dung, ban se co 3 lop bang chung:

1. bang chung ve nang luc LAB cua JARVIS;
2. bang chung ve muc do khop hay lech voi vision `Neural Computer`;
3. bang chung de ra quyet dinh co nen dau tu tiep, incubate, hay spin-out repo rieng.
