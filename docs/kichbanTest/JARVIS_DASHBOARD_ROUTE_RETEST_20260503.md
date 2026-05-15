# JARVIS Dashboard Route Retest - 2026-05-03

## Pham vi

- Thoi gian retest: 2026-05-03, khoang 13:06-13:18 Asia/Bangkok.
- Dashboard: da mo lai `http://127.0.0.1:8002/dashboard`.
- Cach test: goi truc tiep endpoint dashboard chat dang dung: `POST /chat`, sau do doi chieu `/chat/events?session_id=...` va `/runtime/preflight`.
- Build API sau restart cuoi: `runtime-21ba5c44d6cb`, `api_pid=30500`.
- Muc tieu: xac nhan RouteEnvelope co sua dung cac route chinh khong, va tach loi route khoi loi executor/runtime.

## Runtime truoc retest

| Hang muc | Ket qua |
| --- | --- |
| `/health` | Pass: `status=ok`, `service=runtime_api`, port `8002` |
| `/runtime/preflight` | Degraded nhung operational healthy |
| Model runtime | Healthy |
| Chat runtime | Ready |
| Research sources | Healthy, 11 sources |
| LAB runtime | Blocked |

Chi tiet LAB blocker:

```text
Docker LAB requested but not ready: permission denied while trying to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine | Access is denied. Error code: Wsl/EnumerateDistros/Service/E_ACCESSDENIED
```

## Ket qua retest thuc te

| Ca | Prompt | Route ket qua | Executor ket qua | Ket luan |
| --- | --- | --- | --- | --- |
| Calendar negation | `Show my calendar agenda today, maximum 3 events. Do not send email.` | Pass. Balder van nham `office.email/email.send`, nhung `route_envelope` sua ve `office.calendar/office.calendar_agenda`; `handler_family=office_calendar`. | Fail do quyen file token: `[Errno 13] Permission denied: ...calendar_token.json`. | Route da dung; con loi connector permission. |
| Web URL read | `Read and summarize https://example.com for me.` | Pass. `action_surface=web`, `route_endpoint=web.read.target`, `target_hint=https://example.com`; web handler handled. | Fail cham sau khoang 135s: `asyncio.run() cannot be called from a running event loop`; `tool_status=failed`, `browser_session_status=blocked`. | Route da dung; con loi browser/visual fallback va timeout executor. |
| LAB sandbox smoke | `Run a lab sandbox smoke command that prints hello and verify artifact.` | Pass. Balder nham `desktop.command.review`, nhung `route_envelope` sua ve `lab.sandbox/lab.sandbox.run`. | Sau patch fail-closed, tra ve trong 2s voi `action=lab_runtime_blocked`, ly do Docker/WSL permission. | Route da dung; blocker moi truong duoc bao ro, khong con roi vao lab loop cham. |
| Session event filter | Doc events rieng cho calendar/web/lab session | Pass. Moi request chi tra events cua session duoc hoi. | Top-level `session_id` trong item dang null, nhung filter dung dua tren payload. | Can can nhac dua `session_id` len top-level event de UI/debug de doc hon. |

## Loi moi phat hien trong retest

### 1. Web executor khong con 500 nhung van fail cham

Lan retest truoc patch web handler, `POST /chat` voi URL tra `500 Internal Server Error` do exception browser fetch khong duoc catch:

```text
RuntimeError: Browser fetch failed: [WinError 10061] No connection could be made because the target machine actively refused it
```

Da patch safe wrapper de khong lam sap `/chat`. Sau restart, request khong 500 nua, nhung van mat khoang 135s va ket thuc bang:

