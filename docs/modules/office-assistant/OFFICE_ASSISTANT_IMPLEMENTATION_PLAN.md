# Office Assistant Implementation Plan

## Muc tieu hien tai

Huong uu tien moi cua repo la bien JARVIS thanh mot office assistant dung duoc qua cac kenh chat va voice.

Phan nay uu tien:

- office workflows that su dung duoc hang ngay
- chat transport qua Telegram truoc, Zalo sau
- voice note in/out truoc khi nghi den call hay wake-word
- approval-first cho moi hanh dong gui, sua, xoa, dat lich

Phan tam thoi dong bang:

- Neural Computer
- LAB-first execution expansion
- dashboard va demo shell

## Dinh nghia san pham

JARVIS trong phase nay khong duoc xem la "agent lab".

No duoc xem la:

- AI thu ky cho email, lich, file, follow-up, va tong hop cong viec
- mot chat assistant co nho context theo user va theo thread
- mot voice assistant qua voice note, khong phai full duplex voice platform

## Module uu tien

1. `channel-gateway`
   - Telegram webhook/bot
   - Zalo OA webhook/bot
   - session map theo user/channel/thread
   - inbound/outbound normalization cho text, file, voice note
2. `office-assistant`
   - Gmail, Drive, Calendar, Docs/Sheets workflows
   - daily brief, inbox triage, draft reply, follow-up, meeting prep
   - approval contract cho cac action co side effect
3. `orchestrator-kernel`
   - turn routing, policy gate, confirmation, workflow state
   - short-term context theo user/session
4. `memory-knowledge`
   - user continuity, procedural memory, self constraints
   - grounding cho office answers va action planning
5. `voice-pipeline`
   - STT, TTS, voice note summarize/reply
   - attachment handling va transcript persistence
6. `observability-evals`
   - channel delivery logs
   - action audit trail
   - office-flow regression tests

## Repo hien da co nen tang gi

Repo da co nhieu thanh phan co the tai su dung:

- runtime orchestration va API surface
- session history va memory lanes
- retrieval kernel cho memory/knowledge, routing, grounding
- Gmail va Drive connector nen tang
- confirmation/policy flow
- observability, traces, reports, eval runners

Repo van con thieu de dat muc tieu moi:

- Telegram channel lane
- Zalo channel lane that su
- Calendar connector first-class
- office-grade RAG cho email, file, lich, va transcript
- voice pipeline end-to-end
- office workflow packaging theo product capability

## RAG thuc trang cho muc tieu office assistant

Repo khong thieu retrieval core.

Repo da co:

- `KnowledgeBase`
- `KnowledgeRouter`
- `HybridIndexManager`
- `GroundingJudge`
- runtime integration cua retrieval vao orchestrator

Nhung repo van chua co `office-grade RAG`.

Gap chinh:

- ingestion/chunking cho Gmail, Drive, Calendar, attachment, transcript
- embedding + vector retrieval that su
- permission-aware retrieval theo user/account/channel
- citation va grounding packaging cho office actions

Doc canonical cho phan nay nam o:

- `docs/modules/memory-knowledge/OFFICE_RAG_REALITY_AND_GAP.md`

## Nguyen tac thuc thi

1. Telegram text-first truoc Zalo.
2. Voice note truoc call, wake word, hay streaming voice.
3. Approval-first cho moi write action.
4. Khong mo rong dashboard trong phase nay.
5. Khong dung Neural Computer hay LAB plan de quyet dinh backlog active.
6. Moi capability moi phai co test, audit trail, va rollback boundary.

## Thu tu trien khai

### Phase 0 - Scope reset va boundary freeze

Muc tieu:

- tach docs active khoi docs deferred
- chot Office Assistant plan lam canonical roadmap
- giu nguyen Neural Computer, LAB, dashboard o trang thai deferred

Dieu kien qua phase:

- docs da gom theo module
- plan active da ro
- backlog khong con bi dan boi cac lane deferred

### Phase 1 - Telegram text assistant MVP

Muc tieu:

- nhan text tu Telegram
- map `telegram_user_id -> session_id`
- dua input vao runtime turn hien co
- tra reply nguoc lai Telegram
- log inbound/outbound va failure state

Pham vi:

- text message
- basic attachment metadata
- allowlist hoac admin gate cho pilot

Khong lam trong phase nay:

- Zalo
- voice
- multi-account office action phuc tap

Dieu kien qua phase:

- JARVIS co the chat on dinh qua Telegram
- giu context theo user
- co smoke test va webhook/service health test

### Phase 2 - Office RAG foundation

Muc tieu:

- bien retrieval core hien co thanh office-grade RAG cho email, file, lich, va transcript

Pham vi:

- source adapter cho office artifacts
- metadata normalization
- chunking va indexing rules
- retrieval boundary theo user/account/thread
- citation/grounding pack cho office answer va planning

Dieu kien qua phase:

- retrieval doc/file/mail khong con chi dua vao local repo knowledge
- co context pack dung duoc cho email triage, file summary, meeting prep
- co regression test cho grounded retrieval va scope boundary

### Phase 3 - Office skills MVP

Muc tieu:

- dong goi office workflows dung duoc that su

Capability uu tien:

- email triage
- draft reply
- send after approval
- Drive file search + summary
- Calendar planning
- daily brief
- follow-up reminder

Dieu kien qua phase:

- co it nhat 3 workflow office hoan chinh end-to-end
- write actions deu can approval
- co regression tests cho office flows

### Phase 4 - Voice note pipeline

Muc tieu:

- nhan voice note
- STT thanh text
- cho phep reply bang text hoac TTS
- luu transcript vao dung session memory

Khong lam trong phase nay:

- live call
- always-on wake word
- autonomous voice execution khong co guard

Dieu kien qua phase:

- voice note co the di qua cung channel session nhu text
- transcript co audit trail
- co fallback text khi voice service loi

### Phase 5 - Zalo channel

Muc tieu:

- dua Zalo vao cung contract voi Telegram, khong viet mot bot architecture rieng

Pham vi:

- webhook verification
- inbound text
- outbound reply
- session normalization
- voice/file attachment mapping neu API cho phep

Dieu kien qua phase:

- Zalo va Telegram dung chung internal channel contract
- khong can sua kernel ad hoc cho tung kenh

### Phase 6 - Reliability va office automation

Muc tieu:

- nhac viec, digest, follow-up, va office automation co approval
- retry/idempotency cho outbound delivery
- soak va ops prove-out cho channel lane

Dieu kien qua phase:

- co office runbook ro
- co channel health/troubleshooting
- co benchmark/regression pack cho office assistant

## Kien truc code nen huong den

Neu can them code moi, uu tien tach theo huong:

- `ecosystem/channels/telegram/`
- `ecosystem/channels/zalo/`
- `ecosystem/office/`
- `ecosystem/voice/`

`apps/api.py` chi nen la surface mong de nhan webhook va delegate vao module phu hop.

## Tieu chi backlog active

Mot task duoc xem la "active backlog" khi no phuc vu mot trong cac muc sau:

- chat transport qua Telegram/Zalo
- office workflow co gia tri cho email, lich, file, follow-up
- voice note processing
- approval/audit/guard cho office action
- memory va observability can cho cac lane tren

Neu task chi phuc vu Neural Computer, LAB, hay dashboard thi no thuoc `deferred` cho den khi nguoi van hanh doi uu tien.
