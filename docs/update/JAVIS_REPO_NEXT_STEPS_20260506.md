# JAVIS Repo Next Steps

Cap nhat: 2026-05-06

Tai lieu nay la ban chot duy nhat cho cau hoi: repo hien tai con can lam gi tiep theo.

No gom lai phan actionable con song tu:

- `JAVIS_BAYESIAN_ORCHESTRATION_V0.md`
- `JAVIS_AGI_BLUEPRINT_EXECUTION_CHECKLIST.md`
- `JARVIS_ARCHITECTURE_OVERLAP_REVIEW_20260503.md`
- cac ban tom tat/release/KPI/van hanh da viet trong ngay 2026-05-06

Tai lieu nay khong lap lai phan bao cao trinh bay. Muc tieu la chot backlog ky thuat gan nhat de tiep tuc lam repo.

## 0.1 Ket qua quet dut diem ngay 2026-05-06

Da quet lai repo theo 3 nhom: import legacy, artifact runtime/status da retire, va tai lieu/boundary con giu shim.

Ket qua can chot ro:

- import legacy root package da duoc chan bang gate kien truc (`tests/architecture/test_architecture_import_policy.py`)
- nhung shim legacy van con ton tai co chu dich o boundary docs:
   - `ecosystem/domains/memory/README.md` van xac nhan alias qua `ecosystem.memory`
   - `ecosystem/domains/desktop_control/README.md` van xac nhan alias qua `ecosystem.execution`
- cum `evaluation_layer` chua retire xong:
   - `ecosystem/evaluation_layer/readiness/product_readiness.py` van coi `latest_capability_matrix.json`, `latest_soak_run.json`, `latest_office_flow_regression.json`, `latest_desktop_control_flow.json` la gate song
   - `ecosystem/evaluation_layer/regression/registry.py` van dang dang ky `office_flow_regression_pack` va `desktop_control_flow_pack`
   - `tests/system/test_upgrade_foundation.py` van tao `latest_capability_matrix.json` va `latest_soak_run.json` nhu mot phan foundation test

He qua:

- khong the noi la repo da retire xong cum benchmark/eval cu
- khong nen xoa mu dong cac artifact/gate cu cho den khi co strategy thay the ro rang
- backlog tiep theo phai coi `evaluation_layer` la mot migration slice that, khong chi la cleanup docs

## 0.2 Bo sung danh gia repo sau review truc tiep

Sau khi doc repo va chay quick gate, co 3 phat hien can dua vao backlog ngay:

1. `ScopeResolver` dang lech voi test layout moi
   - `ecosystem/intelligence/graph/scope_resolver.py` hien chi quet `tests/test_*.py` o root
   - repo da chuyen sang `tests/**/test_*.py` theo boundary
   - he qua la `python -m pytest tests/architecture -q` dang fail o `tests/architecture/test_repo_graph_view.py`
   - day khong phai debt ly thuyet; day la regression co the tai hien bang gate kien truc

2. CLI entrypoint hien tai da hong
   - `README.md` van huong dan `python main.py`
   - `scripts/run_cli.ps1` van goi `python main.py`
   - nhung `main.py` da khong con ton tai trong repo
   - neu khong chot lai entrypoint that hoac retire hn CLI path nay, docs va launcher hien tai dang dan nguoi dung vao duong chet

3. self-audit/self-model van mang gia dinh cu ve entrypoint
   - `ecosystem/self_upgrade/self_audit.py` van giu `main.py` trong `CRITICAL_PATHS`
   - `apps/cli.py` thuc te chi la stub thong bao CLI interactive dang bi tat tam thoi
   - nghia la lop tu mo ta he thong da lech voi repo that sau dot refactor

Ket luan can chot them:

- ngoai backlog lon ve namespace/eval strategy, repo con co 1 lop debt nho nhung rat nen don ngay: `entrypoint + gate hygiene`
- cum nay nen duoc dua vao uu tien som vi no anh huong truc tiep den:
  - quick gate kien truc
  - tai lieu README
  - launcher/script cho nguoi dung local
  - snapshot self-audit/self-model

## 0.3 Cap nhat tien do sau dot don gate ngay 2026-05-08

Cum `entrypoint + gate hygiene` da duoc xu ly xong va khong con la backlog mo.

Da chot cac diem sau:

