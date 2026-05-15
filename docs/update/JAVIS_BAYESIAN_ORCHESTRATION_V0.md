# JAVIS Bayesian Orchestration V0

Cap nhat: 2026-05-05

Tai lieu nay chuyen hoa y tuong trong `docs/Bao.md` thanh roadmap ky thuat co the trien khai dan tren JARVIS hien tai.

Muc tieu khong phai la viet lai toan bo orchestrator. Muc tieu la them mot lop `belief layer v0` ben tren route/runtime da co, de JARVIS bat dau ra quyet dinh dua tren uncertainty o task level thay vi chi dua tren heuristic + gate + route.

## 0. Checklist trang thai nhanh

### Da xong

- [x] Tao `belief_summary` co `task_type`, `hypotheses`, `observations`, `decision`
- [x] Tao `belief_reliability.py` va tach reliability weight ra module rieng
- [x] Tao `belief_update.py` de update passive-only belief state
- [x] Tao `belief_policy.py` de so sanh `belief_action` voi `runtime_action_family`
- [x] Thread `belief_summary` qua finalize path chung
- [x] Thread `belief_summary` qua short-circuit `web`
- [x] Thread `belief_summary` qua office finalize path rieng
- [x] Thread `belief_policy_summary` qua `web`, `office`, `lab`
- [x] Co runtime/event trace assertion cho `belief_policy_evaluated` o `web`, `office`, `lab`
- [x] `web` da co structured observation (`web_search`) va passive `fetch_more`
- [x] `office` da co structured observation (`office_action`) va passive scoring rieng
- [x] `lab` da co structured observation (`lab_runtime`) va passive `fail_closed`

### Dang lam / da mo mot phan

- [~] `Pha 1 - Passive recommendation`
- [~] `web` recommendation da doc duoc empty-result / grounding-gap, nhung chua doc het cac signal runtime sau crawl/article
- [~] `lab` recommendation da doc blocked runtime, nhung chua doc sau cac signal readiness/result reliability khac
- [~] `office` recommendation da doc payload/confirm/complete, nhung chua co mismatch analytics tong hop
- [~] `Pha 2 - Guarded control` moi chi bat dau o boundary hep nhat (`fail_closed` cho blocked LAB, `fetch_more` cho web short-circuit)

### Chua xong

- [x] Gom mismatch analytics tu event `belief_policy_evaluated`
- [x] Lam giau hon structured observations cho `web` sau search/crawler/article pipeline
- [x] Lam giau hon structured observations cho `lab` ngoai `lab_runtime_blocked`
- [x] Chon 1 guarded-control rule nho de ap dung ngoai boundary hep da co
- [x] Bat dau logging/calibration loop cho reliability weights

### Danh gia nhanh

- `Pha 0`: gan nhu xong
- `Pha 1`: da co khung chinh, chua xong analytics va richness cho moi lane
- `Pha 2`: moi bat dau rat hep
- `Pha 3`: chua bat dau

## 1. Tinh trang hien tai

JARVIS hien da co cac khoi sau:

- route authority tap trung o `domains/action_router/reducer.py`
- runtime orchestration tach thanh stage cho route, desktop pending, reasoning, finalize
- control gate cho `critical`, `experiment`, `desktop confirmation`
- fail-closed semantics cho office/web/lab runtime khong san sang
- grounding, reasoning advisory, routing snapshot, trace metadata
- runtime suite green o muc `263 passed, 28 subtests passed`

Noi cach khac, JARVIS da co boundary orchestration kha ro. Day la nen de dat belief layer o tang ngoai, dung voi tinh than bai bao trong `Bao.md`.

Nhung hien tai JARVIS chua co:

- latent task state ro rang
- posterior update sau moi observation
- reliability weight cho tung tool/source
- utility/value-of-information policy
- belief summary duoc mang xuyen turn

## 2. Nguyen tac thiet ke V0

V0 phai giu 4 nguyen tac:

