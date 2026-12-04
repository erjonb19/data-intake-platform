"""19.3: the proof workflow's scale job runs the volume run on a runner, at $0: no model key
in any step, and its results uploaded."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def wf() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/proof.yml").read_text(encoding="utf-8"))


def test_it_is_a_manual_choice_with_no_model_key():
    w = wf()
    assert "scale" in w[True]["workflow_dispatch"]["inputs"]["job"]["options"]
    assert w[True]["workflow_dispatch"]["inputs"]["scale_sizes"]["default"] == "100000 1000000"
    job = w["jobs"]["scale"]
    assert job["if"] == "inputs.job == 'scale'"
    text = yaml.safe_dump(job)
    assert "secrets." not in text and "DIP_SPEND_CAP_USD" not in text
    assert job["env"]["TF_VAR_profiles"] == '["core"]'
    runs = "\n".join(s.get("run", "") for s in job["steps"])
    assert "scripts/proof_scale.py" in runs and "mem-peak-kib" in runs
    assert any(s.get("with", {}).get("name") == "scale" for s in job["steps"])


def test_the_markdown_table_reports_each_feed():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from proof_scale import markdown

    r = {"members": 100, "ok": True, "warehouse": {"gold_members": 100},
         "eligibility": {"files": 1, "bytes": 2_000_000, "rows": 100, "state": "success",
                         "seconds": 10.0, "rows_per_s": 10.0, "files_per_hour": 360.0}}  # fmt: skip
    text = markdown([r])
    assert "| 100 | eligibility | 1 | 2.0 | 100 | 10.0 s | 10.0 | 360.0 | success |" in text
