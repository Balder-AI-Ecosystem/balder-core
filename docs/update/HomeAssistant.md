# JARVIS x Home Assistant Blueprint V0

Cap nhat: 2026-05-06

## 1. Muc tieu

Tai lieu nay chot huong trien khai Home Assistant cho JARVIS o scope MVP.

Muc tieu khong phai la de JARVIS dieu khien truc tiep Zigbee network ngay lap tuc.

Muc tieu dung la:

- de Home Assistant dong vai tro `Device OS`
- de JARVIS dong vai tro `Brain / Router / Planner`
- mo 1 lane dieu khien nha thong minh local-first, fail-closed, co confirmation
- uu tien 1-2 thiet bi don gian truoc khi mo rong them protocol va workflow

## 2. Nguyen tac kien truc

Khong di theo huong:

`JARVIS -> USB Zigbee -> thiet bi`

Huong duoc chon:

`JARVIS -> Home Assistant API -> Home Assistant integrations -> devices`

Ly do:

- Home Assistant da giai quyet pairing, state, retry, offline detection, entity naming, va automation conflict
- JARVIS nen tap trung vao phan no lam tot hon: hieu y dinh, route, confirmation, workflow, memory, va observability
- REST API cua Home Assistant phu hop voi Python runtime hien co va phu hop voi scope local-first cua repo

## 3. Quy tac chon stack

### 3.1 Giai doan MVP

Stack uu tien:

`JARVIS -> Home Assistant REST API -> ZHA -> Zigbee devices`

Lua chon nay duoc uu tien vi:

- de setup nhat
- it lop trung gian nhat
- phu hop de kiem chung nhanh lane voice -> command -> device action
- giam rui ro truoc khi repo co IoT route/control lane day du

### 3.2 Giai doan mo rong

Chi mo sang day khi MVP da on dinh:

`JARVIS -> Home Assistant API + MQTT event bus -> Zigbee2MQTT -> devices`

MQTT/Zigbee2MQTT chi nen mo sau khi:

- Home Assistant control lane da chay on dinh
- entity mapping da ro rang
- confirmation / audit / rollback path da co
- can event-driven workflow that su

## 4. Pham vi V0

V0 chi cover:

- local Home Assistant instance
- Home Assistant token auth
- 1 switch device co the `turn_on/turn_off`
- 1 sensor device chi doc trang thai
- read command tu text hoac voice
- write command bat buoc confirmation

V0 khong cover:

- direct Zigbee control
- nhieu protocol cung luc
- full smart-home automation engine
- workflow da buoc phuc tap tren nhieu phong/thiet bi
- cloud-dependent assistant features

## 5. Vi tri cua Home Assistant trong he JARVIS

Kien truc muc cao:

```text
User
  -> Voice / Text
  -> JARVIS runtime
  -> JARVIS Home Assistant bridge
  -> Home Assistant REST API
  -> ZHA hoac integration local
  -> Device
```

Phan JARVIS can nam giu:

- intent routing
- confirmation policy
- audit log
- pending action lifecycle
- workflow composition

Phan Home Assistant can nam giu:

- device registry thuc te
- entity state
- service invocation
- protocol integration
- availability / offline truth

## 6. Blueprint module de xay

Blueprint de xay trong repo:

```text
ecosystem/domains/iot/
  __init__.py
  module.py
  home_assistant_client.py
  home_assistant_mapper.py
  safety_policy.py
  entity_registry.py
```

Y nghia tung phan:

- `module.py`: control module facade cho runtime
- `home_assistant_client.py`: client goi REST API Home Assistant
- `home_assistant_mapper.py`: map lenh JARVIS sang `domain/service/entity_id`
- `safety_policy.py`: rule confirmation, allowlist, fail-closed
- `entity_registry.py`: entity alias local, display name, supported capability

## 7. Capability V0 can co

Home Assistant lane dau tien cua JARVIS can expose it nhat:

- `iot.device_snapshot`
- `iot.device_read`
- `iot.device_actuate`

Map lenh toi thieu:

- `iot.device_read`
  - doc state tu Home Assistant entity state
- `iot.device_actuate`
  - map thanh `POST /api/services/<domain>/<service>`

Vi du write action:

```http
POST /api/services/light/turn_on
Authorization: Bearer <token>
Content-Type: application/json

{
  "entity_id": "light.desk_lamp",
  "brightness_pct": 80
}
```

## 8. Kien truc route va confirmation

### 8.1 Read path

1. user noi hoac nhap lenh
2. JARVIS route vao `iot.device_read`
3. bridge goi Home Assistant state API
4. JARVIS tra loi text ngan gon

