# Skill Manifest Spec

## 1. Muc tieu

Tai lieu nay dinh nghia `skill.yaml` la source of truth de core dang ky va load skill repo duoi `D:\Autobot`.

Trong giai doan hien tai, `skill.yaml` van la manifest runtime that su. Ve kien truc dai han, no dong vai tro `tool catalog manifest` cho tung skill.

## 2. Vi tri file

Moi skill repo bat buoc co file:

```text
<repo-root>/skill.yaml
```

Vi du:

- `D:\Autobot\skill-lab\skill.yaml`
- `D:\Autobot\skill-office-mail\skill.yaml`

## 3. Field bat buoc

```yaml
name: skill-office-mail
version: 1.0.0
mode: local_plugin
entrypoint: skill_office_mail.main:Skill
core_api: ">=1.0,<2.0"
capabilities:
  - id: office_mail.email_triage
    description: Read inbox and rank attention items.
    input_schema:
      type: object
    output_schema:
      type: object
permissions:
  internet_access: false
  file_write: false
  external_actions: true
healthcheck:
  kind: python
  target: src.skill_office_mail.main:healthcheck
timeout_ms: 60000
enabled_by_default: true
```

## 4. Dinh nghia field

### 4.1 Root fields

- `name`: ten repo skill, duy nhat trong registry
- `version`: semantic version
- `mode`: `local_plugin` hoac `service`
- `entrypoint`: diem vao chinh de execute skill
- `core_api`: range version ma core ho tro
- `capabilities`: danh sach tool id hien dang duoc expose qua compatibility manifest
- `permissions`: quyen han mac dinh cua skill
- `healthcheck`: cach core kiem tra skill song
- `timeout_ms`: timeout mac dinh
- `enabled_by_default`: skill co duoc bat khi vua dang ky khong

### 4.2 Capability fields

Moi item trong `capabilities` bat buoc co:

- `id`
- `description`
- `input_schema`
- `output_schema`

Co the co them:

- `risk_level`
- `confirmation_required`
- `retry_policy`
- `observability_events`

Ve mat nghia kien truc, `capabilities[].id` hien duoc xem la `tool id` cua skill. Runtime chua can doi ten field ngay, nhung doc moi phai hieu theo huong nay.

## 5. Permissions manifest

```yaml
permissions:
  read_memory: true
  write_memory: false
  internet_access: true
  file_write: false
  external_actions: false
  tool_exec:
    - search
    - browser.read
```

## 6. Healthcheck spec

### local_plugin

```yaml
healthcheck:
  kind: python
  target: skill_office_mail.main:healthcheck
```

### service

```yaml
healthcheck:
  kind: http
  url: http://127.0.0.1:8420/health
```

## 7. Service mode fields bat buoc

Khi `mode: service`, manifest phai co them:

```yaml
service:
  base_url: http://127.0.0.1:8420
  execute_path: /execute
  health_path: /health
```

Co the expose them mot endpoint `/manifest`, nhung core hien tai route theo `skill.yaml` + registry, khong phu thuoc vao HTTP manifest endpoint.

Trong target architecture, `skill.yaml` la bridge giua `registry` va `tool protocol`: core doc manifest de biet skill co nhung tool nao, schema gi, va route vao dispatcher/adaptor nao.

## 8. Quy tac dat ten

- Ten repo va `name` trong manifest phai trung nhau.
- Dung kebab-case cho repo: `skill-office-mail`
- Dung dotted-case cho capability: `office_mail.send_email`

## 9. Quy tac version

- Tang `patch` khi fix bug khong doi contract
- Tang `minor` khi them capability backward-compatible
- Tang `major` khi doi schema, doi hanh vi khong backward-compatible

## 10. Vi du cho LAB

```yaml
name: skill-lab
version: 0.1.0
mode: service
entrypoint: skill_lab_service.app:app
core_api: ">=1.0,<2.0"
capabilities:
  - id: lab.runtime_snapshot
    description: Return the current lab runtime snapshot and latest tool execution summary.
    input_schema:
      type: object
      properties:
        state_dir:
          type: string
        outputs_dir:
          type: string
    output_schema:
      type: object
  - id: lab.health_snapshot
    description: Return the current lab health snapshot.
    input_schema:
      type: object
    output_schema:
      type: object
  - id: lab.runtime_probe
    description: Inspect LAB runtime readiness for a requested sandbox mode and docker image.
    input_schema:
      type: object
      properties:
        requested_mode:
          type: string
        docker_image:
          type: string
        state_dir:
          type: string
        outputs_dir:
          type: string
    output_schema:
      type: object
  - id: lab.execute_tool_action
    description: Execute a delegated tool action through the execution lab service.
    input_schema:
      type: object
      required:
        - adapter_name
        - action
      properties:
        adapter_name:
          type: string
        action:
          type: string
        target:
          type:
            - string
            - "null"
        parameters:
          type: object
        dry_run:
          type: boolean
        confirmed:
          type: boolean
        policy_approved:
          type: boolean
        confirmation_token:
          type:
            - string
            - "null"
        timeout_seconds:
          type:
            - integer
            - "null"
    output_schema:
      type: object
permissions:
  read_memory: false
  write_memory: false
  internet_access: false
  file_write: true
  external_actions: true
healthcheck:
  kind: http
  url: http://127.0.0.1:8410/health
service:
  base_url: http://127.0.0.1:8410
  execute_path: /execute
  health_path: /health
timeout_ms: 180000
enabled_by_default: true
```

## 11. Dieu cam

1. Khong hard-code path skill repo ben trong code skill.
2. Khong bo trong `input_schema` va `output_schema`.
3. Khong dung ten capability mo ho, vi du `run`, `do_task`, `execute_anything`.
4. Khong de mot repo skill khai bao capability thuoc nhieu boundary khong lien quan.