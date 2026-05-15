import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field, field_validator

from ecosystem.config import get_settings
from ecosystem.domains.channels import ChannelGatewayModule
from ecosystem.domains.connectors import ConnectorsModule
from ecosystem.domains.memory import MemoryKnowledgeModule
from ecosystem.domains.memory.history import ChatHistory, chat_history_path
from ecosystem.domains.memory.knowledge import KnowledgeBase
from ecosystem.domains.office import OfficeAssistantModule
from ecosystem.domains.voice import VoicePipelineModule
from ecosystem.evolution import ResearchSelfEvolutionModule
from ecosystem.domains.desktop_control import BrowserAutomationModule, ToolActionManager, ToolActionRequest
from ecosystem.governance_layer.policies import PromotionGate
from ecosystem.governance_layer.tool_registry import ControlPlaneModule, ToolAdapterRegistry
from ecosystem.intelligence.graph import GraphRuntimeMonitor, RepoGraphView, ScopeResolver
from ecosystem.kernel.execution_handoff import build_execution_lab_module, execution_lab_runtime_snapshot
from ecosystem.observability.events import read_recent_events
from ecosystem.runtime.autonomy_lifecycle import VerificationCheck
from ecosystem.runtime.guardian import RuntimeWatchdog
from ecosystem.runtime.ops_reporter import RuntimeOpsReporter
from ecosystem.runtime.orchestrator import get_autonomy_controller, get_scheduler, run_turn
from ecosystem.runtime.preflight import RuntimePreflightManager
from ecosystem.runtime.task_lifecycle import AutonomyTaskQueue
from ecosystem.runtime.workflow_engine import AutonomyWorkflowEngine
from ecosystem.skills import execute_service_tool, execute_service_tool_sync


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
memory_knowledge_module = MemoryKnowledgeModule()
tool_adapter_registry = ToolAdapterRegistry(connectors_module=connectors_module)
tool_action_manager = ToolActionManager(
    browser_automation_module=browser_automation_module,
    connectors_module=connectors_module,
)
execution_lab_module = build_execution_lab_module(tool_manager=tool_action_manager)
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
scope_resolver = ScopeResolver()

_logger = logging.getLogger(__name__)
_CHAT_TASKS: dict[str, asyncio.Task] = {}

_DEFAULT_CORS_ORIGINS = "http://localhost,http://127.0.0.1"
_ALLOWED_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("AUTOBOT_CORS_ORIGINS", _DEFAULT_CORS_ORIGINS).split(",")
    if origin.strip()
]
_CORS_ORIGIN_REGEX = r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|(chrome-extension|moz-extension)://.*)$"
_API_PUBLIC_PATHS = frozenset(
    {
        "/",
        "/health",
        "/openapi.json",
    }
)
_API_PUBLIC_PREFIXES = (
    "/docs",
    "/redoc",
)
_API_WEBHOOK_PATHS = frozenset(
    {
        "/integrations/telegram/webhook",
        "/integrations/zalo/webhook",
    }
)
_BROWSER_EXTENSION_PREVIEW_PATHS = frozenset({"/browser-extension/session"})
_SENSITIVE_RATE_LIMIT_WINDOW_SECONDS = 60.0
_SENSITIVE_RATE_LIMIT_MAX_REQUESTS = 5
_sensitive_rate_limit_buckets: dict[str, deque] = defaultdict(deque)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# --- Simple in-process sliding-window rate limiter (R11) ---
_RATE_LIMIT_WINDOW_SECONDS = 60
_RATE_LIMIT_MAX_REQUESTS = 30
_rate_limit_buckets: dict[str, deque] = defaultdict(deque)


def _check_rate_limit(client_key: str) -> bool:
    """Return True if the request is allowed, False if rate-limited."""
    now = time.monotonic()
    bucket = _rate_limit_buckets[client_key]
    cutoff = now - _RATE_LIMIT_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _RATE_LIMIT_MAX_REQUESTS:
        return False
    bucket.append(now)
    return True

_VOICE_PIPELINE_RUNTIME_CAPABILITY = "voice_pipeline.runtime_snapshot"
_VOICE_PIPELINE_WEBHOOK_CAPABILITY = "voice_pipeline.speech_to_text"
_TELEGRAM_STATUS_CAPABILITY = "channel_gateway.telegram_status"
_TELEGRAM_WEBHOOK_CAPABILITY = "channel_gateway.telegram_webhook"
_ZALO_STATUS_CAPABILITY = "channel_gateway.zalo_status"
_ZALO_WEBHOOK_CAPABILITY = "channel_gateway.zalo_webhook"


