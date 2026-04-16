import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.self_upgrade.autonomy import AutonomousEvolutionManager


async def main() -> int:
    manager = AutonomousEvolutionManager()
    result = await manager.run_cycle(
        goals=["AI", "Marketing", "Toan hoc"],
        allow_promotion=True,
    )
    print(result.autonomy_state_path)
    if result.research_pulse_report_path:
        print(result.research_pulse_report_path)
    if result.research_signal_store_path:
        print(result.research_signal_store_path)
    if result.research_queue_path:
        print(result.research_queue_path)
    if result.self_upgrade_report_path:
        print(result.self_upgrade_report_path)
    if result.research_agenda_path:
        print(result.research_agenda_path)
    print(result.backlog_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
