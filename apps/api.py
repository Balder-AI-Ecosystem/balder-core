import asyncio
import hashlib
import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from ecosystem.channels import ChannelGatewayModule
from ecosystem.evals import (
    AutonomyOutcomeGradeRunner,
    CapabilityMatrixRunner,
    DesktopControlFlowRunner,
    OfficeFlowRegressionRunner,
    ProductReadinessRunner,
    SoftwareInteractionBenchmarkRunner,
    SoakProveOutRunner,
    SoakRunner,
    TranscriptGradeRunner,
)
from ecosystem.control_plane import ControlPlaneModule
from ecosystem.connectors import ConnectorsModule
from ecosystem.evolution import ResearchSelfEvolutionModule
from ecosystem.execution import BrowserAutomationModule, ToolActionManager, ToolActionRequest
from ecosystem.governance import PromotionGate
from ecosystem.graph import GraphRuntimeMonitor
from ecosystem.graph.repo_view import RepoGraphView
from ecosystem.config import get_settings
from ecosystem.memory.history import ChatHistory, chat_history_path
from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.observability.events import read_recent_events
from ecosystem.office import OfficeAssistantModule
from ecosystem.runtime.guardian import RuntimeWatchdog
from ecosystem.runtime.ops_reporter import RuntimeOpsReporter
from ecosystem.runtime.orchestrator import get_autonomy_controller, get_scheduler, run_turn
from ecosystem.runtime.preflight import RuntimePreflightManager
from ecosystem.runtime.autonomy_lifecycle import VerificationCheck
from ecosystem.runtime.task_lifecycle import AutonomyTaskQueue
from ecosystem.runtime.workflow_engine import AutonomyWorkflowEngine
from ecosystem.registry import ToolAdapterRegistry
from ecosystem.voice import VoicePipelineModule

app = FastAPI(title="Autonomous AI Ecosystem API", version="1.0.0")

capability_runner = CapabilityMatrixRunner()
soak_runner = SoakRunner()
soak_proveout_runner = SoakProveOutRunner()
transcript_runner = TranscriptGradeRunner()
autonomy_outcome_runner = AutonomyOutcomeGradeRunner()
product_readiness_runner = ProductReadinessRunner()
office_flow_regression_runner = OfficeFlowRegressionRunner()
desktop_control_flow_runner = DesktopControlFlowRunner()
software_interaction_runner = SoftwareInteractionBenchmarkRunner()
promotion_gate = PromotionGate()
autonomy_controller = get_autonomy_controller()
autonomy_task_queue = AutonomyTaskQueue()
autonomy_workflow_engine = AutonomyWorkflowEngine(task_queue=autonomy_task_queue)
browser_automation_module = BrowserAutomationModule()
connectors_module = ConnectorsModule()
office_assistant_module = OfficeAssistantModule(connectors_module=connectors_module)
research_self_evolution_module = ResearchSelfEvolutionModule()
control_plane_module = ControlPlaneModule()
voice_pipeline_module = VoicePipelineModule()
channel_gateway_module = ChannelGatewayModule(voice_pipeline=voice_pipeline_module)
tool_adapter_registry = ToolAdapterRegistry(connectors_module=connectors_module)
tool_action_manager = ToolActionManager(
    browser_automation_module=browser_automation_module,
    connectors_module=connectors_module,
)
google_workspace_connectors = connectors_module.google_workspace
preflight_manager = RuntimePreflightManager()
ops_reporter = RuntimeOpsReporter()
runtime_watchdog = RuntimeWatchdog(
    scheduler=get_scheduler(),
    autonomy_controller=autonomy_controller,
    preflight_manager=preflight_manager,
)
graph_runtime_monitor = GraphRuntimeMonitor()
DASHBOARD_HTML_PATH = Path(__file__).resolve().parent / "static" / "dashboard" / "index.html"
REPO_GRAPH_HTML_PATH = Path(__file__).resolve().parent / "static" / "repo_graph" / "index.html"
repo_graph_view = RepoGraphView()

@app.on_event("startup")
async def startup_event():
    import asyncio
    scheduler = get_scheduler()
    autonomy_controller.recover_if_needed()
    asyncio.create_task(scheduler.start_heartbeat())
    asyncio.create_task(runtime_watchdog.start())


class AutonomyRunRequest(BaseModel):
    goals: list[str] | None = None
    allow_promotion: bool = True


class AutonomyTaskRequest(BaseModel):
    goal: str
    owner_agent: str = "api"
    run_id: str | None = None
    trace_id: str | None = None
    risk_class: str = "local_write"
    allowed_paths: list[str] | None = None
    denied_paths: list[str] | None = None
    input_artifacts: dict[str, str] | None = None
    rollback_tier: str = "none"
    rollback_plan: str | None = None
    replay_policy: str = "skip"
    idempotency_key: str | None = None


class AutonomyWorkflowStepRequest(BaseModel):
    step_id: str | None = None
    goal: str | None = None
    title: str | None = None
    owner_agent: str | None = None
    depends_on: list[str] | None = None
    risk_class: str = "local_write"
    allowed_paths: list[str] | None = None
    denied_paths: list[str] | None = None
    input_artifacts: dict[str, str] | None = None
    rollback_tier: str = "none"
    rollback_plan: str | None = None
    replay_policy: str = "skip"
    idempotency_key: str | None = None


class AutonomyWorkflowRequest(BaseModel):
    goal: str
    owner_agent: str = "api"
    run_id: str | None = None
    trace_id: str | None = None
    workflow_id: str | None = None
    steps: list[AutonomyWorkflowStepRequest]


