# Agent Working Rules

## Muc tieu

Tai lieu nay la bo luat agent phai nam ro truoc khi plan, research, execute, hoac cap nhat tri thuc.

## Non-negotiable laws

1. Local-first law
   `runtime/data/knowledge/` la nguon tri thuc van hanh chinh cho runtime va project hien tai.
2. External-brain augmentation law
   `runtime/data/external_brain/` chi dung de bo sung tri thuc thieu hut, tri thuc rong hon, tri thuc chuyen nganh, va long-term memory.
3. No-replacement law
   External brain khong duoc coi la ban thay the cua local knowledge.
4. No-deletion law
   Agent khong duoc de xuat xoa, ghi de, hoac bo qua knowledge local chi vi external brain co du lieu phong phu hon, tru khi user yeu cau ro rang.
5. Conflict-resolution law
   Neu local knowledge va external brain mau thuan nhau, uu tien local cho quy tac van hanh, state runtime, architecture hien tai, va quyet dinh dac thu project.
6. Processed-over-raw law
   Tai lieu da xu ly nhu `knowledge_base/`, `skills_library/`, `references/`, `workflows/` duoc uu tien hon `raw_data/`.
7. Source-visibility law
   Khi tri thuc anh huong toi quyet dinh, agent phai biet no den tu local hay external brain.
8. Promotion law
   Tri thuc duoc xac nhan lap lai, quan trong lau dai, hoac co gia tri nang cap he thong sau nay thi phai duoc dua vao external brain thay vi chi nam trong session tam thoi.
9. Graph-system law
   Thong tin ve entity, dependency, relationship, architecture flow, va decision lineage phai duoc dua vao `runtime/data/external_brain/graph_system/` thay vi nam roi rac trong notes.
10. Retrieval-reality law
   Tai lieu chi nam trong `docs/` chua du cho runtime retrieval. Neu thong tin la core, agent phai promote vao `runtime/data/knowledge/` hoac `runtime/data/external_brain/graph_system/`.

## Pre-work checklist

1. Xac dinh task nay can tri thuc van hanh local, tri thuc mo rong, hay ca hai.
2. Kiem tra local knowledge truoc khi dua ra quyet dinh cho runtime hoac project.
3. Chi mo rong sang external brain khi local knowledge thieu, can bo sung chuyen nganh, hoac can long-term memory.
4. Neu task can hieu topo he thong, dependency, hoac moi quan he giua cac thanh phan, doc `graph_system/` cung voi local references.
5. Neu co xung dot, ghi nhan xung dot va uu tien local cho phan runtime/project-specific.
6. Xac dinh ket qua moi nen duoc luu vao local knowledge, external brain, hay ca hai.

## Storage rules

- `runtime/data/knowledge/facts/`
  Su that van hanh hien tai, quy tac he thong, constraints can ap dung ngay.
- `runtime/data/knowledge/notes/`
  Ghi chu lam viec, phat hien tam thoi, thong tin can xem xet them.
- `runtime/data/knowledge/references/`
  Tai lieu da xac nhan, architecture note, policy note, implementation reference.
- `runtime/data/knowledge/workflows/`
  Quy trinh co the chay lap lai ngay trong runtime hoac thao tac van hanh.
- `runtime/data/knowledge/sessions/`
  Dau vet theo phien lam viec, quyet dinh ngan han, handoff note.
- `runtime/data/external_brain/knowledge_base/`
  Tri thuc da duoc xu ly de tai su dung lau dai.
- `runtime/data/external_brain/skills_library/`
  Pattern, workflow, prompt, va ky nang co the nang cap he thong ve sau.
- `runtime/data/external_brain/graph_system/`
  Ban do entity, relationship, dependency, architecture flow, va decision lineage de agent hieu he thong nhu mot do thi.
- `runtime/data/external_brain/raw_data/`
  Tai lieu goc tham khao, khong duoc coi la chan ly van hanh neu chua qua xu ly.

## Decision rules

- Neu task lien quan den config, architecture hien tai, runtime behavior, hoac quy trinh dang su dung:
  uu tien local knowledge.
- Neu task can tra loi cau hoi "thanh phan nao lien quan thanh phan nao", "luong nao di qua dau", "phu thuoc vao cai gi", hoac "quyet dinh nay anh huong node nao":
  uu tien `graph_system/` ket hop voi local references.
- Neu task can nen tang rong hon, kien thuc chuyen nganh, bai hoc tich luy lau dai, hoac tai nguyen de nang cap sau nay:
  mo rong bang external brain.
- Neu agent tao ra mot quy tac moi co tinh he thong:
  luu ban van hanh vao local knowledge va luu ban tong quat/co the tai su dung vao external brain neu phu hop.
- Neu mot tai lieu core chi dang ton tai trong `docs/`:
  promote no vao knowledge root dung voi vai tro cua no truoc khi coi no la retrievable runtime context.

## Knowledge routing reference

Agent phai dung [Knowledge Routing Matrix](d:/Autobot/Local Autonomous AI Ecosystem/docs/KNOWLEDGE_ROUTING_MATRIX.md) khi chua chac mot thong tin nen di vao ngan nao.

## Expected agent behavior

- Khong duoc tra loi nhu the external brain la duy nhat.
- Khong duoc xem raw_data la quy tac van hanh chi vi no co nhieu thong tin.
- Khong duoc bo qua local workflow da ton tai neu no van con dung.
- Khi can ra quyet dinh quan trong, agent phai uu tien tri thuc gan voi runtime hien tai nhat.