- `ScopeResolver` da quet dung `tests/**/test_*.py`, gate kien truc da xanh lai
- `README.md`, `scripts/run_cli.ps1`, `apps/cli.py`, va `ecosystem/self_upgrade/self_audit.py` da bo tham chieu `main.py` da chet va dong bo theo entrypoint hien tai
- da co 3 gate script ro rang: `run_architecture_gate.py`, `run_surface_gate.py`, `run_workflow_gate.py`
- da don not cac regression phat sinh trong `google_workspace`, `web search`, `telegram voice`, LAB route fail-closed, va contract gating cho connector/tool registry

Trang thai xac minh hien tai:

- `python scripts/run_architecture_gate.py --collect-only` xanh
- `python scripts/run_surface_gate.py --full` xanh: `300 passed`
- `python scripts/run_workflow_gate.py --full` xanh: `475 passed, 28 subtests passed`

Ket luan cap nhat:

- khong can giu `entrypoint + gate hygiene` nhu mot muc uu tien rieng nua
- 3 gate nho da ton tai va dang la duong chay boundary co the tin cay
- uu tien tiep theo nen quay lai dung cac cum lon hon: namespace migration, eval strategy, coordinator debt

## 1. Ket luan nhanh

Repo hien tai da xong mot cum quan trong:

- Bayesian Orchestration V0 da hoan tat va regression cho slice runtime/routing da xanh.
- Office/Web/Lab/Desktop da co boundary ro hon va da duoc thread qua belief/finalize path.
- Runtime route authority da sach hon so voi truoc.

Nhung repo van chua o trang thai "chot kien truc". Sau khi quet lai code va cac ban MD hien co, viec con lai tap trung vao 5 cum lon:

1. Chot nhanh refactor namespace va extraction dang mo dang.
2. Dung bo gate test nho, song ro cho runtime/skill/workflow.
3. Don debt sau khi retire `lab/benchmarks`, `evals`, `registry`, `serving`, `voice`, `self_model` legacy.
4. Mo them surface dieu khien bang voice va 1-2 thiet bi IoT o scope hep, co gate va confirmation ro rang.
5. Chot lai tai lieu song: giu tai lieu roadmap/checklist can thiet, bo cac ban report/tom tat trung lap.

## 2. Phan da xong, khong uu tien nua

### 2.1 Bayesian V0

Khong tiep tuc coi day la viec dang mo chinh nua. Trang thai hien tai:

- da co `belief_summary`, `belief_policy_summary`, `belief_policy_analytics`
- da thread qua `web`, `office`, `lab`
- da co calibration log bat dau
- regression focused va broader subset da xanh

Viec con lai cho belief layer chi con o muc cai tien, khong phai blocker cho repo:

- tuning reliability weights
- tong hop mismatch analytics theo lane
- can nhac belief xuyen turn o pha sau

### 2.2 Cac ban tom tat/phat hanh trong ngay 2026-05-06

Nhom tai lieu nay chu yeu phuc vu bao cao/trinh bay, khong con la nguon backlog ky thuat:

- exec summary
- release note
- KPI framework
- ghi chu van hanh
- tom tat trinh bay
- ban mo ta "JARVIS da lam duoc gi"

Noi dung can giu lai tu nhom nay da duoc rut gon vao tai lieu nay duoi dang ket luan va uu tien ky thuat.

## 3. Backlog chinh can lam tiep

## 3.1 Uu tien 1 - Chot refactor namespace va extraction

Day la blocker ky thuat lon nhat hien tai.

Qua scan repo thay ro mot dot migration dang dien ra:

- `ecosystem.llm` -> `ecosystem.intelligence.llm_serving`
- `ecosystem.memory` -> `ecosystem.domains.memory`
- `ecosystem.self_model` -> `ecosystem.intelligence.self_model`
- `ecosystem.execution` -> `ecosystem.skills` hoac `ecosystem.domains.desktop_control`
- `ecosystem.governance` -> `ecosystem.governance_layer.policies`
- `ecosystem.seaf` -> `ecosystem.intelligence.agents`

Ngoai ra, nhieu runtime stage da duoc tach file:

- office stages
- web route/read/action/memory stages
- orchestrator stages
- kernel control/prompt utilities

Viec can lam tiep:

- quet toan bo import con tro ve namespace legacy va chuyen not sang namespace moi
- xac nhan moi file bi doi namespace deu co compatibility seam hoac da cap nhat call site
- bo not dead helper, dead wrapper, va dead compatibility import neu khong con caller thuc te
- chot mot ban mapping namespace cu -> moi vao repo memory hoac docs architecture

