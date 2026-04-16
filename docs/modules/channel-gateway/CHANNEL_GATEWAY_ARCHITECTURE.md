# Channel Gateway Architecture

## Muc tieu

`channel-gateway` la lop gateway cho cac kenh nhan va tra message ben ngoai, nhung khong duoc tro thanh mot bot architecture rieng.

No chi nen lam 4 viec:

- nhan webhook hoac poll update tu kenh ngoai
- normalize event ve internal shape chung
- map `channel user -> session_id`
- dua noi dung vao runtime turn hien co, roi gui reply nguoc lai

## Kenh uu tien

Thu tu active:

1. Telegram text-first
2. Telegram voice note
3. Zalo text-first
4. Zalo voice note neu API thuc te cho phep

Khong uu tien:

- dashboard chat surface
- voice streaming
- always-on wake word
- full call orchestration

## Boundary

`channel-gateway` khong duoc:

- nhung planner rieng cho tung kenh
- thay logic memory hay office workflow
- chen logic Zalo/Telegram truc tiep vao `orchestrator.py`

`channel-gateway` duoc phep:

- verify secret/header/webhook token
- parse provider schema
- luu state giao van va delivery
- retry outbound transport trong boundary nho va ro

## Internal contract

Moi inbound message nen duoc normalize ve shape nhu sau:

```json
{
  "provider": "telegram",
  "chat_id": "123456",
  "user_id": "123456",
  "message_id": 101,
  "thread_id": null,
  "session_id": "telegram:123456",
  "message_kind": "text",
  "text": "soan email follow-up cho toi",
  "voice_file_id": null
}
```

## Session rule

- session mac dinh theo `provider:chat_id`
- neu kenh co thread/topic thi them `thread_id`
- office memory, approval state, va history deu phai bam vao `session_id` nay

## Voice rule

Voice la lane rieng, nhung phai di cung `session_id` voi text.

Thu tu dung:

1. nhan voice attachment metadata
2. dua qua STT
3. luu transcript vao session
4. goi runtime turn bang transcript
5. tra bang text hoac TTS tuy capability

Neu voice chua duoc bat, gateway phai tra ve `deferred/unsupported` ro rang, khong duoc route im lang sang lane khac.

## API surface

Gateway nen cung cap it nhat:

- `GET /tools/channel-gateway`
- `GET /integrations/telegram/health`
- `POST /integrations/telegram/webhook`

Kenh khac nhu Zalo se them route rieng nhung van phai theo cung contract module.

## Observability

Moi inbound/outbound event quan trong phai co:

- provider
- chat_id
- session_id
- message_kind
- delivery status
- error detail neu fail

Khong can dashboard de lam viec nay. Event log va state file da du cho phase hien tai.

## Scaffold hien tai

Scaffold dau tien trong repo nen co:

- `ecosystem/channels/module.py`
- `ecosystem/channels/telegram.py`
- API route cho Telegram health va webhook
- tests cho normalization, allowlist, webhook secret, va turn handoff

## Huong mo rong tiep theo

Sau khi Telegram text lane on dinh, mo rong theo thu tu:

1. office action packaging
2. Telegram voice note
3. Zalo gateway
4. unified outbound retry/idempotency
