# JAVIS Voice + IoT V0 Spec

Cap nhat: 2026-05-06

Tai lieu nay chot scope ky thuat cho dot dau cua `voice command surface` va `1-2 thiet bi IoT`.

## 1. Muc tieu

Muc tieu cua V0 khong phai la bien JAVIS thanh tro ly nha thong minh tong quat.

Muc tieu dung la:

- nhan lenh ngan bang voice
- chuyen voice thanh transcript co audit
- route transcript vao control path hien co
- dieu khien duoc 1 thiet bi read/write don gian va 1 thiet bi read-only hoac an toan
- moi action write deu co confirmation, observability, va fail-closed

## 2. Phi pham vi

V0 khong cover:

- streaming voice full duplex
- nhieu speaker / speaker diarization
- wake-word local phuc tap
- cloud-dependent smart-home platform lon
- nhieu hon 2 thiet bi trong dot dau
- side effect nguy hiem khong confirmation

## 3. Nen hien co trong repo

Repo da co phan nen cho voice:

- `ecosystem/domains/voice/module.py`
- `/tools/voice-pipeline`
- channel gateway voice ingress test
- STT/TTS provider abstraction o muc co the mo rong

Repo chua co phan nen ro cho IoT:

- chua co `ecosystem/domains/iot/`
- chua co IoT route/action boundary
- chua co IoT manifest/runtime snapshot/gate rieng

## 4. Scope V0

### 4.1 Voice surface

Phase dau chi can support cac loai lenh:

- hoi trang thai runtime JAVIS
- mo dashboard hoac runtime snapshot
- lenh doc trang thai IoT
- lenh tac dong IoT ngan co confirmation

Pipeline toi thieu:

1. voice payload vao system
2. STT tao transcript artifact
3. transcript duoc route nhu text command
4. neu la read action: tra loi text ngay
5. neu la write action: tra preview/confirmation
6. sau confirmation moi actuation

### 4.2 IoT surface

V0 chi chon 2 class thiet bi:

- `switch_device`: smart plug hoac relay, co `on/off`
- `sensor_device`: nhiet do/do am hoac trang thai, chi doc

Protocol uu tien:

- local HTTP
hoac
- MQTT noi bo

Trong repo, skeleton dau tien co the bat dau bang local simulator adapter.

## 5. Boundary kien truc

### 5.1 Domain moi

Them boundary moi:

```text
ecosystem/domains/iot/
```

Public import path:

```python
from ecosystem.domains.iot import IoTControlModule, LocalIoTDeviceSimulator
```

### 5.2 Capability toi thieu

IoT module V0 can expose:

- `iot.device_snapshot`
- `iot.device_read`
- `iot.device_actuate`

### 5.3 Risk va confirmation

Rule V0:

- read action: `read_only`, khong confirmation
- write action: `external_side_effect`, bat buoc preview/confirmation
- unknown device: fail-closed
- timeout: fail-closed
- unsupported command: fail-closed

## 6. Data model toi thieu

Device shape:

```python
{
  "device_id": "plug_living_room",
  "device_type": "switch",
  "protocol": "simulator",
  "display_name": "Living Room Plug",
  "capabilities": ["power"],
  "read_only": false,
}
```

Action preview shape:

```python
{
  "status": "awaiting_confirmation",
  "device_id": "plug_living_room",
  "desired_state": {"power": "on"},
  "confirmation_token": "...",
}
```

## 7. Workflow V0

### 7.1 Voice -> IoT read

1. User noi: "kiem tra o cam phong khach"
2. STT tao transcript
3. Router route vao `iot.device_read`
4. Module doc state
5. JAVIS tra loi text ngan

### 7.2 Voice -> IoT write

1. User noi: "bat o cam phong khach"
2. STT tao transcript
3. Router route vao `iot.device_actuate`
4. Module tra preview + confirmation token
5. User xac nhan
6. Module moi thuc thi actuation
7. Audit/event/state snapshot duoc cap nhat

## 8. Gate can co ngay

### 8.1 Voice gate

- voice pipeline snapshot
- STT success/fail path
- transcript artifact duoc ghi

### 8.2 IoT gate

- runtime snapshot co 2 thiet bi simulator
- read state pass
- actuation preview pass
- confirmed actuation pass
- unconfirmed actuation khong duoc write state

### 8.3 Voice IoT workflow gate

- transcript voice route thanh IoT command
- write action co confirmation
- final state dung

## 9. Dinh nghia done

Dot V0 dat khi:

- voice command surface xu ly lenh ngan on dinh
- IoT module co runtime snapshot, manifest, health snapshot
- co 1 switch device va 1 sensor device trong simulator
- write action can confirmation va co audit artifact
- co test gate pass cho `voice`, `iot`, `voice_iot_workflow`

## 10. Thu tu trien khai

1. Dung `domains/iot` + local simulator.
2. Viet gate test cho read/preview/confirm.
3. Noi route/control path cho IoT command text.
4. Noi transcript voice vao IoT workflow.
5. Sau khi on dinh moi can nhac local HTTP/MQTT that.