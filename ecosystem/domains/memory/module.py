from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from .history import ChatHistory, chat_history_path
from .knowledge import KnowledgeBase
from .navigation import NavigationMemory


class MemoryKnowledgeModule:
    def __init__(
        self,
        *,
        settings=None,
        history_factory: Callable[[Any, str | None], ChatHistory] | None = None,
        knowledge_base_factory: Callable[[], KnowledgeBase] | None = None,
        navigation_memory_factory: Callable[..., NavigationMemory] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._history_factory = history_factory or self._default_history_factory
        self._knowledge_base_factory = knowledge_base_factory or KnowledgeBase
        self._navigation_memory_factory = navigation_memory_factory or NavigationMemory

    def history(self, session_id: str | None = None):
        return self._history_factory(self.settings, session_id)

    def knowledge_base(self):
        return self._knowledge_base_factory()

    def navigation_memory(self):
        return self._navigation_memory_factory(settings=self.settings)

    def parse_navigation_save_request(self, navigation_memory, message: str):
        return navigation_memory.parse_save_request(message)

    def parse_preferred_site_save_request(self, navigation_memory, message: str):
        return navigation_memory.parse_preferred_site_save_request(message)

    def upsert_navigation_destination(self, navigation_memory, request):
        return navigation_memory.upsert_destination(request)

    def upsert_preferred_site(self, navigation_memory, request):
        return navigation_memory.upsert_preferred_site(request)

    def parse_navigation_read_request(self, navigation_memory, message: str, **kwargs):
        return navigation_memory.parse_read_request(message, **kwargs)

    def parse_navigation_interaction_request(self, navigation_memory, message: str, **kwargs):
        return navigation_memory.parse_interaction_request(message, **kwargs)

    def parse_navigation_workflow_clauses(self, navigation_memory, message: str):
        return navigation_memory.parse_workflow_clauses(message)

    def resolve_navigation_open_target(self, navigation_memory, query: str):
        return navigation_memory.resolve_open_target(query)

    def list_recent_turns(self, history, *, limit: int | None = None):
        return history.list_recent(limit=limit)

    def recent_context(self, history, *, limit: int = 5) -> str:
        return history.get_recent(limit=limit)

    def save_history_message(self, history, role: str, message: str, *, meta: dict[str, Any] | None = None) -> None:
        history.save(role, message, meta=meta)

    async def search_knowledge(
        self,
        kb,
        query: str,
        *,
        top_k: int | None = None,
        profile_id: str | None = None,
        to_thread_runner=asyncio.to_thread,
    ):
        return await to_thread_runner(kb.search, query, top_k=top_k, profile_id=profile_id)

    async def build_knowledge_context(
        self,
        kb,
        query: str,
        *,
        top_k: int | None = None,
        profile_id: str | None = None,
        to_thread_runner=asyncio.to_thread,
    ) -> str:
        return await to_thread_runner(kb.build_context, query, top_k=top_k, profile_id=profile_id)

    async def recover_knowledge(
        self,
        kb,
        query: str,
        *,
        top_k: int | None = None,
        profile_id: str | None = None,
        to_thread_runner=asyncio.to_thread,
    ) -> dict[str, Any]:
        context = await self.build_knowledge_context(
            kb,
            query,
            top_k=top_k,
            profile_id=profile_id,
            to_thread_runner=to_thread_runner,
        )
        hits = await self.search_knowledge(
            kb,
            query,
            top_k=top_k,
            profile_id=profile_id,
            to_thread_runner=to_thread_runner,
        )
        return {"context": context, "hits": hits}

    def assess_grounding(self, kb, knowledge_hits: list[Any], **kwargs) -> dict[str, Any]:
        return kb.assess_grounding(knowledge_hits, **kwargs)

    def primary_lane(self, kb) -> str | None:
        return str((getattr(kb, "last_query_plan", {}) or {}).get("primary_lane") or "").strip() or None

    def knowledge_conflict_score(self, kb) -> float:
        return float(getattr(kb, "knowledge_conflict_score", 0.0) or 0.0)

    def runtime_snapshot(self) -> dict[str, Any]:
        health = self.health_snapshot()
        return {
            "updated_at": health.updated_at or datetime.now(timezone.utc).isoformat(),
            "status": health.status,
            "available": health.available,
            "detail": health.detail,
            "counters": dict(health.counters or {}),
            "evidence": dict(health.evidence or {}),
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="memory_knowledge",
            module_version="0.1.0",
            enabled=True,
            owner="memory-knowledge",
            capabilities=[
                CapabilityDescriptor(
                    name="memory_knowledge.chat_history",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=15,
                    failure_categories=["permission_denied", "invalid_request"],
                    input_schema={"type": "object", "properties": {"session_id": {"type": "string"}}},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["memory.history.read", "memory.history.write"],
                ),
                CapabilityDescriptor(
                    name="memory_knowledge.retrieve_context",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["verification_failed", "invalid_request"],
                    input_schema={"type": "object", "required": ["query"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["memory.retrieval.search", "memory.retrieval.context"],
                ),
                CapabilityDescriptor(
                    name="memory_knowledge.navigation_memory",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["permission_denied", "invalid_request"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["memory.navigation.read", "memory.navigation.write"],
                ),
            ],
            health_endpoint="memory_knowledge.health_snapshot",
            task_types=[
                "memory_knowledge.chat_history",
                "memory_knowledge.retrieve_context",
                "memory_knowledge.navigation_memory",
            ],
            status="available",
            auth_status="not_required",
        )

    def health_snapshot(self) -> HealthSnapshot:
        knowledge_base = self.knowledge_base()
        knowledge_status = knowledge_base.status() if hasattr(knowledge_base, "status") else {}
        navigation_memory = self.navigation_memory()
        history_path = chat_history_path(Path(self.settings.runtime_dir) / "state")
        local_root = str(((knowledge_status.get("roots") or {}).get("local")) or self.settings.knowledge_dir)
        external_root = str(((knowledge_status.get("roots") or {}).get("external_brain")) or self.settings.external_brain_dir)
        document_count = int(knowledge_status.get("documents") or 0)
        navigation_path = str(getattr(navigation_memory, "storage_path", ""))
        return HealthSnapshot(
            status="available",
            available=True,
            detail=f"documents={document_count} | local_root={local_root} | navigation_path={navigation_path}",
            counters={
                "document_count": document_count,
                "local_zone_count": len((knowledge_status.get("zones") or {})),
                "lane_count": len((knowledge_status.get("lanes") or {})),
            },
            evidence={
                "roots": {
                    "local": local_root,
                    "external_brain": external_root,
                },
                "chat_history_path": str(history_path),
                "navigation_path": navigation_path,
            },
        )

    @staticmethod
    def _default_history_factory(settings, session_id: str | None = None) -> ChatHistory:
        return ChatHistory(chat_history_path(Path(settings.runtime_dir) / "state", session_id))
