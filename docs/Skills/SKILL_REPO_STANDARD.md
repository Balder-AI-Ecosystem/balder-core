# Skill Repo Standard

## 1. Muc tieu

Moi repo skill duoi `D:\Autobot` phai doc lap ve boundary, co the test rieng, va ket noi voi core bang mot contract on dinh.

Chuan dich cua contract do la `MCP/tool protocol`. Neu runtime hien tai van dung manifest + custom transport, phan do chi duoc xem la compatibility layer.

## 2. Cau truc toi thieu cua mot repo skill

Moi repo skill bat buoc co:

- `README.md`
- `skill.yaml`
- `pyproject.toml`
- `src/<package>/`
- `tests/`

## 3. README bat buoc phai tra loi 5 cau hoi

- skill nay phu trach capability nao
- skill nay phu trach tool nao
- mode ket noi la `local_plugin` hay `service`
- file entrypoint nam o dau
- healthcheck nam o dau
- repo nay hien dang la bridge tam thoi hay implementation doc lap thuc su

Trong giai doan chuyen doi, duoc phep ghi ro `capability` hien tai chinh la `tool id` cua skill.

## 4. Entrypoint contract

### local_plugin

Repo phai expose class `Skill` va ham `healthcheck`.

### service

Repo phai expose tool execution surface va health endpoint phu hop voi `skill.yaml`.

Neu runtime core chua goi `tool` envelope native, repo service van co the duy tri compatibility execute endpoint, nhung README va manifest phai mo ta ro day la transport tam thoi.

## 5. Manifest contract

`skill.yaml` la source of truth cho:

- `name`
- `version`
- `mode`
- `entrypoint`
- `core_api`
- `capabilities`
- `permissions`
- `healthcheck`
- `timeout_ms`

Ve mat kien truc, `capabilities[].id` duoc xem la tool catalog cua skill trong giai doan chuyen doi.

## 6. Tool boundary rule

Mot repo skill chi nen chua mot boundary ro rang.

Vi du hop le theo hien trang refactor:

- `skill-office-mail`
- `skill-web-research`
- `skill-web-browser`
- `skill-browser-session`
- `skill-lab`

Khong nen de mot repo skill gom nhieu boundary khong lien quan neu core da tach roi.

## 7. Bridge mode duoc phep nhung phai minh bach

Trong giai doan refactor, repo skill duoc phep la bridge quanh implementation cu, nhung phai ro rang:

- `README.md` noi ro la bridge tam thoi
- `healthcheck` va execution surface van theo contract chuan
- core route qua skill repo, khong route truc tiep qua business handler cu o luong chinh
- target architecture van la tool server mindset, khong dong nhat bridge tam thoi voi standard cuoi cung

## 8. Dependency rule

- Skill duoc phep phu thuoc vao shared contracts cua core trong giai doan tach.
- Skill khong duoc import `ecosystem/runtime/*` hay orchestrator logic cua core.
- Neu skill con phu thuoc vao implementation cu, phu thuoc do phai bi co lap vao bridge ro rang va co the xoa dan.
- Skill service khong nen khoa chat vao request envelope `capability/parameters` nhu mot public standard lau dai; phai de san duong migrate sang `tool/input/context`.

## 9. Test rule

Moi repo skill bat buoc co it nhat:

- 1 test xac nhan manifest/capability ton tai
- 1 test xac nhan contract execute hoac health hoat dong

## 10. Definition of done cho mot skill repo

Mot repo skill duoc xem la hop le cho dot refactor nay khi:

- co repo rieng duoi `D:\Autobot`
- co `skill.yaml`
- co README mo ta boundary va mode ket noi
- co entry trong `config/skills_registry.yaml`
- core da co it nhat mot diem route/handoff goi qua repo do
- co focused tests xanh cho registry/load/route co lien quan

## 11. Root cleanup rule sau khi tach

Sau khi boundary da tach xong, root repo phai duoc don theo thu tu nay:

- xoa artifact tam thoi va file probe khong phuc vu runtime, test hay contract
- giu lai `apps/`, `ecosystem/kernel/`, `ecosystem/runtime/`, `ecosystem/contracts/`, `ecosystem/config/`, `ecosystem/observability/`, `ecosystem/governance_layer/`, `ecosystem/self_upgrade/`
- giu lai shared provider hoac shared bridge neu core van can de fallback co kiem soat
- khong de luong chinh cua core route truc tiep vao business handler cu neu skill repo da ton tai

Neu mot thu muc hoac script van ton tai o root sau khi da co skill repo, no phai thuoc mot trong 2 nhom sau:

- shared runtime asset ma nhieu skill cung can
- transitional fallback co chu dich, co the xoa dan sau khi service/local_plugin skill on dinh

Khong duoc giu lai file tam, output test, scratch note, probe file, hay artifact debug trong root repo sau cleanup phase.

Ap dung cho hien trang repo nay:

- `browser_extension/` duoc xem la shared runtime asset cho desktop/browser bridge, khong phai rac tam
- `lab/experiments/` chi la noi chua scratch experiment; sau cleanup chi nen giu `README.md` hoac artifact co chu dich, khong giu `exp_*.py`, `hello.txt`, hay file probe tu phat sinh

## 12. Cleanup boundary rule cho artifact runtime va docs history

Khong duoc xep vao nhom `xoa ngay` chi vi trong ten co ve tam thoi hoac lich su. Truoc khi xoa, phai kiem tra ca 3 lop sau:

- code/runtime co tham chieu path hay khong
- docs/registry co link truc tiep den artifact hay khong
- artifact do co dang giu benchmark evidence, audit trail hay operational trace can doi chieu hay khong

Ap dung cho repo hien tai:

- `runs/` la artifact lich su, nhung van duoc benchmark docs tham chieu truc tiep; muon bo thi phai doi docs sang trang thai `archived/removed` truoc
- `runtime/tmp/` la scratch root cua runtime; duoc phep don noi dung theo chinh sach rotation, nhung khong xoa tho ca boundary folder khi core van con dung path nay
- `runtime/outputs/` la output root co chu dich cho runtime/observability; khong xem la rac de cleanup thu cong
- `docs/deferred/` la docs history co chu dich; neu muon loai bo thi phai cap nhat `docs/README.md` va `docs/DOCUMENTATION_REGISTRY.md` truoc

Rule thuc thi:

- `delete now`: chi danh cho probe file, scratch file, test output ro rang khong con tham chieu
- `keep as runtime asset`: danh cho shared runtime root va output root
- `keep as documented history`: danh cho benchmark evidence va deferred docs dang con duoc navigation/doc registry su dung
- `archive later`: danh cho artifact lon can giam kich thuoc repo, nhung phai co chinh sach archive ro rang truoc khi bo khoi workspace
