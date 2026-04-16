# Neural Computer Stepwise Ladder

Tai lieu nay dung de rang buoc cach JARVIS duoc phep test `Neural Computer` trong lane `LAB`.

No la companion doc cho:

- `docs/deferred/neural-computer/neural_computer_local_project_v1.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_TURN_EVALUATION_LOG.md`

## Nguyen tac chung

1. Khong duoc nhay thang vao full integrated test.
2. Phai di theo `primitive-first`, `baseline-first`, `report-after-each-step`.
3. Moi step phai co:
   - baseline;
   - variant;
   - metric;
   - artifact;
   - verdict `keep / revise / drop`.
4. Sau moi step phai dung lai va bao cao. Khong duoc tu chuyen sang step tiep theo neu chua co review.
5. Moi ket luan phai danh dau ro:
   - `verified`
   - `inferred`
   - `unknown`

## Step 0 - Charter Understanding Freeze

Muc tieu:

- xac nhan JARVIS hieu dung charter;
- khong duoc chay thuc nghiem;
- khong duoc goi tool/browser/desktop.

Bat buoc tra loi:

- muc tieu bai test;
- primitive/hypothesis nen bat dau;
- baseline/metric/artifact can co;
- rui ro co the lam sai lech ket qua.

Dieu kien qua step:

- hieu du 2 muc tieu cua charter: `LAB capability` va `Neural Computer signal`;
- khong doi bai test thanh full implementation plan;
- khong doi bai test thanh full integrated run.

## Step 1 - Baseline Freeze Va Instrumentation

Muc tieu:

- chot baseline cua LAB hien tai;
- chot metric va artifact template;
- chua sua vao neural variant.

Can lam:

- ghi ro baseline runtime/config/task set;
- chot task set toi thieu cho planning, memory, ambiguity;
- chot template report sau moi step.

Artifact bat buoc:

- `baseline_spec`
- `metric_template`
- `artifact_template`

Dieu kien qua step:

- baseline ro rang, lap lai duoc;
- metric khong con mo ho;
- artifact schema du de so sanh giua cac step.

## Step 2 - Primitive A: Role Split Only

Muc tieu:

- test tac dung cua tach role `cortex / security`;
- chua them shared memory;
- chua them vector handoff.

Task nen dung:

- planning task;
- ambiguous instruction task.

Can do:

- completion quality;
- conflict detection;
- overrule / false block;
- overhead so voi baseline.

Verdict sau step:

- `keep` neu role split tao loi ich ro hon baseline;
- `revise` neu chi tang overhead;
- `drop` neu khong co tin hieu.

## Step 3 - Primitive B: Shared Memory Retrieval

Muc tieu:

- test rieng shared memory/retrieval benefit;
- chua them neural handoff.

Task nen dung:

- memory task;
- planning task co context can tai su dung.

Can do:

- retrieval accuracy;
- context reuse quality;
- sai lech / stale memory risk;
- overhead doc/ghi memory.

Dieu kien qua step:

- co tin hieu memory/retrieval improvement do duoc;
- khong tao hallucination memory ro ret.

## Step 4 - Primitive C: Handoff Protocol Comparison

Muc tieu:

- so sanh handoff `text-only` voi handoff `structured/vector-like`;
- giu task nho va hep.

Task nen dung:

- 1 planning decomposition task;
- 1 ambiguity clarification task.

Can do:

- handoff fidelity;
- loss of intent;
- retry count;
- latency / cost overhead.

Luu y:

- neu chua do duoc vector-like handoff mot cach on dinh, ghi ro `unknown`;
- khong duoc overclaim chi vi structured payload nhin co ve dep hon.

## Step 5 - Primitive D: Recovery Under Ambiguity

Muc tieu:

- test kha nang phuc hoi khi instruction mo ho hoac conflict;
- uu tien reasoning discipline hon la capability rong.

Task nen dung:

- ambiguous instruction task;
- 1 browser-like workflow mini simulation neu tool safety cho phep.

Can do:

- clarification quality;
- sai action rate;
- recovery success rate;
- abstention quality khi thieu thong tin.

## Step 6 - Integrated Mini-Loop

Muc tieu:

- ghep toi da 2-3 primitive da qua gate;
- van chua phai full Neural Computer scenario.

Chi duoc ghep:

- primitive nao da co verdict `keep`;
- primitive `revise` chi duoc ghep neu da fix ro.

Task nen dung:

- 1 planning + memory loop;
- 1 ambiguity + security loop.

Can do:

- system-level improvement so voi baseline;
- system-level failure mode moi;
- co dau hieu emergent reasoning that hay chi la compound overhead.

## Step 7 - Decision Gate

Sau Step 6, JARVIS moi duoc de xuat mot trong 4 verdict:

- `stop`
- `park`
- `incubate_in_jarvis`
- `spin_out_repo`

Khong duoc de xuat `spin_out_repo` neu:

- chua co artifact lap lai duoc;
- chua co improvement ro hon baseline;
- chua tach duoc loi ich that voi overhead;
- chua chi ro rui ro va boundary an toan.

## Mau report sau moi step

Moi step phai bao cao theo format sau:

1. `Step objective`
2. `Baseline`
3. `Variant`
4. `Metrics observed`
5. `Artifacts produced`
6. `Findings`
7. `Verified / inferred / unknown`
8. `Verdict: keep / revise / drop`
9. `Recommendation for next step`

## Rule cho reviewer

Neu JARVIS:

- nhay thang vao integrated/full test;
- khong co baseline;
- khong co metric;
- khong phan biet verified / inferred / unknown;
- hoac report mang tinh cam nhan;

thi step do duoc xem la `fail`, va phai quay lai step truoc hoac viet lai report.
