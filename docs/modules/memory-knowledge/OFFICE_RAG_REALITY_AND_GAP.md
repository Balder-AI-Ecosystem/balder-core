# Office RAG Reality And Gap

## Scope

Doc nay chot ro mot diem de tranh nhiu:

- repo khong thieu retrieval core
- repo dang thieu `office-grade RAG`

No duoc viet theo uu tien hien tai cua repo:

- office assistant
- Telegram/Zalo chat va voice
- approval-first office actions

Neural Computer, LAB, va dashboard khong nam trong pham vi doc nay.

## Ket luan ngan

Repo hien da co mot retrieval stack dung duoc cho local/runtime knowledge.

No da co:

- query routing
- local-first search
- hybrid retrieval theo keyword + term overlap + graph overlap
- context building
- grounding/conflict scoring
- runtime integration

Nhung no chua phai mot RAG stack day du cho bai toan office assistant.

Cai con thieu la:

- ingestion/chunking cho du lieu van phong
- embedding + vector retrieval that su
- permission-aware retrieval theo user/source
- citation/grounding packaging cho email, file, lich, voice transcript

## Live implementation da ton tai

Retrieval core hien song trong cac module sau:

- `ecosystem/memory/knowledge.py`
- `ecosystem/memory/router.py`
- `ecosystem/memory/library.py`
- `ecosystem/memory/hybrid.py`
- `ecosystem/memory/grounding.py`
- `ecosystem/memory/module.py`
- `ecosystem/runtime/orchestrator.py`

Test coverage lien quan da co o:

- `tests/test_hybrid_retrieval.py`
- `tests/test_answer_grounding.py`
- `tests/test_knowledge_base.py`
- `tests/test_knowledge_router.py`
- `tests/test_memory_knowledge_module.py`

## Repo dang co gi roi

### 1. Retrieval kernel

`KnowledgeBase` da search va build context tu local knowledge + external brain.

Nhiem vu hien co:

- hop nhat ket qua retrieval
- tinh `knowledge_conflict_score`
- tao context block cho answer planning

### 2. Query routing

`KnowledgeRouter` da route query qua cac lane:

- `self`
- `procedural`
- `user`
- `world`

No cung da co compute-profile aware budget de quyet do sau retrieval.

### 3. Hybrid retrieval

`HybridIndexManager` da co:

- keyword retrieval
- term-based "semantic" retrieval
- metadata support
- graph overlap scoring

Day la `RAG-lite`, khong phai dense semantic retrieval.

Phan "semantic" hien tai van la token/term overlap, khong phai embedding search that su.

### 4. Grounding va confidence

`GroundingJudge` da cho phep phan loai answer thanh:

- `known_fact`
- `retrieved_grounded`
- `reasoned_inference`
- `insufficient_confidence`

Dieu nay rat quan trong cho office assistant vi no giu duoc logic:

- co bang chung thi moi tra loi tu tin
- co xung dot thi phai ha confidence

### 5. Runtime integration

`orchestrator.py` da goi retrieval neu turn `needs_knowledge`.

Nghia la retrieval khong nam tren giay. No da vao luong runtime that.

## Cai con thieu de thanh office-grade RAG

### 1. Ingestion pipeline cho du lieu van phong

Repo chua co mot ingestion pipeline day du cho:

- Gmail thread
- Drive file
- Calendar event
- Docs/Sheets artifact
- Telegram/Zalo attachment
- voice transcript

Can co:

- source adapter
- metadata normalization
- chunking strategy theo tung loai tai lieu
- re-index trigger khi source thay doi

### 2. Dense retrieval that su

Repo co scaffold cho `embeddings` va `vector_db_snapshots`, nhung retrieval hien tai chua dua tren embedding/vector index song.

Can bo sung:

- embedding generation
- vector store hoac vector snapshot local
- hybrid fusion giua lexical va dense retrieval
- rerank theo source trust va freshness

### 3. Permission-aware va source-aware retrieval

Office assistant khong the chi "search documents".

No phai biet:

- user nao duoc phep thay gi
- thread nao dang noi ve account nao
- tai lieu nao den tu Gmail, Drive, Calendar, chat, hay local memory
- ket qua nao duoc phep dua vao context de planning hoac reply

Day la gap quan trong nhat neu muon di len Telegram/Zalo office assistant.

### 4. Citation va answer packaging cho office flows

Office answer can tra loi theo dang:

- tom tat duoc cite nguon
- goi y hanh dong dua tren bang chung cu the
- draft email co reference ro
- lich hop va file lien quan duoc dinh kem theo ngua canh

Grounding core da co, nhung packaging cho office task chua co.

### 5. Retrieval tied to action planning

Office assistant can retrieval khong chi de tra loi, ma con de:

- chuan bi action plan
- xac dinh can approval hay khong
- lay context truoc khi draft mail/dat lich/gui file

Day la lop `office memory + retrieval + policy` ma repo chua dong goi thanh capability.

## Huong xu ly dung voi repo hien tai

Khong nen viet lai retrieval tu dau.

Nen xem memory-knowledge hien tai la:

- retrieval kernel
- grounding kernel
- lane routing kernel

Lop can them la `office RAG layer` nam tren kernel nay.

## Backlog uu tien de bo sung

### Phase A - Office source ingestion

- them source adapter cho Gmail, Drive, Calendar, chat transcript, voice transcript
- chot metadata schema chung cho office artifacts
- chot chunking rules theo source type

### Phase B - Dense retrieval

- them embedding pipeline
- them vector index local-friendly
- ghep hybrid retrieval voi keyword + dense + metadata rerank

### Phase C - Permission va context boundary

- gan artifact voi `user_id`, `account_id`, `channel_id`, `thread_id`
- filter retrieval theo session/account scope
- ngan cross-user leakage trong channel assistant

### Phase D - Office answer/action grounding

- citation format cho office answer
- evidence pack cho draft reply, file summary, meeting prep, follow-up
- approval context cho cac write actions

### Phase E - Eval

- retrieval benchmark cho office docs
- regression test cho grounded answer
- eval cho wrong-source, stale-doc, va cross-user leakage

## Tac dong den roadmap hien tai

Neu huong san pham la:

- Telegram truoc
- office workflows truoc
- voice note sau
- Zalo sau Telegram

thi office RAG phai duoc xem la nen tang cua phase office skills, khong phai mot viec phu.

No khong can xong het truoc Telegram text MVP.

Nhung no phai xong phan co ban truoc khi mo rong:

- email triage that su
- file summary that su
- meeting prep that su
- daily brief that su

## Quyet dinh thuc thi

Trong giai doan nay:

- giu lai retrieval core hien co
- khong dong vao Neural Computer va LAB de xu ly bai toan nay
- bo sung office RAG theo huong additive
- uu tien local-first va permission-safe truoc khi toi uu fancy semantic search