1. Khong dap lai runtime hien co.
2. Khong thay route authority hien tai.
3. Chi chen them belief state o cac lane gia tri cao.
4. Moi buoc deu co metadata va test de kiem chung.

V0 duoc xem la thanh cong neu:

- belief layer chi ra duoc JARVIS dang tin vao gia thuyet nao
- JARVIS co the giam overconfident tool hop
- JARVIS co them tieu chi dung/hoi them/leo thang ngoai heuristic co dinh
- khong lam vo route/runtime suite hien co

## 3. Pham vi V0

Khong lam Bayes full tong quat cho moi task ngay tu dau. V0 chi nen cover 3 nhom co gia tri cao va da co runtime surface ro:

### 3.1 LAB lane

Latent state so cap:

- `goal_is_valid`
- `environment_ready`
- `experiment_result_reliable`
- `safe_to_continue`

Observation co san:

- `lab_runtime` readiness
- sandbox execution result
- judge score
- failure analyzer result
- code review / critic review

### 3.2 Web research lane

Latent state so cap:

- `query_requires_fresh_web`
- `source_set_sufficient`
- `answer_grounded_enough`
- `need_more_fetch`

Observation co san:

- route envelope web
- fetch/browser-session result
- article extraction result
- grounding contract
- reasoning advisory

### 3.3 Office side-effect lane

Latent state so cap:

- `intent_is_side_effecting`
- `payload_complete`
- `confirmation_sufficient`
- `execution_safe`

Observation co san:

- office route
- pending_action metadata
- office module result
- confirmation reply

## 4. Belief state V0 de xuat

Khong dung posterior tren model parameters. V0 can mot task belief state nho, minh bach, serializable.

De xuat shape:

```python
{
  "task_type": "lab|web_research|office_side_effect",
  "hypotheses": [
    {"id": "h1", "label": "...", "belief": 0.62},
    {"id": "h2", "label": "...", "belief": 0.28},
    {"id": "h3", "label": "...", "belief": 0.10},
  ],
  "observations": [
    {
      "source": "lab_runtime|crawler|browser_fetch|judge|office_action",
      "kind": "runtime_status|fetch_result|judge_score|confirmation_reply",
      "reliability": 0.0,
      "summary": "..."
    }
  ],
  "decision": {
    "recommended_action": "continue|stop|ask_confirm|fetch_more|fail_closed",
    "confidence": 0.0,
    "reason": "..."
  }
}
```

V0 khong can xac suat hoc thuat phuc tap. Chi can:

- normalize ve tong = 1
- update theo score/rule don gian
- co reliability weight rieng theo source

## 5. Reliability weight V0

V0 nen bat dau bang weight thu cong + co so cap nhat sau.

Vi du:

- lab runtime readiness cache: 0.95
- sandbox execution result: 0.90
- unit test / judge score: 0.85
- browser fetch raw content: 0.75
- browser session observe current page: 0.70
- retrieval tom tat tu LLM: 0.45
- self-query / reasoning advisory: 0.40
- user short confirmation reply: 0.60

Ban dau weight de o config hoac module constants la du. Chua can online learning ngay.

## 6. Decision policy V0

V0 chua can utility theory day du. Co the dung utility rule heuristic co trong so:

- neu belief cho `environment_ready` qua thap -> fail-closed
- neu belief cho `source_set_sufficient` chua dat nguong -> fetch them
- neu belief cho `payload_complete` thap nhung task co side effect -> hoi lai / confirm
- neu belief cho `experiment_result_reliable` thap -> stop va bao cao unverified

Muc tieu cua phan nay la thay cau hoi:

- "co route roi thi cu di tiep"

bang:

- "co route roi, nhung belief hien tai co du de di tiep khong?"

## 7. Noi cam vao runtime hien co

Khong nen cam belief layer vao reducer route core. Diem hop ly nhat hien tai la sau khi da co route/control nhung truoc khi finalize ket qua.

De xuat cac diem gan:

### 7.1 `kernel_stage_runner.py`

Tai day hien da co:

- `intent`
- `control`
- `flow_id`
- `reasoning_advisory`

