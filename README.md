# Autonomous AI Ecosystem
 
JARVIS is a local-first runtime for chat, action execution, web/office/desktop automation, self-modeling, and autonomy cycles.
 
## Main Entry Points
 
- CLI: `python -m apps.cli` (currently a stub during the runtime simplification phase)
- API: `python -m apps.api`
 
## Repository Structure
 
```text
apps/        entry points
ecosystem/   runtime and domain code
runtime/     state, logs, outputs, local data
config/      json config
docs/        architecture and runbook
scripts/     helper scripts
tests/       grouped test suites by boundary
```
 
## Skill Ecosystem
 
JARVIS core is extended by **17 specialized repositories** (16 skills and 1 MCP server) that interact through a standardized contract (`skill.yaml`). This modular design allows for independent evolution and deployment of capabilities.
 
### Communication Channels
- **skill-channel-telegram**: Telegram gateway for chat and voice notes.
- **skill-channel-zalo**: Zalo gateway for message and webhook handling.
 
### Office & Productivity
- **skill-google-workspace**: Integration with Gmail and Google Drive.
- **skill-office-mail**: Advanced mailbox triage and drafting.
- **skill-office-calendar**: Agenda management and meeting preparation.
- **skill-office-docs**: Document composition and summarization.
- **skill-office-reminder**: Creation and management of reminders.
 
### Browser & Web Automation
- **skill-web-browser**: Lightweight URL fetching and opening.
- **skill-web-research**: Web search preparation and content extraction.
- **skill-browser-session**: Interactive browser automation (click, type, etc.).
 
### Memory & Intelligence
- **skill-memory-recall**: Contextual retrieval from memory history.
- **skill-navigation-memory**: Persistence for destinations and preferred sites.
- **skill-voice-pipeline**: Speech-to-text and voice runtime processing.
- **skill-lab**: Runtime inspection and delegated tool execution.
- **skill_agent_workflow**: Adaptive business workflow management.
 
### Integration Layer
- **jarvis-mcp-server**: MCP bridge for external clients like VS Code and Claude.
 
## Current Routing Architecture
 
The routing has been cleaned up according to these principles:
 
- `ecosystem.domains.action_router.reducer.reduce_route` is the routing authority.
- `ecosystem.domains.action_router.surfaces.route_turn_surface` is a shim that collects signals and builds `TurnSurfaceDecision`.
- `RouteEnvelope` is the canonical contract for office/web/lab executors.
- `ecosystem.runtime.orchestrator` only dispatches based on decisions and does not re-route.
- No more cross-fallbacks like `office -> web` or `web -> office`.
- If a route requires execution but the handler is missing, the runtime returns `route_dispatch_failed`.
 
Related Documents:
 
- [docs/architecture/ARCHITECTURE.md](file:///d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/docs/architecture/ARCHITECTURE.md)
- [docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md](file:///d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md)
- [docs/architecture/JARVIS_ROUTE_ENVELOPE_CONTRACT_20260503.md](file:///d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/docs/architecture/JARVIS_ROUTE_ENVELOPE_CONTRACT_20260503.md)
 
## Test Layout
 
Tests are no longer located flat at the root `tests/`. They are grouped by boundary:
 
- `tests/architecture/`
- `tests/autonomy/`
- `tests/benchmarks/`
- `tests/browser_agent/`
- `tests/connectors/`
- `tests/desktop_control/`
- `tests/governance/`
- `tests/intelligence/`
- `tests/kernel/`
- `tests/memory/`
- `tests/office/`
- `tests/observability/`
- `tests/research/`
- `tests/routing/`
- `tests/runtime/`
- `tests/skills/`
- `tests/system/`
 
Remaining at root `tests/`:
 
- `tests/conftest.py`
- `tests/README.md`
 
## Test Gates
 
### 1. Quick gate
 
Checks structure, collection, and import policy:
 
```powershell
python scripts/run_architecture_gate.py --collect-only
```
 
### 2. Route gate
 
Used when modifying the router, route contracts, or office/web dispatch:
 
```powershell
python scripts/run_workflow_gate.py
```
 
Expanded:
 
```powershell
python scripts/run_workflow_gate.py --full
```
 
By default, the small gate focuses on routing contracts/core + autonomy. `--full` adds `tests/routing/runtime/`, `tests/runtime/`, and `tests/governance/`.
 
Current Status:
 
```text
152 passed
```
 
### 3. Runtime gate
 
Used when modifying the API, orchestrator, task lifecycle, or lab/runtime ops:
 
```powershell
python -m pytest tests/runtime -q
```
 
### 4. Browser/Desktop gate
 
Used when modifying the browser agent, extension, GUI broker, or desktop control:
 
```powershell
python -m pytest tests/browser_agent tests/desktop_control -q
```
 
### 5. Office/Connector gate
 
Used when modifying Google Workspace, office assistant, or office bridge:
 
```powershell
python -m pytest tests/office tests/connectors -q
```
 
### 6. Memory/Kernel gate
 
Used when modifying RAG, navigation, context, or kernel stage/control:
 
```powershell
python -m pytest tests/memory tests/kernel -q
```
 
### Surface gate
 
Used when a small combined gate is needed for office, connectors, browser/desktop, memory, and skills:
 
```powershell
python scripts/run_surface_gate.py
```
 
Expanded:
 
```powershell
python scripts/run_surface_gate.py --full
```
 
By default, the small gate skips `tests/connectors/` as this boundary currently requires a separate migration.
 
### 7. Heavy gate
 
Run only when benchmark/readiness/soak testing is needed:
 
```powershell
python -m pytest tests/benchmarks tests/system -q
```
 
## Project Status & Contributing
 
This ecosystem is an open-source initiative under the **MIT License**. While the core kernel and routing architecture are robust, several modules are currently in a **stub** or **migration** state as we transition to a more unified standard.
 
**We actively encourage contributions to the following incomplete areas:**
 
- **CLI Interface (`apps/cli.py`):** Currently a stub; needs a full interactive implementation.
- **Connectors Migration:** The legacy connector logic is being migrated to the new domain-based structure.
- **Voice & Hardware Domains:** Architectural placeholders exist, but full implementation is pending.
- **MCP Standardization:** Transitioning all skills to the Model Context Protocol (MCP) and standard tool schemas.
 
If you are interested in improving these modules or adding new capabilities, feel free to submit a Pull Request or open an Issue.
 
## Working Rules
 
Read first:
 
- [WORKING_RULES.md](file:///d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/WORKING_RULES.md)
- [tests/README.md](file:///d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/tests/README.md)
 
Important Principles:
 
- Use the graph/scope resolver before reading broadly.
- Routing refactors must keep `reduce_route()` as the routing authority.
- New tests must be placed in the correct boundary folder; do not add `test_*.py` files to root `tests/` without a very clear reason.
