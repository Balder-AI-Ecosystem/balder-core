# Core Repo Standard

## 1. Muc tieu cua core sau refactor

Core chi giu cac trach nhiem sau:

- orchestration va routing
- skill registry va compatibility gate
- runtime surface (`apps/`, API, CLI)
- governance, policy, audit, observability
- self-upgrade va autonomy control
- shared contracts ma skill duoc phep phu thuoc

Ve chuan giao tiep, core phai coi `MCP/tool protocol` la dich. Bat ky local import hoac custom service envelope nao con ton tai deu la compatibility mechanism.

Core khong con la noi chua business logic cua tung skill.

## 2. Nhung thu duoc phep nam trong core

- `apps/`
- `ecosystem/runtime/`
- `ecosystem/kernel/`
- `ecosystem/contracts/`
- `ecosystem/config/`
- `ecosystem/observability/`
- `ecosystem/governance_layer/`
- `ecosystem/self_upgrade/`
- `ecosystem/skills/`

## 3. Nhung thu khong duoc phep giu trong core sau khi da co repo skill

- implementation business logic cua office skill
- implementation web search/crawler/browser skill
- implementation browser session skill
- implementation LAB runtime nhu mot internal module bat buoc

Neu core can goi cac nang luc nay, core chi duoc:

- resolve tool/capability qua registry + manifest
- goi qua protocol adapter cua local plugin hoac service skill
- fallback local tam thoi chi khi boundary chua duoc xoa het

## 4. Quy tac import

- Core duoc import `ecosystem.contracts.*`, `ecosystem.skills.*`, shared config va governance.
- Core khong duoc import nguoc business logic tu repo skill qua path tam, path tuy bien, hoac `sys.path` hack trong runtime code.
- Neu can bridge tam thoi, bridge phai nam ro o mot facade boundary, de xoa duoc sau.

## 5. Quy tac router va handoff

- Routing phai dua tren `tool id` (hoac `capability id` trong compatibility mode), khong dua tren class noi bo cua skill.
- Moi lane can co facade/handoff o core neu runtime can goi nang luc ben ngoai.
- Facade duoc phep co local fallback trong giai doan refactor, nhung khong duoc che giau capability mapping.
- Core adapter duoc phep map `tool -> capability` trong giai doan chuyen doi, nhung khong duoc de phan map nay ro ri vao business logic skill.

## 6. File bat buoc trong core

- `config/skills_registry.yaml`
- `docs/Skills/SKILL_CONTRACT_SPEC.md`
- `docs/Skills/SKILL_MANIFEST_SPEC.md`
- `docs/Skills/SKILL_REGISTRY_AND_COMPATIBILITY_SPEC.md`
- `docs/Skills/CORE_REPO_STANDARD.md`
- `docs/Skills/SKILL_REPO_STANDARD.md`

## 7. Definition of done cho core boundary

Mot domain duoc xem la da tach khoi core khi:

- da co repo skill rieng duoi `D:\Autobot`
- da co entry trong `skills_registry.yaml`
- da co `skill.yaml`
- runtime call site chinh cua core da route qua contract skill hoac facade contract-aware theo huong tool protocol
- core khong can import business handler cua domain do de phuc vu luong chinh