Day la diem hop ly de tao belief scaffold ban dau.

### 7.2 `orchestrator_finalize_stage.py`

Tai day da co day du context de quyet dinh:

- direct self response
- control gate response
- lab execution branch
- grounding contract
- knowledge hits

Belief decision co the duoc dung tai day de chon:

- tra loi ngay
- fetch them
- fail-closed
- yeu cau confirm

### 7.3 `kernel_coordination.py`

Noi nay hien da publish coordination metadata. V0 co the chen them `belief_summary` vao day de xuyen turn va xuyen trace.

## 8. Artifact can them cho V0

Toi thieu can co cac module sau:

- `ecosystem/runtime/belief_state.py`
  - dataclass / schema cho belief state
- `ecosystem/runtime/belief_observations.py`
  - mapping tool result -> observation
- `ecosystem/runtime/belief_reliability.py`
  - reliability weight table
- `ecosystem/runtime/belief_update.py`
  - update belief tu observations
- `ecosystem/runtime/belief_policy.py`
  - recommended action tu belief state

Trang thai cap nhat:

- `belief_state.py`, `belief_reliability.py`, `belief_update.py` da ton tai
- `belief_policy.py` da ton tai o muc passive-only: danh dau `aligned/mismatch` giua belief recommendation va runtime action family, chua override behavior
- `belief_update.py` hien la passive-only: chuyen observation -> normalized hypotheses + decision summary
- `belief_update.py` da bat dau suy ra `decision.recommended_action` phong phu hon cho mot so truong hop:
  - `web_research + need_more_fetch` -> `fetch_more`
- `lab + blocked runtime observation` -> `fail_closed`
- `belief_state.py` da bat dau suy ra `fail_closed` cho case `lab_runtime_blocked` o short-circuit LAB runtime path
- `belief_state.py` va `turn_handler_surface_helpers.py` da bat dau dua structured `lab_runtime` observation vao belief summary:
  - `status`
  - `writable_lab_ready`
  - `effective_mode`
  - `reason`
- `turn_handler_surface_helpers.py` va `navigation_read_stage.py` gio da dua structured `web_search` observation vao belief summary:
  - `search_status`
  - `crawler_status`
  - `article_status`
  - `article_count`
  - `primary_url`
- `office_turns.py` gio da dua structured `office_action` observation vao belief summary:
  - `status`
  - `mode`
  - `payload_ready`
  - `pending`
  - `recipient`
  - `subject`
  - `summary`
- `belief_update.py` gio da doc `web_search` observation theo kieu passive-only:
  - `article_count=0` -> day belief sang `need_more_fetch`
  - completed web search co article count huu ich khong bi coi nham la empty-result
- `belief_update.py` gio da doc `office_action` observation theo kieu passive-only:
  - `payload_ready=true` -> tang tin vao `payload_complete`
  - `status=needs_confirmation` / `pending=true` -> tang tin vao `confirmation_sufficient`
  - `status=completed` -> tang tin vao `execution_safe`
- runtime chua dung `belief_update.py` de override hay gate response

Co the bat dau cuc nho, khong can dep ngay.

## 9. Ke hoach trien khai theo pha

### Pha 0. Metadata-only

Muc tieu:

- tao belief summary ma chua can doi flow

Trang thai hien tai:

- da co `ecosystem/runtime/belief_state.py` de build `belief_summary` metadata-only
- da co `ecosystem/runtime/belief_reliability.py` de tach reliability weight khoi summary builder
- `belief_summary` da duoc thread qua `kernel_stage_runner.py`, `kernel_coordination.py`, `orchestrator_response_stage.py`
- `belief_summary` da duoc mo rong qua cac finalize path ngoai reasoning stage:
  - `ecosystem/runtime/turn_handler_surface_helpers.py` cho short-circuit `web`
  - `ecosystem/runtime/office_turns.py` cho office finalize path rieng
