# Runbook

## CLI

```powershell
python main.py
```

## API

```powershell
python -m apps.api
```

## Runtime state

- Logs: `runtime/logs/`
- Outputs: `runtime/outputs/`
- State: `runtime/state/`
- Local knowledge: `runtime/data/knowledge/`
- External brain: `runtime/data/external_brain/`

## Model roles

- `gemma4:e2b` -> intent routing and lightweight responses
- `gemma4:e4b` -> reasoning and planning

## Knowledge endpoints

- `GET /knowledge/status`
- `GET /knowledge/search?query=...`

## Knowledge behavior

- Runtime uu tien retrieve tu `runtime/data/knowledge/`.
- `runtime/data/external_brain/` bo sung tri thuc thieu hut, tri thuc chuyen nganh, va long-term memory.
- `runtime/data/external_brain/graph_system/` luu ban do quan he he thong cho agent hieu topology va dependencies.
- Khong co co che auto xoa knowledge local khi bat external brain.

## Agent preflight

Truoc khi lam viec, agent phai nam ro [Agent Working Rules](d:/Autobot/Local Autonomous AI Ecosystem/docs/AGENT_WORKING_RULES.md).
Dung [Core Component Coverage](d:/Autobot/Local Autonomous AI Ecosystem/docs/CORE_COMPONENT_COVERAGE.md) de kiem tra xem mot phan core da duoc map vao runtime knowledge va graph system hay chua.
Dung [System Reality Map](d:/Autobot/Local Autonomous AI Ecosystem/docs/SYSTEM_REALITY_MAP.md) de xem nhanh thanh phan nao nam o dau, doc/ghi gi, va lien he voi phan nao.

Luu y: tai lieu trong `docs/` khong tu dong tro thanh runtime knowledge. Phan core quan trong cho agent phai duoc seed vao `runtime/data/knowledge/` hoac `runtime/data/external_brain/graph_system/` de retrievable thuc su.

- Check local knowledge truoc.
- Doc `graph_system/` neu task can hieu system topology, dependency, hoac impact chain.
- Mo rong bang external brain khi local khong du.
- Uu tien local neu co xung dot.
- Khong xem external brain la ban thay the cua local knowledge.
- Dung [Knowledge Routing Matrix](d:/Autobot/Local Autonomous AI Ecosystem/docs/KNOWLEDGE_ROUTING_MATRIX.md) de luu tri thuc vao dung ngan.
- Promote tri thuc quan trong, tai su dung lau dai vao external brain.