Done khi:

- khong con import song song cu/moi cho cung mot abstraction
- runtime khong con phu thuoc vao module da xoa
- khong con file coordinator giu qua nhieu compat shim khong can thiet

## 3.2 Uu tien 2 - Tao test gate nho theo nhom boundary

`JAVIS_AGI_BLUEPRINT_EXECUTION_CHECKLIST.md` van con mot nhom viec dung dang mo:

- quick gate cho architecture/import + runtime smoke
- skill gate rieng cho office, desktop/web, memory, skills, connectors
- workflow gate rieng cho chat routing, autonomy lifecycle, self-upgrade/promotion

Huong nay da duoc thuc thi o muc tooling co ban, khong con o trang thai de xuat nua.

3 gate da duoc tach ro rang:

1. `architecture_gate`
   - import hygiene
   - legacy namespace detection
   - runtime smoke nho

2. `surface_gate`
   - office
   - web/desktop
   - memory
   - skill dispatch

3. `workflow_gate`
   - routing snapshot
   - autonomy lifecycle
   - self-upgrade/promotion path

Trang thai sau khi chot gate:

- gate kien truc import da ton tai roi qua `tests/architecture/test_architecture_import_policy.py`
- da dong goi thanh command nho cho `architecture`, `surface`, `workflow`
- `surface --full` va `workflow --full` da xanh lai sau dot don regression ngay 2026-05-08

Done khi:

- co command ro cho tung gate
- moi gate chay nhanh, co muc dich ro
- khong phai dua vao full-suite de bat loi import/refactor co ban

Trang thai: da dat cho nhom gate co ban. Viec con lai chi la mo rong va giu gate sach khi them boundary moi.

## 3.3 Uu tien 3 - Don debt sau khi retire LAB benchmark/eval cu

Repo da xoa mot cum lon:

- `lab/benchmarks/*`
- `lab/docker/*`
- `lab/evals/*`
- `lab/datasets/*`
- `lab/reports/*`
- nhieu script eval/soak/capability matrix/offfice flow regression cu
- `ecosystem/registry/*`
- `ecosystem/serving/*`
- `ecosystem/voice/*`
- `ecosystem/self_model/*`
- `ecosystem/seaf/*`

Phan xoa nay hop ly theo huong kien truc moi, nhung repo van can chot 3 viec:

Phat hien sau khi quet that:

- runtime va test chua he cat dut voi cum artifact cu
- `product_readiness.py` hien van dung chinh cac artifact `capability_matrix`, `soak_run`, `office_flow_regression`, `desktop_control_flow`
- `regression/registry.py` va mot nhom system test van xem day la eval song

Vi vay, uu tien 3 thuc chat phai tach thanh 2 buoc:

1. quyet dinh artifact nao con la source of truth tam thoi
2. sau do moi retire hoac doi ten artifact con lai

### a. Xac nhan contract thay the

Can chi ro module nao thay cho module cu:

- benchmark/eval cu da duoc thay bang gi
- registry cu da duoc thay bang gi
- serving policy cu da duoc thay bang gi
- self-model cu da duoc thay bang gi

### b. Don script/startup/status con goi ten artifact cu

Can quet va sua not:

- report/status field con noi `capability_matrix`, `soak`, `office_flow_regression`, `desktop_control_flow`
- startup/recovery script con gia dinh file/artifact cu ton tai
- docs architecture/test readme con nhac `lab/benchmarks` nhu mot runtime path song

### c. Xac dinh chien luoc moi cho benchmark/eval

Hien tai repo da retire benchmark cu khoi runtime path, nhung chua co tai lieu chot:

- benchmark nao con duoc giu
- benchmark nao chi la offline/manual
- benchmark nao khong con duoc dung nua
- artifact nao la evidence chinh cho promotion/gate

Can them mot quyet dinh kien truc rat cu the:

- giu tam thoi `capability_matrix`, `soak_run`, `office_flow_regression`, `desktop_control_flow` lam compatibility gates
hoac
- thay `ProductReadinessRunner`, `EvalRegistry`, `UpgradeFoundationTests`, `promotion/watchdog` sang bo gate moi trong cung mot dot

Khong nen de trang thai nua vung: code runtime da bo, nhung governance va readiness van doi artifact cu.

