"""CLI runner for daily automated AutoML training & champion promotion."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    from backend.automl_arena import run_automl_tournament_sync

    force = "--force" in sys.argv
    trigger = "github_actions_cron" if "--cron" in sys.argv else "cli"
    res = run_automl_tournament_sync(max_symbols=115, force=force, trigger=trigger)
    champ = res.get("champion") or {}
    print(f"AutoML complete ({res.get('elapsed_ms')} ms) | Trigger={trigger}")
    print(f"Champion: {champ.get('id')} | Score={champ.get('selection_score')} | ROC-AUC={champ.get('roc_auc')} | Top10%={champ.get('precision_top10_pct')}% | Lift={champ.get('lift_x')}x")
    print(f"Promotion: {res.get('promoted')} — {res.get('promotion_reason')}")
    print(json.dumps({"leaderboard": res.get("leaderboard", [])[:5]}, indent=2))


if __name__ == "__main__":
    main()
