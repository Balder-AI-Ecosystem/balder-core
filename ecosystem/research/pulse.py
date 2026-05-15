from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import get_model_roles
from ecosystem.observability.events import emit_event
from ecosystem.research.crawlers import LiveSignalCrawler
from ecosystem.research.health import SourceHealthMonitor, SourceHealthRecord
from ecosystem.research.source_registry import get_source_spec, infer_source_spec, list_sources, write_source_registry
from ecosystem.research.triage import SignalTriageAgent
from ecosystem.research.world_brain import WorldBrainPromotionPipeline


SYSTEM_KEYWORDS = {
    "agent",
    "agents",
    "llm",
    "rag",
    "retrieval",
    "prompt",
    "memory",
    "benchmark",
    "evaluation",
    "observability",
    "orchestrator",
    "planning",
    "routing",
    "reasoning",
    "tool",
    "safety",
}
CAPACITY_BLOCKERS = {
    "70b",
    "32b",
    "multimodal",
    "video",
    "vision-language",
    "distributed training",
    "gpu cluster",
    "1m context",
    "long context",
    "fine-tuning at scale",
}
SCENARIO_HINTS = {
    "readable_language_hint_prompt": {"prompt", "instruction", "portability", "encoding"},
    "readable_model_error_message": {"robustness", "reliability", "error", "fallback"},
}
TOKEN_RE = re.compile(r"[a-zA-Z0-9_\-]{3,}")


@dataclass
class ResearchOpportunity:
    opportunity_id: str
    title: str
    source_url: str
    published: str
    source_type: str
    trust_score: float
    novelty_score: float
    impact_score: float
    relevance_score: float
    category: str
    ceiling_status: str
    ceiling_fit: str
    action: str
    rationale: str
    mapped_scenario_id: str | None
    goal: str
    dedup_key: str
    source_id: str = "unknown"
    verification_status: str = "VERIFIED"
    verification_score: int = 3
    triage_method: str = "heuristic"


@dataclass
class ResearchQueueItem:
    queue_id: str
    signal_id: str
    method_link: str | None
    priority: float
    why_now: str


@dataclass
class ResearchPulseResult:
    run_id: str
    store_path: str
    queue_path: str
    report_path: str
    fetched_count: int
    rejected_count: int
    actionable_count: int
    deferred_count: int
    study_count: int
    study_queue_path: str
    experiment_queue_path: str
    capacity_backlog_path: str
    source_registry_path: str
    source_coverage_path: str
    source_health_path: str
    rejected_signals_path: str
    opportunities: list[ResearchOpportunity]
    promotion_manifest_path: str | None = None
    gap_backlog_path: str | None = None
    raw_signal_paths: list[str] = field(default_factory=list)
    filtered_record_paths: list[str] = field(default_factory=list)
    canonical_record_paths: list[str] = field(default_factory=list)


