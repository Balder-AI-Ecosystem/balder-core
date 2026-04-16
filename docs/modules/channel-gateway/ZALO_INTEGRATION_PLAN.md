# Zalo Integration Plan For JARVIS

## Mục tiêu

Kết nối JARVIS với Zalo theo hướng:

- người dùng nhắn tin trên Zalo
- Zalo đẩy webhook về JARVIS
- JARVIS xử lý qua `run_turn(...)`
- JARVIS gửi phản hồi ngược lại cho đúng user trên Zalo

Mục tiêu của phase đầu không phải là làm full chatbot platform, mà là tạo một cầu nối ổn định giữa:

- `Zalo Official Account (OA)`
- HTTP runtime hiện có của JARVIS

## Thực tế hiện tại của repo

Repo hiện đã có HTTP surface phù hợp để làm lõi xử lý chat:

- `POST /chat` tại `apps/api.py`
- `GET /chat/history` tại `apps/api.py`
- turn orchestration tại `ecosystem/runtime/orchestrator.py`
- session history tại `ecosystem/memory/history.py`

Repo hiện chưa có:

- connector Zalo
- webhook verification cho Zalo
- outbound sender gọi Zalo OA OpenAPI
- session mapping giữa `zalo_user_id` và conversation/session của JARVIS

Kết luận: cần thêm một integration lane mới, nhưng chỉ nên làm mỏng, bám vào runtime chat hiện có thay vì dựng một bot architecture riêng.

## Kiến trúc đề xuất

Luồng tối thiểu:

1. User gửi message đến Zalo OA
2. Zalo gọi webhook của JARVIS
3. JARVIS parse event, lấy:
   - `zalo_user_id`
   - `message_id`
   - `text`
4. JARVIS map `zalo_user_id -> session_id`
5. JARVIS gửi text vào `run_turn(...)`
6. JARVIS nhận response
7. JARVIS gọi Zalo OA OpenAPI để reply
8. JARVIS ghi log và state integration

Sơ đồ logic:

```text
Zalo User
  -> Zalo OA
  -> /integrations/zalo/webhook
  -> ZaloAdapter
  -> run_turn(...)
  -> ZaloSender
  -> Zalo OA reply API
  -> Zalo User
```

## Boundary kỹ thuật

JARVIS nên chỉ chịu trách nhiệm:

- hiểu ý người dùng
- xử lý turn
- giữ context hội thoại
- trả response text hoặc instruction

Adapter Zalo nên chịu trách nhiệm:

- verify webhook request
- parse event schema của Zalo
- gửi reply đúng format API của Zalo
- retry, dedupe, rate-limit

Không nên trộn logic Zalo trực tiếp vào `orchestrator.py`.

## Component nên thêm

### 1. Webhook route

Đề xuất path:

- `POST /integrations/zalo/webhook`
- có thể thêm `GET /integrations/zalo/health`

Vai trò:

- nhận callback từ Zalo OA
- verify signature / token nếu Zalo yêu cầu
- parse message event
- gọi service adapter

File đề xuất:

- `apps/integrations/zalo.py`
  hoặc
- `ecosystem/integrations/zalo/webhook.py`

### 2. Zalo adapter service

Vai trò:

- chuẩn hóa event Zalo về internal shape
- lọc event không cần xử lý
- dựng input cho JARVIS
- nhận output rồi chọn cách gửi lại

Internal normalized event tối thiểu:

```json
{
  "platform": "zalo",
  "zalo_user_id": "user_123",
  "message_id": "msg_456",
  "text": "ban la ai",
  "timestamp": 1710000000
}
```

### 3. Session mapping

JARVIS hiện đang dùng history chung. Khi nối Zalo, cần session isolation theo user.

Cần có mapping:

- `zalo_user_id -> session_id`

Phase đầu có thể dùng:

- `session_id = "zalo:" + zalo_user_id`

Nếu `ChatHistory` hiện chưa hỗ trợ đa session, cần thêm một lớp session-aware history hoặc tách file theo user.

Ví dụ:

- `runtime/state/chat_sessions/zalo_<user_id>.json`

### 4. Zalo sender

Vai trò:

- gọi Zalo OA OpenAPI để gửi text reply
- xử lý token
- retry với lỗi tạm thời
- log request/response

File đề xuất:

- `ecosystem/integrations/zalo/client.py`

### 5. Integration state và logs

Đề xuất state/log riêng:

- `runtime/state/zalo_integration_status.json`
- `runtime/state/zalo_session_map.json`
- `runtime/logs/zalo_events.jsonl`
- `runtime/logs/zalo_delivery.jsonl`

## Env vars / config cần có

Tối thiểu:

- `ZALO_OA_ACCESS_TOKEN`
- `ZALO_OA_APP_ID`
- `ZALO_OA_SECRET`
- `ZALO_WEBHOOK_VERIFY_TOKEN`
- `ZALO_API_BASE_URL`

Nếu có refresh token flow:

- `ZALO_OA_REFRESH_TOKEN`

Config runtime đề xuất thêm:

- `zalo_enabled`
- `zalo_webhook_enabled`
- `zalo_reply_timeout_seconds`
- `zalo_dedupe_ttl_seconds`

## Session và context strategy

