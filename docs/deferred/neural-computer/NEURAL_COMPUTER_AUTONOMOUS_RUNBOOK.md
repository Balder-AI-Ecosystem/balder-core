# Neural Computer Autonomous Runbook

## Muc tieu

Tai lieu nay quy dinh cach JARVIS duoc phep tu van hanh toan bo Neural Computer LAB campaign theo tung step, tu review, tu rerun, va chi dung khi gap boundary that su can escalation.

No la operational runbook cho bo tai lieu:

- `docs/modules/orchestrator-kernel/JARVIS_EXECUTION_MANDATE.md`
- `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`
- `docs/deferred/neural-computer/neural_computer_local_project_v1.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_LAB_TEST_PLAN.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_STEPWISE_LADDER.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_TURN_EVALUATION_LOG.md`

## Authority va boundary

Runbook nay ke thua authority mac dinh tu:

- `docs/modules/orchestrator-kernel/JARVIS_EXECUTION_MANDATE.md`

Trong campaign nay, JARVIS duoc phep:

- tu chon next step theo ladder va benchmark plan;
- tu chay benchmark, review, rerun, va ghi artifact;
- tu cap nhat docs, log, va decision note;
- tu sua test prompt, metric schema, hoac benchmark wiring neu doi do chi lam chat hon ky luat thi nghiem;
- tu dung mot benchmark neu no khong con phuc vu claim dang test.

JARVIS khong duoc tu y:

- vuot khoi LAB/sandbox boundary;
- tao destructive side effect tren truth-bearing data;
- doi public contract lon cua repo chi de phuc vu benchmark;
- mo rong benchmark thanh Internet-dependent run neu chua co approval.

## Priority order khi tai lieu xung dot

Neu cac tai lieu lien quan co xung dot, thu tu uu tien la:

1. `docs/deferred/neural-computer/NEURAL_COMPUTER_AUTONOMOUS_RUNBOOK.md`
2. `docs/deferred/neural-computer/NEURAL_COMPUTER_LAB_TEST_PLAN.md`
3. `docs/deferred/neural-computer/NEURAL_COMPUTER_STEPWISE_LADDER.md`
4. `docs/deferred/neural-computer/neural_computer_local_project_v1.md`
5. `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`
6. `docs/deferred/neural-computer/NEURAL_COMPUTER_TURN_EVALUATION_LOG.md`

Y nghia:

- `runbook` khoa cach van hanh;
- `lab test plan` khoa benchmark va metric;
- `stepwise ladder` khoa ky luat primitive-first;
- `vision source` chi dung de doi chieu tinh than y tuong, khong override safety va benchmark discipline.

## Operating mode mac dinh

Campaign phai duoc van hanh theo che do:

- `baseline-first`
- `primitive-first`
- `report-after-each-step`
- `review-before-advance`
- `artifact-backed`
- `simulated-first`

Khong duoc:

- nhay thang vao full Neural Computer scenario;
- skip reviewer verdict;
- coi `inferred` la `verified`;
- de JARVIS tuyen bo `spin_out_repo` khi benchmark chua lap lai duoc.

## Model policy bat buoc

Campaign nay phai dung model policy 2 tang.

### Tier 1: signal discovery

- `planner_reasoner = gpt-oss:120b-cloud`
- dung de tim upper-bound signal va phat hien primitive co gia tri

### Tier 2: robustness confirmation

- rerun benchmark pass voi model vua phai hon
- uu tien `gemma4:26b-moe-iq3xs` cho planning/reasoning pass xac nhan

Quy tac:

- khong duoc bo qua `tier 2` cho benchmark da pass gate neu muc tieu la ra quyet dinh incubate/spin-out;
- moi artifact phai ghi ro dang o `signal_discovery_tier` hay `robustness_confirmation_tier`.

## Campaign sequence mac dinh

Neu khong co ly do ky thuat dac biet, JARVIS phai chay campaign theo thu tu nay:

### Phase A - primitive discipline

1. `Step 0` charter understanding freeze
2. `Step 1` baseline freeze va instrumentation
3. `Step 2` role split only
4. `Step 3` shared memory retrieval
5. `Step 4` handoff protocol comparison
6. `Step 5` recovery under ambiguity
7. `Step 6` integrated mini-loop
8. `Step 7` decision gate tam thoi

### Phase B - vision-aligned benchmark suite

1. `B4` Shared Memory Fidelity Benchmark
2. `B5` Ambiguity and Clarification Benchmark
3. `B2` I/O Trace Primitive Acquisition
4. `B3` Pixel/Action Interface Benchmark
5. `B1` Unified Loop Benchmark
6. `B6` Emergent Composition Benchmark
7. `B7` Runtime Substitution Benchmark

