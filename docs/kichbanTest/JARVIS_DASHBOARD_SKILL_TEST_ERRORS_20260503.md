# JARVIS Dashboard Skill Test Error Log - 2026-05-03

## Pham vi

- Thoi gian test: 2026-05-03, khoang 11:36-11:48 Asia/Bangkok.
- Dashboard da mo lai tai: `http://127.0.0.1:8002/dashboard`.
- Runtime health: `status=ok`, `service=runtime_api`, `build_id=runtime-0bb553680c01`, `api_pid=44288`.
- Cach test: gui prompt qua cung endpoint ma dashboard form dang goi: `POST /chat`, sau do doc `/chat/events`, `/chat/history`, `/runtime/preflight`.
- Luu y: moi request deu dung session rieng va da goi `/chat/cancel` sau khi client timeout de tranh turn treo.

## Trang thai runtime truoc test

| Hang muc | Ket qua |
| --- | --- |
| Health | Pass: runtime API healthy tren port 8002 |
| Dashboard | Pass: da mo `http://127.0.0.1:8002/dashboard` |
| Chat runtime | Ready theo `/runtime/preflight` |
| Model runtime | Healthy theo `/runtime/preflight` |
| Research sources | Healthy, 11 sources configured |
| LAB runtime | Blocked |
| Google Workspace connector | `/connectors/google-workspace` bao `overall_status=ready`, 3 connector enabled/ready |

Chi tiet loi LAB preflight:

```text
Docker LAB requested but not ready: permission denied while trying to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine | Access is denied. Error code: Wsl/EnumerateDistros/Service/E_ACCESSDENIED
```

## Ket qua test tu de den kho

| Cap | Skill/luong | Prompt rut gon | Ket qua thuc te | Loi ghi nhan |
| --- | --- | --- | --- | --- |
| 1 | General chat | `2 + 2 bang may?` | Timeout sau 180s. History chi co user message, khong co assistant response. Events dung o `REASONING` voi `gemma4:26b-moe-iq3xs`. | Basic chat khong tra loi duoc trong dashboard path. |
| 2 | Office Calendar | `show my Google Calendar agenda... Do not send email.` | Timeout sau 90s. Router lai phan loai `handler_family=office_email`, `endpoint=email.send` vi prompt co cum `send email` trong cau phu dinh. | Router khong hieu negation, route sai Calendar thanh Email. |
| 3 | Web skill mode | `chat_mode=web` voi prompt fetch `https://example.com` | API tra 422 ngay. | UI/API mode mismatch: `ChatRequest.chat_mode` chi chap nhan `auto`, `chat`, `actions`; khong chap nhan `web`. |
| 4 | Web search auto | fetch `https://example.com` va summarize | Timeout sau 120s. Router vao `action_surface=web`, nhung crawler lai search tren TechCrunch/CNET/ThanhNien/VnExpress bang nguyen prompt, khong fetch truc tiep `https://example.com`; sau do ket o synthesis `REASONING`. | Web fetch URL bi bien thanh search query; synthesis model timeout. |
| 5 | Lab sandbox | run lab sandbox smoke command | Timeout sau 90s. Router ban dau thanh `desktop.command.review`, sau do analysis thanh `knowledge_lookup`/`research_lab`; chi chay knowledge recovery, khong vao sandbox executor. | Lab request khong route vao lab executor; Docker LAB cung dang blocked boi quyen Docker/WSL. |
| 6 | Office Calendar clean | `Show my calendar agenda today, maximum 3 events.` | Timeout sau 60s. Router dung `office_calendar`, analysis la `get_calendar_events`, nhung khong goi `OFFICE_CALENDAR_AGENDA`; ket o `REASONING` voi model local. | Office calendar route dung surface nhung execution khong toi handler truoc timeout. |

## Loi quan sat bo sung

1. `/chat/events?session_id=...` khong loc dung theo `session_id`.
   - Khi goi voi `session_id=dash-skill-test-20260503-basic`, response van tra ve nhieu event cu cua cac session khac.
   - Anh huong: dashboard Flow/Lab de hien thi nham trace, kho debug turn thuc te.

2. `/runtime/debug` timeout sau 30s.
   - Trong luc dashboard/chat da bi timeout, goi debug cung khong tra ket qua trong 30s.
   - Anh huong: mat cong cu chan doan nhanh khi runtime dang ket.