- `belief_policy_summary` da duoc thread qua cung 3 boundary tren de so sanh belief recommendation voi runtime action family
- `lab` short-circuit path `lab_runtime_blocked` gio da co passive `fail_closed` summary va aligned policy logging
- `web` short-circuit path gio da mang structured `web_search` observation vao `belief_summary.observations`, thay vi chi dua vao route/advisory marker
- `office` finalize path gio da mang structured `office_action` observation vao `belief_summary.observations`, thay vi chi dua vao `intent_control` + pending marker
- `web`, `office` va `lab` da co runtime assertion cho event `belief_policy_evaluated` va `turn_completed` ngay tai direct finalize boundary
- chua tham gia vao runtime decision policy; chi xuat hien trong trace/event/result/meta
- da validate bang runtime slice hep:
  - `tests/runtime/test_orchestrator_self_model_stage.py`
  - `tests/runtime/test_orchestrator_control_stage.py`
  - `tests/runtime/test_orchestrator_web_stage.py`
  - `tests/runtime/test_orchestrator_office_stage.py`
- da co unit test rieng cho metadata-only belief scaffold:
  - `tests/runtime/test_belief_state.py`

Lam:

- them `belief_summary` vao turn metadata
- ghi observation tu LAB/web/office result
- chua thay doi decision runtime

Trang thai validate gan nhat:
- focus slice cho self-model/control metadata: `23 passed`
- focus slice cho `web` / `office` / `lab` finalize boundary va trace contract: `17 passed`
- focus slice cho belief update/policy + lane-specific observations: `16 passed`
- regression slice hien tai cho belief/runtime da cham: `50 passed`

Done khi:

- khong vo runtime suite
- co the doc duoc belief summary trong trace/result

### Pha 1. Passive recommendation

Muc tieu:

- belief layer dua ra `recommended_action` nhung chua ep runtime phai theo

Lam:

- tinh reliability-weighted observations
- tao recommended action cho `lab`, `web research`, `office side-effect`
- log sai khac giua runtime action va belief recommendation

Trang thai hien tai:

- `belief_policy_summary` da phan loai runtime action family o muc bao thu:
  - `ask_confirm` khi co `pending_action` hoac `control_mode=critical`
  - `fetch_more` cho mot so web fetch/search finalize path ro rang
  - `fail_closed` cho `lab_runtime_blocked`
  - con lai xem nhu `continue`
- `web` lane:
  - co structured `web_search` observation
  - co passive `fetch_more` cho grounding-gap va empty-result that (`article_count=0`)
  - co trace-contract test cho `belief_policy_evaluated`
  - da them structured signal sau search/crawler/article pipeline:
    - `headline_count`
    - `source_count`
    - `extracted_article_count`
    - `article_content_chars`
    - `has_crawl_signal`
- `office` lane:
  - co structured `office_action` observation
  - co passive scoring rieng cho payload readiness / confirmation / execution-safe
  - co trace-contract test cho `belief_policy_evaluated`
  - guarded-control da duoc mo rong them cho office finalize path:
    - co `pending_action` hoac belief `ask_confirm` -> materialize `control_mode=critical`
- `lab` lane:
  - co structured `lab_runtime` observation (`status`, `writable_lab_ready`, `effective_mode`, `reason`)
  - co passive `fail_closed` tu blocked runtime observation
  - co trace-contract test cho `belief_policy_evaluated`
  - da them `lab_execution` observation o finalize chung voi signal:
    - `content_status`
    - `grounding_mode`
    - `grounding_confidence`
    - `grounding_confidence_bucket`
    - `knowledge_hits`
- mismatch analytics da duoc gom thanh `belief_policy_analytics` va thread qua:
  - result payload
  - assistant history meta
  - event `turn_completed`
  - event `belief_policy_evaluated`
- `belief_policy_analytics` hien co cac field co the tong hop truc tiep:
  - `alignment_state`
  - `mismatch`
  - `mismatch_kind`
  - `task_type`
  - `belief_action`
  - `runtime_action_family`
  - `confidence`
  - `confidence_bucket`
