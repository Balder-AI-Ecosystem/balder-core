from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.evals.soak_runner import SoakRunner


@dataclass
class SoakCampaignRound:
    round_index: int
    started_at: str
    ended_at: str
    overall_status: str
    passed_probes: int
    total_probes: int
    pass_rate: float
    report_path: str | None
    note: str


@dataclass
class SoakCampaignResult:
    campaign_id: str
    updated_at: str
    started_at: str
    ended_at: str
    overall_status: str
    total_rounds: int
    passed_rounds: int
    pass_rate: float
    interval_minutes: int
    probe_count_per_round: int
    total_duration_seconds: float
    items: list[SoakCampaignRound]
    report_path: str


class SoakCampaignRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_soak_campaign.json"
        self.history_path = self.state_dir / "soak_campaign_history.jsonl"
        self.soak_runner = SoakRunner(state_dir=self.state_dir, outputs_dir=self.outputs_dir)

    def run(
        self,
        *,
        rounds: int | None = None,
        interval_minutes: int | None = None,
        probe_count: int | None = None,
        sleep_between_rounds: bool = True,
    ) -> dict[str, Any]:
        total_rounds = max(1, int(rounds or self.settings.soak_campaign_rounds))
        interval_minutes = max(0, int(interval_minutes if interval_minutes is not None else self.settings.soak_campaign_interval_minutes))
        probe_count = max(1, int(probe_count or self.settings.soak_campaign_probe_count))

        started = time.perf_counter()
        started_at = datetime.now(timezone.utc)
        campaign_id = started_at.strftime("%Y%m%dT%H%M%SZ")
        items: list[SoakCampaignRound] = []
        for round_index in range(total_rounds):
            round_started_at = datetime.now(timezone.utc).isoformat()
            soak = self.soak_runner.run(probe_count=probe_count, interval_seconds=0.5)
            round_ended_at = datetime.now(timezone.utc).isoformat()
            items.append(
                SoakCampaignRound(
                    round_index=round_index + 1,
                    started_at=round_started_at,
                    ended_at=round_ended_at,
                    overall_status=str(soak.get("overall_status") or "unknown"),
                    passed_probes=int(soak.get("passed_probes") or 0),
                    total_probes=int(soak.get("total_probes") or 0),
                    pass_rate=float(soak.get("pass_rate") or 0.0),
                    report_path=soak.get("report_path"),
                    note=str(soak.get("overall_status") or "unknown"),
                )
            )
            if round_index + 1 < total_rounds and interval_minutes > 0 and sleep_between_rounds:
                time.sleep(interval_minutes * 60)

        passed_rounds = sum(1 for item in items if item.overall_status == "pass")
        campaign_pass_rate = (passed_rounds / total_rounds) if total_rounds else 0.0
        overall_status = "pass" if passed_rounds == total_rounds else "degraded"
        report_path = self._write_report(
            campaign_id=campaign_id,
            items=items,
            overall_status=overall_status,
            passed_rounds=passed_rounds,
            total_rounds=total_rounds,
            total_duration_seconds=round(max(0.0, time.perf_counter() - started), 3),
        )
        ended_at = datetime.now(timezone.utc)
        result = SoakCampaignResult(
            campaign_id=campaign_id,
            updated_at=ended_at.isoformat(),
            started_at=started_at.isoformat(),
            ended_at=ended_at.isoformat(),
            overall_status=overall_status,
            total_rounds=total_rounds,
            passed_rounds=passed_rounds,
            pass_rate=round(campaign_pass_rate, 3),
            interval_minutes=interval_minutes,
            probe_count_per_round=probe_count,
            total_duration_seconds=round(max(0.0, time.perf_counter() - started), 3),
            items=items,
            report_path=report_path,
        )
        payload = asdict(result)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self._append_history(payload)
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "campaign_id": None,
                "started_at": None,
                "ended_at": None,
                "overall_status": "unknown",
                "total_rounds": 0,
                "passed_rounds": 0,
                "pass_rate": 0.0,
                "interval_minutes": self.settings.soak_campaign_interval_minutes,
                "probe_count_per_round": self.settings.soak_campaign_probe_count,
                "total_duration_seconds": 0.0,
                "items": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload = json.loads(self.path.read_text(encoding="utf-8-sig"))
        payload["path"] = str(self.path)
        return payload

    def _write_report(
        self,
        *,
        campaign_id: str,
        items: list[SoakCampaignRound],
        overall_status: str,
        passed_rounds: int,
        total_rounds: int,
        total_duration_seconds: float,
    ) -> str:
        path = self.outputs_dir / f"soak_campaign_{campaign_id}.md"
        lines = [
            "# Soak Campaign",
            "",
            f"- Campaign ID: `{campaign_id}`",
            f"- Overall status: `{overall_status}`",
            f"- Passed rounds: `{passed_rounds}/{total_rounds}`",
            f"- Total duration: `{total_duration_seconds}` seconds",
            "",
        ]
        for item in items:
            lines.extend(
                [
                    f"## Round {item.round_index}",
                    "",
                    f"- Status: `{item.overall_status}`",
                    f"- Passed probes: `{item.passed_probes}/{item.total_probes}`",
                    f"- Pass rate: `{item.pass_rate}`",
                    f"- Report: `{item.report_path or 'n/a'}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _append_history(self, payload: dict[str, Any]) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