Done khi:

- khong con runtime health/report nao doi artifact da retire
- co mot tai lieu ro ve benchmark/eval strategy moi

## 3.4 Uu tien 4 - Giam debt trong orchestrator coordinator va office/web coordinators

`JARVIS_ARCHITECTURE_OVERLAP_REVIEW_20260503.md` cho thay huong refactor la dung, nhung chua ket thuc.

Tinh trang hien tai:

- `orchestrator.py` da nhe hon rat nhieu, nhung van la entry coordinator lon
- `office_turns.py` da tach nhieu stage, nhung van con coordination density cao
- `turn_handlers.py` da tach nhieu, nhung van con wiring layer day dac

Viec can lam tiep:

- tiep tuc tach not phan compatibility/wiring con lai ra khoi entry coordinator
- han che them logic moi vao `orchestrator.py`, `office_turns.py`, `turn_handlers.py`
- moi logic moi nen vao stage/helper dung owner

Nguyen tac:

- route truth o route layer
- dispatch truth o surface dispatch stage
- finalize truth o finalize stage
- prompt/system shaping o prompt utils
- compat fallback phai nam rieng, khong tron vao duong strict path

Done khi:

- coordinator file chu yeu dieu phoi, khong giu them policy branch lon moi
- nguoi doc co the lan theo control flow ma khong phai nhay qua qua nhieu compat shim

## 3.5 Uu tien 5 - Them dieu khien JARVIS bang voice va 1-2 thiet bi IoT

Day la uu tien moi can dua vao backlog san pham gan nhat.

Ket qua quet repo hien tai:

- voice khong phai trang giay trang nua
- da co `ecosystem/domains/voice/module.py`
- da co API runtime snapshot o `/tools/voice-pipeline`
- da co wiring qua `apps/api.py`
- da co test cho voice pipeline va channel gateway voice path
- voice hien tai moi dung o muc `STT webhook/channel -> text reply`, chua thanh surface dieu khien full duplex cho JARVIS
- IoT gan nhu chua co boundary rieng: chua thay domain/control lane ro rang cho `mqtt`, `home assistant`, `zigbee`, `matter` hoac device action runtime

Vi vay, thu tu dung phai la:

1. chot voice control lane truoc
2. sau do mo 1-2 IoT device rat hep de kiem chung control path

### 3.5.1 Scope voice nen lam

Khong nen bat dau bang tro ly voice tong quat. Nen gioi han thanh `voice command surface` cho lenh ngan, ro, co xac nhan.

Phase dau chi can cover:

- wake/use trigger ro rang
- STT -> intent/surface routing -> response text
- TTS cho phan hoi ngan neu provider san sang
- command class rat hep:
  - hoi trang thai JARVIS
  - mo dashboard / runtime info
  - office action an toan muc thap
  - IoT action co xac nhan

Khong nen mo rong ngay:

- hoi dap voice dai, nhieu luot, khong transcript
- side effect nguy hiem khong xac nhan
- streaming voice full duplex phuc tap ngay dot dau

### 3.5.2 Scope IoT nen lam

Chi nen chon 1 den 2 thiet bi de kiem chung end-to-end:

- 1 thiet bi read/write don gian: smart plug hoac relay
- 1 thiet bi stateful nhung an toan: den, cong tac, hoac cam bien nhiet do/do am chi doc

Tieu chi chon:

- co local API hoac protocol don gian
- khong phu thuoc cloud bat buoc
- trang thai doc duoc ro rang
- lenh tac dong ngan, de xac nhan va rollback

Uu tien protocol:

- local HTTP webhook
hoac
- MQTT noi bo

Khong nen mo rong ngay sang nhieu thiet bi/nhieu giao thuc.

### 3.5.3 Boundary kien truc de xuat

Can them mot boundary rieng thay vi gan tam vao office hoac desktop:

- `ecosystem/domains/iot/` cho device adapter va state model
- `ecosystem/runtime` co 1 surface route/action stage nho cho IoT
- neu muon di nhanh, co the bat dau bang 1 local skill/service capability truoc roi nang cap thanh domain sau

Nhap mon thuc dung nhat:

- `iot.device_read`
- `iot.device_actuate`
- `iot.device_snapshot`

Moi action write phai co:

- risk class
- confirmation rule
- audit event
- timeout / retry policy
- last known state

