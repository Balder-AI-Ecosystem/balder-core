# JARVIS Consumer Build Plan

## Muc tieu

Tai lieu nay chot huong refactor repo hien tai thanh mot ban `JARVIS Consumer Build` de phuc vu khach hang ca nhan tren Windows.

Muc tieu khong phai la giu nguyen toan bo repo lab hien tai. Muc tieu la:

- tao mot san pham de show va ban duoc
- uu tien tra nghiem `AI thu ky` truoc
- giu `AI quan gia` lam lop wow-factor va premium capability
- tach bot phan `lab / self-upgrade / ops-internal` khoi duong san pham

## Luat san pham

1. San pham phai text-first, approval-first, Windows-first.
2. Moi action co rui ro phai co preview va approval.
3. Moi feature consumer phai co gia tri ro voi nguoi dung ca nhan, khong chi co gia tri nghien cuu.
4. Dashboard va shell moi phai la consumer-facing, khong duoc de LAB-first lam trung tam.
5. Product build va lab build phai co bien gioi ro rang.

## Dinh nghia 2 persona san pham

### 1. AI Thu Ky

Vai tro:

- quan ly lich, email, file, viec can follow-up
- tong hop thong tin cho ngay lam viec
- nhac viec va goi y hanh dong
- soan thao va chuan bi noi dung, nhung khong tu y gui neu chua duoc duyet

Gia tri ma khach tra tien:

- tiet kiem thoi gian
- giam quyen dinh vi mo
- khong quen viec
- nho dung ngu canh ca nhan

### 2. AI Quan Gia

Vai tro:

- dieu khien browser/app tren Windows
- mo file, mo app, thao tac desktop co guard
- nhin man hinh, hieu context, ho tro thuc thi
- chay routine hang ngay tren may ca nhan

Gia tri ma khach tra tien:

- giam thao tac lap lai
- tao cam giac co tro ly that o canh
- lam duoc viec tren may thay vi chi chat

## Product package de ban

### Package A: Secretary

Phai co:

- daily brief
- calendar planning
- email triage
- reminder va follow-up
- file/doc search + summary
- personal memory
- approval-before-send

### Package B: Butler

Phai co:

- browser assist
- desktop assist
- screen-aware support
- guarded task execution
- routine automation co gioi han

### Package C: Jarvis Voice

Chi mo sau:

- speech to text
- text to speech
- push-to-talk
- interrupt / cancel
- wake behavior co kiem soat

## Danh gia repo hien tai

## Repo da co san

- runtime orchestration va API day du
- browser/gui execution substrate da co that
- Gmail va Drive connector da co that
- tool confirmation flow da co that
- traces / evals / watchdog / readiness da co
- Windows runtime supervisor va GUI broker da co

Dieu nay co nghia:

- repo hien tai manh ve `engine`
- repo hien tai chua manh ve `consumer shell`

## Repo chua dap ung chuan consumer

- UI hien van LAB-first
- shell hien van la dashboard ky thuat + floating chat
- khong co auth/product security ro cho public deployment
- khong co onboarding cho nguoi dung cuoi
- chua co package `Secretary` rieng
- chua co package `Butler` rieng
- chua co voice stack end-to-end
- browser extension van o dang unpacked demo
- chua co reminder/notification transport first-class
- chua co calendar connector first-class
- chua co action center de approve/reject/undo cho consumer

## Dinh huong refactor

Refactor theo 3 tang:

1. `jarvis_core`
2. `jarvis_consumer`
3. `jarvis_ops`

### 1. jarvis_core

Giu:

- orchestrator va task lifecycle
- memory va grounding
- execution modules
- browser/gui runtime substrate
- connector runtime abstraction
- minimal API contracts
- observability can ban cho consumer support

### 2. jarvis_consumer

Them moi:

- secretary workflows
- butler workflows
- Windows shell
- consumer dashboard
- settings va permissions
- approval center
- reminders / notifications
- session memory cho user ca nhan