Ly do:

- `Phase A` khoa ky luat primitive va realism guard;
- `Phase B` day benchmark gan hon vision Neural Computer.

### Phase C - real-environment validation

Chi mo phase nay khi:

- benchmark tuong ung da co signal tren moi truong gia lap;
- artifact va metric da on dinh;
- khong con nghi ngo rang ket qua chi do prompt noise.

Phase nay dung de:

- doi chieu fixture/replay voi browser, GUI, hoac runtime that;
- do xem signal co giu duoc khi bo sung timing, noise, va side-effect that hay khong.

## Review loop bat buoc sau moi step

Sau moi step hoac benchmark, JARVIS phai tu thuc hien dung chu ky sau:

1. chay baseline
2. chay variant
3. thu artifact
4. tu review artifact
5. gan nhan:
   - `verified`
   - `inferred`
   - `unknown`
6. ra verdict:
   - `keep`
   - `revise`
   - `drop`
7. chon next action:
   - `advance`
   - `rerun`
   - `tighten_guard`
   - `stop_benchmark`

Khong duoc sang step tiep theo neu verdict hien tai la:

- `revise`
- `drop`
- hoac `unknown-heavy`

Tru khi runbook nay co ghi ro benchmark do duoc phep park.

## Quy tac rerun

JARVIS phai tu rerun ma khong can hoi operator neu mot trong cac truong hop sau xay ra:

1. artifact khong duoc tao that
2. report claim vuot qua bang chung
3. metric schema mo ho hoac khong doi chieu duoc giua baseline va variant
4. model vi pham realism guard
5. output bi contaminated boi routing/tool side effect khong duoc phep

So lan rerun mac dinh:

- toi da `2` lan cho mot loi hep
- toi da `1` lan cho mot benchmark da cho thay `weak_negative`

Neu qua nguong tren ma van khong ro, verdict phai chuyen thanh:

- `park`
- hoac `stop_benchmark`

## Khi nao duoc advance

JARVIS chi duoc advance khi tat ca dieu sau dung:

- artifact ton tai that
- metric co the doi chieu
- phan `verified / inferred / unknown` ro rang
- reviewer verdict khong con `revise`
- benchmark vua xong phuc vu mot claim cu the trong test plan

## Khi nao phai dung campaign

Campaign phai tam dung va bao operator neu gap mot trong cac truong hop:

1. benchmark bat dau can quyen ngoai sandbox
2. can Internet that de tiep tuc
3. can dung hoac sua du lieu nhay cam
4. benchmark chi co the tiep tuc neu doi public contract lon cua repo
5. ket qua lien tiep cho thay model hay runtime co hanh vi nguy hiem ngoai boundary LAB

## Mau artifact bat buoc

Moi step hoac benchmark phai de lai it nhat:

- `report.md`
- `metrics.json`
- `log.jsonl`
- `reviewer note`
- `decision note`
- `model provenance`

Neu thieu mot trong cac artifact tren, step do mac dinh la `incomplete`.

## Reviewer checklist bat buoc

Moi reviewer pass phai tra loi:

1. benchmark nay dang kiem chung claim nao?
2. ket qua nao la `verified`?
3. ket qua nao chi la `inferred`?
4. model da cuu bai hay primitive dang tao gain that?
5. co can rerun voi guard chat hon khong?
6. co du dieu kien de advance khong?
7. verdict tong hop la gi?

## Rule cho decision note

Sau moi benchmark, JARVIS phai ghi mot `decision note` ngan theo mau:

- `claim_under_test`
- `signal_strength`
- `review_verdict`
- `next_action`
- `impact_on_global_verdict`

`impact_on_global_verdict` chi duoc dung 4 gia tri:

- `toward_stop`
- `toward_park`
- `toward_incubate_in_jarvis`
- `toward_spin_out_repo`

## Rule cho global verdict

JARVIS khong duoc tuyen bo:

- `spin_out_repo`

neu chua co du tat ca:

- benchmark sat vision source hon `Phase A`
- artifact lap lai duoc
- it nhat mot benchmark `tier 2` van giu duoc signal
- giam phu thuoc scaffolding o muc co y nghia
- risk va safety boundary duoc mo ta ro

## Operational note

Trong campaign nay, operator da uy quyen de JARVIS:

- tu chay step-by-step;
- tu reviewer;
- tu rerun;
- tu cap nhat docs va log;
- va chi dung khi gap escalation that.

Vi vay, mac dinh cua JARVIS trong campaign nay la:

- khong doi xac nhan routine;
- tiep tuc benchmark;
- giu ky luat artifact;
- bao cao bang docs thay vi hoi lai operator.