class AutonomyWorkflowStepStartRequest(BaseModel):
    step_id: str | None = None
    detail: str | None = None


class AutonomyTaskTransitionRequest(BaseModel):
    status: str
    detail: str | None = None


class VerificationCheckRequest(BaseModel):
    name: str
    status: str
    detail: str = ""
    path: str | None = None


class AutonomyTaskCompleteRequest(BaseModel):
    verification_checks: list[VerificationCheckRequest]
    output_artifacts: dict[str, str] | None = None


class AutonomyTaskFailRequest(BaseModel):
    message: str
    error: str | None = None


class AutonomyWorkflowStepTransitionRequest(BaseModel):
    status: str
    detail: str | None = None


class AutonomyWorkflowStepCompleteRequest(BaseModel):
    verification_checks: list[VerificationCheckRequest]
    output_artifacts: dict[str, str] | None = None


class AutonomyWorkflowStepFailRequest(BaseModel):
    message: str
    error: str | None = None


class SoakRunRequest(BaseModel):
    probe_count: int | None = None
    interval_seconds: float | None = None


class SoakProveOutRequest(BaseModel):
    required_campaigns: int | None = None
    required_hours: float | None = None
    freshness_hours: int | None = None
    max_non_pass_campaigns: int | None = None
    max_gap_hours: float | None = None


class ProductReadinessRequest(BaseModel):
    target_mode: str = "prod"


class ToolActionRequestModel(BaseModel):
    adapter_name: str
    action: str
    target: str | None = None
    parameters: dict[str, Any] | None = None
    dry_run: bool = False
    confirmed: bool = False
    confirmation_token: str | None = None
    timeout_seconds: int | None = None


class GoogleWorkspaceOAuthStartRequest(BaseModel):
    redirect_uri: str | None = None


class GoogleWorkspaceOAuthExchangeRequest(BaseModel):
    code: str
    state: str
    redirect_uri: str | None = None
    timeout_seconds: int | None = None


class OfficeEmailTriageRequest(BaseModel):
    query: str | None = None
    max_results: int | None = None
    timeout_seconds: int | None = None


class OfficeDriveSummaryRequest(BaseModel):
    query: str | None = None
    page_size: int | None = None
    modified_within_days: int | None = None
    timeout_seconds: int | None = None


class OfficeEmailStatsRequest(BaseModel):
    query: str | None = None
    max_results: int | None = None
    timeout_seconds: int | None = None


class OfficeCalendarAgendaRequest(BaseModel):
    calendar_id: str | None = None
    days_ahead: int | None = None
    max_results: int | None = None
    query: str | None = None
    timeout_seconds: int | None = None


class OfficeMeetingPrepRequest(BaseModel):
    event_id: str | None = None
    calendar_id: str | None = None
    days_ahead: int | None = None
    email_query: str | None = None
    email_max_results: int | None = None
    drive_query: str | None = None
    drive_page_size: int | None = None
    timeout_seconds: int | None = None


class OfficeSendTestEmailRequest(BaseModel):
    recipient: str | None = None
    subject: str | None = None
    body_text: str | None = None
    timeout_seconds: int | None = None


class OfficeDraftReplyRequest(BaseModel):
    message_id: str
    instruction: str | None = None
    tone: str | None = None
    include_signature: bool | None = None
    signature_text: str | None = None
    timeout_seconds: int | None = None


class OfficeSendEmailRequest(BaseModel):
    recipient: str
    subject: str
    body_text: str
    cc: list[str] | None = None
    bcc: list[str] | None = None
    thread_id: str | None = None
    confirmed: bool | None = None
    timeout_seconds: int | None = None


class OfficeDailyBriefRequest(BaseModel):
    email_query: str | None = None
    email_max_results: int | None = None
    drive_query: str | None = None
    drive_page_size: int | None = None
    drive_modified_within_days: int | None = None
    calendar_id: str | None = None
    calendar_days_ahead: int | None = None
    calendar_max_results: int | None = None
    timeout_seconds: int | None = None


class BrowserExtensionSessionRequest(BaseModel):
    session_id: str
    browser_name: str | None = None
    extension_version: str | None = None
    tab_id: int | None = None
    window_id: int | None = None
    url: str
    title: str | None = None
    visible_text: str | None = None
    elements: list[dict[str, Any]] | None = None
    page_language: str | None = None
    selection_text: str | None = None
    user_agent: str | None = None


class BrowserExtensionCommandCompletionRequest(BaseModel):
    session_id: str | None = None
    status: str
    detail: str | None = None
    evidence: dict[str, Any] | None = None


class KnowledgeHitResponse(BaseModel):
    path: str
    zone: str
    source: str
    score: float


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class ChatHistoryItemResponse(BaseModel):
    role: str
    content: str


def _chat_history(session_id: str | None = None) -> ChatHistory:
    settings = get_settings()
    return ChatHistory(chat_history_path(settings.state_dir, session_id))