### 3. jarvis_ops

Tach ra khoi duong san pham:

- lab/
- benchmark runners
- self-upgrade lanes
- promotion/canary internal gates
- research pulse internal
- product-readiness internal for engineering
- governance/control-plane noi bo khong phuc vu customer experience

## Nhung module nen tach khoi repo consumer

Can dua ra khoi consumer build hoac de thanh optional internal pack:

- `lab/`
- `ecosystem/evals/`
- `ecosystem/research/`
- `ecosystem/self_upgrade/`
- `ecosystem/governance/`
- `ecosystem/control_plane/`
- cac benchmark adapter khong phuc vu consumer
- cac docs ve benchmark / self-evolution / neural-computer

Ly do:

- giam do phuc tap
- giam drift giua product va lab
- giam chi phi maintain
- giam rui ro khi ship cho khach

## Nhung module can tao moi

### jarvis_secretary

Phu trach:

- daily brief
- inbox triage
- email drafting
- calendar planning
- reminder engine
- follow-up engine
- personal preference memory

### jarvis_butler

Phu trach:

- browser task runner
- desktop task runner
- screen context actions
- guarded automation routines

### jarvis_voice

Phu trach:

- STT
- TTS
- push-to-talk
- interrupt / cancel
- voice session state

### jarvis_shell_windows

Phu trach:

- tray app
- native launcher
- status panel
- approval center
- notification surface

### jarvis_transport

Phu trach:

- notifications
- reminder delivery
- outbound email send with approval
- Zalo / messaging transport neu can

## Feature map can co trong consumer build

## Phase 1: Secretary MVP

Bat buoc:

- [ ] personal dashboard hom nay
- [ ] daily brief
- [ ] Gmail read path on dinh
- [ ] Google Calendar connector
- [ ] task/reminder store
- [ ] draft email with approval
- [ ] document/file summary
- [ ] contact memory va preference memory
- [ ] explicit approval center
- [ ] clean settings page cho account va permissions

Khong bat buoc o phase nay:

- [ ] voice full duplex
- [ ] autonomous desktop control
- [ ] public multi-user deployment

## Phase 2: Butler Demo

Bat buoc:

- [ ] browser observation
- [ ] browser click/fill flow co guard
- [ ] desktop app open/focus/basic action
- [ ] screen evidence capture
- [ ] explain-before-act
- [ ] action log
- [ ] one-click stop / cancel

Khong bat buoc o phase nay:

- [ ] full autonomous workflows dai
- [ ] unrestricted GUI execution
- [ ] hidden background aggressive automation

## Phase 3: Jarvis Voice

Bat buoc:

- [ ] STT
- [ ] TTS
- [ ] push-to-talk
- [ ] streaming replies
- [ ] interrupt when user speaks
- [ ] privacy toggle for microphone

## Nhung model con thieu

## Bat buoc cho Secretary

- [ ] calendar extraction / event parsing model path
- [ ] email drafting quality path
- [ ] reranker hoac preference scorer cho personal memory
- [ ] lightweight classifier cho action-risk / approval decision

## Bat buoc cho Butler

- [ ] OCR / screen parser manh hon
- [ ] stronger vision grounding path
- [ ] UI-target locator / click planner

## Bat buoc cho Voice

- [ ] STT model
- [ ] TTS model
- [ ] VAD / microphone activity gate
- [ ] wake or push-to-talk controller

## Chi nen them sau

- [ ] diarization / multi-speaker
- [ ] wake-word always-on
- [ ] affective voice style engine

## Danh sach refactor ky thuat

## A. Entry points

- [ ] bo drift giua README, docs, CLI, dashboard
- [ ] chot entrypoint consumer duy nhat cho Windows
- [ ] bo hoac tach han consumer shell khoi API operator shell

## B. API

