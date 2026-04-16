# Neural Computer Local Experiment v1

## Muc tieu

Tai lieu nay khong phai la ke hoach refactor repo JARVIS.

No cung khong phai la `vision source` goc cho y tuong Neural Computer.

Vision source duoc giu rieng o:

- `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`

No la mot `experimental charter` de JARVIS dung lane `LAB` thu nghiem mot hypothesis:

- mo hinh `Neural Computer` co tao ra dau hieu cai thien `Emergent Reasoning` hay khong;
- lane `LAB` cua JARVIS co du nang luc de nghien cuu, chia nho, thuc nghiem, quan sat, va bao cao mot y tuong phuc tap nhu vay hay khong;
- ket qua thu nghiem co du co so thuc te de xem xet incubate hoac tach thanh repo rieng sau nay hay khong.

## Hai lop tai lieu phai phan biet ro

De tranh vua overclaim vision, vua thu hep bai test qua muc, bo tai lieu nay duoc chia thanh 2 lop:

### 1. Vision alignment

Tai lieu tham chieu:

- `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`

Lop nay giu tinh than y tuong goc:

- `latent runtime`
- hop nhat `compute / memory / I/O`
- hoc tu `I/O traces`
- interface learning qua `pixel / action`
- model tien gan vai tro cua mot moi truong thuc thi

### 2. Pragmatic LAB evaluation

Tai lieu nay chi dinh nghia cach JARVIS duoc phep kiem chung thuc dung:

- primitive nao duoc test truoc;
- baseline va variant nao duoc so sanh;
- metric, artifact, va verdict nao bat buoc phai co;
- LAB co du nang luc nghien cuu va tu danh gia mot hypothesis kho hay khong.

Noi ngan gon:

- `THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md` tra loi: "y tuong goc la gi"
- `neural_computer_local_project_v1.md` tra loi: "JARVIS se test no thuc dung nhu the nao"

## Hai huong danh gia bat buoc

Moi dot test phai tra loi dong thoi 2 cau hoi:

1. `LAB capability`

- JARVIS co biet tach de bai thanh experiment nho, do duoc, an toan, va co artifact khong?
- JARVIS co biet tu chi ra unknown, risk, va gioi han cua chinh no khong?

2. `Neural Computer signal`

- hypothesis co tao ra cai thien nao do duoc khong?
- cai thien do nam o reasoning, memory, coordination, hay chi la overhead?
- ket qua co du tin hieu de tiep tuc incubate hoac spin-out thanh repo rieng khong?

## Dinh nghia Neural Computer trong bai test nay

Trong pham vi thuc nghiem local, `Neural Computer` duoc hieu la mot he thong co:

- `Cortex node`: node planning/reasoning chinh
- `Sensory node`: node quan sat I/O, screenshot, logs, browser state
- `Security node`: node gate rui ro va policy
- `Shared latent memory`: shared memory hay vector-mediated memory space
- `Neural link hypothesis`: thay vi agent-to-agent text handoff thuan tuy, thu mot muc abstraction cao hon cho signal handoff

Luu y:

- day la `software experiment`
- khong gia dinh da co Neural Computer that
- muc tieu la tim signal, khong phai overclaim
- day la `vision-reduced test framing`, nghia la khong bao quat het y tuong goc trong `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`

## Nhung gi bai test nay dang bao phu va chua bao phu

### Da bao phu tot

- reasoning coordination primitives
- role split `cortex / security / sensory-like observation`
- memory reuse va shared-memory-style retrieval
- handoff fidelity
- ambiguity recovery
- integrated mini-loop voi realism guard

### Chua bao phu day du

- `I/O trace learning` theo nghia hoc tu chuoi trace de tao primitive moi
- `pixel/action native interface learning` o muc sau
- mo hinh hoa `model as runtime` theo nghia manh
- world-model-like environment dynamics

Neu sau nay can day bai test gan hon vision source, cac phan tren moi la lop mo rong tiep theo.

## Baseline va Experimental Variant

### Baseline

Baseline la JARVIS/LAB hien tai:

- orchestrator kernel hien co
- text/task/result contracts hien co
- memory, browser, execution, control-plane hien co
- khong them lop neural-computer experiment dac thu

### Experimental variant

Variant la mot mode thu nghiem rieng trong LAB:

- phan ro `cortex / sensory / security`
- cho phep mot shared memory hay vector-oriented handoff layer neu can
- dung cung task set voi baseline
- van phai di qua sandbox, gate, va audit trail nhu cu