```text
Khong the quan sat giao dien cho `https://example.com`: asyncio.run() cannot be called from a running event loop
```

Phan nay la loi executor/browser fallback, khong phai loi route.

### 2. LAB route dung nhung can fail-closed khi runtime blocked

Lan retest dau, `lab.sandbox.run` da duoc chon dung nhung orchestrator khong co guard lab route nen request timeout 120s. Da them guard: neu route yeu cau `lab.sandbox.run` va `writable_lab_ready=false`, response tra `lab_runtime_blocked` nhanh, kem `route_envelope` va runtime reason.

### 3. Calendar connector permission

Calendar route da chay dung handler `OFFICE_CALENDAR_AGENDA`, nhung doc token bi chan:

```text
[Errno 13] Permission denied: 'D:\\Autobot\\Local Autonomous AI Ecosystem\\runtime\\state\\connectors\\google_workspace\\calendar_token.json'
```

Can sua permission/credential store rieng, khong nen sua bang router.

## Test code da chay sau patch

```text
python -m pytest tests\routing\core\test_route_envelope.py tests\routing\core\test_action_surface_router.py tests\routing\runtime\test_chat_multi_turn_routing.py tests\routing\contracts\test_web_route_contract.py tests\routing\contracts\test_office_route_contract.py -q
```

Ket qua:

```text
44 passed in 16.19s
```

## Ket luan

RouteEnvelope dang giai quyet dung nhom loi route chinh:

- Negation calendar/email khong con day nham sang send email.
- URL read khong con bi bien thanh search/query lane.
- Lab sandbox smoke khong con bi desktop/reasoning nhan nham.
- Route da chon executor se fail-closed khi executor/runtime khong san sang, thay vi roi xuong reasoning sai lane.

## Cap nhat fix tiep - 2026-05-03

Da tiep tuc sua hai diem quan sat trong retest:

1. `web.read.target` voi URL explicit khong con tu dong roi sang visual browser fallback sau khi HTTP fetch fail.
   - Ly do: URL read la contract direct-fetch; neu fetch loi thi tra loi loi fetch co cau truc, khong mo browser/GUI fallback cham.
   - Tranh lai loi cham ~135s va nested async trong visual inspector: `asyncio.run() cannot be called from a running event loop`.

2. `/chat/events` van filter theo `payload.session_id`, dong thoi copy `payload.session_id` len top-level `session_id`.
   - Dashboard/debug doc event de hon.
   - Khong thay doi contract payload cu.

Test moi da chay:

```text
python -m pytest tests\test_web_search_flow.py::WebSearchTurnHandlerTests::test_target_url_read_fetch_failure_does_not_try_visual_fallback tests\test_runtime_api.py::RuntimeApiTests::test_recent_chat_events_promotes_payload_session_id_to_top_level -q
```

Ket qua:

```text
2 passed in 6.25s
```

Regression route da chay lai:

```text
python -m pytest tests\routing\core\test_route_envelope.py tests\routing\core\test_action_surface_router.py tests\routing\runtime\test_chat_multi_turn_routing.py tests\routing\contracts\test_web_route_contract.py tests\routing\contracts\test_office_route_contract.py -q
```

Ket qua:

```text
44 passed in 10.91s
```

Ghi chu: lan chay rong `tests\test_web_search_flow.py tests\test_runtime_api.py -q` da in `115 passed, 28 subtests passed in 373.18s`, nhung tool wrapper het timeout ngay sau khi pytest in ket qua nen exit code la `124`. Hai regression moi va bo route chinh o tren da co exit code sach.

Van con loi thuc thi can tach backlog rieng:

- Google Calendar token bi permission denied.

## Cap nhat live dashboard smoke - 2026-05-03

Ly do bo sung: unit test route khong du de ket luan dashboard dung. Da chuyen sang test that qua HTTP runtime dang chay:

```text
python scripts\runtime_live_smoke.py --base-url http://127.0.0.1:8002
```

Loi thuc te tim duoc khi smoke:

- Runtime co proxy env chet: `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY=http://127.0.0.1:9`.
- `web_browser.fetch` bi day qua proxy chet nen URL doc that fail `WinError 10061`.
- External web browser skill handoff co the cham/chet truoc khi toi local executor.
- Sau khi fetch thanh cong, URL read van goi Gemma de summarize, lam dashboard doi ~98s.