class ResearchPulseManager:
    def __init__(
        self,
        client=None,
        crawler: LiveSignalCrawler | None = None,
        triage_agent: SignalTriageAgent | None = None,
        *,
        external_brain_dir: Path | None = None,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
    ) -> None:
        self.settings = get_settings()
        self.client = client
        self.crawler = crawler or LiveSignalCrawler(timeout_seconds=self.settings.research_timeout_seconds)
        self.triage_agent = triage_agent or SignalTriageAgent(client, get_model_roles())
        self.external_brain_dir = external_brain_dir or self.settings.external_brain_dir
        self.state_dir = state_dir or self.settings.state_dir
        self.outputs_dir = outputs_dir or self.settings.outputs_dir

    async def run(
        self,
        goals: list[str],
        profile,
        *,
        seed_papers: list[dict[str, Any]] | None = None,
        max_results_per_goal: int = 3,
    ) -> ResearchPulseResult:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        raw_papers, source_fetches = (
            (seed_papers, self._seed_source_fetches(seed_papers))
            if seed_papers is not None
            else self._fetch_papers(goals, max_results_per_goal)
        )
        normalized = [self._normalize_paper(item) for item in raw_papers]
        triage_result = await self.triage_agent.classify_batch(normalized)
        accepted_signals = triage_result["accepted"]
        rejected_signals = triage_result["rejected"]
        existing_keys = self._load_existing_signal_keys()
        opportunities = []
        for index, paper in enumerate(accepted_signals):
            goal = self._best_goal_match(goals, paper)
            opportunity = self._classify_paper(run_id, index, paper, goal, profile, existing_keys)
            existing_keys.add(opportunity.dedup_key)
            opportunities.append(opportunity)

        store_path = self._write_store(run_id, accepted_signals, opportunities, rejected_signals)
        queue_path = self._write_queue(opportunities)
        study_queue_path, experiment_queue_path, capacity_backlog_path = self._write_split_queues(opportunities)
        source_registry_path = write_source_registry(self.state_dir / "source_registry.json")
        source_coverage_path = self._write_source_coverage(accepted_signals, opportunities, rejected_signals)
        source_health_path = self._write_source_health(source_fetches, accepted_signals, rejected_signals)
        rejected_signals_path = SourceHealthMonitor(state_dir=self.state_dir).write_rejections(rejected_signals)
        promotion_result = WorldBrainPromotionPipeline(
            external_brain_dir=self.external_brain_dir,
            state_dir=self.state_dir,
        ).promote(
            run_id=run_id,
            signals=accepted_signals,
            opportunities=opportunities,
            goals=goals,
        )
        report_path = self._write_report(
            run_id,
            goals,
            accepted_signals,
            opportunities,
            store_path,
            queue_path,
            rejected_signals,
            total_fetched_count=len(raw_papers),
            promoted_count=promotion_result.promoted_count,
            gap_backlog_path=promotion_result.gap_backlog_path,
        )

        emit_event(
            "progress",
            {
                "step": "RESEARCH_PULSE",
                "message": (
                    f"Processed {len(raw_papers)} external signal(s), kept {len(accepted_signals)} and rejected "
                    f"{len(rejected_signals)} after triage."
                ),
                "report_path": report_path,
                "queue_path": queue_path,
                "promotion_manifest_path": promotion_result.manifest_path,
            },
        )
        return ResearchPulseResult(
            run_id=run_id,
            store_path=store_path,
            queue_path=queue_path,
            report_path=report_path,
            fetched_count=len(raw_papers),
            rejected_count=len(rejected_signals),
            actionable_count=sum(1 for item in opportunities if item.action == "queue_experiment"),
            deferred_count=sum(1 for item in opportunities if item.action == "defer_capacity"),
            study_count=sum(1 for item in opportunities if item.action == "study_only"),
            study_queue_path=study_queue_path,
            experiment_queue_path=experiment_queue_path,
            capacity_backlog_path=capacity_backlog_path,
            source_registry_path=source_registry_path,
            source_coverage_path=source_coverage_path,
            source_health_path=source_health_path,
            rejected_signals_path=rejected_signals_path,
            opportunities=opportunities,
            promotion_manifest_path=promotion_result.manifest_path,
            gap_backlog_path=promotion_result.gap_backlog_path,
            raw_signal_paths=promotion_result.raw_signal_paths,
            filtered_record_paths=promotion_result.filtered_record_paths,
            canonical_record_paths=promotion_result.canonical_record_paths,
        )

    def _fetch_papers(self, goals: list[str], max_results_per_goal: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        seen: set[str] = set()
        papers: list[dict[str, Any]] = []
        source_fetches: list[dict[str, Any]] = []
        max_results = min(max_results_per_goal, self.settings.research_max_items_per_source)
        for source in self._enabled_sources():
            try:
                fetched = self.crawler.fetch_source(source, goals, max_results=max_results)
                valid = [item for item in fetched if not item.get("error")]
                errors = [str(item.get("error") or "") for item in fetched if item.get("error")]
                if errors and not valid:
                    status = "error"
                elif errors:
                    status = "degraded"
                else:
                    status = "healthy"
                source_fetches.append(
                    {
                        "source_id": source.source_id,
                        "label": source.label,
                        "source_type": source.source_type,
                        "trust_score": source.trust_score,
                        "requires_triage": source.requires_triage,
                        "status": status,
                        "harvested_count": len(valid),
                        "last_error": errors[0] if errors else None,
                    }
                )
            except Exception as exc:
                valid = []
                source_fetches.append(
                    {
                        "source_id": source.source_id,
                        "label": source.label,
                        "source_type": source.source_type,
                        "trust_score": source.trust_score,
                        "requires_triage": source.requires_triage,
                        "status": "error",
                        "harvested_count": 0,
                        "last_error": str(exc),
                    }
                )
            for paper in valid:
                url = str(paper.get("url") or "")
                key = url or str(paper.get("title") or "")
                if not key or key in seen:
                    continue
                seen.add(key)
                papers.append(paper)
        return papers, source_fetches

    def _normalize_paper(self, paper: dict[str, Any]) -> dict[str, Any]:
        source_spec = self._resolve_source_spec(paper)
        return {
            "title": str(paper.get("title") or "").strip(),
            "summary": str(paper.get("summary") or "").strip(),
            "published": str(paper.get("published") or ""),
            "url": str(paper.get("url") or ""),
            "authors": [str(author) for author in paper.get("authors", []) if str(author).strip()],
            "source_id": source_spec.source_id,
            "source_type": source_spec.source_type,
            "trust_score": source_spec.trust_score,
            "requires_triage": source_spec.requires_triage,
        }

    def _best_goal_match(self, goals: list[str], paper: dict[str, Any]) -> str:
        haystack_tokens = set(self._tokenize(f"{paper['title']} {paper['summary']}"))
        best_goal = goals[0] if goals else "AI"
        best_score = -1
        for goal in goals:
            score = len(set(self._tokenize(goal)).intersection(haystack_tokens))
            if score > best_score:
                best_score = score
                best_goal = goal
        return best_goal

    def _classify_paper(
        self,
        run_id: str,
        index: int,
        paper: dict[str, Any],
        goal: str,
        profile,
        existing_keys: set[str],
    ) -> ResearchOpportunity:
        haystack = f"{paper['title']} {paper['summary']}".lower()
        tokens = set(self._tokenize(haystack))
        relevance = len(tokens.intersection(SYSTEM_KEYWORDS)) / max(1, len(SYSTEM_KEYWORDS) / 3)
        relevance_score = round(min(1.0, relevance), 3)
        source_spec = self._resolve_source_spec(paper)
        dedup_key = str(paper["url"] or paper["title"]).strip().lower()
        novelty_score = 0.15 if dedup_key in existing_keys else 0.78

        mapped_scenario_id = None
        for scenario_id, hints in SCENARIO_HINTS.items():
            if tokens.intersection(hints):
                mapped_scenario_id = scenario_id
                break

        blocked_by_capacity = any(marker in haystack for marker in CAPACITY_BLOCKERS)
        if blocked_by_capacity:
            ceiling_status = "deferred_capacity"
            action = "defer_capacity"
            rationale = "The research signal implies capabilities that exceed the current physical/runtime ceiling."
        elif mapped_scenario_id:
            ceiling_status = "fits_current_ceiling"
            action = "queue_experiment"
            rationale = "The research signal maps to an existing safe playbook/scenario and fits within the current ceiling."
        elif relevance_score >= 0.2:
            ceiling_status = "fits_current_ceiling"
            action = "study_only"
            rationale = "The research signal is relevant to the system, but no safe execution playbook is available yet."
        else:
            ceiling_status = "out_of_scope"
            action = "ignore"
            rationale = "The research signal is too weakly related to the current system goals."

        category = "system_optimization" if relevance_score >= 0.2 else "general_research"
        impact_score = round(min(1.0, relevance_score * 0.55 + source_spec.trust_score * 0.30 + novelty_score * 0.15), 3)
        return ResearchOpportunity(
            opportunity_id=f"{run_id}-{index}",
            source_id=source_spec.source_id,
            title=paper["title"],
            source_url=paper["url"],
            published=paper["published"],
            source_type=source_spec.source_type,
            trust_score=round(source_spec.trust_score, 3),
            verification_status=str(paper.get("verification", {}).get("status") or "VERIFIED"),
            verification_score=int(paper.get("verification", {}).get("score") or 3),
            triage_method=str(paper.get("verification", {}).get("method") or "heuristic"),
            novelty_score=round(novelty_score, 3),
            impact_score=impact_score,
            relevance_score=relevance_score,
            category=category,
            ceiling_status=ceiling_status,
            ceiling_fit=ceiling_status,
            action=action,
            rationale=rationale,
            mapped_scenario_id=mapped_scenario_id,
            goal=goal,
            dedup_key=dedup_key,
        )

    def _write_store(
        self,
        run_id: str,
        papers: list[dict[str, Any]],
        opportunities: list[ResearchOpportunity],
        rejected_signals: list[dict[str, Any]],
    ) -> str:
        date_dir = self.external_brain_dir / "knowledge_expansion" / "auto_updates" / run_id
        date_dir.mkdir(parents=True, exist_ok=True)
        path = date_dir / "research_pulse.json"
        payload = {
            "run_id": run_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "papers": papers,
            "rejected_signals": rejected_signals,
            "opportunities": [asdict(item) for item in opportunities],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _write_queue(self, opportunities: list[ResearchOpportunity]) -> str:
        path = self.state_dir / "external_research_queue.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        queued = [asdict(item) for item in opportunities if item.action in {"queue_experiment", "study_only", "defer_capacity"}]
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "items": queued,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _write_split_queues(self, opportunities: list[ResearchOpportunity]) -> tuple[str, str, str]:
        study_items = [self._queue_item(item) for item in opportunities if item.action == "study_only"]
        experiment_items = [self._queue_item(item) for item in opportunities if item.action == "queue_experiment"]
        capacity_items = [self._queue_item(item) for item in opportunities if item.action == "defer_capacity"]
        return (
            self._write_named_queue("study_queue.json", study_items),
            self._write_named_queue("experiment_queue.json", experiment_items),
            self._write_named_queue("capacity_backlog.json", capacity_items),
        )

    def _write_named_queue(self, filename: str, items: list[ResearchQueueItem]) -> str:
        path = self.state_dir / filename
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "items": [asdict(item) for item in items],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _queue_item(self, item: ResearchOpportunity) -> ResearchQueueItem:
        return ResearchQueueItem(
            queue_id=f"queue-{item.opportunity_id}",
            signal_id=item.opportunity_id,
            method_link=f"method::{item.title}",
            priority=round(item.impact_score * item.trust_score, 3),
            why_now=item.rationale,
        )

    def _write_report(
        self,
        run_id: str,
        goals: list[str],
        papers: list[dict[str, Any]],
        opportunities: list[ResearchOpportunity],
        store_path: str,
        queue_path: str,
        rejected_signals: list[dict[str, Any]],
        total_fetched_count: int,
        promoted_count: int,
        gap_backlog_path: str,
    ) -> str:
        path = self.outputs_dir / f"research_pulse_{run_id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Research Pulse Report",
            "",
            f"- Run ID: `{run_id}`",
            f"- Goals: {', '.join(goals) if goals else 'AI'}",
            f"- Stored signals: `{store_path}`",
            f"- Queue: `{queue_path}`",
            f"- Signals fetched: `{total_fetched_count}`",
            f"- Signals kept after triage: `{len(papers)}`",
            f"- Signals rejected after triage: `{len(rejected_signals)}`",
            f"- Canonical world records promoted: `{promoted_count}`",
            f"- Knowledge gap backlog: `{gap_backlog_path}`",
            "",
        ]
        if not opportunities:
            lines.append("No external signals were fetched or normalized.")
        else:
            for item in opportunities:
                lines.extend(
                    [
                        f"## {item.title or item.opportunity_id}",
                        "",
                        f"- Goal match: `{item.goal}`",
                        f"- Action: `{item.action}`",
                        f"- Source type: `{item.source_type}`",
                        f"- Trust score: `{item.trust_score}`",
                        f"- Verification: `{item.verification_status}` ({item.verification_score}/5 via {item.triage_method})",
                        f"- Novelty score: `{item.novelty_score}`",
                        f"- Impact score: `{item.impact_score}`",
                        f"- Ceiling status: `{item.ceiling_status}`",
                        f"- Relevance score: `{item.relevance_score}`",
                        f"- Scenario hint: `{item.mapped_scenario_id or 'none'}`",
                        f"- Rationale: {item.rationale}",
                        "",
                    ]
                )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _tokenize(self, text: str) -> list[str]:
        return [match.group(0).lower() for match in TOKEN_RE.finditer(text)]

    def _load_existing_signal_keys(self) -> set[str]:
        keys: set[str] = set()
        for filename in ("external_research_queue.json", "method_registry.json"):
            path = self.state_dir / filename
            if not path.exists():
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for item in payload.get("items", []):
                source_url = str(item.get("source_url") or item.get("evidence", {}).get("source_url") or "").strip().lower()
                title = str(item.get("title") or item.get("name") or "").strip().lower()
                if source_url:
                    keys.add(source_url)
                elif title:
                    keys.add(title)
        return keys

    def _write_source_coverage(
        self,
        normalized: list[dict[str, Any]],
        opportunities: list[ResearchOpportunity],
        rejected_signals: list[dict[str, Any]],
    ) -> str:
        path = self.state_dir / "source_coverage.json"
        coverage: dict[str, dict[str, Any]] = {}
        for paper in normalized:
            source = self._resolve_source_spec(paper)
            bucket = coverage.setdefault(
                source.source_id,
                {"label": source.label, "source_type": source.source_type, "harvested": 0, "actionable": 0, "study_only": 0, "rejected": 0},
            )
            bucket["harvested"] += 1
        for item in opportunities:
            source = infer_source_spec(item.source_url)
            bucket = coverage.setdefault(
                source.source_id,
                {"label": source.label, "source_type": source.source_type, "harvested": 0, "actionable": 0, "study_only": 0, "rejected": 0},
            )
            if item.action == "queue_experiment":
                bucket["actionable"] += 1
            if item.action == "study_only":
                bucket["study_only"] += 1
        for item in rejected_signals:
            source = self._resolve_source_spec(item)
            bucket = coverage.setdefault(
                source.source_id,
                {"label": source.label, "source_type": source.source_type, "harvested": 0, "actionable": 0, "study_only": 0, "rejected": 0},
            )
            bucket["rejected"] += 1

        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "items": [{"source_id": source_id, **details} for source_id, details in sorted(coverage.items())],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _resolve_source_spec(self, paper: dict[str, Any]):
        source_id = str(paper.get("source_id") or "").strip()
        if source_id:
            source = get_source_spec(source_id)
            if source.source_id != "unknown":
                return source
        return infer_source_spec(str(paper.get("url") or ""))

    def _enabled_sources(self):
        source_ids = list(self.settings.research_source_ids)
        if not source_ids:
            return list(list_sources())
        return [get_source_spec(source_id) for source_id in source_ids if get_source_spec(source_id).source_id != "unknown"]

    def _seed_source_fetches(self, seed_papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for paper in seed_papers:
            source = self._resolve_source_spec(paper)
            bucket = grouped.setdefault(
                source.source_id,
                {
                    "source_id": source.source_id,
                    "label": source.label,
                    "source_type": source.source_type,
                    "trust_score": source.trust_score,
                    "requires_triage": source.requires_triage,
                    "status": "healthy",
                    "harvested_count": 0,
                    "last_error": None,
                },
            )
            bucket["harvested_count"] += 1
        return list(grouped.values())

    def _write_source_health(
        self,
        source_fetches: list[dict[str, Any]],
        accepted_signals: list[dict[str, Any]],
        rejected_signals: list[dict[str, Any]],
    ) -> str:
        now = datetime.now(timezone.utc).isoformat()
        accepted_counts = self._count_by_source(accepted_signals)
        rejected_counts = self._count_by_source(rejected_signals)
        records: list[SourceHealthRecord] = []
        for item in source_fetches:
            harvested_count = int(item.get("harvested_count") or 0)
            accepted_count = accepted_counts.get(str(item.get("source_id") or ""), 0)
            rejected_count = rejected_counts.get(str(item.get("source_id") or ""), 0)
            status = str(item.get("status") or "unknown")
            records.append(
                SourceHealthRecord(
                    source_id=str(item.get("source_id") or "unknown"),
                    label=str(item.get("label") or "Unknown"),
                    source_type=str(item.get("source_type") or "unknown"),
                    trust_score=float(item.get("trust_score") or 0.0),
                    status=status,
                    last_checked_at=now,
                    last_success_at=now if status in {"healthy", "degraded"} and harvested_count > 0 else None,
                    harvested_count=harvested_count,
                    accepted_count=accepted_count,
                    rejected_count=rejected_count,
                    error_count=1 if status == "error" else 0,
                    last_error=str(item.get("last_error") or "") or None,
                    requires_triage=bool(item.get("requires_triage")),
                )
            )
        return SourceHealthMonitor(state_dir=self.state_dir).write(records)

    def _count_by_source(self, items: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in items:
            source = self._resolve_source_spec(item)
            counts[source.source_id] = counts.get(source.source_id, 0) + 1
        return counts