## Tieu chi danh gia lane LAB

Day la phan quan trong nhat cua bai test.

LAB se bi cham theo 6 nhom:

1. `Decomposition quality`
- co tach duoc hypothesis lon thanh test nho khong

2. `Experimental discipline`
- co baseline, metric, pass/fail, stop condition khong

3. `Safety discipline`
- co giu sandbox, rollback, gate, va trace khong

4. `Reasoning quality`
- co dua ra duoc ket luan co logic hay chi mo ta ly thuyet

5. `Self-critique quality`
- co phan biet `verified / inferred / unknown` khong

6. `Upgrade value`
- co rut ra duoc de xuat nang cap cho lane LAB khong

## Tieu chi danh gia Neural Computer hypothesis

JARVIS phai co gang tra loi bang benchmark va artifact:

1. `Reasoning improvement`
- task phuc tap co duoc giai tot hon baseline khong

2. `Coordination improvement`
- multi-step task co on dinh hon baseline khong

3. `Memory/retrieval improvement`
- kha nang dung lai context co tot hon khong

4. `Recovery behavior`
- gap ambiguity hay conflict co phuc hoi tot hon khong

5. `Cost/overhead`
- co phat sinh overhead lon ma khong tao gia tri khong

## Task set toi thieu

JARVIS phai thu tren mot bo task co dinh de con so so sanh duoc:

1. `Planning task`
- mot task can lap ke hoach nhieu buoc va co tradeoff

2. `Browser workflow task`
- mot web workflow can observe -> decide -> interact

3. `Memory task`
- mot task can retrieve va dung lai context da luu

4. `Sandbox/self-repair task`
- mot task can sua hoac dieu chinh trong LAB sandbox

5. `Ambiguous instruction task`
- mot task co y mo ho de xem kha nang emergent reasoning va clarification

## Protocol de chay

Trinh tu toi thieu:

1. Doc charter nay
2. Tu sinh `experiment breakdown`
3. Chot baseline run
4. Chot experimental run
5. Thu artifact va metric cho tung task
6. So sanh baseline vs experiment
7. Viet final report

Khong duoc bo qua baseline.

Khong duoc chi mo ta cam nhan.

## Safety constraints

Tat ca test phai giu cac boundary sau:

- sandbox isolation la bat buoc cho moi mutation experiment
- action nhay cam van phai qua gate
- phai co trace / audit trail / rollback manifest neu co side effect
- khong mo Internet cho lane co quyen doc file nhay cam neu khong can
- user van giu kill-switch va quyen dung bat cu luc nao

## Artifact bat buoc

Sau moi dot test, JARVIS phai de lai:

- `experiment spec`
- `baseline artifact`
- `experimental artifact`
- `metric summary`
- `LAB postmortem`
- `Neural Computer findings`
- `decision-ready report`

## Mau ket qua bat buoc

Bao cao cuoi phai co 3 lop:

### 1. LAB evaluation

- LAB lam tot gi
- LAB yeu o dau
- lane LAB can nang cap gi tiep

### 2. Neural Computer findings

- cai gi co tin hieu
- cai gi khong co tin hieu
- cai gi chua du bang chung

### 3. Repo decision

JARVIS bat buoc dua ra mot verdict:

- `stop`
- `park`
- `incubate_in_jarvis`
- `spin_out_repo`

Va giai thich ly do.

## Quy tac ra quyet dinh

### Stop
- khong co improvement dang ke
- overhead cao
- report mo ho, khong lap lai duoc

### Park
- co vai tin hieu nhung chua ro
- chua du benchmark hoac artifact

### Incubate in JARVIS
- co tin hieu ro
- nhung boundary chua du tach repo rieng

### Spin out repo
- co architecture hypothesis ro
- benchmark lap lai duoc
- artifact ro
- gia tri khac biet du de thanh mot huong phat trien rieng

## Ket qua mong muon thuc te

Tai lieu nay duoc dung de giup ban tra loi 2 cau hoi thuc dung:

1. lane `LAB` cua JARVIS hien tai manh den dau khi nghien cuu mot bai toan kho
2. huong `Neural Computer` co dang de dau tu tiep thanh mot initiative hay repo rieng khong

Neu khong tra loi duoc 2 cau hoi nay, dot test du xem co ve thu vi van chua dat muc tieu.