- [ ] tach consumer API khoi operator/internal API
- [ ] them auth / API key / session auth
- [ ] gom route theo `secretary`, `butler`, `settings`, `approvals`
- [ ] khong expose thang nhom route internal cho consumer build

## C. UI

- [ ] bo LAB-first copy
- [ ] lam consumer dashboard that
- [ ] tao daily brief screen
- [ ] tao approval center
- [ ] tao notifications/reminders panel
- [ ] them onboarding flow

## D. Memory

- [ ] tach memory engineering khoi memory customer
- [ ] co session memory theo user
- [ ] co contact memory
- [ ] co preference memory
- [ ] co memory controls: forget / export / clear

## E. Connectors

- [ ] nang Gmail thanh consumer-ready
- [ ] them Google Calendar connector
- [ ] chot Drive file retrieval UX
- [ ] define send-email path co approval

## F. Execution

- [ ] chot policy `suggest / ask / act`
- [ ] action log co the doc duoc
- [ ] undo / stop / cancel path
- [ ] harden browser + GUI cho demo flow ngan

## G. Packaging

- [ ] launcher Windows 1-click
- [ ] startup / tray integration
- [ ] package browser extension
- [ ] package config cho khach cuoi
- [ ] install / uninstall / reset flow

## H. Security

- [ ] local-first by default
- [ ] localhost by default
- [ ] auth for remote/LAN mode
- [ ] secrets isolation
- [ ] permission scopes theo capability

## Muc tieu kien truc sau refactor

Consumer build sau refactor phai co layout ro rang:

```text
apps/
  consumer_api.py
  consumer_shell/
  windows_shell/

jarvis_core/
  orchestrator/
  memory/
  execution/
  connectors/
  observability/

jarvis_secretary/
  briefing/
  mail/
  calendar/
  reminders/
  preferences/

jarvis_butler/
  browser/
  desktop/
  routines/
  approvals/

jarvis_voice/
  stt/
  tts/
  session/

jarvis_ops/
  internal_only/
```

Khong can dung dung layout nay 100 phan tram, nhung phai dat duoc y tuong:

- core tach khoi product shell
- secretary va butler la product modules that
- ops-lab khong con nam tren critical path consumer

## Thu tu lam viec de toi uu toc do

1. Freeze pham vi `Secretary MVP`
2. Tach `consumer shell` khoi dashboard LAB
3. Tach `consumer API` khoi operator/internal API
4. Tao `approval center`
5. Them `calendar + reminders`
6. Chot `email drafting + send approval`
7. Dua `browser/gui` thanh `Butler Demo`
8. Sau cung moi them `voice`

## Definition of done cho consumer build dau tien

Ban dau tien duoc goi la `Consumer Build Ready for Pilot` khi:

- [ ] co dashboard consumer ro rang
- [ ] co daily brief
- [ ] co Gmail + Calendar + Drive path on dinh
- [ ] co reminders
- [ ] co draft + approval + send flow
- [ ] co browser demo flow ngan
- [ ] co install path Windows ro rang
- [ ] co auth/co so security toi thieu
- [ ] khong phu thuoc vao lab/evals de user su dung hang ngay

## Viec can lam truoc khi copy repo sang folder moi

- [ ] copy file plan nay sang repo moi
- [ ] chot ten folder moi, vi du `Jarvis Consumer Build`
- [ ] chot scope phase 1: Secretary-only hay Secretary + Butler Demo
- [ ] quyet dinh co giu lai internal modules trong repo moi hay tach workspace rieng

## Khuyen nghi cuoi cung

De ban nhanh:

- ship `AI Thu Ky` truoc
- dung `AI Quan Gia` de demo
- voice de sau
- tieu chuan ship la `an toan, ro rang, de hieu`, khong phai `tu dong toi da`

Neu phai chon mot huong duy nhat:

- `Secretary MVP + Butler Demo + Windows Shell`

Do la to hop co co hoi chot khach cao nhat voi effort hop ly nhat.