def _read_json_file(path: Path) -> dict:
    if not path.exists():
        return {}
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _runtime_build_snapshot() -> dict[str, Any]:
    settings = get_settings()
    build_inputs = [
        ("apps/api.py", settings.root_dir / "apps" / "api.py"),
        ("ecosystem/runtime/orchestrator.py", settings.root_dir / "ecosystem" / "runtime" / "orchestrator.py"),
        ("ecosystem/execution/software_tools.py", settings.root_dir / "ecosystem" / "execution" / "software_tools.py"),
        ("ecosystem/memory/navigation.py", settings.root_dir / "ecosystem" / "memory" / "navigation.py"),
    ]
    digest = hashlib.sha1()
    source_files: list[dict[str, Any]] = []
    for relative_path, path in build_inputs:
        try:
            stat = path.stat()
        except OSError:
            continue
        digest.update(f"{relative_path}:{stat.st_size}:{stat.st_mtime_ns}".encode("utf-8"))
        source_files.append(
            {
                "path": relative_path,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            }
        )
    build_id = f"runtime-{digest.hexdigest()[:12]}" if source_files else "runtime-unknown"
    return {
        "build_id": build_id,
        "source_files": source_files,
    }


LOADED_RUNTIME_BUILD = _runtime_build_snapshot()


def _changed_build_files(loaded: dict[str, Any], current: dict[str, Any]) -> list[str]:
    loaded_files = {
        str(item.get("path")): (item.get("size_bytes"), item.get("modified_at"))
        for item in list(loaded.get("source_files") or [])
    }
    current_files = {
        str(item.get("path")): (item.get("size_bytes"), item.get("modified_at"))
        for item in list(current.get("source_files") or [])
    }
    changed_paths = [
        path
        for path in sorted(set(loaded_files) | set(current_files))
        if loaded_files.get(path) != current_files.get(path)
    ]
    return changed_paths


def _runtime_service_snapshot() -> dict[str, Any]:
    settings = get_settings()
    payload = _read_json_file(settings.state_dir / "runtime_service_status.json")
    payload["path"] = str(settings.state_dir / "runtime_service_status.json")
    return payload


def _vision_observer_snapshot() -> dict[str, Any]:
    settings = get_settings()
    payload = _read_json_file(settings.state_dir / "vision_model_runtime.json")
    payload["path"] = str(settings.state_dir / "vision_model_runtime.json")
    return payload