Fix them:

- `web_browser.fetch` bo proxy env bang `urllib.request.ProxyHandler({})`.
- `execute_browser_tool_action_async()` cho `web_browser.fetch` di local executor truoc, khong phu thuoc external skill service.
- `web.read.target` voi direct URL va fetch thanh cong tra fast digest tu fetch evidence, khong goi model local.
- `scripts/runtime_live_smoke.py` them regression live cho `Read and summarize https://example.com for me.`; fail neu:
  - route khong phai `web.read.target`
  - `navigation_read.tool_status` khong `completed`
  - dung visual fallback
  - model khong phai `browser_fetch`
  - thoi gian > 30s

Ket qua live smoke sau fix:

```text
OK  POST /chat [auto_web_url] 10.3s | surface='web' intent='analyze_navigation_destination' content_len=207
OK  POST /chat [chat_simple] 55.5s | surface='chat' intent='simple_command' content_len=4
OK  POST /chat [auto_greeting] 63.4s | surface='chat' intent='greeting_and_identity_query' content_len=524
OK  POST /chat [actions_stub] 65.9s | surface='chat' intent='open_application' content_len=95

All tiers completed without failures.
```

Live smoke truc tiep rieng web URL sau fix:

```text
elapsed_ms=10794
route_endpoint=web.read.target
tool_status=completed
model=browser_fetch
visual_fallback_used=false
content=Da doc `Example Domain` tu `https://example.com`. Tom tat nhanh: ...
```

Ket luan cap nhat: router web URL khong chi dung unit test ma da pass qua dung dashboard API path. Van can cai thien toc do chat general vi cac turn dung Gemma con mat 55-66s, nhung khong con HTTP error/timeout trong live smoke hien tai.

## Cap nhat live dashboard script - 2026-05-03

Ly do bo sung: nguoi dung van gap `send fail` tren dashboard, nen da goi truc tiep `/chat` voi cac input trong `docs/kichbanTest/javis_dashboard_test_script.md` thay vi chi test unit.

Loi thuc te tim duoc:

- Chat co ban co the timeout vi intent router goi LLM cho cau greeting don gian.
- Cau tao file `hello_world.md` bi Balder map nham sang `web.read.target` do keyword `noi dung`.
- Cau live news co the timeout o buoc synthesis bang model local.
- Self-model hoi `IntentRouter` rank sai sang module khac.
- Diagnosis/Failure Registry goi LLM thay vi doc trace/failure artifacts truc tiep.
- LAB/self-upgrade co the chay vong lap dai dong bo trong `/chat`, gay dashboard timeout.
- Autonomy Cycle bi Office/Drive bat nham do keyword `bao cao`, va sau do intent router van co the goi LLM.

Fix them:

- Them fast intent rules cho dashboard greeting, local diagnosis/Failure Registry, va Autonomy Cycle.
- Them workspace-file gate trong Balder de request tao/sua file khong bi route sang web read.
- Them autonomy control gate de Autonomy Cycle khong bi Office router bat nham.
- Self-model boost `IntentRouter` ve `ecosystem/kernel/intent/routing.py`, kem cau tra loi truc tiep 5 mode: `chat`, `research`, `plan`, `execute`, `causal`.
- Web news fallback sang `search_digest` tu evidence da crawl, khong goi model tong hop khi khong can.
- LAB route tra nhanh `lab_runtime_ready`/fail-closed trong `/chat`, khong chay LAB loop dai dong bo de tranh `send fail`.

Test code da chay:

```text
python -m pytest tests\routing\core\test_intent_router.py tests\routing\core\test_self_model_router.py -q
25 passed in 2.88s