3. History luu user message ngay ca khi turn timeout va da cancel.
   - Vi du `dash-skill-test-20260503-basic` chi co role `user`, khong co assistant.
   - Anh huong: lan sau doc history co the thay turn dang do dang ma khong co trang thai loi kem theo.

4. Noi dung tieng Viet qua PowerShell/JSON hien bi mojibake trong mot so event/history.
   - Co the do console encoding cua client test, chua ket luan la loi dashboard.
   - Can kiem tra lai bang UI/browser hoac client UTF-8 ro rang.

## Uu tien sua

| Uu tien | Loi | De xuat |
| --- | --- | --- |
| P0 | Basic chat va cac luong can model deu timeout o `REASONING` | Them timeout noi bo ngan hon cho model call, fallback model nhe, va tra loi loi co cau truc len dashboard thay vi treo den client timeout. |
| P0 | `/chat/events` loc sai session | Sua filter theo `session_id`/`trace_id`; dashboard chi nen render event cua turn hien tai. |
| P1 | Calendar prompt phu dinh bi route sang email | Them test negation cho Balder/router: `do not send email`, `khong gui email`, `chi xem lich`. |
| P1 | Web URL fetch bi chuyen thanh search query | Khi prompt co URL ro rang, uu tien direct fetch/read URL truoc khi search trusted sources. |
| P1 | Lab sandbox prompt khong vao executor | Them route rule cho `lab sandbox`, `smoke command`, `verify artifact`; neu LAB preflight blocked thi tra loi blocked ngay. |
| P2 | `chat_mode` mismatch | Dong bo dashboard mode voi schema API, hoac API chap nhan aliases `web`, `lab`, `deep` neu UI co cac mode nay. |
| P2 | `/runtime/debug` timeout | Tach debug window probe/tool probe khoi health fast path, dat timeout rieng cho probe cham. |

## Ket luan

Dashboard mo duoc va runtime health bao ok, nhung test thuc te qua dashboard chat path chua dat. Loi nghiem trong nhat la turn de nhat cung ket o model reasoning va khong co assistant response. Cac skill nang hon bi cong don boi ba nhom loi: route sai truoc khi vao handler, execution khong vao dung skill executor, va model synthesis timeout sau khi tool/recovery bat dau.

## Cap nhat fix route - 2026-05-03

Da chuyen huong sua tu patch rule rieng le sang mot contract route trung tam:
`RouteEnvelope`.

File chinh:

- `ecosystem/domains/action_router/route_envelope.py`
- `ecosystem/domains/action_router/surfaces.py`
- `ecosystem/runtime/office_turns.py`
- `ecosystem/runtime/turn_handlers.py`
- `ecosystem/runtime/orchestrator.py`
- `apps/api.py`

Thay doi hanh vi:

- Prompt Calendar co phu dinh "do not send email" khong con bi day vao
  `office.send_email`; envelope chuyen ve `office.calendar_agenda` khi co dau
  hieu calendar/agenda.
- Prompt web co URL va intent read/fetch/summarize/analyze vao
  `web.read.target`; handler uu tien URL trong envelope truoc khi parse lai raw
  message.
- Prompt lab sandbox smoke/verify vao `lab.sandbox.run` som hon reasoning
  fallback.
- Neu route da chon executor nhung handler tra miss, orchestrator tra
  `route_dispatch_failed` thay vi roi xuong chat/reasoning.
- `/chat/events?session_id=...` loc nghiem theo session va event `ACTION_ROUTER`
  co `session_id`.

Doc kien truc moi:

- `docs/architecture/JARVIS_ROUTE_ENVELOPE_CONTRACT_20260503.md`

Test da chay:

```text
python -m pytest tests/routing/core/test_route_envelope.py tests/routing/core/test_action_surface_router.py tests/routing/contracts/test_web_route_contract.py tests/routing/contracts/test_office_route_contract.py -q
```

Ket qua: `35 passed`.

Cap nhat sau khi noi vao orchestrator fallback:

```text
python -m pytest tests/routing/core/test_route_envelope.py tests/routing/core/test_action_surface_router.py tests/routing/runtime/test_chat_multi_turn_routing.py tests/routing/contracts/test_web_route_contract.py tests/routing/contracts/test_office_route_contract.py -q
```

Ket qua: `44 passed`.

Ghi chu: `python -m py_compile ...` bi chan khi ghi `__pycache__` voi
`WinError 5 Access is denied`, nen compile rieng khong hoan tat. Pytest o tren
da import va thuc thi cac module route lien quan.
