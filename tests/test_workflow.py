import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


@pytest.fixture
def workflow():
    path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_schedule_and_manual_dispatch(workflow):
    triggers = workflow["on"]
    assert triggers["schedule"] == [
        {"cron": "7,37 * * * *", "timezone": "Asia/Shanghai"},
        {"cron": "17 8 * * *", "timezone": "Asia/Shanghai"},
    ]
    assert triggers["workflow_dispatch"]["inputs"]["mode"]["options"] == [
        "collect", "digest", "full",
    ]
    assert workflow["concurrency"] == {"group": "daily-publish", "queue": "max"}


@pytest.mark.parametrize(
    ("event", "cron", "mode", "expected"),
    [
        ("schedule", "7,37 * * * *", "", ("true", "false", "false")),
        ("schedule", "17 8 * * *", "", ("true", "true", "true")),
        ("workflow_dispatch", "", "collect", ("true", "false", "false")),
        ("workflow_dispatch", "", "digest", ("false", "true", "false")),
        ("workflow_dispatch", "", "full", ("true", "true", "false")),
        ("workflow_dispatch", "", "unknown", None),
    ],
)
def test_workflow_routes(workflow, tmp_path, event, cron, mode, expected):
    steps = workflow["jobs"]["update"]["steps"]
    route = next(step for step in steps if step.get("id") == "route")
    output_path = tmp_path / "output"
    run = subprocess.run(
        [sys.executable, "-c", route["run"]],
        env={
            **os.environ,
            "EVENT": event,
            "CRON": cron,
            "MODE": mode,
            "GITHUB_OUTPUT": str(output_path),
        },
        capture_output=True,
        text=True,
    )
    if expected is None:
        assert run.returncode != 0
        assert not output_path.exists()
        return
    assert run.returncode == 0, run.stderr
    names = ("collect", "digest", "scheduled")
    assert output_path.read_text().splitlines() == [
        f"{name}={value}" for name, value in zip(names, expected, strict=True)
    ]


def test_workflow_publishes_before_reporting_partial_failure(workflow):
    update, deploy, report = (workflow["jobs"][job] for job in ("update", "deploy", "report"))
    steps = {step.get("id"): step for step in update["steps"]}
    assert steps["collect"]["continue-on-error"] is True
    assert steps["digest"]["continue-on-error"] is True
    assert steps["digest"]["env"]["DEEPSEEK_API_KEY"] == "${{ secrets.DEEPSEEK_API_KEY }}"
    assert deploy["needs"] == "update"
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}
    assert report["needs"] == ["update", "deploy"]