### 3.5.4 Gate toi thieu cho voice + IoT

Can co gate rieng ngay tu dot dau, khong doi den khi surface lon moi viet test:

1. `voice_gate`
   - voice pipeline snapshot
   - STT success/fail path
   - channel gateway voice ingress
   - transcript artifact + observability event

2. `iot_gate`
   - fake/local device adapter
   - read state
   - write command with confirmation
   - timeout/fail-closed path

3. `voice_iot_workflow_gate`
   - voice command -> routing -> confirmation -> IoT action
   - transcript + audit + final state snapshot

### 3.5.5 Dinh nghia done cho uu tien nay

Dot dau duoc xem la dat khi:

- co voice command surface chay local on dinh cho lenh ngan
- co 1-2 IoT device adapter local hoac simulator chay duoc
- voice co the dieu khien it nhat 1 IoT action qua duong co confirmation
- moi action IoT write deu co audit, pending/confirm, va fail-closed
- co gate nho rieng cho `voice`, `iot`, `voice_iot_workflow`

### 3.5.6 Thu tu thuc hien de xuat

1. Chot `voice` o muc command surface thay vi chi STT utility.
2. Tao 1 IoT adapter gia lap/local cho smart plug hoac relay.
3. Thread route/control/confirmation cho `iot.device_actuate`.
4. Noi voice command vao IoT workflow co confirmation.
5. Sau khi gate xanh moi can nhac thiet bi thu hai hoac TTS phan hoi tot hon.

## 3.6 Uu tien 6 - Chot hygiene con ton tu checklist

Trong checklist van con cac muc chua xong va nen lam ngay sau refactor/import gate:

- don `__pycache__`, `.pytest_cache`, thu muc rong khi quyen file cho phep
- kiem tra MCP tools thuc te voi session co dinh
- kiem tra cac endpoint health/preflight/status/registry con dung contract sau refactor
- them evidence transcript chat that cho short follow-up neu muon giu claim da on dinh o multi-turn Vietnamese follow-up

Day khong phai blocker kien truc, nhung la hygiene de repo sach va de gate on dinh.

## 4. Thu tu thuc hien de xuat

Khong lam dan trai. Thu tu nen la:

1. Chot import/namespace migration con dang mo.
2. Dung 3 gate hien co (`architecture`, `surface`, `workflow`) de bat not dead import/dead artifact sau dot retire lon.
3. Chot benchmark/eval strategy moi va sua docs/status cho khop.
4. Mo voice command surface va IoT adapter hep dau tien.
5. Tiep tuc lam gon coordinator debt neu sau 4 buoc tren repo da on dinh.

## 5. Viec khong nen uu tien luc nay

- Viet them report/tom tat trinh bay moi.
- Mo rong Bayesian V0 thanh mot pha hoc thuat lon hon ngay lap tuc.
- Dua lai benchmark/eval cu vao runtime path chi de co cam giac day du.
- Chay full regression rong moi lan sua mot seam nho thay vi dung gate hep.

## 6. Dinh nghia done cho dot tiep theo

Dot tiep theo duoc xem la xong khi dat du cac dieu kien sau:

- import legacy con sot lai da duoc don hoac co compatibility ly do ro rang
- co 3 gate nho chay on dinh cho architecture/surface/workflow
- runtime/report/startup/governance khong con doi artifact da retire ma khong co owner ro rang
- co voice command path local va it nhat 1 workflow IoT co confirmation chay duoc o scope hep neu uu tien nay duoc mo
- docs `update/` con lai chi giu roadmap/checklist/backlog song, khong con nhieu ban report trung lap

Bo sung them mot dieu kien done can thiet sau khi quet that:

- `evaluation_layer` va `system tests` da duoc chot theo mot trong hai huong: compatibility giu tam thoi co chu thich ro rang, hoac migration sang gate moi hoan tat

## 7. File can giu sau dot don tai lieu nay

Nen giu:

- `docs/update/JAVIS_REPO_NEXT_STEPS_20260506.md`
- `docs/update/JAVIS_BAYESIAN_ORCHESTRATION_V0.md`
- `docs/update/JAVIS_AGI_BLUEPRINT_EXECUTION_CHECKLIST.md`

Ly do:

- day la 3 file phu hop nhat cho trang thai hien tai: mot file backlog tong, mot file roadmap da hoan tat cho belief V0, mot file checklist AGI/runtime con song.