Đây là chỗ quan trọng nhất nếu muốn JARVIS trên Zalo không “ngu đi”.

Nguyên tắc:

- mỗi `zalo_user_id` phải có context riêng
- không dùng chung `session_history.json` cho mọi user Zalo
- không reset context sau mỗi webhook

Đề xuất phase đầu:

- 1 user Zalo = 1 session file
- mỗi inbound message tạo 1 turn trong session đó
- mỗi outbound reply ghi lại vào cùng session

Nếu sau này có group chat hoặc nhiều OA:

- `platform:user_id:oa_id`

## Dedupe và retry

Webhook platform thường có resend. Cần chặn xử lý trùng.

Đề xuất:

- lưu `message_id` đã xử lý trong TTL cache hoặc file state
- nếu `message_id` đã xử lý thì trả `200` nhưng không gọi `run_turn(...)` lần nữa

State ví dụ:

```json
{
  "processed_message_ids": {
    "msg_123": 1710000000
  }
}
```

## Bảo mật

Cần có:

- verify request từ Zalo theo đúng spec OA webhook
- không log plaintext token
- rotate token qua env/config
- rate-limit webhook endpoint
- reject payload malformed

Không nên:

- hardcode token trong code
- để webhook route public mà không verify

## Timeout và async handling

Zalo webhook thường cần response nhanh. Trong khi `run_turn(...)` của JARVIS có thể chậm.

Có 2 hướng:

### Hướng A: synchronous đơn giản

- webhook nhận message
- gọi `run_turn(...)`
- gửi reply rồi trả `200`

Ưu điểm:

- dễ làm

Nhược:

- dễ timeout nếu model chậm

### Hướng B: ack nhanh + xử lý nền

- webhook nhận message và validate
- trả `200` sớm
- đẩy job xử lý nền
- worker gọi `run_turn(...)`
- worker gửi reply lại qua Zalo API

Ưu điểm:

- phù hợp hơn với local LLM chậm

Nhược:

- thêm job queue/state

Khuyến nghị:

- phase đầu có thể làm synchronous nếu chỉ POC
- bản dùng thật nên đi theo hướng `ack nhanh + background job`

## Khả năng của phase đầu

Nên hỗ trợ:

- inbound text
- outbound text
- per-user session
- dedupe
- logging
- health/status

Chưa cần ngay:

- image/file message
- button/template/rich card
- broadcast
- analytics nâng cao
- multi-OA tenancy

## Mapping vào runtime hiện tại

Không nên đổi core flow chat.

Chỉ cần thêm một adapter layer:

- webhook route đọc event Zalo
- adapter gọi `run_turn(message)`
- adapter ghi/đọc session theo `zalo_user_id`

Nếu `run_turn(...)` hiện chưa nhận `session_id`, đây là thay đổi runtime quan trọng nhất cần làm trước Zalo:

- thêm `session_id` vào `run_turn(...)`
- cho `ChatHistory` đọc/ghi theo session

Nếu không làm bước này, nhiều user Zalo sẽ đè context lên nhau.

## Phase triển khai

### Phase 0: chuẩn bị hợp đồng runtime

- thêm `session_id` support cho chat history / turn runtime
- xác định file/state cho session mapping
- thêm observability cho integration

### Phase 1: Zalo adapter tối thiểu

- tạo webhook route
- parse inbound text event
- gọi `run_turn(...)`
- gửi text reply về Zalo

### Phase 2: reliability

- dedupe theo `message_id`
- retry outbound send
- timeout handling
- dead-letter / failed delivery log

### Phase 3: UX và vận hành

- command whitelist nếu cần
- greeting / fallback riêng cho Zalo
- support button/menu nếu OA cần

## Rủi ro chính

### 1. Không có session isolation

Hậu quả:

- user A và user B dùng chung context

Đây là blocker kiến trúc số 1.

### 2. Model local trả lời chậm

Hậu quả:

- webhook timeout
- reply muộn

Cần background execution hoặc ack nhanh.

### 3. OA token / quyền API

Hậu quả:

- nhận webhook được nhưng không gửi reply được

### 4. Schema Zalo thay đổi hoặc có nhiều loại event

Hậu quả:

- parser fail
- xử lý sai loại event

## Acceptance criteria

Tích hợp được coi là xong phase đầu khi:

1. user nhắn text vào Zalo OA
2. JARVIS nhận đúng text
3. JARVIS giữ đúng context riêng của user đó
4. JARVIS reply ngược lại đúng user
5. không xử lý trùng message khi webhook resend
6. log/state đủ để debug delivery failure

## Đề xuất thực thi sau này

Thứ tự đúng khi bắt tay làm:

1. thêm `session_id` vào runtime chat
2. scaffold Zalo webhook + sender mock
3. test local với payload mẫu
4. nối thật với OA sandbox/test OA
5. thêm dedupe + retry
6. mới tối ưu UX

## Khuyến nghị chốt

Nên coi Zalo là một `transport adapter`, không phải một chatbot system riêng.

Kiến trúc đúng cho JARVIS là:

- `JARVIS core` hiểu ý user và xử lý turn
- `Zalo adapter` chỉ làm transport, auth, dedupe, delivery

Nếu giữ ranh giới này, tích hợp sẽ gọn, dễ debug, và không làm core runtime nặng thêm không cần thiết.
