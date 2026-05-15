# Skill Contract Spec

## 1. Muc tieu

Tai lieu nay dinh nghia contract giao tiep chuan giua `autobot-core` va moi skill repo dat duoi `D:\Autobot`.

Trang thai kien truc can chot ro:

- `MCP/tool protocol` la chuan dich
- bridge custom hien tai cua core la lop tuong thich tam thoi
- doc nay mo ta ca `canonical target` va `current compatibility transport`

Muc tieu:

- Core co the route, execute, timeout, healthcheck va disable tung skill doc lap.
- Skill co the phat trien, release va test rieng ma khong can import business logic vao core.
- Cung mot contract dung cho ca `local_plugin` va `service`.

## 2. Pham vi ap dung

Ap dung cho:

- `D:\Autobot\skill-lab`
- `D:\Autobot\skill-office-mail`
- `D:\Autobot\skill-office-calendar`
- `D:\Autobot\skill-office-docs`
- `D:\Autobot\skill-office-reminder`
- `D:\Autobot\skill-browser-automation`
- `D:\Autobot\skill-web-search`
- `D:\Autobot\skill-web-crawler`
- `D:\Autobot\skill-channel-telegram`
- `D:\Autobot\skill-channel-zalo`
- `D:\Autobot\skill-voice-pipeline`
- `D:\Autobot\skill-memory-recall`
- `D:\Autobot\skill-navigation-memory`

Khong ap dung truc tiep cho:

- core runtime
- self_upgrade internals
- config loader
- logger va tracing internals

## 3. Mo hinh tong quan

```text
User / Runtime Event
    ↓
Core Router
    ↓
Skill Registry
    ↓
Dispatcher
    ↓
Skill Contract
    ↓
Skill Repo (plugin hoac service)
```

## 4. Chuan dich

Chuan dich cho `core <-> skill` la `tool protocol`.

Core route theo `tool id`, khong route theo module noi bo.

Canonical execute request:

```json
{
  "tool": "lab.runtime_snapshot",
  "input": {},
  "context": {
    "task_id": "uuid",
    "session_id": "operator-a"
  }
}
```

Canonical execute response:

```json
{
  "ok": true,
  "tool": "lab.runtime_snapshot",
  "output": {
    "status": "available"
  },
  "error": null,
  "meta": {
    "duration_ms": 12
  }
}
```

Trong giai doan hien tai, core chua dung envelope nay native. Core dang dung lop compatibility dispatcher de map qua transport hien tai.

## 5. Kieu ket noi duoc phep

### 4.1 local_plugin

Dung cho skill nhe, import va execute cung process voi core.

Yeu cau:

- co `entrypoint` hop le
- khong khoi tao side effect nang khi import
- ho tro timeout do core quan ly
- khong duoc phep import nguoc business logic tu core runtime

### 4.2 service

Dung cho skill co runtime rieng va duoc core goi qua HTTP contract.

Yeu cau:

- expose execute endpoint
- expose health endpoint
- co manifest + capability metadata trong `skill.yaml`
- tu quan ly process/runtime rieng

## 6. Base contract bat buoc

Moi skill phai cung cap 3 lop contract:

1. `manifest contract`
2. `health contract`
3. `execute contract`

## 7. Current compatibility transport

Bridge service hien tai cua core dang gui request nhu sau:

```json
{
  "capability": "lab.runtime_snapshot",
  "task_id": "uuid",
  "parameters": {
    "state_dir": "D:/Autobot/skill-lab/runtime/state"
  },
  "session_id": "operator-a"
}
```

Core service dispatcher hien tai gui dung 4 field tren. Skill service khong nen tu che them wrapper request rieng neu core chua ho tro.

## 7. Service execute response schema

```json
{
  "task_id": "uuid",
  "status": "completed",
  "detail": "Execution LAB runtime snapshot ready.",
  "capability": "lab.runtime_snapshot",
  "module_name": "skill-lab",
  "artifacts": {
    "result": {
      "status": "available"
    }
  },
  "evidence": {},
  "next_actions": [],
  "failure_category": null
}
```

Core se unwrap `artifacts.result` de lay payload capability khi dispatch service skill.

## 8. Quy tac mapping giua canonical target va compatibility transport

Trong khi runtime chua migrate xong, mapping chuan la:

- `tool` -> `capability`
- `input` -> `parameters`
- `context.task_id` -> `task_id`
- `context.session_id` -> `session_id`
- `ok/output/error/meta` -> payload service task-style hien tai

Core adapter duoc phep map 2 chieu o boundary dispatcher. Skill implementation khong nen phai biet den no.

## 9. Field bat buoc

### 8.1 Service request

- `capability`
- `task_id`
- `parameters`

### 8.2 Service response

- `task_id`
- `status`
- `capability`
- `detail`
- `artifacts`

## 10. Gia tri hop le cho `status`

- `completed`
- `awaiting_confirmation`
- `blocked`
- `failed`
- `timeout`
- `unsupported`

## 11. Failure contract

Khi that bai, skill phai tra ve:

```json
{
  "task_id": "uuid",
  "status": "failed",
  "detail": "Send email requires confirmation.",
  "capability": "office_mail.send_email",
  "module_name": "skill-office-mail",
  "artifacts": {},
  "evidence": {},
  "next_actions": [],
  "failure_category": "policy"
}
```

`failure_category` toi thieu nen dung mot trong cac nhom sau:

- `invalid_request`
- `permission_denied`
- `timeout`
- `tool_unavailable`
- `external_service`
- `verification_failed`
- `internal_error`

## 12. Health contract

Moi skill phai tra ve snapshot nhu sau:

```json
{
  "status": "available",
  "available": true,
  "updated_at": "2026-04-19T10:00:00Z",
  "detail": "gmail=ready | auth=ok",
  "counters": {
    "request_count": 10,
    "failure_count": 1
  },
  "evidence": {}
}
```

## 13. Quy tac tuong thich

- Core goi skill qua capability, khong goi qua ham noi bo.
- Skill khong duoc phu thuoc truc tiep vao `ecosystem/runtime/*` cua core.
- Skill duoc phep phu thuoc vao shared provider package neu package do co version ro rang.
- Moi breaking change phai tang `major version`.
- Neu skill dung `src-layout`, `entrypoint` trong manifest phai la import package path that su, vi du `skill_lab_service.app:app`, khong dung `src.skill_lab_service.app:app`.
- Khi thiet ke skill moi, xem `tool protocol` la hop dong chinh; custom service envelope hien tai la migration debt.

## 14. Quy tac cho LAB

`skill-lab` van dung contract nay, nhung contract song hien tai da duoc thu hep con:

- `lab.runtime_snapshot`
- `lab.health_snapshot`
- `lab.runtime_probe`
- `lab.execute_tool_action`

Khong duoc bo qua contract chi vi LAB la repo lon.

## 15. Quy tac cho plugin mode vs service mode

### local_plugin

- Execute la method call qua entrypoint
- Health co the la method call
- Timeout do core quan ly

### service

- Execute la local HTTP request theo schema o muc 6
- Health la endpoint doc lap
- Timeout do ca core va skill service phoi hop quan ly

Ve kien truc, service mode nen duoc hieu la `tool server`, khong phai business-logic extension cua core.

## 16. Nguyen tac khong duoc vi pham

1. Core khong import business logic skill repo.
2. Skill khong import nguoc `orchestrator.py` hay runtime turn handlers.
3. Skill phai tu mo ta duoc capability bang manifest va schema, khong dua vao hard-code trong core.
4. Mot skill hong khong duoc lam sap skill khac.