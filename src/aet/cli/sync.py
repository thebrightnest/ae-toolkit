"""aet queue sync — Reconcile the existing work queue.

Loads the existing queue, drops terminal records (the board is open work),
recomputes the dependency DAG, and persists the result. Intake is curated:
sync **never adds new plans** (that is `aet sprint add`) and it does **not**
scan the plans directory or derive status from it.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import typer

from aet.backends.factory import create_backend  # noqa: E402
from aet.plan_parser import ROUTING_GATE_KEYS, is_task_inert, parse_frontmatter  # noqa: E402
from aet.queue import QueueIntegrityError, build_blocks, current_state, lease_guard  # noqa: E402

_CARRIED_GATE_KEYS = (
    *ROUTING_GATE_KEYS,
    *(f"{key}_reason" for key in ROUTING_GATE_KEYS),
)


def _report_gate_key_drift(tasks: list[dict]) -> None:
    """Warn when an inert task's plan_file has carried gate keys differing from spec."""
    for task in tasks:
        inert, _ = is_task_inert(task)
        if not inert:
            continue
        plan_file_str = task.get("plan_file")
        if not plan_file_str:
            continue
        plan_path = Path(plan_file_str)
        if not plan_path.is_file():
            continue
        spec = task.get("spec")
        if not isinstance(spec, dict):
            continue
        spec_fm = spec.get("frontmatter")
        if not isinstance(spec_fm, dict):
            spec_fm = {}
        plan_fm = parse_frontmatter(plan_path)
        drifted = [
            key
            for key in _CARRIED_GATE_KEYS
            if (key in plan_fm or key in spec_fm) and plan_fm.get(key) != spec_fm.get(key)
        ]
        if drifted:
            print(
                f"⚠️  Gate-key drift for '{task.get('id')}' "
                f"({', '.join(drifted)} differs from spec). "
                f"Re-ingest with: aet sprint add {plan_file_str}"
            )


def _sync(args: argparse.Namespace) -> int:
    queue_file = args.queue_file
    backend = create_backend(
        config_path=args.config,
        queue_file=queue_file,
        history_file=args.history_file,
    )
    backend.fetch()

    try:
        data = backend.load()
    except QueueIntegrityError as exc:
        # Mutating command: fail closed with a one-line refusal, not a
        # traceback. The error message names the recovery path (ADR-024).
        print(f"⛔ {exc}", file=sys.stderr)
        return 1
    queue = data["queue"]

    # The board is the set of open work. Anything already terminal does not
    # belong in the live queue.
    final_queue: list[dict] = []
    skipped_terminal = 0
    for task in queue:
        if current_state(task) in {"merged", "abandoned"}:
            skipped_terminal += 1
            continue
        final_queue.append(task)

    build_blocks(final_queue)

    for task in final_queue:
        backend.sync_task(task, is_new=False)

    if not lease_guard(queue_file, force=args.force):
        backend.close()
        return 1

    backend.save(final_queue, wrapper={"queue_updated_at": datetime.now().isoformat()})

    _report_gate_key_drift(final_queue)

    print(
        f"\n✅ Sync complete: 0 new tasks added, {len(final_queue)} existing tasks preserved, "
        f"{skipped_terminal} skipped (already settled)."
    )
    backend.close()
    return 0


app = typer.Typer()


@app.command("sync")
def sync(
    queue_file: str = typer.Option(
        ".agents/aet-queue", "--queue-file", help="Path to queue anchor"
    ),
    history_file: str = typer.Option(
        ".agents/work-history.jsonl", "--history-file", help="Path to work-history.jsonl"
    ),
    plans_dir: str = typer.Option(
        "docs/plans", "--plans-dir", help="Deprecated and ignored: sync no longer scans the plans directory."
    ),
    config: str = typer.Option(
        ".agents/aet-config.json", "--config", help="Path to AET queue backend configuration"
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Override a live run lease and mutate the queue anyway (with a warning).",
    ),
) -> None:
    """Reconcile the existing work queue (never scans docs/plans)."""
    args = argparse.Namespace(
        queue_file=queue_file,
        history_file=history_file,
        plans_dir=plans_dir,
        config=config,
        force=force,
    )
    rc = _sync(args)
    raise typer.Exit(rc)


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    try:
        return app(argv, standalone_mode=False)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 0


if __name__ == "__main__":
    app()