- da bat dau calibration logging cho reliability loop:
  - append event vao `runtime/state/belief_reliability_events.jsonl`
  - cap nhat aggregate theo `observation source` trong `runtime/state/belief_reliability_summary.json`
- guarded control moi chi duoc materialize o boundary hep nhat:
  - `lab_runtime_blocked` -> `control_mode=fail_closed`
  - web short-circuit `fetch_more` -> `control_mode=fetch_more`
  - finalize chung `web_research + weak grounding` -> `control_mode=fetch_more`
  - office finalize `ask_confirm` -> `control_mode=critical`

Done khi:

- co du lieu de xem policy nao hay bi lech

### Pha 2. Guarded control

Muc tieu:

- de belief layer tham gia mot so quyet dinh fail-closed/ask-confirm/fetch-more

Lam:

- neu belief thap hon nguong thi chan finalize hoac doi sang cautious response
- chi ap dung cho lane da chon san, khong override route truth

Trang thai hien tai:

- da co guarded-control buoc dau cho `lab_runtime_blocked` tai `turn_handler_surface_helpers.py`
- `lab_runtime_blocked` da materialize thanh `control_mode=fail_closed` nhat quan trong result/meta/events
- web short-circuit turn co belief recommendation `fetch_more` da materialize thanh `control_mode=fetch_more` nhat quan trong result/meta/events
- cac thay doi nay van khong doi route truth; chi lam ro semantics o boundary runtime

Done khi:

- giam duoc overconfident answer / under-grounded answer

### Pha 3. Online calibration

Muc tieu:

- cap nhat reliability weight dua tren ket qua that

Lam:

- them logging outcome -> source reliability
- cap nhat weight offline truoc, online sau

Done khi:

- JARVIS bat dau hoc nguon nao dang tin hon theo domain

## 10. Test plan V0

Can test rieng, khong tron voi toan bo runtime ngay lap tuc.

De xuat:

- `tests/runtime/test_belief_state.py`
- `tests/runtime/test_belief_update.py`
- `tests/runtime/test_belief_policy.py`
- `tests/runtime/test_belief_lab_lane.py`
- `tests/runtime/test_belief_web_lane.py`
- `tests/runtime/test_belief_office_lane.py`

Invariant quan trong:

- belief layer khong duoc doi route truth
- belief layer khong duoc bo qua control gate
- belief layer chi duoc tang muc than trong, khong duoc tang muc side effect tu dong
- khi uncertainty cao, he thong phai hoi them, fetch them, hoac fail-closed

## 11. Nhung dieu chua lam trong V0

V0 chu y khong om qua nhieu:

- khong lam Bayes tren token
- khong huan luyen posterior tren model parameters
- khong lam agent marketplace tong quat
- khong lam multi-agent planner tong quat cho moi domain
- khong thay reducer route hien tai bang Bayesian router

Day la V0 de xac nhan huong, khong phai phien ban cuoi.

## 12. Dinh nghia thanh cong

V0 thanh cong neu sau 1 dot nho JARVIS co the noi ro hon:

- Toi dang tin vao gia thuyet nao?
- Toi dang thieu evidence gi?
- Toi co nen goi them tool khong?
- Toi co nen dung lai va fail-closed khong?
- Nguon nao dang duoc tin nhieu nhat va vi sao?

Neu chua tra loi duoc 5 cau hoi nay, thi chua the goi la Bayesian orchestration du chi moi o muc toi thieu.

## 13. Buoc khoi dong de xuat

Neu bat dau ngay trong repo nay, thu tu hop ly nhat la:

1. Tao `belief_state.py` + `belief_reliability.py`
2. Tao `belief_summary` metadata o `kernel_stage_runner.py`
3. Khoa behavior metadata-only bang `tests/runtime/test_belief_state.py`
4. Chi cover truoc cho `lab` lane roi mo rong tiep sang `web research` va `office side-effect`
5. Sau do moi them `belief_update.py` va `belief_policy.py`

Day la cach it rui ro nhat de di tu JARVIS hien tai sang mot orchestrator co uncertainty model, ma khong vo nhung gi runtime dang lam tot.