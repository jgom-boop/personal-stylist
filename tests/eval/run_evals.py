"""Golden evaluation runner executing ADK AgentEvaluator against Journey 1 cases."""

from __future__ import annotations

import asyncio
from pathlib import Path

from google.adk.evaluation.agent_evaluator import AgentEvaluator

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_EVALSET = EVAL_DIR / "evalsets" / "personal_stylist.evalset.json"


async def run_golden_evals(evalset_path: Path = DEFAULT_EVALSET) -> None:
    """Execute ADK AgentEvaluator over the golden Journey 1 evalset."""
    await AgentEvaluator.evaluate(
        agent_module="app",
        eval_dataset_file_path_or_dir=str(evalset_path),
        num_runs=1,
        print_detailed_results=True,
    )


def main() -> int:
    asyncio.run(run_golden_evals())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
