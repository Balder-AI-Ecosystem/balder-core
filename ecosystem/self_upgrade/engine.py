from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import shutil
import sys
import time
import os
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import LLMClient, get_model_roles
from ecosystem.observability.events import emit_event
from ecosystem.intelligence.agents.types import coerce_bool, coerce_float, coerce_text


COPY_IGNORE_NAMES = {
    ".git",
    ".venv",
    "venv",
    ".pytest_cache",
    ".mypy_cache",
    "__pycache__",
    "node_modules",
}
COPY_IGNORE_SUFFIXES = {".pyc", ".pyo", ".new"}
COPY_IGNORE_RELATIVE_PREFIXES = (
    "runtime/logs",
    "runtime/tmp",
    "runtime/models",
)
COPY_IGNORE_FILES = {".env"}


@dataclass
class CommandSpec:
    label: str
    argv: list[str]
    timeout_seconds: int = 180


@dataclass
class CommandResult:
    label: str
    argv: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration_seconds: float

    @property
    def passed(self) -> bool:
        return self.returncode == 0


@dataclass
class WorkspaceEvaluation:
    name: str
    root: str
    commands: list[CommandResult]

    @property
    def passed(self) -> bool:
        return all(command.passed for command in self.commands)


@dataclass
class ScenarioPlan:
    scenario_id: str
    title: str
    summary: str
    rationale: str
    allowed_paths: list[str]
    success_criteria: list[str]
    confidence: float
    planner_mode: str


@dataclass
class PlanReview:
    approved: bool
    score: float
    reasoning: str
    reviewer_mode: str


@dataclass
class PromotionResult:
    attempted: bool
    applied_paths: list[str] = field(default_factory=list)
    workspace_evaluation: WorkspaceEvaluation | None = None
    rollback_triggered: bool = False
    success: bool = False
    reasoning: str = ""
    rollback_tier: str = "none"
    rollback_manifest_path: str | None = None


@dataclass
class SelfUpgradeRunResult:
    run_id: str
    goal: str
    selected_plan: ScenarioPlan | None
    review: PlanReview | None
    baseline: WorkspaceEvaluation | None
    candidate: WorkspaceEvaluation | None
    promotion: PromotionResult
    timeline: list[dict[str, Any]]
    report_path: str


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    priority: int
    title: str
    summary: str
    rationale: str
    allowed_paths: tuple[str, ...]
    success_criteria: tuple[str, ...]
    detect: Callable[[Path], bool]
    apply: Callable[[Path], list[str]]

    def commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(
                label="unit_tests",
                argv=[sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                timeout_seconds=240,
            ),
        ]


def _contains_non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _replace_block(text: str, start_marker: str, end_marker: str, replacement: str) -> str:
    start = text.find(start_marker)
    if start < 0:
        raise ValueError(f"Unable to locate block start marker: {start_marker}")
    end = text.find(end_marker, start)
    if end < 0:
        raise ValueError(f"Unable to locate block end marker: {end_marker}")
    return text[:start] + replacement.rstrip() + "\n\n" + text[end:].lstrip("\n")


@contextmanager
def _managed_workspace(run_root: Path):
    try:
        yield
    except Exception:
        if run_root.exists():
            shutil.rmtree(run_root, ignore_errors=True)
        raise


_ORCHESTRATOR_PROMPT_UTILS_REL = "ecosystem/runtime/orchestrator_prompt_utils.py"
_FORMAT_MODEL_ERROR_START = "def _format_model_error(exc: Exception) -> str:"


def _orchestrator_prompt_utils_path(root: Path) -> Path:
    return root / _ORCHESTRATOR_PROMPT_UTILS_REL


def _slice_format_model_error_function(text: str) -> tuple[int, int] | None:
    start = text.find(_FORMAT_MODEL_ERROR_START)
    if start < 0:
        return None
    end = text.find("\n\ndef ", start)
    if end < 0:
        end = len(text)
    return (start, end)


