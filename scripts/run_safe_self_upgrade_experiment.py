import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.self_upgrade import SafeSelfUpgradePipeline


async def main() -> int:
    pipeline = SafeSelfUpgradePipeline()
    result = await pipeline.run(
        "Select one low-risk self-improvement, validate it in an isolated clone, and promote it only if baseline and candidate tests justify the change.",
        allow_promotion=True,
    )
    print(result.report_path)
    return 0 if result.promotion.success else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
