# Skill Registry And Compatibility Spec

## 1. Muc tieu

Tai lieu nay dinh nghia cach `autobot-core` dang ky, resolve, bat/tat va kiem tra tuong thich cho cac skill repo dat duoi `D:\Autobot`.

Trang thai can chot ro:

- registry van la co che dung
- manifest van la co che dung
- dispatcher hien tai la compatibility dispatcher
- target dispatch standard la `MCP/tool protocol`

## 2. Path convention

Tat ca repo tach ra dat truc tiep duoi:

```text
D:\Autobot\<repo-name>
```

Vi du:

- `D:\Autobot\Local Autonomous AI Ecosystem`
- `D:\Autobot\skill-lab`
- `D:\Autobot\skill-office-mail`

## 3. Registry file

Registry trung tam cua core de xuat:

```text
D:\Autobot\Local Autonomous AI Ecosystem\config\skills_registry.yaml
```

## 4. Registry schema

```yaml
skills:
  - name: skill-office-mail
    path: D:\Autobot\skill-office-mail
    mode: local_plugin
    enabled: true
    manifest: D:\Autobot\skill-office-mail\skill.yaml
    core_api: ">=1.0,<2.0"

  - name: skill-lab
    path: D:\Autobot\skill-lab
    mode: service
    enabled: true
    manifest: D:\Autobot\skill-lab\skill.yaml
    core_api: ">=1.0,<2.0"
```

## 5. Field bat buoc trong registry

- `name`
- `path`
- `mode`
- `enabled`
- `manifest`
- `core_api`

## 6. Quy tac resolve

Core resolve skill theo thu tu sau:

1. Doc `skills_registry.yaml`
2. Xac thuc `path` ton tai
3. Xac thuc `skill.yaml` ton tai
4. Kiem tra `name` trong registry khop `name` trong manifest
5. Kiem tra `core_api` tuong thich
6. Load capability index
7. Chi khi tat ca hop le moi dua skill vao router/disptacher

Trong target architecture, buoc 6 duoc hieu la build `tool index`, trong do `capability id` hien tai la `tool id` tuong ung.

## 7. Quy tac compatibility

### 7.1 Cap core

Core phai co `core_api_version`, vi du:

```text
1.0.0
```

### 7.2 Cap skill

Moi skill khai bao:

```yaml
core_api: ">=1.0,<2.0"
```

Neu khong tuong thich:

- skill khong duoc load
- registry danh dau `blocked`
- core ghi event va health detail ro ly do

## 8. Trang thai skill trong registry

Moi skill trong runtime co the o mot trong cac trang thai:

- `enabled`
- `disabled`
- `blocked`
- `degraded`

Y nghia:

- `enabled`: duoc route binh thuong
- `disabled`: tat bang cau hinh hoac operator action
- `blocked`: sai manifest, sai version, sai health, path loi
- `degraded`: van route duoc mot phan, nhung co loi phu tro

## 9. Capability index

Sau khi load manifest, core build capability index:

```text
office_mail.email_triage -> skill-office-mail
office_mail.send_email -> skill-office-mail
lab.runtime_snapshot -> skill-lab
lab.execute_tool_action -> skill-lab
```

Quy tac:

- mot capability chi thuoc mot skill primary
- neu co capability trung, core phai bao loi registry

Ve kien truc dai han, phan nay nen duoc doc la `tool index`.

## 10. Health va readiness policy

### local_plugin

- healthcheck thanh cong thi skill duoc `enabled`
- healthcheck loi thi `blocked` hoac `degraded`

### service

- can ping `health_path`
- chi route request moi khi health payload co `status` thuoc `{available, pass, running, degraded}` va `available` khong phai `false`

Core hien tai route qua HTTP custom envelope, nhung huong migrate la route qua `tool protocol adapter` thay vi tiep tuc mo rong custom dispatcher.

## 11. Disable policy

Core phai ho tro tat tung skill ma khong anh huong skill khac.

Vi du:

- `skill-web-crawler` loi -> disable `skill-web-crawler`
- `skill-office-mail` va `skill-lab` van chay binh thuong

## 12. Upgrade policy

Khi nang cap skill repo:

1. pull code hoac deploy repo skill
2. kiem tra `skill.yaml`
3. kiem tra `core_api`
4. chay healthcheck
5. reload registry entry
6. chi sau do moi route traffic

## 13. Y nghia voi muc tieu phat trien song song

Spec nay ton tai de dam bao:

- co the sua 3-4 skill repo cung luc
- moi repo release doc lap
- core chi can giu contract on dinh
- mot skill loi khong pha vo toan bo he

## 14. Dieu cam

1. Khong hard-code duong dan repo skill trong router/orchestrator.
2. Khong import business logic tu repo skill vao core.
3. Khong cho 2 skill dang ky cung mot capability ma khong co co che override ro rang.
4. Khong bo qua buoc compatibility check.
5. Khong coi custom service envelope hien tai la chuan dai han neu dang thiet ke skill/router moi.