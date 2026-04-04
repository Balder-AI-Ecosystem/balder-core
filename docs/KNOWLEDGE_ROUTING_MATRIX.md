# Knowledge Routing Matrix

## Muc tieu

Tai lieu nay tra loi cau hoi: "Thong tin nay phai di vao ngan nao?"

## Routing questions

1. Day la su that van hanh hien tai hay tri thuc mo rong de tai su dung lau dai?
2. Day la tai lieu goc, tai lieu da xu ly, ky nang dung ngay, hay ban do quan he?
3. Day la thong tin tam thoi theo session hay policy/reference on dinh?
4. Day co mo ta entity, dependency, luong, hay quyet dinh cua he thong khong?

## Matrix

- Runtime fact, constraint, quy tac dang co hieu luc ngay bay gio
  -> `runtime/data/knowledge/facts/`
- Tam ghi chu, gia thuyet, phat hien dang xac minh
  -> `runtime/data/knowledge/notes/`
- Architecture note, policy note, implementation reference da xac nhan
  -> `runtime/data/knowledge/references/`
- Quy trinh lap lai, checklist, thao tac van hanh, playbook
  -> `runtime/data/knowledge/workflows/`
- Quyet dinh theo phien, handoff, log tam thoi, trace thao tac
  -> `runtime/data/knowledge/sessions/`
- Khai niem da xu ly va co the tai su dung lau dai
  -> `runtime/data/external_brain/knowledge_base/concepts/`
- Ban tom tat tinh gon cua tri thuc da xac nhan
  -> `runtime/data/external_brain/knowledge_base/summaries/`
- Cap doi cau hoi-tra loi co the retrieve nhanh
  -> `runtime/data/external_brain/knowledge_base/qa_pairs/`
- Tai lieu goc chua xu ly: sach, paper, article, transcript
  -> `runtime/data/external_brain/raw_data/`
- Prompt, reasoning pattern, workflow tai su dung, ky nang agent
  -> `runtime/data/external_brain/skills_library/`
- Bai hoc lau dai tu thanh cong/that bai, memory theo thoi gian
  -> `runtime/data/external_brain/memory/`
- Entity canon cua he thong: agent, service, module, model, dataset, API
  -> `runtime/data/external_brain/graph_system/entities/`
- Quan he giua cac entity: depends_on, calls, writes_to, reads_from, owned_by, supersedes
  -> `runtime/data/external_brain/graph_system/relationships/`
- Ban do kien truc tong the, flow xu ly dau-cuoi, topo he thong
  -> `runtime/data/external_brain/graph_system/architecture_graph/`
- Ban do phu thuoc giua module, service, data store, model, pipeline
  -> `runtime/data/external_brain/graph_system/dependency_graph/`
- Lich su quyet dinh va tac dong cua quyet dinh len cac node he thong
  -> `runtime/data/external_brain/graph_system/decision_graph/`
- Benchmark, test case, hallu test, log danh gia
  -> `runtime/data/external_brain/evaluation/`
- Crawler, search result, tri thuc loc tu dong, auto-update job
  -> `runtime/data/external_brain/knowledge_expansion/`
- Chunk, metadata, keyword/semantic index artifact
  -> `runtime/data/external_brain/indexing/`

## Dual-write rules

- Mot quy tac van hanh moi cua runtime:
  ghi vao `knowledge/facts/` va neu co gia tri tong quat thi promote them vao `external_brain/knowledge_base/`.
- Mot workflow vua dung ngay trong project vua co the tai su dung ve sau:
  ghi vao `knowledge/workflows/` va `external_brain/skills_library/workflows/`.
- Mot architecture change anh huong moi quan he giua cac thanh phan:
  ghi reference vao `knowledge/references/` va cap nhat `external_brain/graph_system/`.

## Tie-break rules

- Khong chac giua `knowledge/references/` va `external_brain/knowledge_base/`:
  neu no project/runtime-specific thi vao local reference, neu no tong quat va tai su dung lau dai thi vao knowledge base.
- Khong chac giua `knowledge/notes/` va `external_brain/raw_data/`:
  ghi chu do agent tao ra trong qua trinh lam viec vao notes, tai lieu goc tu ben ngoai vao raw_data.
- Khong chac giua `references/` va `graph_system/`:
  van ban mo ta di vao references, con node-edge-flow-dependency di vao graph system.