### 8.2 Write path

1. user noi hoac nhap lenh
2. JARVIS route vao `iot.device_actuate`
3. module chi tao preview
4. he thong tra `awaiting_confirmation`
5. chi sau khi xac nhan moi goi Home Assistant service API
6. log record + cap nhat runtime snapshot

Rule bat buoc:

- moi write action deu confirmation
- entity khong nam trong allowlist thi block
- Home Assistant timeout thi fail-closed
- entity state khong ro thi khong duoc suy doan la thanh cong

## 9. Device scope khuyen nghi

Nen bat dau bang 2 entity nhu sau:

### 9.1 1 switch device

Vi du:

- `switch.workbench_plug`
hoac
- `light.desk_lamp`

Lenh can support:

- bat
- tat
- kiem tra trang thai

### 9.2 1 sensor device

Vi du:

- `sensor.office_temperature`
hoac
- `sensor.office_humidity`

Lenh can support:

- doc gia tri hien tai
- bao qua nguong co san

## 10. Voice x Home Assistant

Home Assistant khong phai diem bat dau. Voice command surface cua JARVIS van la diem vao dau tien.

Flow V0:

1. Telegram/webhook voice vao JARVIS
2. `VoicePipelineModule` tao transcript artifact
3. transcript route vao lane IoT/Home Assistant
4. neu la read command: tra loi ngay
5. neu la write command: tra preview va cho xac nhan
6. sau confirmation moi goi Home Assistant API

Dieu nay giu dung huong da chot trong repo:

- voice la command surface
- Home Assistant la device execution boundary

## 11. Khuyen nghi ve entity registry

Khong nen de JARVIS goi entity raw ngay tu user utterance.

Can co 1 lop mapping local:

```json
{
  "ban den": {
    "entity_id": "light.desk_lamp",
    "device_class": "switch_like",
    "allowed_actions": ["turn_on", "turn_off", "read_state"],
    "confirmation_required": true
  },
  "cam bien phong lam viec": {
    "entity_id": "sensor.office_temperature",
    "device_class": "sensor",
    "allowed_actions": ["read_state"],
    "confirmation_required": false
  }
}
```

Muc dich:

- giam ambiguity
- block entity ngoai allowlist
- cho phep dat alias theo ngon ngu tu nhien

## 12. Gate can co

### 12.1 Home Assistant client gate

- auth token hop le
- ping duoc Home Assistant
- lay duoc state cua 1 entity test
- goi duoc 1 service test trong dry-run hoac mock

### 12.2 IoT gate

- `iot.device_snapshot` pass
- `iot.device_read` pass voi 1 sensor
- `iot.device_actuate` preview pass voi 1 switch
- confirm actuation pass voi 1 switch
- unconfirmed actuation khong duoc goi API write

### 12.3 Voice Home Assistant workflow gate

- voice -> transcript -> read sensor
- voice -> transcript -> preview turn_on switch
- confirmation -> goi Home Assistant API -> state thay doi

## 13. Dinh nghia done cho dot dau

Dot dau dat khi:

- JARVIS goi duoc Home Assistant local bang Python runtime
- co 1 bridge module rieng cho Home Assistant
- co 1 entity registry allowlist ro rang
- voice co the doc 1 sensor
- voice co the bat/tat 1 switch qua confirmation
- moi write action co audit artifact va fail-closed
- co gate rieng cho `home_assistant_client`, `iot`, `voice_home_assistant_workflow`

## 14. Thu tu thuc hien

1. Giu simulator IoT hien tai de khoa API shape va gate.
2. Tao `home_assistant_client.py` voi auth + get state + call service.
3. Tao `entity_registry.py` cho 1-2 entity allowlist.
4. Noi `iot.device_read` vao Home Assistant state API.
5. Noi `iot.device_actuate` vao Home Assistant service API qua confirmation.
6. Viet test mock cho client va workflow.
7. Sau khi on dinh moi can nhac MQTT/Zigbee2MQTT.

## 15. Ket luan

Blueprint nay chot mot huong ro rang:

- JARVIS khong dieu khien Zigbee truc tiep
- Home Assistant la tang dieu khien thiet bi
- JARVIS la tang hieu lenh, route, confirmation, va workflow

Neu lam dung thu tu nay, repo se co duong nang cap tot:

- hien tai: voice -> web task don gian -> IoT simulator
- buoc tiep: voice -> Home Assistant local cho 1-2 entity that
- buoc sau nua: event-driven MQTT/Zigbee2MQTT khi can scale