class RepoGraphScopeRequest(BaseModel):
    task_text: str
    current_file: str | None = None
    mode: str | None = None
    max_initial_files: int = 6
    max_scope_expansion: int = 3


@asynccontextmanager
async def _app_lifespan(_app: FastAPI):
    settings = get_settings()
    if not settings.execution_enabled:
        _logger.warning(
            "execution_enabled=false — tool execution is DISABLED. "
            "Set execution_enabled=true in config/runtime.json to enable."
        )
    scheduler = get_scheduler()
    autonomy_controller.recover_if_needed()
    heartbeat_task = asyncio.create_task(scheduler.start_heartbeat())
    watchdog_task = asyncio.create_task(runtime_watchdog.start())
    warmup_task = asyncio.create_task(_background_model_warmup(settings))
    try:
        yield
    finally:
        for task in (heartbeat_task, watchdog_task, warmup_task):
            task.cancel()
        for task in (heartbeat_task, watchdog_task, warmup_task):
            with suppress(asyncio.CancelledError):
                await task


async def _background_model_warmup(settings) -> None:
    """Pre-load the primary LLM into VRAM shortly after startup.

    Runs in the background so it does not block the API from accepting requests.
    Uses a 5-second delay to let uvicorn finish its own startup first.
    """
    await asyncio.sleep(5)
    from ecosystem.intelligence.llm_serving import LLMClient, get_model_roles  # local import to avoid early init
    try:
        client = LLMClient()
        models = get_model_roles()
        primary_model = models.get("chat") or models.get("intent") or ""
        if primary_model:
            _logger.info("Background warmup: loading model %s into VRAM …", primary_model)
            success = await asyncio.to_thread(client.warmup_model, primary_model)
            _logger.info("Background warmup complete: model=%s success=%s", primary_model, success)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("Background warmup failed (non-fatal): %s", exc)


app = FastAPI(
    title="Autonomous AI Ecosystem API",
    version="1.0.0",
    lifespan=_app_lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_CORS_ORIGINS,
    allow_origin_regex=_CORS_ORIGIN_REGEX,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Forwarded-For", "Authorization", "X-API-Key"],
)


def _configured_api_key() -> str:
    return str(os.getenv("AUTOBOT_API_KEY", "")).strip()


def _path_is_public(path: str) -> bool:
    if path in _API_PUBLIC_PATHS or path in _API_WEBHOOK_PATHS:
        return True
    return any(path.startswith(prefix) for prefix in _API_PUBLIC_PREFIXES)


def _client_key_from_forwarded_for(x_forwarded_for: str | None) -> str:
    client_key = str(x_forwarded_for or "local").split(",")[0].strip()
    return client_key or "local"


def _check_sensitive_rate_limit(client_key: str) -> bool:
    now = time.monotonic()
    bucket = _sensitive_rate_limit_buckets[client_key]
    cutoff = now - _SENSITIVE_RATE_LIMIT_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _SENSITIVE_RATE_LIMIT_MAX_REQUESTS:
        return False
    bucket.append(now)
    return True


def _validate_email_address(value: str) -> str:
    email = str(value or "").strip()
    if not _EMAIL_RE.match(email):
        raise ValueError("Invalid email address format")
    return email


@app.middleware("http")
async def _browser_extension_preflight_guard(request: Request, call_next):
    origin = str(request.headers.get("Origin") or "").strip()
    requested_method = str(request.headers.get("Access-Control-Request-Method") or "").strip().upper()
    if (
        request.method == "OPTIONS"
        and request.url.path in _BROWSER_EXTENSION_PREVIEW_PATHS
        and requested_method == "POST"
        and origin.startswith(("chrome-extension://", "moz-extension://"))
    ):
        return Response(
            status_code=200,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "POST",
                "Access-Control-Allow-Headers": "Content-Type, X-Forwarded-For, Authorization, X-API-Key",
            },
        )
    return await call_next(request)