python -m pytest tests\routing\core\test_balder_v5_router_mapping.py tests\routing\runtime\test_web_search_flow.py::WebSearchTurnHandlerTests::test_handle_search_turn_builds_fast_digest_from_extracted_articles tests\routing\core\test_intent_router.py tests\routing\core\test_self_model_router.py -q
34 passed in 2.60s

python -m pytest tests\routing\core\test_action_surface_router.py::ActionSurfaceRouterTests::test_autonomy_cycle_report_word_does_not_route_to_office tests\routing\core\test_balder_v5_router_mapping.py tests\routing\core\test_intent_router.py tests\routing\core\test_self_model_router.py tests\routing\runtime\test_web_search_flow.py::WebSearchTurnHandlerTests::test_handle_search_turn_builds_fast_digest_from_extracted_articles -q
35 passed in 2.62s

python -m pytest tests\routing\core\test_intent_router.py tests\routing\core\test_action_surface_router.py::ActionSurfaceRouterTests::test_autonomy_cycle_report_word_does_not_route_to_office -q
13 passed in 2.48s
```

Live retest `/chat` sau restart runtime:

```text
01_basic_chat      ok 1.8s  surface=chat intent=general_chat action=answer
02_execute_file    ok 12.6s surface=chat intent=workspace_action action=confirm_required
03_live_web_news   ok 48.1s surface=web  intent=web_search_news action=search_web_fresh_news model=search_digest
04_self_model      ok 1.8s  endpoint=self_model.query model=self_model_direct
05_diagnosis       ok 1.7s  intent=incident_query model=self_model_direct
06_lab_loop        ok 2.1s  surface=lab intent=lab_runtime_ready action=lab_runtime_ready
07_self_upgrade    ok 2.1s  surface=lab intent=lab_runtime_ready action=lab_runtime_ready
08_autonomy_cycle  ok 1.9s  surface=chat intent=trigger_autonomy_cycle action=confirm_required
```

Trang thai runtime sau cung:

```text
GET /health => status=ok, api_pid=36428, build_id=runtime-8da2fa7c341a
Dashboard: http://127.0.0.1:8002/dashboard
```

Ket luan cap nhat: cac input trong script khong con tao loi router sai lane hoac timeout dong bo trong `/chat`. LAB/autonomy/self-upgrade duoc gate/tra nhanh thay vi chay dai trong request dashboard; neu can chay thuc su thi nen dua sang worker/asynchronous runner rieng.

## Cap nhat route cleanup - 2026-05-03

Sau dot lam sach route core, can doc lai retest nay voi cac thay doi sau:

1. Route authority da doi
   - `ecosystem/domains/action_router/surfaces.py` gio la shim thu signal.
   - `ecosystem/domains/action_router/reducer.py` moi la noi chot route truth.

2. Dispatch policy da doi
   - Khong con fallback cheo `office -> web`.
   - Khong con fallback cheo `web -> office`.
   - Neu route can execution ma handler miss, runtime tra
     `route_dispatch_failed` thay vi roi xuong chat/reasoning.

3. Executor contract da doi
   - `office_turns.py` va `turn_handlers.py` uu tien `route_envelope` hop le.
   - Cac test moi khoa hanh vi "khong planner lai lane khi da co envelope".

Regression route hien tai:

```text
python -m pytest tests/routing/core/test_action_surface_router.py tests/routing/core/test_balder_v5_router_mapping.py tests/routing/core/test_intent_router.py tests/routing/core/test_self_model_router.py tests/routing/runtime/test_office_turns.py tests/routing/runtime/test_web_search_flow.py tests/routing/runtime/test_chat_multi_turn_routing.py -q
```

Ket qua:

```text
103 passed
```

Pham vi con lai:

- Tai lieu nay xac nhan dashboard path khong con loi route chinh.
- Cum orchestrator prompt runtime da duoc tach xong thanh 6 suite theo stage ownership va da validate pass `77` test.
