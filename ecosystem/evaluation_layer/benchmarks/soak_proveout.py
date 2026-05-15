from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class SoakProveOutResult:
    updated_at: str
    overall_status: str
    reason: str
    required_campaigns: int
    required_hours: float
    freshness_hours: int
    max_non_pass_campaigns: int
    max_gap_hours: float
    evaluated_campaigns: int
    passed_campaigns: int
    non_pass_campaigns: int
    observed_span_hours: float
    max_observed_gap_hours: float | None
    freshness_ok: bool
    gap_ok: bool
    latest_campaign_status: str | None
    latest_campaign_at: str | None
    window_started_at: str | None
    window_ended_at: str | None
    history_path: str
    campaign_ids: list[str]
    report_path: str


class SoakProveOutRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_soak_proveout.json"
        self.history_path = self.state_dir / "soak_campaign_history.jsonl"

    def run(
        self,
        *,
        required_campaigns: int | None = None,
        required_hours: float | None = None,
        freshness_hours: int | None = None,
        max_non_pass_campaigns: int | None = None,
        max_gap_hours: float | None = None,
    ) -> dict[str, Any]:
        required_campaigns = max(1, int(required_campaigns or self.settings.soak_proveout_required_campaigns))
        required_hours = max(0.0, float(required_hours if required_hours is not None else self.settings.soak_proveout_required_hours))
        freshness_hours = max(1, int(freshness_hours or self.settings.soak_proveout_freshness_hours))
        max_non_pass_campaigns = max(
            0,
            int(
                max_non_pass_campaigns
                if max_non_pass_campaigns is not None
                else self.settings.soak_proveout_max_non_pass_campaigns
            ),
        )
        max_gap_hours = max(
            0.0,
            float(max_gap_hours if max_gap_hours is not None else self.settings.soak_proveout_max_gap_hours),
        )

        campaigns = self._read_history()
        now = datetime.now(timezone.utc)
        latest = campaigns[-1] if campaigns else {}
        latest_at = self._parse_dt(latest.get("updated_at"))
        freshness_ok = bool(latest_at and (now - latest_at) <= timedelta(hours=freshness_hours))

        evaluated = campaigns[-required_campaigns:] if len(campaigns) >= required_campaigns else list(campaigns)
        passed_campaigns = sum(1 for item in evaluated if str(item.get("overall_status") or "") == "pass")
        non_pass_campaigns = sum(1 for item in evaluated if str(item.get("overall_status") or "") != "pass")
        span_hours = self._span_hours(evaluated)
        max_observed_gap_hours = self._max_gap_hours(evaluated)
        gap_ok = (
            max_gap_hours == 0.0
            or len(evaluated) <= 1
            or (max_observed_gap_hours is not None and max_observed_gap_hours <= max_gap_hours)
        )
        coverage_ok = len(evaluated) >= required_campaigns and span_hours >= required_hours
        status_ok = non_pass_campaigns <= max_non_pass_campaigns and passed_campaigns == len(evaluated) and len(evaluated) >= required_campaigns

        if not campaigns:
            overall_status = "unknown"
            reason = "No soak campaign history is available yet."
        elif not freshness_ok:
            overall_status = "degraded"
            reason = "Latest soak campaign is stale."
        elif not coverage_ok:
            overall_status = "degraded"
            reason = "Recent soak campaign history does not cover the required prove-out window yet."
        elif not gap_ok:
            overall_status = "degraded"
            reason = "Recent soak campaign history has a gap larger than the allowed prove-out gap."
        elif not status_ok:
            overall_status = "blocked"
            reason = "One or more recent soak campaigns did not pass."
        else:
            overall_status = "pass"
            reason = "Recent soak campaign history satisfies prove-out coverage and pass-rate requirements."

        report_path = self._write_report(
            overall_status=overall_status,
            reason=reason,
            required_campaigns=required_campaigns,
            required_hours=required_hours,
            freshness_hours=freshness_hours,
            max_non_pass_campaigns=max_non_pass_campaigns,
            max_gap_hours=max_gap_hours,
            evaluated=evaluated,
            passed_campaigns=passed_campaigns,
            non_pass_campaigns=non_pass_campaigns,
            span_hours=span_hours,
            max_observed_gap_hours=max_observed_gap_hours,
        )
        payload = asdict(
            SoakProveOutResult(
                updated_at=now.isoformat(),
                overall_status=overall_status,
                reason=reason,
                required_campaigns=required_campaigns,
                required_hours=required_hours,
                freshness_hours=freshness_hours,
                max_non_pass_campaigns=max_non_pass_campaigns,
                max_gap_hours=max_gap_hours,
                evaluated_campaigns=len(evaluated),
                passed_campaigns=passed_campaigns,
                non_pass_campaigns=non_pass_campaigns,
                observed_span_hours=round(span_hours, 3),
                max_observed_gap_hours=round(max_observed_gap_hours, 3) if max_observed_gap_hours is not None else None,
                freshness_ok=freshness_ok,
                gap_ok=gap_ok,
                latest_campaign_status=str(latest.get("overall_status")) if latest else None,
                latest_campaign_at=latest.get("updated_at") if latest else None,
                window_started_at=evaluated[0].get("started_at") if evaluated else None,
                window_ended_at=evaluated[-1].get("ended_at") if evaluated else None,
                history_path=str(self.history_path),
                campaign_ids=[str(item.get("campaign_id") or "unknown") for item in evaluated],
                report_path=report_path,
            )
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "reason": "Soak prove-out has not been evaluated yet.",
                "required_campaigns": self.settings.soak_proveout_required_campaigns,
                "required_hours": self.settings.soak_proveout_required_hours,
                "freshness_hours": self.settings.soak_proveout_freshness_hours,
                "max_non_pass_campaigns": self.settings.soak_proveout_max_non_pass_campaigns,
                "max_gap_hours": self.settings.soak_proveout_max_gap_hours,
                "evaluated_campaigns": 0,
                "passed_campaigns": 0,
                "non_pass_campaigns": 0,
                "observed_span_hours": 0.0,
                "max_observed_gap_hours": None,
                "freshness_ok": False,
                "gap_ok": False,
                "latest_campaign_status": None,
                "latest_campaign_at": None,
                "window_started_at": None,
                "window_ended_at": None,
                "history_path": str(self.history_path),
                "campaign_ids": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload = json.loads(self.path.read_text(encoding="utf-8-sig"))
        payload["path"] = str(self.path)
        return payload

    def _read_history(self) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            latest_campaign_path = self.state_dir / "latest_soak_campaign.json"
            if latest_campaign_path.exists():
                try:
                    payload = json.loads(latest_campaign_path.read_text(encoding="utf-8-sig"))
                except json.JSONDecodeError:
                    return []
                return [payload] if isinstance(payload, dict) and payload else []
            return []
        items: list[dict[str, Any]] = []
        for raw in self.history_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        items.sort(key=lambda item: str(item.get("updated_at") or ""))
        return items

    def _span_hours(self, campaigns: list[dict[str, Any]]) -> float:
        if not campaigns:
            return 0.0
        started_at = self._parse_dt(campaigns[0].get("started_at") or campaigns[0].get("updated_at"))
        ended_at = self._parse_dt(campaigns[-1].get("ended_at") or campaigns[-1].get("updated_at"))
        if not started_at or not ended_at:
            return 0.0
        return max(0.0, (ended_at - started_at).total_seconds() / 3600.0)

    def _max_gap_hours(self, campaigns: list[dict[str, Any]]) -> float | None:
        if len(campaigns) <= 1:
            return 0.0
        max_gap = 0.0
        for previous, current in zip(campaigns, campaigns[1:]):
            previous_ended_at = self._parse_dt(previous.get("ended_at") or previous.get("updated_at"))
            current_started_at = self._parse_dt(current.get("started_at") or current.get("updated_at"))
            if not previous_ended_at or not current_started_at:
                return None
            gap_hours = max(0.0, (current_started_at - previous_ended_at).total_seconds() / 3600.0)
            max_gap = max(max_gap, gap_hours)
        return max_gap

    def _parse_dt(self, raw: Any) -> datetime | None:
        if not raw:
            return None
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return None

    def _write_report(
        self,
        *,
        overall_status: str,
        reason: str,
        required_campaigns: int,
        required_hours: float,
        freshness_hours: int,
        max_non_pass_campaigns: int,
        max_gap_hours: float,
        evaluated: list[dict[str, Any]],
        passed_campaigns: int,
        non_pass_campaigns: int,
        span_hours: float,
        max_observed_gap_hours: float | None,
    ) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.outputs_dir / f"soak_proveout_{run_id}.md"
        lines = [
            "# Soak Prove-Out",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Reason: {reason}",
            f"- Required campaigns: `{required_campaigns}`",
            f"- Required hours: `{required_hours}`",
            f"- Freshness hours: `{freshness_hours}`",
            f"- Max non-pass campaigns: `{max_non_pass_campaigns}`",
            f"- Max gap hours: `{max_gap_hours}`",
            f"- Evaluated campaigns: `{len(evaluated)}`",
            f"- Passed campaigns: `{passed_campaigns}`",
            f"- Non-pass campaigns: `{non_pass_campaigns}`",
            f"- Observed span hours: `{round(span_hours, 3)}`",
            f"- Max observed gap hours: `{round(max_observed_gap_hours, 3) if max_observed_gap_hours is not None else 'unknown'}`",
            "",
        ]
        for item in evaluated:
            lines.extend(
                [
                    f"## Campaign {item.get('campaign_id') or 'unknown'}",
                    "",
                    f"- Status: `{item.get('overall_status')}`",
                    f"- Started: `{item.get('started_at')}`",
                    f"- Ended: `{item.get('ended_at')}`",
                    f"- Report: `{item.get('report_path') or 'n/a'}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)