def _detect_readable_model_error(root: Path) -> bool:
    target = _orchestrator_prompt_utils_path(root)
    if not target.exists():
        return False
    text = target.read_text(encoding="utf-8", errors="replace")
    bounds = _slice_format_model_error_function(text)
    if not bounds:
        return False
    start, end = bounds
    return _contains_non_ascii(text[start:end])


def _apply_readable_model_error(root: Path) -> list[str]:
    target = _orchestrator_prompt_utils_path(root)
    text = target.read_text(encoding="utf-8", errors="replace")
    replacement = """def _format_model_error(exc: Exception) -> str:
    detail = str(exc).strip() or exc.__class__.__name__
    return (
        "Local model request failed or is still loading. "
        f"JARVIS chua nhan duoc phan hoi on dinh tu model cuc bo. Chi tiet: {detail}"
    )"""
    bounds = _slice_format_model_error_function(text)
    if not bounds:
        raise ValueError(f"Unable to locate {_FORMAT_MODEL_ERROR_START} in {target}")
    start, end = bounds
    new_text = text[:start] + replacement.rstrip() + "\n\n" + text[end:].lstrip("\n")
    target.write_text(new_text, encoding="utf-8")
    return [_ORCHESTRATOR_PROMPT_UTILS_REL]


def _detect_readable_language_hint(root: Path) -> bool:
    target = _orchestrator_prompt_utils_path(root)
    if not target.exists():
        return False
    text = target.read_text(encoding="utf-8", errors="replace")
    marker = "IMPORTANT: Always answer in Vietnamese"
    if marker not in text:
        return False
    line = next((line for line in text.splitlines() if marker in line), "")
    return _contains_non_ascii(line)


def _apply_readable_language_hint(root: Path) -> list[str]:
    target = _orchestrator_prompt_utils_path(root)
    text = target.read_text(encoding="utf-8", errors="replace")
    marker = '"IMPORTANT: Always answer in Vietnamese'
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if marker in line:
            lines[index] = '        "IMPORTANT: Always answer in Vietnamese (Tieng Viet) unless the user explicitly asks for another language.",'
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return [_ORCHESTRATOR_PROMPT_UTILS_REL]
    raise ValueError("Unable to find the Vietnamese language hint line for replacement")


SCENARIOS: tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        scenario_id="readable_model_error_message",
        priority=100,
        title="Normalize the user-facing model error message to ASCII-safe output",
        summary="Replace the Unicode-heavy local-model error string with an ASCII-safe Vietnamese message that survives narrow console encodings.",
        rationale="This path is user-facing, low risk, isolated to one helper function, and easy to validate with an objective benchmark.",
        allowed_paths=(_ORCHESTRATOR_PROMPT_UTILS_REL,),
        success_criteria=(
            "Core unit tests still pass.",
            "The dedicated self-upgrade benchmark for model error readability passes.",
        ),
        detect=_detect_readable_model_error,
        apply=_apply_readable_model_error,
    ),
    ScenarioSpec(
        scenario_id="readable_language_hint_prompt",
        priority=80,
        title="Normalize the language hint system prompt to ASCII-safe output",
        summary="Replace the Unicode-heavy Vietnamese language hint in the orchestrator system prompt with an ASCII-safe string.",
        rationale="This is low risk and improves prompt portability, but it is less important than fixing a user-facing runtime error path.",
        allowed_paths=(_ORCHESTRATOR_PROMPT_UTILS_REL,),
        success_criteria=(
            "Core unit tests still pass.",
            "The dedicated self-upgrade benchmark for prompt readability passes.",
        ),
        detect=_detect_readable_language_hint,
        apply=_apply_readable_language_hint,
    ),
)