def _gui_window_probe(*, timeout_seconds: int = 5, broker_snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    adapter = tool_action_manager.adapters.get("gui")
    if adapter is None:
        return {
            "updated_at": _utc_now(),
            "status": "missing",
            "detail": "GUI adapter is not configured.",
            "window_count": 0,
            "items": [],
            "desktop_session_attached": False,
        }
    if hasattr(adapter, "broker_client"):
        snapshot = broker_snapshot or browser_automation_module.gui_broker_snapshot()
        if bool(snapshot.get("available")):
            result = adapter.broker_client.submit(
                {"action": "list_windows", "parameters": {}, "timeout_seconds": timeout_seconds},
                timeout_seconds=timeout_seconds + 5,
            )
            evidence = dict(result.get("evidence") or {})
            window_count = int(evidence.get("window_count") or 0)
            return {
                "updated_at": str(result.get("updated_at") or _utc_now()),
                "status": str(result.get("status") or "failed"),
                "detail": str(result.get("detail") or ""),
                "window_count": window_count,
                "items": list(evidence.get("items") or [])[:5],
                "desktop_session_attached": window_count > 0,
            }
    result = adapter.execute(
        ToolActionRequest(
            adapter_name="gui",
            action="list_windows",
            policy_approved=True,
            timeout_seconds=timeout_seconds,
        )
    )
    evidence = dict(result.get("evidence") or {})
    window_count = int(evidence.get("window_count") or 0)
    return {
        "updated_at": _utc_now(),
        "status": str(result.get("status") or "failed"),
        "detail": str(result.get("detail") or ""),
        "window_count": window_count,
        "items": list(evidence.get("items") or [])[:5],
        "desktop_session_attached": window_count > 0,
    }


def _runtime_debug_payload(*, include_window_probe: bool) -> dict[str, Any]:
    loaded_build = dict(LOADED_RUNTIME_BUILD)
    current_build = _runtime_build_snapshot()
    runtime_service = _runtime_service_snapshot()
    browser_automation = browser_automation_module.runtime_snapshot()
    connectors = connectors_module.runtime_snapshot()
    research_self_evolution = research_self_evolution_module.runtime_snapshot()
    control_plane = control_plane_module.runtime_snapshot()
    broker = dict(browser_automation.get("gui_broker") or {})
    browser_extension = dict(browser_automation.get("browser_extension") or {})
    browser_debug = dict(browser_automation.get("browser_debug") or {})
    session_name = str(broker.get("session_name") or "").strip() or None
    gui_summary = {
        "updated_at": broker.get("updated_at"),
        "status": broker.get("status"),
        "available": bool(broker.get("available")),
        "detail": broker.get("detail"),
        "pid": broker.get("pid"),
        "session_name": session_name,
        "session_id": broker.get("session_id"),
        "active_console_session_id": broker.get("active_console_session_id"),
        "attached_to_active_session": broker.get("attached_to_active_session"),
        "requests_pending": broker.get("requests_pending"),
        "path": broker.get("path"),
        "desktop_session_attached": bool(broker.get("attached_to_active_session")) and bool(broker.get("available")),
    }
    payload = {
        "status": "ok",
        "generated_at": _utc_now(),
        "api": {
            "pid": os.getpid(),
            "build_id": loaded_build.get("build_id"),
            "source_build_id": current_build.get("build_id"),
            "source_build_matches_loaded": loaded_build.get("build_id") == current_build.get("build_id"),
        },
        "build": {
            "loaded": loaded_build,
            "current_source": current_build,
            "changed_files": _changed_build_files(loaded_build, current_build),
        },
        "runtime_service": runtime_service,
        "browser_automation": browser_automation,
        "connectors": connectors,
        "research_self_evolution": research_self_evolution,
        "control_plane": control_plane,
        "gui_broker": gui_summary,
        "browser_extension": browser_extension,
        "browser_debug": browser_debug,
        "vision_observer": _vision_observer_snapshot(),
    }
    if include_window_probe:
        window_probe = _gui_window_probe(broker_snapshot=broker)
        gui_summary["window_probe_window_count"] = int(window_probe.get("window_count") or 0)
        gui_summary["window_probe_attached"] = bool(window_probe["desktop_session_attached"])
        payload["gui_window_probe"] = window_probe
    return payload


def _health_payload() -> dict[str, Any]:
    payload = _runtime_debug_payload(include_window_probe=False)
    return {
        "status": "ok",
        "service": "runtime_api",
        "build_id": payload["api"]["build_id"],
        "api_pid": payload["api"]["pid"],
        "runtime_service": {
            "status": payload["runtime_service"].get("status"),
            "supervisor_pid": payload["runtime_service"].get("supervisor_pid"),
            "port": payload["runtime_service"].get("port"),
            "updated_at": payload["runtime_service"].get("updated_at"),
        },
        "gui_broker": {
            "status": payload["gui_broker"].get("status"),
            "available": payload["gui_broker"].get("available"),
            "pid": payload["gui_broker"].get("pid"),
            "session_name": payload["gui_broker"].get("session_name"),
            "desktop_session_attached": payload["gui_broker"].get("desktop_session_attached"),
            "updated_at": payload["gui_broker"].get("updated_at"),
        },
        "browser_extension": {
            "status": payload["browser_extension"].get("status"),
            "available": payload["browser_extension"].get("available"),
            "updated_at": payload["browser_extension"].get("updated_at"),
        },
    }


def _dashboard_lab_payload() -> dict:
    settings = get_settings()
    preflight = preflight_manager.run()
    watchdog = runtime_watchdog.snapshot()
    reports = ops_reporter.snapshot()
    canary = promotion_gate.snapshot_canary()
    autonomy = autonomy_controller.snapshot()
    lifecycle = _read_json_file(settings.state_dir / "latest_autonomy_lifecycle.json")
    product_readiness = product_readiness_runner.snapshot()
    trace_snapshot = graph_runtime_monitor.snapshot()
    lab_runtime = _read_json_file(settings.state_dir / "lab_runtime.json")
    recent_traces = []
    for item in trace_snapshot.get("recent_traces", [])[:5]:
        recent_traces.append(
            {
                "trace_id": item.get("trace_id"),
                "flow_id": item.get("flow_id"),
                "flow_label": item.get("flow_label"),
                "status": item.get("status"),
                "updated_at": item.get("updated_at"),
                "last_message": item.get("last_message"),
                "root_cause": item.get("root_cause"),
            }
        )
    return {
        "generated_at": preflight.get("updated_at"),
        "preflight": preflight,
        "watchdog": watchdog,
        "reports": reports,
        "canary": canary,
        "autonomy": autonomy,
        "autonomy_lifecycle": lifecycle,
        "product_readiness": product_readiness,
        "lab_runtime": lab_runtime,
        "traces": {
            "active_trace_id": trace_snapshot.get("active_trace_id"),
            "recent": recent_traces,
        },
        "events": read_recent_events(limit=24),
    }


@app.get("/health")
async def health() -> dict:
    return _health_payload()


@app.get("/dashboard", response_class=HTMLResponse)
@app.get("/dashboard/", response_class=HTMLResponse)
@app.get("/dashboard/index.html", response_class=HTMLResponse)
async def dashboard() -> FileResponse:
    if not DASHBOARD_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="Dashboard UI is not available.")
    return FileResponse(DASHBOARD_HTML_PATH)


@app.get("/dashboard/api/lab")
async def dashboard_lab() -> dict:
    return _dashboard_lab_payload()


@app.get("/repo-graph", response_class=HTMLResponse)
@app.get("/repo-graph/", response_class=HTMLResponse)
@app.get("/repo-graph/index.html", response_class=HTMLResponse)
async def repo_graph() -> FileResponse:
    if not REPO_GRAPH_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="Repo graph UI is not available.")
    return FileResponse(REPO_GRAPH_HTML_PATH)


@app.get("/repo-graph/data")
async def repo_graph_data() -> dict:
    return await asyncio.to_thread(repo_graph_view.build_payload)


@app.get("/traces/live")
async def traces_live() -> dict:
    return graph_runtime_monitor.snapshot()


@app.post("/traces/replay")
async def traces_replay(trace_id: str | None = None) -> dict:
    return graph_runtime_monitor.replay_last_failed_trace(trace_id=trace_id)


@app.post("/traces/compare")
async def traces_compare(before_trace_id: str | None = None, after_trace_id: str | None = None) -> dict:
    return graph_runtime_monitor.compare_traces(
        before_trace_id=before_trace_id,
        after_trace_id=after_trace_id,
    )


@app.get("/autonomy/status")
async def autonomy_status() -> dict:
    return autonomy_controller.snapshot()


@app.get("/autonomy/lifecycle")
async def autonomy_lifecycle() -> dict:
    settings = get_settings()
    return _read_json_file(settings.state_dir / "latest_autonomy_lifecycle.json")


