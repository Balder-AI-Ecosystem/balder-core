# External Brain Product Mapping

Nguon tham chieu:

- [External Brain Knowledge Library Structure](d:/Autobot/Local Autonomous AI Ecosystem/docs/updates/External%20Brain%20Knowledge%20Library%20Structure.md)
- [Agent Working Rules](d:/Autobot/Local Autonomous AI Ecosystem/docs/AGENT_WORKING_RULES.md)
- [Core Component Coverage](d:/Autobot/Local Autonomous AI Ecosystem/docs/CORE_COMPONENT_COVERAGE.md)
- [System Reality Map](d:/Autobot/Local Autonomous AI Ecosystem/docs/SYSTEM_REALITY_MAP.md)

## Mapping vao he thong

Tai lieu goc mo ta `external_brain/` nhu bo nho thuc cua he thong. Trong product runtime, no duoc dung nhu tang bo sung cho he local-first, khong phai thay the toan bo knowledge local.

```text
runtime/data/knowledge/
  facts/
  notes/
  references/
  workflows/
  sessions/
```

```text
runtime/data/external_brain/
  core_knowledge/
  engineering/
  projects/
  knowledge_base/
  raw_data/
  skills_library/
  memory/
  graph_system/
  evaluation/
  knowledge_expansion/
  indexing/
  configs/
```

## Runtime connection

- `ecosystem/config/settings.py`
  Tach `knowledge_dir` local khoi `external_brain_dir`.
- `ecosystem/memory/library.py`
  Tao 2 library rieng: local knowledge va external brain.
- `ecosystem/memory/knowledge.py`
  Merge `LocalKnowledgeLibrary` va `ExternalBrainLibrary` khi retrieve.
- `ecosystem/runtime/orchestrator.py`
  Khi intent can knowledge, context duoc nap tu local truoc, sau do bo sung bang external brain.
- `apps/api.py`
  Mo them product endpoints:
  - `/knowledge/status`
  - `/knowledge/search`

## Product rules

- `runtime/data/knowledge/` la knowledge root local cua runtime.
- `runtime/data/external_brain/` la tang bo sung tri thuc thieu hut, tri thuc chuyen nganh, va bo nho dai han.
- `runtime/data/external_brain/graph_system/` la ban do quan he cua he thong de agent hieu entity, dependency, workflow flow, va decision lineage.
- Khi score ngang nhau, hit tu local duoc uu tien hon external brain.
- `knowledge_base/` va `skills_library/` duoc uu tien cao nhat khi retrieve.
- `graph_system/architecture_graph` va `graph_system/dependency_graph` duoc uu tien cao khi task can hieu cau truc he thong.
- `raw_data/` van duoc searchable nhung co trong so thap hon.
- Markdown metadata nhu `Tags`, `Source`, `Date`, `Summary` duoc tinh bonus khi rank.
- Runtime khong auto xoa knowledge local de chuyen sang external brain.

## Agent laws before work

- Truoc khi plan, research, hoac execute, agent phai doc va tuan thu [Agent Working Rules](d:/Autobot/Local Autonomous AI Ecosystem/docs/AGENT_WORKING_RULES.md).
- Dung [Core Component Coverage](d:/Autobot/Local Autonomous AI Ecosystem/docs/CORE_COMPONENT_COVERAGE.md) de xac nhan cac phan runtime core da duoc seed vao knowledge roots.
- Dung [System Reality Map](d:/Autobot/Local Autonomous AI Ecosystem/docs/SYSTEM_REALITY_MAP.md) khi can biet mot phan nam o dau, doc/ghi gi, va quan he voi phan khac nhu the nao.
- Local knowledge la truth gan nhat voi runtime hien tai.
- External brain la lop bo sung va long-term memory, khong phai ban thay the.
- Graph system la lop mo ta quan he cua he thong, rat quan trong cho agent hieu duoc kien truc va tac dong thay doi.
- Neu local va external mau thuan, local thang cho runtime/project-specific decisions.
- `raw_data/` khong duoc override `knowledge_base/`, `skills_library/`, `references/`, hoac `workflows/` neu chua duoc xac nhan.
- Khi khong chac tri thuc moi nen di vao dau, agent phai dung [Knowledge Routing Matrix](d:/Autobot/Local Autonomous AI Ecosystem/docs/KNOWLEDGE_ROUTING_MATRIX.md).
- Ket qua quan trong va co gia tri nang cap he thong sau nay phai duoc promote vao external brain o dung zone.

## Chu ky van hanh de nghi

1. Luu tri thuc van hanh truc tiep vao `runtime/data/knowledge/`.
2. Nap tri thuc bo sung, tri thuc rong hoac tri thuc chuyen nganh vao `external_brain/`.
3. Chuan hoa tri thuc da xu ly vao `knowledge_base/` hoac `skills_library/`.
4. Dung API `GET /knowledge/search` de kiem tra retrievability cua ca 2 tang.
5. Khi chat/plan, orchestrator se retrieve local truoc va mo rong bang external brain khi can.