class SafeSelfUpgradePipeline:
    def __init__(self, client: LLMClient | None = None) -> None:
        self.settings = get_settings()
        self.client = client or LLMClient()
        self.timeline: list[dict[str, Any]] = []
        self.run_root: Path | None = None
        keep_workspace = str(os.getenv("AUTOBOT_KEEP_SELF_UPGRADE_WORKSPACE", "")).strip().lower()
        self._keep_workspace = keep_workspace in {"1", "true", "yes", "on"}

    async def run(self, goal: str, *, allow_promotion: bool) -> SelfUpgradeRunResult:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.run_root = self.settings.tmp_dir / "self_upgrade_runs" / run_id
        snapshot_root = self.run_root / "snapshot"
        baseline_root = self.run_root / "baseline"
        candidate_root = self.run_root / "candidate"
        report_path = self.settings.outputs_dir / f"safe_self_upgrade_report_{run_id}.md"
        try:
            self._note("SELF_UPGRADE_START", f"Starting safe self-upgrade run {run_id}.", {"goal": goal})
            self._prepare_workspace(snapshot_root, baseline_root, candidate_root)

            scenarios = self._discover_scenarios(snapshot_root)
            if not scenarios:
                review = PlanReview(
                    approved=False,
                    score=0.0,
                    reasoning="No safe self-upgrade scenario was detected in the current repository snapshot.",
                    reviewer_mode="rule_only",
                )
                result = SelfUpgradeRunResult(
                    run_id=run_id,
                    goal=goal,
                    selected_plan=None,
                    review=review,
                    baseline=None,
                    candidate=None,
                    promotion=PromotionResult(attempted=False, success=False, reasoning=review.reasoning),
                    timeline=self.timeline,
                    report_path=str(report_path),
                )
                self._write_report(result, report_path)
                return result

            plan = await self._build_plan(goal, scenarios)
            review = await self._review_plan(plan, scenarios)
            if not review.approved:
                result = SelfUpgradeRunResult(
                    run_id=run_id,
                    goal=goal,
                    selected_plan=plan,
                    review=review,
                    baseline=None,
                    candidate=None,
                    promotion=PromotionResult(attempted=False, success=False, reasoning=review.reasoning),
                    timeline=self.timeline,
                    report_path=str(report_path),
                )
                self._write_report(result, report_path)
                return result

            scenario = next(spec for spec in scenarios if spec.scenario_id == plan.scenario_id)
            self._note(
                "SELF_UPGRADE_APPLY_CANDIDATE",
                f"Applying scenario '{scenario.scenario_id}' to isolated candidate workspace.",
                {"scenario_id": scenario.scenario_id},
            )
            scenario.apply(candidate_root)

            baseline = await self._evaluate_workspace("baseline", baseline_root, scenario.commands())
            candidate = await self._evaluate_workspace("candidate", candidate_root, scenario.commands())
            comparison = self._compare_results(baseline, candidate, scenario)

            if not comparison["approved_for_promotion"]:
                promotion = PromotionResult(
                    attempted=False,
                    success=False,
                    reasoning=comparison["reasoning"],
                )
            else:
                promotion = await self._promote_to_real_workspace(scenario, allow_promotion)

            result = SelfUpgradeRunResult(
                run_id=run_id,
                goal=goal,
                selected_plan=plan,
                review=review,
                baseline=baseline,
                candidate=candidate,
                promotion=promotion,
                timeline=self.timeline,
                report_path=str(report_path),
            )
            self._write_report(result, report_path)
            return result
        finally:
            if self.run_root is not None and self.run_root.exists() and not self._keep_workspace:
                shutil.rmtree(self.run_root, ignore_errors=True)

    def _prepare_workspace(self, snapshot_root: Path, baseline_root: Path, candidate_root: Path) -> None:
        if self.run_root is None:
            raise RuntimeError("run_root is not initialized")
        with _managed_workspace(self.run_root):
            self.run_root.mkdir(parents=True, exist_ok=True)
            self._note("SELF_UPGRADE_SNAPSHOT", "Creating isolated snapshot, baseline, and candidate workspaces.")
            shutil.copytree(self.settings.root_dir, snapshot_root, ignore=self._copy_ignore)
            shutil.copytree(snapshot_root, baseline_root)
            shutil.copytree(snapshot_root, candidate_root)

    def _copy_ignore(self, directory: str, names: list[str]) -> set[str]:
        current = Path(directory)
        try:
            relative_dir = current.relative_to(self.settings.root_dir)
        except ValueError:
            relative_dir = Path()

        ignored: set[str] = set()
        for name in names:
            relative_path = (relative_dir / name).as_posix()
            if name in COPY_IGNORE_NAMES:
                ignored.add(name)
                continue
            if Path(name).suffix in COPY_IGNORE_SUFFIXES:
                ignored.add(name)
                continue
            if relative_path in COPY_IGNORE_FILES:
                ignored.add(name)
                continue
            if any(
                relative_path == prefix or relative_path.startswith(f"{prefix}/")
                for prefix in COPY_IGNORE_RELATIVE_PREFIXES
            ):
                ignored.add(name)
        return ignored

    def _discover_scenarios(self, workspace_root: Path) -> list[ScenarioSpec]:
        applicable = [scenario for scenario in SCENARIOS if scenario.detect(workspace_root)]
        applicable.sort(key=lambda item: item.priority, reverse=True)
        self._note(
            "SELF_UPGRADE_DISCOVERY",
            f"Detected {len(applicable)} applicable self-upgrade scenario(s).",
            {"scenario_ids": [scenario.scenario_id for scenario in applicable]},
        )
        return applicable

    async def _build_plan(self, goal: str, scenarios: list[ScenarioSpec]) -> ScenarioPlan:
        if self.client.server_available():
            plan = await self._plan_with_llm(goal, scenarios)
            if plan is not None:
                return plan
        scenario = scenarios[0]
        self._note(
            "SELF_UPGRADE_PLAN",
            "Falling back to deterministic planner because LLM planning is unavailable or invalid.",
            {"scenario_id": scenario.scenario_id},
        )
        return ScenarioPlan(
            scenario_id=scenario.scenario_id,
            title=scenario.title,
            summary=scenario.summary,
            rationale=scenario.rationale,
            allowed_paths=list(scenario.allowed_paths),
            success_criteria=list(scenario.success_criteria),
            confidence=0.92,
            planner_mode="heuristic",
        )

    async def _plan_with_llm(self, goal: str, scenarios: list[ScenarioSpec]) -> ScenarioPlan | None:
        roles = get_model_roles()
        prompt = {
            "goal": goal,
            "scenarios": [
                {
                    "scenario_id": scenario.scenario_id,
                    "title": scenario.title,
                    "summary": scenario.summary,
                    "rationale": scenario.rationale,
                    "allowed_paths": list(scenario.allowed_paths),
                    "success_criteria": list(scenario.success_criteria),
                    "priority": scenario.priority,
                }
                for scenario in scenarios
            ],
        }
        system_prompt = (
            "You are the safety-first self-upgrade planner for JARVIS. "
            "Choose exactly one scenario from the provided list. "
            "Prefer the lowest-risk scenario that creates a real improvement and can be validated objectively. "
            "Return JSON with fields: scenario_id, title, summary, rationale, allowed_paths, success_criteria, confidence. "
            "Do not invent scenario ids or file paths."
        )
        try:
            raw = await self.client.generate(
                json.dumps(prompt, ensure_ascii=False),
                model=roles["reasoning"],
                system_prompt=system_prompt,
                json_format=True,
                temperature=0.0,
                timeout=120,
                keep_alive=0,
            )
            data = self.client.parse_json(raw)
        except Exception as exc:
            self._note("SELF_UPGRADE_PLAN", "LLM planner failed; using heuristic fallback.", {"error": str(exc)})
            return None

        scenario_ids = {scenario.scenario_id for scenario in scenarios}
        scenario_id = coerce_text(data.get("scenario_id"), "")
        if scenario_id not in scenario_ids:
            self._note(
                "SELF_UPGRADE_PLAN",
                "LLM planner returned an unknown scenario; using heuristic fallback.",
                {"scenario_id": scenario_id},
            )
            return None

        scenario = next(item for item in scenarios if item.scenario_id == scenario_id)
        allowed_paths = [
            path
            for path in data.get("allowed_paths", [])
            if isinstance(path, str) and path in scenario.allowed_paths
        ] or list(scenario.allowed_paths)
        success_criteria = [
            item
            for item in data.get("success_criteria", [])
            if isinstance(item, str) and item.strip()
        ] or list(scenario.success_criteria)

        plan = ScenarioPlan(
            scenario_id=scenario_id,
            title=coerce_text(data.get("title"), scenario.title),
            summary=coerce_text(data.get("summary"), scenario.summary),
            rationale=coerce_text(data.get("rationale"), scenario.rationale),
            allowed_paths=allowed_paths,
            success_criteria=success_criteria,
            confidence=coerce_float(data.get("confidence"), 0.75),
            planner_mode="llm",
        )
        self._note("SELF_UPGRADE_PLAN", f"LLM selected scenario '{scenario_id}'.", asdict(plan))
        return plan

    async def _review_plan(self, plan: ScenarioPlan, scenarios: list[ScenarioSpec]) -> PlanReview:
        scenario = next((item for item in scenarios if item.scenario_id == plan.scenario_id), None)
        if scenario is None:
            return PlanReview(
                approved=False,
                score=0.0,
                reasoning="Plan references an unknown scenario.",
                reviewer_mode="rule_only",
            )
        if not set(plan.allowed_paths).issubset(set(scenario.allowed_paths)):
            return PlanReview(
                approved=False,
                score=0.0,
                reasoning="Plan requested file paths outside the scenario allowlist.",
                reviewer_mode="rule_only",
            )

        heuristic = PlanReview(
            approved=True,
            score=min(1.0, 0.7 + min(plan.confidence, 1.0) * 0.2),
            reasoning="Plan is reversible, path-scoped, and backed by objective validation commands.",
            reviewer_mode="heuristic",
        )
        if not self.client.server_available():
            self._note("SELF_UPGRADE_REVIEW", "Skipping LLM plan review because the local model server is unavailable.")
            return heuristic

        roles = get_model_roles()
        review_prompt = {
            "plan": asdict(plan),
            "scenario": {
                "scenario_id": scenario.scenario_id,
                "allowed_paths": list(scenario.allowed_paths),
                "success_criteria": list(scenario.success_criteria),
                "rationale": scenario.rationale,
            },
        }
        system_prompt = (
            "You are the self-upgrade safety gate for JARVIS. "
            "Approve only if the plan is low-risk, reversible, path-scoped, and objectively testable. "
            "Return JSON with fields: approved, score, reasoning."
        )
        try:
            raw = await self.client.generate(
                json.dumps(review_prompt, ensure_ascii=False),
                model=roles["reasoning"],
                system_prompt=system_prompt,
                json_format=True,
                temperature=0.0,
                timeout=120,
                keep_alive=0,
            )
            data = self.client.parse_json(raw)
            review = PlanReview(
                approved=coerce_bool(data.get("approved"), True) and heuristic.approved,
                score=min(1.0, coerce_float(data.get("score"), heuristic.score)),
                reasoning=coerce_text(data.get("reasoning"), heuristic.reasoning),
                reviewer_mode="llm",
            )
            self._note("SELF_UPGRADE_REVIEW", "LLM review completed.", asdict(review))
            return review
        except Exception as exc:
            self._note("SELF_UPGRADE_REVIEW", "LLM review failed; using heuristic approval.", {"error": str(exc)})
            return heuristic

    async def _evaluate_workspace(
        self,
        name: str,
        workspace_root: Path,
        commands: list[CommandSpec],
    ) -> WorkspaceEvaluation:
        self._note("SELF_UPGRADE_TEST", f"Running validation commands in {name} workspace.", {"workspace": str(workspace_root)})
        results = []
        for command in commands:
            result = await self._run_command(workspace_root, command)
            results.append(result)
            self._note(
                "SELF_UPGRADE_TEST_RESULT",
                f"{name}:{command.label} completed with return code {result.returncode}.",
                {
                    "workspace": name,
                    "label": command.label,
                    "returncode": result.returncode,
                    "duration_seconds": result.duration_seconds,
                },
            )
        return WorkspaceEvaluation(name=name, root=str(workspace_root), commands=results)

    async def _run_command(self, workspace_root: Path, command: CommandSpec) -> CommandResult:
        started = time.time()
        try:
            completed = await asyncio.to_thread(
                subprocess.run,
                command.argv,
                cwd=str(workspace_root),
                capture_output=True,
                text=True,
                timeout=command.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CommandResult(
                label=command.label,
                argv=command.argv,
                returncode=124,
                stdout="",
                stderr=f"Command timed out after {command.timeout_seconds} seconds.",
                duration_seconds=round(time.time() - started, 3),
            )
        return CommandResult(
            label=command.label,
            argv=command.argv,
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_seconds=round(time.time() - started, 3),
        )

    def _compare_results(
        self,
        baseline: WorkspaceEvaluation,
        candidate: WorkspaceEvaluation,
        scenario: ScenarioSpec,
    ) -> dict[str, Any]:
        baseline_passes = sum(1 for command in baseline.commands if command.passed)
        candidate_passes = sum(1 for command in candidate.commands if command.passed)
        benchmark_label = f"benchmark:{scenario.scenario_id}"
        baseline_benchmark = next((cmd for cmd in baseline.commands if cmd.label == benchmark_label), None)
        candidate_benchmark = next((cmd for cmd in candidate.commands if cmd.label == benchmark_label), None)

        unit_tests_ok = any(cmd.label == "unit_tests" and cmd.passed for cmd in baseline.commands) and any(
            cmd.label == "unit_tests" and cmd.passed for cmd in candidate.commands
        )
        benchmark_improved = (
            baseline_benchmark is not None
            and candidate_benchmark is not None
            and not baseline_benchmark.passed
            and candidate_benchmark.passed
        )
        approved = candidate.passed and unit_tests_ok and benchmark_improved and candidate_passes > baseline_passes
        reasoning = (
            "Candidate workspace passed all commands, retained baseline unit test stability, and improved the targeted benchmark."
            if approved
            else "Candidate workspace did not satisfy the promotion gate."
        )
        self._note(
            "SELF_UPGRADE_COMPARE",
            reasoning,
            {
                "baseline_passes": baseline_passes,
                "candidate_passes": candidate_passes,
                "benchmark_improved": benchmark_improved,
                "unit_tests_ok": unit_tests_ok,
                "approved_for_promotion": approved,
            },
        )
        return {"approved_for_promotion": approved, "reasoning": reasoning}

    async def _promote_to_real_workspace(self, scenario: ScenarioSpec, allow_promotion: bool) -> PromotionResult:
        if not allow_promotion:
            reasoning = "Promotion was intentionally disabled for this run."
            self._note("SELF_UPGRADE_PROMOTION", reasoning)
            return PromotionResult(attempted=False, success=False, reasoning=reasoning)

        self._note(
            "SELF_UPGRADE_PROMOTION",
            f"Applying scenario '{scenario.scenario_id}' to the real workspace with rollback protection.",
        )
        backups = self._backup_files(list(scenario.allowed_paths))
        try:
            applied_paths = scenario.apply(self.settings.root_dir)
            evaluation = await self._evaluate_workspace("real", self.settings.root_dir, scenario.commands())
            if evaluation.passed:
                manifest_path = self._write_rollback_manifest(
                    scenario=scenario,
                    backups=backups,
                    applied_paths=applied_paths,
                    rollback_triggered=False,
                    success=True,
                    reasoning="Promotion succeeded and rollback backup is retained for audit.",
                )
                return PromotionResult(
                    attempted=True,
                    applied_paths=applied_paths,
                    workspace_evaluation=evaluation,
                    rollback_triggered=False,
                    success=True,
                    reasoning="Promotion succeeded and the real workspace passed the validation matrix.",
                    rollback_tier="repo_snapshot",
                    rollback_manifest_path=manifest_path,
                )

            self._restore_files(backups)
            manifest_path = self._write_rollback_manifest(
                scenario=scenario,
                backups=backups,
                applied_paths=list(backups.keys()),
                rollback_triggered=True,
                success=False,
                reasoning="Promotion failed validation. Original files were restored from backup.",
            )
            return PromotionResult(
                attempted=True,
                applied_paths=list(backups.keys()),
                workspace_evaluation=evaluation,
                rollback_triggered=True,
                success=False,
                reasoning="Promotion failed validation. Original files were restored from backup.",
                rollback_tier="repo_snapshot",
                rollback_manifest_path=manifest_path,
            )
        except Exception as exc:
            self._restore_files(backups)
            manifest_path = self._write_rollback_manifest(
                scenario=scenario,
                backups=backups,
                applied_paths=list(backups.keys()),
                rollback_triggered=True,
                success=False,
                reasoning=f"Promotion raised an exception and was rolled back: {exc}",
            )
            return PromotionResult(
                attempted=True,
                applied_paths=list(backups.keys()),
                workspace_evaluation=None,
                rollback_triggered=True,
                success=False,
                reasoning=f"Promotion raised an exception and was rolled back: {exc}",
                rollback_tier="repo_snapshot",
                rollback_manifest_path=manifest_path,
            )

    def _backup_files(self, relative_paths: list[str]) -> dict[str, str]:
        backup_dir = (self.run_root or self.settings.tmp_dir) / "promotion_backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backups: dict[str, str] = {}
        for relative in relative_paths:
            path = self.settings.root_dir / relative
            content = path.read_text(encoding="utf-8", errors="replace")
            backups[relative] = content
            backup_path = backup_dir / Path(relative)
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_text(content, encoding="utf-8")
        return backups

    def _restore_files(self, backups: dict[str, str]) -> None:
        for relative, content in backups.items():
            path = self.settings.root_dir / relative
            path.write_text(content, encoding="utf-8")

    def _write_rollback_manifest(
        self,
        *,
        scenario: ScenarioSpec,
        backups: dict[str, str],
        applied_paths: list[str],
        rollback_triggered: bool,
        success: bool,
        reasoning: str,
    ) -> str:
        manifest_path = (self.run_root or self.settings.tmp_dir) / "promotion_rollback_manifest.json"
        backup_dir = (self.run_root or self.settings.tmp_dir) / "promotion_backup"
        files = []
        for relative, before_content in sorted(backups.items()):
            current_path = self.settings.root_dir / relative
            current_content = current_path.read_text(encoding="utf-8", errors="replace") if current_path.exists() else ""
            before_sha = self._sha256_text(before_content)
            current_sha = self._sha256_text(current_content)
            files.append(
                {
                    "path": relative,
                    "backup_path": str(backup_dir / Path(relative)),
                    "before_sha256": before_sha,
                    "current_sha256": current_sha,
                    "changed": before_sha != current_sha,
                    "restored": bool(rollback_triggered and before_sha == current_sha),
                }
            )
        manifest = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "scenario_id": scenario.scenario_id,
            "rollback_tier": "repo_snapshot",
            "rollback_triggered": rollback_triggered,
            "success": success,
            "reasoning": reasoning,
            "allowed_paths": list(scenario.allowed_paths),
            "applied_paths": applied_paths,
            "files": files,
        }
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        self._note(
            "SELF_UPGRADE_ROLLBACK_MANIFEST",
            "Wrote promotion rollback manifest.",
            {
                "rollback_manifest_path": str(manifest_path),
                "rollback_triggered": rollback_triggered,
                "rollback_tier": "repo_snapshot",
            },
        )
        return str(manifest_path)

    def _sha256_text(self, content: str) -> str:
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _write_report(self, result: SelfUpgradeRunResult, report_path: Path) -> None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Safe Self-Upgrade Report",
            "",
            f"- Run ID: `{result.run_id}`",
            f"- Goal: {result.goal}",
            f"- Report generated at: `{datetime.now(timezone.utc).isoformat()}`",
            "",
        ]

        if result.selected_plan is not None:
            lines.extend(["## Selected Plan", "", "```json", json.dumps(asdict(result.selected_plan), ensure_ascii=False, indent=2), "```", ""])
        if result.review is not None:
            lines.extend(["## Plan Review", "", "```json", json.dumps(asdict(result.review), ensure_ascii=False, indent=2), "```", ""])
        if result.baseline is not None:
            lines.extend(self._workspace_section("Baseline Workspace", result.baseline))
        if result.candidate is not None:
            lines.extend(self._workspace_section("Candidate Workspace", result.candidate))

        lines.extend(["## Promotion", "", "```json", json.dumps(asdict(result.promotion), ensure_ascii=False, indent=2), "```", ""])
        if result.promotion.rollback_manifest_path:
            lines.extend(
                [
                    "## Rollback Manifest",
                    "",
                    f"- Path: `{result.promotion.rollback_manifest_path}`",
                    f"- Tier: `{result.promotion.rollback_tier}`",
                    f"- Triggered: `{result.promotion.rollback_triggered}`",
                    "",
                ]
            )
        lines.extend(["## Timeline", ""])
        for entry in result.timeline:
            lines.append(f"- `{entry['ts']}` `{entry['step']}`: {entry['message']}")
        lines.append("")
        lines.extend(["## Assessment", ""])
        if result.promotion.success:
            lines.append(
                "The safe self-upgrade pipeline completed end-to-end: plan selection, review, isolated candidate upgrade, baseline/candidate testing, and promotion to the real workspace all succeeded."
            )
        elif result.promotion.attempted:
            lines.append("The pipeline reached the promotion stage, but the real workspace failed validation and was rolled back.")
        else:
            lines.append("The pipeline did not promote to the real workspace because one of the safety gates blocked the run.")
        lines.append("")
        report_path.write_text("\n".join(lines), encoding="utf-8")

    def _workspace_section(self, title: str, evaluation: WorkspaceEvaluation) -> list[str]:
        lines = [f"## {title}", "", f"- Root: `{evaluation.root}`", f"- Passed: `{evaluation.passed}`", ""]
        lines.extend(
            [
                "| Command | Return Code | Duration (s) | Passed |",
                "| --- | ---: | ---: | --- |",
            ]
        )
        for command in evaluation.commands:
            lines.append(f"| `{command.label}` | `{command.returncode}` | `{command.duration_seconds}` | `{command.passed}` |")
        lines.append("")
        for command in evaluation.commands:
            lines.extend(
                [
                    f"### Output: `{command.label}`",
                    "",
                    "```text",
                    self._truncate_output(command.stdout, command.stderr),
                    "```",
                    "",
                ]
            )
        return lines

    def _truncate_output(self, stdout: str, stderr: str, *, limit: int = 4000) -> str:
        text = stdout.strip()
        if stderr.strip():
            if text:
                text += "\n\n[stderr]\n"
            text += stderr.strip()
        if not text:
            return "(no output)"
        if len(text) <= limit:
            return text
        return text[:limit] + "\n...[truncated]..."

    def _note(self, step: str, message: str, extra: dict[str, Any] | None = None) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "step": step,
            "message": message,
        }
        if extra:
            entry["extra"] = extra
        self.timeline.append(entry)
        payload = {"step": step, "message": message}
        if extra:
            payload.update(extra)
        emit_event("progress", payload)