@app.get("/autonomy/tasks")
async def autonomy_tasks() -> dict:
    return {"items": [asdict(item) for item in autonomy_task_queue.list_records()]}


@app.get("/autonomy/workflows")
async def autonomy_workflows() -> dict:
    return {"items": [asdict(item) for item in autonomy_workflow_engine.list_records()]}


@app.get("/autonomy/workflows/{workflow_id}")
async def autonomy_workflow_detail(workflow_id: str) -> dict:
    record = autonomy_workflow_engine.get_workflow(workflow_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Workflow not found: {workflow_id}")
    return {"item": asdict(record)}


@app.post("/autonomy/tasks")
async def autonomy_tasks_enqueue(payload: AutonomyTaskRequest) -> dict:
    try:
        record = autonomy_task_queue.enqueue(
            goal=payload.goal,
            owner_agent=payload.owner_agent,
            run_id=payload.run_id,
            trace_id=payload.trace_id,
            risk_class=payload.risk_class,
            allowed_paths=payload.allowed_paths,
            denied_paths=payload.denied_paths,
            input_artifacts=payload.input_artifacts,
            rollback_tier=payload.rollback_tier,
            rollback_plan=payload.rollback_plan,
            replay_policy=payload.replay_policy,
            idempotency_key=payload.idempotency_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/workflows")
async def autonomy_workflows_create(payload: AutonomyWorkflowRequest) -> dict:
    try:
        record = autonomy_workflow_engine.create_workflow(
            goal=payload.goal,
            owner_agent=payload.owner_agent,
            run_id=payload.run_id,
            trace_id=payload.trace_id,
            workflow_id=payload.workflow_id,
            steps=[
                {
                    "step_id": item.step_id,
                    "goal": item.goal,
                    "title": item.title,
                    "owner_agent": item.owner_agent,
                    "depends_on": item.depends_on,
                    "risk_class": item.risk_class,
                    "allowed_paths": item.allowed_paths,
                    "denied_paths": item.denied_paths,
                    "input_artifacts": item.input_artifacts,
                    "rollback_tier": item.rollback_tier,
                    "rollback_plan": item.rollback_plan,
                    "replay_policy": item.replay_policy,
                    "idempotency_key": item.idempotency_key,
                }
                for item in payload.steps
            ],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/tasks/{task_id}/transition")
async def autonomy_tasks_transition(task_id: str, payload: AutonomyTaskTransitionRequest) -> dict:
    try:
        record = autonomy_task_queue.transition(task_id, payload.status, detail=payload.detail)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/workflows/{workflow_id}/steps/start")
async def autonomy_workflows_start_step(workflow_id: str, payload: AutonomyWorkflowStepStartRequest) -> dict:
    try:
        record = autonomy_workflow_engine.start_step(
            workflow_id,
            step_id=payload.step_id,
            detail=payload.detail,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Workflow not found: {workflow_id}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/workflows/{workflow_id}/steps/{step_id}/transition")
async def autonomy_workflows_transition_step(
    workflow_id: str,
    step_id: str,
    payload: AutonomyWorkflowStepTransitionRequest,
) -> dict:
    try:
        record = autonomy_workflow_engine.transition_step(
            workflow_id,
            step_id,
            status=payload.status,
            detail=payload.detail,
        )
    except KeyError as exc:
        missing = str(exc.args[0]) if exc.args else ""
        if missing == workflow_id:
            raise HTTPException(status_code=404, detail=f"Workflow not found: {workflow_id}") from exc
        raise HTTPException(status_code=404, detail=f"Workflow step not found: {step_id}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/tasks/{task_id}/complete")
async def autonomy_tasks_complete(task_id: str, payload: AutonomyTaskCompleteRequest) -> dict:
    checks = [
        VerificationCheck(
            name=item.name,
            status=item.status,
            detail=item.detail,
            path=item.path,
        )
        for item in payload.verification_checks
    ]
    try:
        record = autonomy_task_queue.complete(
            task_id,
            verification_checks=checks,
            output_artifacts=payload.output_artifacts,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/workflows/{workflow_id}/steps/{step_id}/complete")
async def autonomy_workflows_complete_step(
    workflow_id: str,
    step_id: str,
    payload: AutonomyWorkflowStepCompleteRequest,
) -> dict:
    checks = [
        VerificationCheck(
            name=item.name,
            status=item.status,
            detail=item.detail,
            path=item.path,
        )
        for item in payload.verification_checks
    ]
    try:
        record = autonomy_workflow_engine.complete_step(
            workflow_id,
            step_id,
            verification_checks=checks,
            output_artifacts=payload.output_artifacts,
        )
    except KeyError as exc:
        missing = str(exc.args[0]) if exc.args else ""
        if missing == workflow_id:
            raise HTTPException(status_code=404, detail=f"Workflow not found: {workflow_id}") from exc
        raise HTTPException(status_code=404, detail=f"Workflow step not found: {step_id}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/tasks/{task_id}/fail")
async def autonomy_tasks_fail(task_id: str, payload: AutonomyTaskFailRequest) -> dict:
    try:
        record = autonomy_task_queue.fail(task_id, message=payload.message, error=payload.error)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}") from exc
    return {"item": asdict(record)}


@app.post("/autonomy/workflows/{workflow_id}/steps/{step_id}/fail")
async def autonomy_workflows_fail_step(
    workflow_id: str,
    step_id: str,
    payload: AutonomyWorkflowStepFailRequest,
) -> dict:
    try:
        record = autonomy_workflow_engine.fail_step(
            workflow_id,
            step_id,
            message=payload.message,
            error=payload.error,
        )
    except KeyError as exc:
        missing = str(exc.args[0]) if exc.args else ""
        if missing == workflow_id:
            raise HTTPException(status_code=404, detail=f"Workflow not found: {workflow_id}") from exc
        raise HTTPException(status_code=404, detail=f"Workflow step not found: {step_id}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": asdict(record)}


@app.post("/autonomy/run")
async def autonomy_run(payload: AutonomyRunRequest) -> dict:
    return await autonomy_controller.trigger(
        goals=payload.goals,
        allow_promotion=payload.allow_promotion,
        trigger_source="manual",
    )


@app.get("/runtime/preflight")
async def runtime_preflight() -> dict:
    return preflight_manager.run()


@app.get("/runtime/watchdog")
async def runtime_watchdog_status() -> dict:
    return runtime_watchdog.snapshot()


@app.post("/runtime/watchdog/run")
async def runtime_watchdog_run() -> dict:
    return await asyncio.to_thread(runtime_watchdog.tick)


@app.get("/runtime/debug")
async def runtime_debug() -> dict:
    return await asyncio.to_thread(_runtime_debug_payload, include_window_probe=True)


@app.get("/runtime/policy")
async def runtime_policy() -> dict:
    return autonomy_controller.policy_snapshot()


@app.get("/runtime/reports")
async def runtime_reports() -> dict:
    return ops_reporter.snapshot()


@app.post("/runtime/reports/run")
async def runtime_reports_run() -> dict:
    import asyncio

    return await asyncio.to_thread(ops_reporter.tick, force_daily=True, force_weekly=True)


@app.get("/evals/capability/latest")
async def evals_capability_latest() -> dict:
    return capability_runner.snapshot()


@app.post("/evals/capability/run")
async def evals_capability_run() -> dict:
    import asyncio

    return await asyncio.to_thread(capability_runner.run_default)


@app.get("/evals/transcript/latest")
async def evals_transcript_latest() -> dict:
    return transcript_runner.snapshot()


@app.post("/evals/transcript/run")
async def evals_transcript_run() -> dict:
    import asyncio

    return await asyncio.to_thread(transcript_runner.run)


@app.get("/evals/autonomy-outcome/latest")
async def evals_autonomy_outcome_latest() -> dict:
    return autonomy_outcome_runner.snapshot()


@app.post("/evals/autonomy-outcome/run")
async def evals_autonomy_outcome_run() -> dict:
    import asyncio

    return await asyncio.to_thread(autonomy_outcome_runner.run)


@app.get("/evals/product-readiness/latest")
async def evals_product_readiness_latest() -> dict:
    return product_readiness_runner.snapshot()


@app.post("/evals/product-readiness/run")
async def evals_product_readiness_run(payload: ProductReadinessRequest) -> dict:
    import asyncio

    return await asyncio.to_thread(product_readiness_runner.run, target_mode=payload.target_mode)


@app.get("/evals/office-flow-regression/latest")
async def evals_office_flow_regression_latest() -> dict:
    return office_flow_regression_runner.snapshot()


@app.post("/evals/office-flow-regression/run")
async def evals_office_flow_regression_run() -> dict:
    return await asyncio.to_thread(office_flow_regression_runner.run)


@app.get("/evals/desktop-control-flow/latest")
async def evals_desktop_control_flow_latest() -> dict:
    return desktop_control_flow_runner.snapshot()


@app.post("/evals/desktop-control-flow/run")
async def evals_desktop_control_flow_run() -> dict:
    return await asyncio.to_thread(desktop_control_flow_runner.run)


@app.get("/tools/registry")
async def tools_registry() -> dict:
    return tool_adapter_registry.snapshot()


@app.post("/tools/registry/default")
async def tools_registry_default() -> dict:
    import asyncio

    return await asyncio.to_thread(tool_adapter_registry.write_default)


@app.get("/tools/executions/latest")
async def tools_execution_latest() -> dict:
    return tool_action_manager.snapshot()


@app.get("/tools/confirmations")
async def tools_confirmations() -> dict:
    return tool_action_manager.pending_confirmations()


@app.get("/tools/gui-broker")
async def tools_gui_broker() -> dict:
    return browser_automation_module.gui_broker_snapshot()


@app.get("/tools/browser-extension")
async def tools_browser_extension() -> dict:
    return browser_automation_module.extension_snapshot()


@app.get("/tools/browser-automation")
async def tools_browser_automation() -> dict:
    return browser_automation_module.runtime_snapshot()


@app.get("/tools/connectors")
async def tools_connectors() -> dict:
    return connectors_module.runtime_snapshot()


@app.get("/tools/research-self-evolution")
async def tools_research_self_evolution() -> dict:
    return research_self_evolution_module.runtime_snapshot()


@app.get("/tools/control-plane")
async def tools_control_plane() -> dict:
    return control_plane_module.runtime_snapshot()


@app.get("/tools/channel-gateway")
async def tools_channel_gateway() -> dict:
    return channel_gateway_module.runtime_snapshot()


@app.get("/tools/voice-pipeline")
async def tools_voice_pipeline() -> dict:
    return voice_pipeline_module.snapshot()


@app.get("/tools/office-assistant")
async def tools_office_assistant() -> dict:
    return office_assistant_module.snapshot()


@app.get("/connectors/google-workspace")
async def connectors_google_workspace() -> dict:
    return connectors_module.google_workspace_snapshot()


@app.post("/connectors/google-workspace/refresh")
async def connectors_google_workspace_refresh() -> dict:
    return await asyncio.to_thread(connectors_module.google_workspace_refresh)


@app.post("/connectors/google-workspace/{connector_name}/oauth/start")
async def connectors_google_workspace_oauth_start(
    connector_name: str,
    payload: GoogleWorkspaceOAuthStartRequest,
) -> dict:
    try:
        return await asyncio.to_thread(
            connectors_module.google_workspace_start_oauth,
            connector_name,
            redirect_uri=payload.redirect_uri,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/connectors/google-workspace/{connector_name}/oauth/exchange")
async def connectors_google_workspace_oauth_exchange(
    connector_name: str,
    payload: GoogleWorkspaceOAuthExchangeRequest,
) -> dict:
    try:
        return await asyncio.to_thread(
            connectors_module.google_workspace_exchange_oauth_code,
            connector_name,
            code=payload.code,
            state=payload.state,
            redirect_uri=payload.redirect_uri,
            timeout_seconds=payload.timeout_seconds or 20,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/office/email-triage")
async def office_email_triage(payload: OfficeEmailTriageRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.email_triage,
        query=str(payload.query or ""),
        max_results=int(payload.max_results or 8),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/drive-summary")
async def office_drive_summary(payload: OfficeDriveSummaryRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.drive_summary,
        query=str(payload.query or ""),
        page_size=int(payload.page_size or 8),
        modified_within_days=int(payload.modified_within_days or 7),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/email-stats-today")
async def office_email_stats_today(payload: OfficeEmailStatsRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.email_stats_today,
        query=str(payload.query or ""),
        max_results=int(payload.max_results or 25),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/calendar-agenda")
async def office_calendar_agenda(payload: OfficeCalendarAgendaRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.calendar_agenda,
        calendar_id=str(payload.calendar_id or "primary"),
        days_ahead=int(payload.days_ahead or 1),
        max_results=int(payload.max_results or 10),
        query=str(payload.query or ""),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/meeting-prep")
async def office_meeting_prep(payload: OfficeMeetingPrepRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.meeting_prep,
        event_id=str(payload.event_id or ""),
        calendar_id=str(payload.calendar_id or "primary"),
        days_ahead=int(payload.days_ahead or 7),
        email_query=str(payload.email_query or ""),
        email_max_results=int(payload.email_max_results or 5),
        drive_query=str(payload.drive_query or ""),
        drive_page_size=int(payload.drive_page_size or 5),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/send-test-email")
async def office_send_test_email(payload: OfficeSendTestEmailRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.send_test_email,
        recipient=str(payload.recipient or ""),
        subject=str(payload.subject or ""),
        body_text=str(payload.body_text or ""),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/draft-reply")
async def office_draft_reply(payload: OfficeDraftReplyRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.draft_reply,
        message_id=str(payload.message_id or ""),
        instruction=str(payload.instruction or ""),
        tone=str(payload.tone or "professional"),
        include_signature=bool(True if payload.include_signature is None else payload.include_signature),
        signature_text=str(payload.signature_text or ""),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/send-email")
async def office_send_email(payload: OfficeSendEmailRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.send_email,
        recipient=str(payload.recipient or ""),
        subject=str(payload.subject or ""),
        body_text=str(payload.body_text or ""),
        cc=list(payload.cc or []),
        bcc=list(payload.bcc or []),
        thread_id=str(payload.thread_id or ""),
        confirmed=bool(payload.confirmed),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/office/daily-brief")
async def office_daily_brief(payload: OfficeDailyBriefRequest) -> dict:
    return await asyncio.to_thread(
        office_assistant_module.daily_brief,
        email_query=str(payload.email_query or ""),
        email_max_results=int(payload.email_max_results or 6),
        drive_query=str(payload.drive_query or ""),
        drive_page_size=int(payload.drive_page_size or 6),
        drive_modified_within_days=int(payload.drive_modified_within_days or 7),
        calendar_id=str(payload.calendar_id or "primary"),
        calendar_days_ahead=int(payload.calendar_days_ahead or 1),
        calendar_max_results=int(payload.calendar_max_results or 8),
        timeout_seconds=int(payload.timeout_seconds or 20),
    )


@app.post("/tools/execute")
async def tools_execute(payload: ToolActionRequestModel) -> dict:
    return await asyncio.to_thread(
        tool_action_manager.execute,
        ToolActionRequest(
            adapter_name=payload.adapter_name,
            action=payload.action,
            target=payload.target,
            parameters=payload.parameters or {},
            dry_run=payload.dry_run,
            confirmed=payload.confirmed,
            confirmation_token=payload.confirmation_token,
            timeout_seconds=payload.timeout_seconds,
        ),
    )


@app.get("/browser-extension/status")
async def browser_extension_status() -> dict:
    return browser_automation_module.extension_snapshot()


@app.post("/browser-extension/session")
async def browser_extension_session(payload: BrowserExtensionSessionRequest) -> dict:
    return await asyncio.to_thread(
        browser_automation_module.extension_bridge.update_session,
        payload.model_dump(),
    )


@app.get("/browser-extension/commands/next")
async def browser_extension_commands_next(
    session_id: str = Query(..., min_length=1),
    url: str = Query(""),
    title: str = Query(""),
    browser_name: str = Query(""),
    tab_id: int | None = Query(None),
    window_id: int | None = Query(None),
) -> dict:
    return await asyncio.to_thread(
        browser_automation_module.extension_bridge.next_command,
        session_id=session_id,
        page_url=url,
        page_title=title,
        browser_name=browser_name,
        tab_id=int(tab_id or 0),
        window_id=int(window_id or 0),
    )


@app.post("/browser-extension/commands/{command_id}/complete")
async def browser_extension_commands_complete(
    command_id: str,
    payload: BrowserExtensionCommandCompletionRequest,
) -> dict:
    try:
        return await asyncio.to_thread(
            browser_automation_module.extension_bridge.complete_command,
            command_id,
            status=payload.status,
            session_id=str(payload.session_id or ""),
            detail=str(payload.detail or ""),
            evidence=payload.evidence or {},
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/evals/soak/latest")
async def evals_soak_latest() -> dict:
    return soak_runner.snapshot()


@app.post("/evals/soak/run")
async def evals_soak_run(payload: SoakRunRequest) -> dict:
    import asyncio

    return await asyncio.to_thread(
        soak_runner.run,
        probe_count=payload.probe_count,
        interval_seconds=payload.interval_seconds,
    )


@app.get("/evals/soak-proveout/latest")
async def evals_soak_proveout_latest() -> dict:
    return soak_proveout_runner.snapshot()


@app.post("/evals/soak-proveout/run")
async def evals_soak_proveout_run(payload: SoakProveOutRequest) -> dict:
    import asyncio

    return await asyncio.to_thread(
        soak_proveout_runner.run,
        required_campaigns=payload.required_campaigns,
        required_hours=payload.required_hours,
        freshness_hours=payload.freshness_hours,
        max_non_pass_campaigns=payload.max_non_pass_campaigns,
        max_gap_hours=payload.max_gap_hours,
    )


@app.get("/evals/software-interaction/latest")
async def evals_software_interaction_latest() -> dict:
    return software_interaction_runner.snapshot()


@app.post("/evals/software-interaction/run")
async def evals_software_interaction_run() -> dict:
    import asyncio

    return await asyncio.to_thread(software_interaction_runner.run)


@app.get("/governance/canary")
async def governance_canary() -> dict:
    return dict(control_plane_module.governance_snapshot().get("canary") or {})


@app.get("/integrations/telegram/health")
async def integrations_telegram_health() -> dict:
    return channel_gateway_module.telegram_snapshot()


@app.post("/integrations/telegram/webhook")
async def integrations_telegram_webhook(
    payload: dict[str, Any],
    x_telegram_bot_api_secret_token: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict:
    telegram = channel_gateway_module.telegram
    if not telegram.verify_webhook_secret(x_telegram_bot_api_secret_token):
        raise HTTPException(status_code=403, detail="Telegram webhook secret mismatch.")
    return await telegram.handle_webhook(payload, turn_runner=run_turn)


@app.get("/integrations/zalo/health")
async def integrations_zalo_health() -> dict:
    return channel_gateway_module.zalo_snapshot()


@app.post("/integrations/zalo/webhook")
async def integrations_zalo_webhook(
    payload: dict[str, Any],
    x_zalo_webhook_secret: str | None = Header(None, alias="X-Zalo-Webhook-Secret"),
) -> dict:
    zalo = channel_gateway_module.zalo
    if not zalo.verify_webhook_secret(x_zalo_webhook_secret):
        raise HTTPException(status_code=403, detail="Zalo webhook secret mismatch.")
    return await zalo.handle_webhook(payload, turn_runner=run_turn)



@app.post("/chat")
async def chat(payload: ChatRequest) -> dict:
    message = str(payload.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message must not be empty.")
    settings = get_settings()
    chat_timeout_seconds = min(max(int(settings.ollama_generation_timeout), 30), 90)
    try:
        session_id = str(payload.session_id or "").strip() or None
        if session_id:
            return await asyncio.wait_for(run_turn(message, session_id=session_id), timeout=chat_timeout_seconds)
        return await asyncio.wait_for(run_turn(message), timeout=chat_timeout_seconds)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail=(
                "JARVIS xu ly turn qua lau va da bi timeout. "
                "Hay thu lai voi cau hoi gon hon hoac doi model local on dinh hon."
            ),
        ) from exc


@app.get("/chat/history", response_model=list[ChatHistoryItemResponse])
async def chat_history(
    limit: int = Query(20, ge=1, le=50),
    session_id: str | None = Query(None),
) -> list[ChatHistoryItemResponse]:
    history = _chat_history(session_id=session_id)
    return [
        ChatHistoryItemResponse(role=item["role"], content=item["content"])
        for item in history.list_recent(limit=limit)
    ]




@app.get("/")
async def root() -> dict:
    payload = _health_payload()
    payload["message"] = "Runtime API is available."
    payload["dashboard"] = "/dashboard"
    payload["runtime_debug"] = "/runtime/debug"
    return payload


@app.get("/knowledge/status")
async def knowledge_status() -> dict:
    kb = KnowledgeBase()
    return kb.status()


@app.get("/knowledge/search", response_model=list[KnowledgeHitResponse])
async def knowledge_search(query: str = Query(..., min_length=3)) -> list[KnowledgeHitResponse]:
    kb = KnowledgeBase()
    hits = kb.search(query)
    return [
        KnowledgeHitResponse(path=hit.path, zone=hit.zone, source=hit.source, score=hit.score)
        for hit in hits
    ]

if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run(app, host=settings.service_host, port=settings.service_port)