@app.middleware("http")
async def _api_key_guard(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    if _path_is_public(request.url.path):
        return await call_next(request)
    configured_key = _configured_api_key()
    if not configured_key:
        return await call_next(request)
    provided = request.headers.get("X-API-Key") or request.query_params.get("api_key")
    if not provided or not secrets.compare_digest(str(provided), configured_key):
        return JSONResponse({"error": "Unauthorized"}, status_code=401)
    return await call_next(request)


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
    recipient: str = Field(max_length=254)
    subject: str = Field(max_length=500)
    body_text: str = Field(max_length=100_000)
    cc: list[str] | None = Field(default=None, max_length=20)
    bcc: list[str] | None = Field(default=None, max_length=20)
    thread_id: str | None = Field(default=None, max_length=128)
    confirmed: bool | None = None
    timeout_seconds: int | None = None

    @field_validator("recipient")
    @classmethod
    def _validate_recipient(cls, value: str) -> str:
        return _validate_email_address(value)

    @field_validator("cc", "bcc")
    @classmethod
    def _validate_recipients_list(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [_validate_email_address(item) for item in value]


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
    session_id: str = Field(max_length=64)
    browser_name: str | None = Field(default=None, max_length=64)
    extension_version: str | None = Field(default=None, max_length=32)
    tab_id: int | None = None
    window_id: int | None = None
    url: str = Field(max_length=2048)
    title: str | None = Field(default=None, max_length=512)
    visible_text: str | None = Field(default=None, max_length=50_000)
    elements: list[dict[str, Any]] | None = Field(default=None, max_length=200)
    page_language: str | None = Field(default=None, max_length=16)
    selection_text: str | None = Field(default=None, max_length=10_000)
    user_agent: str | None = Field(default=None, max_length=512)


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
    message: str = Field(min_length=1, max_length=16_000)
    session_id: str | None = Field(default=None, max_length=64)
    chat_mode: str = Field(default="auto", max_length=16)

    @field_validator("chat_mode")
    @classmethod
    def _validate_chat_mode(cls, value: str) -> str:
        normalized = str(value or "auto").strip().lower()
        if normalized not in {"auto", "chat", "actions"}:
            raise ValueError("chat_mode must be one of: auto, chat, actions")
        return normalized


class ChatCancelRequest(BaseModel):
    session_id: str | None = Field(default=None, max_length=64)


class ChatHistoryItemResponse(BaseModel):
    role: str
    content: str


def _chat_history(session_id: str | None = None) -> ChatHistory:
    settings = get_settings()
    return ChatHistory(chat_history_path(settings.state_dir, session_id))


def _chat_task_key(session_id: str | None) -> str:
    return str(session_id or "").strip() or "default"


def _chat_turn_timeout_seconds(settings) -> int:
    base_timeout = max(int(getattr(settings, "ollama_generation_timeout", 30) or 30), 30)
    # A full turn can include routing, retrieval, one or more model calls, and tool work.
    return max(90, min(300, base_timeout * 3))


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


def _google_workspace_callback_uri() -> str:
    return "http://127.0.0.1:8002/connectors/google-workspace/oauth/callback"


def _service_task_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex}"


def _execute_service_tool_payload_sync(
    *,
    tool: str,
    input: dict[str, Any],
    task_prefix: str,
) -> dict[str, Any] | None:
    return execute_service_tool_sync(
        tool=tool,
        input=input,
        context={"task_id": _service_task_id(task_prefix)},
    )


async def _execute_service_tool_payload(
    *,
    tool: str,
    input: dict[str, Any],
    task_prefix: str,
) -> dict[str, Any] | None:
    return await execute_service_tool(
        tool=tool,
        input=input,
        context={"task_id": _service_task_id(task_prefix)},
    )


def _voice_skill_parameters() -> dict[str, Any]:
    return {
        "state_dir": str(voice_pipeline_module.state_dir),
        "outputs_dir": str(voice_pipeline_module.outputs_dir),
    }


def _channel_skill_parameters() -> dict[str, Any]:
    settings = get_settings()
    return {
        "state_dir": str(channel_gateway_module.state_dir),
        "outputs_dir": str(settings.outputs_dir),
    }


def _voice_pipeline_snapshot() -> dict[str, Any]:
    payload = _execute_service_tool_payload_sync(
        tool=_VOICE_PIPELINE_RUNTIME_CAPABILITY,
        input=_voice_skill_parameters(),
        task_prefix="voice-runtime",
    )
    if payload is not None:
        return payload
    return voice_pipeline_module.snapshot()


def _telegram_snapshot() -> dict[str, Any]:
    payload = _execute_service_tool_payload_sync(
        tool=_TELEGRAM_STATUS_CAPABILITY,
        input=_channel_skill_parameters(),
        task_prefix="telegram-status",
    )
    if payload is not None:
        return payload
    return channel_gateway_module.telegram_snapshot()


def _zalo_snapshot() -> dict[str, Any]:
    payload = _execute_service_tool_payload_sync(
        tool=_ZALO_STATUS_CAPABILITY,
        input=_channel_skill_parameters(),
        task_prefix="zalo-status",
    )
    if payload is not None:
        return payload
    return channel_gateway_module.zalo_snapshot()


def _channel_gateway_snapshot() -> dict[str, Any]:
    telegram = _telegram_snapshot()
    zalo = _zalo_snapshot()
    voice_pipeline = _voice_pipeline_snapshot()
    updated_at = (
        str(telegram.get("updated_at") or zalo.get("updated_at") or "").strip()
        or datetime.now(timezone.utc).isoformat()
    )
    status = "ready" if bool(telegram.get("available")) or bool(zalo.get("available")) else "planned"
    if status != "ready" and (
        str(telegram.get("status") or "") == "partial"
        or str(zalo.get("status") or "") == "partial"
    ):
        status = "partial"
    available = bool(telegram.get("available")) or bool(zalo.get("available"))
    return {
        "updated_at": updated_at,
        "status": status,
        "available": available,
        "detail": (
            f"telegram={telegram.get('status') or 'planned'} | zalo={zalo.get('status') or 'planned'} "
            f"| auth={telegram.get('auth_status') or 'missing'}/{zalo.get('auth_status') or 'missing'} "
            f"| voice={voice_pipeline.get('status') or 'planned'}"
        ),
        "counters": {
            "telegram_allowed_chat_count": int((telegram.get("counters") or {}).get("allowed_chat_count") or 0),
            "zalo_allowed_user_count": int((zalo.get("counters") or {}).get("allowed_user_count") or 0),
            "voice_transcription_count": int((voice_pipeline.get("counters") or {}).get("transcription_count") or 0),
        },
        "telegram": telegram,
        "zalo": zalo,
        "voice_pipeline": voice_pipeline,
    }


def _raise_if_permission_denied(payload: dict[str, Any]) -> None:
    failure_category = str(payload.get("failure_category") or "").strip()
    detail = str(payload.get("detail") or "").strip()
    if failure_category == "permission_denied" or "secret mismatch" in detail.lower():
        raise HTTPException(status_code=403, detail=detail or "Webhook secret mismatch.")


async def _execute_telegram_webhook_via_skill(
    payload: dict[str, Any],
    *,
    provided_secret: str | None,
) -> dict[str, Any] | None:
    parameters = _channel_skill_parameters()
    parameters.update(
        {
            "payload": payload,
            "provided_secret": provided_secret,
        }
    )
    return await _execute_service_tool_payload(
        tool=_TELEGRAM_WEBHOOK_CAPABILITY,
        input=parameters,
        task_prefix="telegram-webhook",
    )


async def _execute_zalo_webhook_via_skill(
    payload: dict[str, Any],
    *,
    provided_secret: str | None,
) -> dict[str, Any] | None:
    parameters = _channel_skill_parameters()
    parameters.update(
        {
            "payload": payload,
            "provided_secret": provided_secret,
        }
    )
    return await _execute_service_tool_payload(
        tool=_ZALO_WEBHOOK_CAPABILITY,
        input=parameters,
        task_prefix="zalo-webhook",
    )


def _parse_iso_datetime(value: str | None) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    normalized = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_chat_event(item: dict[str, Any], *, session_id: str | None = None) -> bool:
    kind = str(item.get("kind") or "").strip().lower()
    if kind not in {"progress", "turn_completed", "reasoning_escalation_scored", "error"}:
        return False

    payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
    step = str(item.get("step") or "").strip().upper()
    event_session_id = str(payload.get("session_id") or "").strip() or None
    requested_session_id = str(session_id or "").strip() or None
    if requested_session_id is not None and event_session_id != requested_session_id:
        return False

    if step in {"ANALYSIS", "ACTION_ROUTER", "RECOVERY", "REASONING", "GATE", "SELF_MODEL", "DESKTOP_ACTION"}:
        return True
    if step.startswith("OFFICE_") or step.startswith("WEB_") or step.startswith("NAVIGATION_"):
        return True
    if kind == "reasoning_escalation_scored":
        return True
    if payload.get("action_surface") in {"office", "web", "desktop"}:
        return True
    if payload.get("turn_kind") in {"chat", "action", "execute"}:
        return True
    return False


def _recent_chat_events(*, since: str | None = None, limit: int = 30, session_id: str | None = None) -> list[dict[str, Any]]:
    since_dt = _parse_iso_datetime(since)
    raw_items = read_recent_events(limit=max(limit * 4, 80))
    filtered: list[dict[str, Any]] = []
    for item in raw_items:
        if not _is_chat_event(item, session_id=session_id):
            continue
        event_dt = _parse_iso_datetime(str(item.get("ts") or ""))
        if since_dt is not None and event_dt is not None and event_dt < since_dt:
            continue
        normalized_item = dict(item)
        payload = normalized_item.get("payload") if isinstance(normalized_item.get("payload"), dict) else {}
        event_session_id = str(payload.get("session_id") or "").strip()
        if event_session_id and not str(normalized_item.get("session_id") or "").strip():
            normalized_item["session_id"] = event_session_id
        filtered.append(normalized_item)
    return filtered[-limit:]


def _runtime_build_snapshot() -> dict[str, Any]:
    settings = get_settings()
    build_inputs = [
        ("apps/api.py", settings.root_dir / "apps" / "api.py"),
        ("ecosystem/runtime/orchestrator.py", settings.root_dir / "ecosystem" / "runtime" / "orchestrator.py"),
        (
            "ecosystem/domains/desktop_control/software_tools.py",
            settings.root_dir / "ecosystem" / "domains" / "desktop_control" / "software_tools.py",
        ),
        (
            "ecosystem/domains/memory/navigation.py",
            settings.root_dir / "ecosystem" / "domains" / "memory" / "navigation.py",
        ),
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
    execution_lab = execution_lab_runtime_snapshot(execution_module=execution_lab_module)
    memory_knowledge = memory_knowledge_module.runtime_snapshot()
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
        "execution_lab": execution_lab,
        "memory_knowledge": memory_knowledge,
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
    settings = get_settings()
    loaded_build = dict(LOADED_RUNTIME_BUILD)
    runtime_service = _runtime_service_snapshot()
    gui_broker = _read_json_file(settings.state_dir / "gui_broker" / "status.json")
    browser_extension = _read_json_file(settings.state_dir / "browser_extension" / "health.json")
    return {
        "status": "ok",
        "service": "runtime_api",
        "build_id": loaded_build.get("build_id"),
        "api_pid": os.getpid(),
        "runtime_service": {
            "status": runtime_service.get("status"),
            "supervisor_pid": runtime_service.get("supervisor_pid"),
            "port": runtime_service.get("port"),
            "updated_at": runtime_service.get("updated_at"),
        },
        "gui_broker": {
            "status": gui_broker.get("status"),
            "available": gui_broker.get("available"),
            "pid": gui_broker.get("pid"),
            "session_name": gui_broker.get("session_name"),
            "desktop_session_attached": bool(gui_broker.get("attached_to_active_session"))
            and bool(gui_broker.get("available")),
            "updated_at": gui_broker.get("updated_at"),
        },
        "browser_extension": {
            "status": browser_extension.get("status"),
            "available": browser_extension.get("available"),
            "updated_at": browser_extension.get("updated_at"),
        },
    }


@app.get("/health")
async def health() -> dict:
    return await asyncio.to_thread(_health_payload)


@app.get("/dashboard", response_class=HTMLResponse)
@app.get("/dashboard/", response_class=HTMLResponse)
@app.get("/dashboard/index.html", response_class=HTMLResponse)
async def dashboard() -> FileResponse:
    if not DASHBOARD_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="Dashboard UI is not available.")
    return FileResponse(DASHBOARD_HTML_PATH)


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


@app.post("/repo-graph/resolve-scope")
async def repo_graph_resolve_scope(request: RepoGraphScopeRequest) -> dict:
    return await asyncio.to_thread(
        scope_resolver.resolve_scope,
        task_text=request.task_text,
        current_file=request.current_file,
        mode=request.mode,
        max_initial_files=request.max_initial_files,
        max_scope_expansion=request.max_scope_expansion,
    )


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
async def autonomy_run(payload: AutonomyRunRequest, x_forwarded_for: str | None = Header(None)) -> dict:
    client_key = _client_key_from_forwarded_for(x_forwarded_for)
    if not _check_sensitive_rate_limit(client_key):
        raise HTTPException(status_code=429, detail="Rate limit exceeded for autonomy operations.")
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


@app.get("/tools/execution-lab")
async def tools_execution_lab() -> dict:
    return execution_lab_runtime_snapshot(execution_module=execution_lab_module)


@app.get("/tools/memory-knowledge")
async def tools_memory_knowledge() -> dict:
    return memory_knowledge_module.runtime_snapshot()


@app.get("/tools/control-plane")
async def tools_control_plane() -> dict:
    return control_plane_module.runtime_snapshot()


@app.get("/tools/channel-gateway")
async def tools_channel_gateway() -> dict:
    return _channel_gateway_snapshot()


@app.get("/tools/voice-pipeline")
async def tools_voice_pipeline() -> dict:
    return _voice_pipeline_snapshot()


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
            redirect_uri=str(payload.redirect_uri or "").strip() or _google_workspace_callback_uri(),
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


@app.get("/connectors/google-workspace/oauth/callback")
async def connectors_google_workspace_oauth_callback(
    code: str = Query(..., min_length=1),
    state: str = Query(..., min_length=1),
    error: str | None = Query(None),
    error_description: str | None = Query(None),
):
    if str(error or "").strip():
        message = str(error_description or error or "OAuth authorization was denied.").strip()
        return HTMLResponse(
            content=(
                "<!DOCTYPE html><html><head><meta charset='utf-8'><title>OAuth Failed</title></head>"
                f"<body style=\"font-family:Segoe UI,sans-serif;background:#111;color:#f4f1ea;padding:32px;\">"
                f"<h1 style=\"margin:0 0 12px;font-size:20px;\">Google OAuth failed</h1>"
                f"<p style=\"margin:0;color:#c9c3b8;\">{message}</p>"
                "</body></html>"
            ),
            status_code=400,
        )
    session = await asyncio.to_thread(connectors_module.google_workspace_oauth_session, state)
    connector_name = str(session.get("connector_name") or "").strip()
    redirect_uri = str(session.get("redirect_uri") or "").strip() or None
    if not connector_name:
        raise HTTPException(status_code=400, detail="OAuth session state is missing or expired.")
    try:
        payload = await asyncio.to_thread(
            connectors_module.google_workspace_exchange_oauth_code,
            connector_name,
            code=code,
            state=state,
            redirect_uri=redirect_uri,
            timeout_seconds=30,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token_paths = "<br>".join(
        str(path)
        for path in list(payload.get("token_paths") or [payload.get("token_path")])
        if str(path or "").strip()
    )
    return HTMLResponse(
        content=(
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>OAuth Complete</title></head>"
            "<body style=\"font-family:Segoe UI,sans-serif;background:#111;color:#f4f1ea;padding:32px;\">"
            "<h1 style=\"margin:0 0 12px;font-size:20px;\">Google OAuth completed</h1>"
            f"<p style=\"margin:0 0 10px;color:#c9c3b8;\">Connector: {payload.get('connector') or connector_name}</p>"
            f"<p style=\"margin:0;color:#c9c3b8;\">Token paths:<br>{token_paths}</p>"
            "</body></html>"
        ),
        status_code=200,
    )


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
async def office_send_email(payload: OfficeSendEmailRequest, x_forwarded_for: str | None = Header(None)) -> dict:
    client_key = _client_key_from_forwarded_for(x_forwarded_for)
    if not _check_sensitive_rate_limit(client_key):
        raise HTTPException(status_code=429, detail="Rate limit exceeded for sensitive office operations.")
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
async def tools_execute(payload: ToolActionRequestModel, x_forwarded_for: str | None = Header(None)) -> dict:
    client_key = _client_key_from_forwarded_for(x_forwarded_for)
    if not _check_sensitive_rate_limit(client_key):
        raise HTTPException(status_code=429, detail="Rate limit exceeded for tool execution.")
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
            policy_approved=False,  # never trust client; only server-side code may set this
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


@app.get("/governance/canary")
async def governance_canary() -> dict:
    return dict(control_plane_module.governance_snapshot().get("canary") or {})


@app.get("/integrations/telegram/health")
async def integrations_telegram_health() -> dict:
    return _telegram_snapshot()


@app.post("/integrations/telegram/webhook")
async def integrations_telegram_webhook(
    payload: dict[str, Any],
    x_telegram_bot_api_secret_token: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict:
    skill_payload = await _execute_telegram_webhook_via_skill(
        payload,
        provided_secret=x_telegram_bot_api_secret_token,
    )
    if skill_payload is not None:
        _raise_if_permission_denied(skill_payload)
        return skill_payload
    telegram = channel_gateway_module.telegram
    if not telegram.verify_webhook_secret(x_telegram_bot_api_secret_token):
        raise HTTPException(status_code=403, detail="Telegram webhook secret mismatch.")
    return await telegram.handle_webhook(payload, turn_runner=run_turn)


@app.get("/integrations/zalo/health")
async def integrations_zalo_health() -> dict:
    return _zalo_snapshot()


@app.post("/integrations/zalo/webhook")
async def integrations_zalo_webhook(
    payload: dict[str, Any],
    x_zalo_webhook_secret: str | None = Header(None, alias="X-Zalo-Webhook-Secret"),
) -> dict:
    skill_payload = await _execute_zalo_webhook_via_skill(
        payload,
        provided_secret=x_zalo_webhook_secret,
    )
    if skill_payload is not None:
        _raise_if_permission_denied(skill_payload)
        return skill_payload
    zalo = channel_gateway_module.zalo
    if not zalo.verify_webhook_secret(x_zalo_webhook_secret):
        raise HTTPException(status_code=403, detail="Zalo webhook secret mismatch.")
    return await zalo.handle_webhook(payload, turn_runner=run_turn)



@app.post("/chat")
async def chat(payload: ChatRequest, x_forwarded_for: str | None = Header(None)) -> dict:
    client_key = str(x_forwarded_for or "local").split(",")[0].strip()
    if not _check_rate_limit(client_key):
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Max 30 requests per minute.")
    message = str(payload.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message must not be empty.")
    settings = get_settings()
    chat_timeout_seconds = _chat_turn_timeout_seconds(settings)
    session_id = str(payload.session_id or "").strip() or None
    chat_mode = str(payload.chat_mode or "auto").strip().lower()
    task_key = _chat_task_key(session_id)
    existing_task = _CHAT_TASKS.get(task_key)
    if existing_task is not None and not existing_task.done():
        raise HTTPException(status_code=409, detail="A chat turn is already running for this session.")
    task = asyncio.create_task(run_turn(message, session_id=session_id, chat_mode=chat_mode))
    _CHAT_TASKS[task_key] = task
    try:
        return await asyncio.wait_for(task, timeout=chat_timeout_seconds)
    except asyncio.CancelledError as exc:
        raise HTTPException(status_code=499, detail="Chat turn was cancelled.") from exc
    except TimeoutError as exc:
        task.cancel()
        raise HTTPException(
            status_code=504,
            detail=(
                "JARVIS xu ly turn qua lau va da bi timeout. "
                "Hay thu lai voi cau hoi gon hon hoac doi model local on dinh hon."
            ),
        ) from exc
    finally:
        if _CHAT_TASKS.get(task_key) is task:
            _CHAT_TASKS.pop(task_key, None)


@app.post("/chat/cancel")
async def chat_cancel(payload: ChatCancelRequest) -> dict[str, Any]:
    task_key = _chat_task_key(payload.session_id)
    task = _CHAT_TASKS.get(task_key)
    if task is None or task.done():
        return {"status": "idle", "session_id": task_key, "cancelled": False}
    task.cancel()
    return {"status": "cancelling", "session_id": task_key, "cancelled": True}


@app.get("/chat/events")
async def chat_events(
    since: str | None = Query(None),
    limit: int = Query(30, ge=1, le=100),
    session_id: str | None = Query(None),
) -> dict[str, Any]:
    items = _recent_chat_events(since=since, limit=limit, session_id=session_id)
    return {
        "generated_at": _utc_now(),
        "items": items,
    }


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
