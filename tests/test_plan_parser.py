"""Tests for plan_parser frontmatter carry, validation, and unknown-key warnings."""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path

from aet import plan_parser
from aet.cli.orchestrator import _report_gate_decision, stage_enabled
from aet.workflow import WorkflowStage


def _verify_stage() -> WorkflowStage:
    return WorkflowStage(
        name="verify",
        skills=["aet-verify"],
        evidence="verify",
        gate_key="verify",
        gate_default="critical-only",
    )


def test_queued_normal_plan_preserves_verify_required_end_to_end(tmp_path: Path) -> None:
    plan_path = tmp_path / "docs" / "plans" / "active" / "feat-verify.md"
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text(
        "---\n"
        "id: feat-verify\n"
        "size: S\n"
        "pipeline: standard\n"
        "work_class: normal\n"
        "verify: required\n"
        "verify_reason: UI layout needs live check\n"
        "ui_impact: major\n"
        "design_reference: docs/designs/home.html\n"
        "design_fidelity: match\n"
        "---\n\n"
        "# Plan: Verify Normal Plan\n\n"
        "## Task List\n\n"
        "1. Render UI (traces: R-1)\n",
        encoding="utf-8",
    )

    spec = plan_parser.extract_plan_spec(plan_path)
    assert spec is not None
    fm = spec["frontmatter"]
    assert fm["verify"] == "required"
    assert fm["verify_reason"] == "UI layout needs live check"
    assert fm["ui_impact"] == "major"
    assert fm["design_reference"] == "docs/designs/home.html"
    assert fm["design_fidelity"] == "match"

    rendered_path = tmp_path / "worktree" / "plan.md"
    assert plan_parser.render_plan(rendered_path, {"id": "feat-verify", "spec": spec})
    rendered_fm = plan_parser.parse_frontmatter(rendered_path)
    assert rendered_fm["verify"] == "required"
    assert rendered_fm["verify_reason"] == "UI layout needs live check"

    assert stage_enabled(_verify_stage(), rendered_fm) is True
    assert "verify" in plan_parser.required_verdict_kinds(rendered_fm)


def test_queued_critical_plan_preserves_verify_skipped_with_reason(tmp_path: Path) -> None:
    plan_path = tmp_path / "docs" / "plans" / "active" / "crit-skip.md"
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text(
        "---\n"
        "id: crit-skip\n"
        "size: S\n"
        "pipeline: full\n"
        "work_class: critical\n"
        "verify: skipped\n"
        "verify_reason: pure unit-tested library refactor\n"
        "---\n\n"
        "# Plan: Critical Skip Verify\n\n"
        "## Task List\n\n"
        "1. Refactor core (traces: R-1)\n",
        encoding="utf-8",
    )

    spec = plan_parser.extract_plan_spec(plan_path)
    assert spec is not None
    fm = spec["frontmatter"]
    assert fm["verify"] == "skipped"
    assert fm["verify_reason"] == "pure unit-tested library refactor"

    rendered_path = tmp_path / "worktree" / "plan.md"
    assert plan_parser.render_plan(rendered_path, {"id": "crit-skip", "spec": spec})
    rendered_fm = plan_parser.parse_frontmatter(rendered_path)

    enabled = stage_enabled(_verify_stage(), rendered_fm)
    assert enabled is False
    buf = io.StringIO()
    with redirect_stdout(buf):
        _report_gate_decision(_verify_stage(), rendered_fm, enabled)
    assert "source: frontmatter" in buf.getvalue()
    assert "verify" not in plan_parser.required_verdict_kinds(rendered_fm)


def _write_minimal_plan(tmp_path: Path, name: str, extra_fm: str) -> Path:
    plan_path = tmp_path / "docs" / "plans" / "active" / f"{name}.md"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(
        "---\n"
        f"id: {name}\n"
        "size: S\n"
        "pipeline: standard\n"
        f"{extra_fm}"
        "---\n\n"
        "# Plan: Test\n\n"
        "## Task List\n\n"
        "1. Do thing (traces: R-1)\n",
        encoding="utf-8",
    )
    return plan_path


def test_intake_validates_ui_impact_and_design_fidelity_keys(tmp_path: Path) -> None:
    valid_none = _write_minimal_plan(tmp_path, "valid-none", "ui_impact: none\n")
    valid_match = _write_minimal_plan(
        tmp_path,
        "valid-match",
        "ui_impact: major\ndesign_reference: docs/designs/app.html\ndesign_fidelity: match\n",
    )
    valid_list = _write_minimal_plan(
        tmp_path,
        "valid-list",
        "ui_impact: major\ndesign_reference:\n"
        "  - docs/designs/a.html\n  - https://example.com/b\ndesign_fidelity: direction\n",
    )
    bad_impact = _write_minimal_plan(tmp_path, "bad-impact", "ui_impact: high\n")
    bad_fidelity = _write_minimal_plan(
        tmp_path, "bad-fidelity", "ui_impact: major\ndesign_fidelity: pixel\n"
    )
    match_no_ref = _write_minimal_plan(
        tmp_path, "match-no-ref", "ui_impact: major\ndesign_fidelity: match\n"
    )
    empty_ref_list = _write_minimal_plan(
        tmp_path,
        "empty-ref-list",
        "ui_impact: major\ndesign_reference:\n  - docs/designs/a.html\n  - ''\ndesign_fidelity: match\n",
    )

    assert plan_parser.intake_validation_errors([valid_none, valid_match, valid_list]) == []

    errors = dict(
        plan_parser.intake_validation_errors([bad_impact, bad_fidelity, match_no_ref, empty_ref_list])
    )
    assert "ui_impact" in errors[bad_impact]
    assert "design_fidelity" in errors[bad_fidelity]
    assert "design_reference" in errors[match_no_ref]
    assert "design_reference" in errors[empty_ref_list]


def test_intake_warns_on_unknown_frontmatter_key_and_allows_known_metadata(
    tmp_path: Path, capsys
) -> None:
    assert "status" not in plan_parser.KNOWN_PLAN_FM_KEYS

    known_meta = _write_minimal_plan(
        tmp_path,
        "known-meta",
        "prd: docs/prds/example.md\n"
        "epic: demo\n"
        "author: alice\n"
        "identity:\n"
        "  - entity: item\n",
    )
    unknown_key = _write_minimal_plan(
        tmp_path,
        "unknown-key",
        "verfiy: required\n",
    )

    assert plan_parser.intake_validation_errors([known_meta]) == []
    captured = capsys.readouterr()
    assert captured.err == ""

    assert plan_parser.intake_validation_errors([unknown_key]) == []
    captured = capsys.readouterr()
    assert "verfiy" in captured.err
