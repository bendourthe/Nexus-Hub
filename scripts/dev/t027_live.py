"""Run the separately authorized two-arm T027 trial from its reviewed checkout."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .t027_arms import run_arm
from .t027_budget import Refused, enroll_ledger, experiment_ledger, start_arm, transaction
from .t027_provider import AnthropicSender

PILOT_KEY = "NEXUS_PILOT_ANTHROPIC_API_KEY"
ROOT = Path(__file__).resolve().parents[2]
INSTALLED_VERIFIER = ("check_plan_completion.py", "completion_minor.py", "approval_page.py",
                      "approval_binding.py", "repo_host.py", "nexus_process.py", "completion_budget.py")


def checked(*command, binary=False):
    allowed = ("SystemRoot", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP",
               "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "CODEX_SESSION_ID", "CODEX_THREAD_ID")
    env = {k: os.environ[k] for k in allowed if k in os.environ}
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, timeout=90,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise Refused("Required local check failed: " + Path(command[0]).name + " " + command[1])
    return result.stdout if binary else result.stdout.decode("utf-8").strip()


def verify(controller, receipt):
    session = os.environ.get("CODEX_SESSION_ID")
    if not session or not re.fullmatch("[a-f0-9]{64}", receipt):
        raise Refused("Current native session and exact receipt are required")
    installed = Path.home() / ".nexus-hub" / "scripts" / "check_plan_completion.py"
    bootstrap = ("import os,runpy,sys; p=sys.argv.pop(1); sys.path.insert(0,os.path.dirname(p)); "
                 "sys.argv[0]=p; runpy.run_path(p,run_name='__main__')")
    try:
        proof = json.loads(checked(sys.executable, "-I", "-B", "-c", bootstrap, str(installed), "record",
                                   "verify-t027-live", "--repo", str(controller), "--session", session,
                                   "--receipt", receipt))
    except Refused as error:
        raise Refused("The installed verifier could not read the live receipt; merge the reviewed change, "
                      "reinstall Nexus-Hub from develop, then capture") from error
    if (set(proof) != {"reviewed_head", "receipt", "ledger_commitment"} or proof["receipt"] != receipt
            or not re.fullmatch("[a-f0-9]{40}", str(proof["reviewed_head"]))):
        raise Refused("Native live receipt could not be verified")
    git = ("git", "--no-replace-objects", "-C", str(ROOT))
    if Path(checked(*git, "rev-parse", "--show-toplevel")).resolve() != ROOT:
        raise Refused("Reviewed repository path differs")
    if checked(*git, "rev-parse", "HEAD") != proof["reviewed_head"] or checked(*git, "status", "--porcelain"):
        raise Refused("A clean checkout of the exact reviewed revision is required")
    paths = ["scripts/dev/t027_" + module + ".py" for module in
             ("arms", "budget", "live", "messages", "provider", "transport")]
    for package in ("scripts/__init__.py", "scripts/dev/__init__.py"):
        if checked(*git, "ls-tree", proof["reviewed_head"], "--", package):
            paths.append(package)
        elif (ROOT / package).exists():
            raise Refused("Unexpected package initializer")
    for name in paths:
        path = ROOT / name
        expected = checked(*git, "cat-file", "blob", proof["reviewed_head"] + ":" + name, binary=True)
        if path.resolve() != path or path.read_bytes().replace(b"\r\n", b"\n") != expected.replace(b"\r\n", b"\n"):
            raise Refused("Runner source differs from reviewed revision: " + name)
    # The verifier that answered must itself be the reviewed code: merge, reinstall, then capture.
    for name in INSTALLED_VERIFIER:
        expected = checked(*git, "cat-file", "blob", proof["reviewed_head"] + ":scripts/" + name, binary=True)
        try:
            present = (installed.parent / name).read_bytes()
        except OSError as error:
            raise Refused("Installed verifier is incomplete: " + name) from error
        if present.replace(b"\r\n", b"\n") != expected.replace(b"\r\n", b"\n"):
            raise Refused("Installed verifier differs from the reviewed revision (" + name
                          + "); install Nexus-Hub from revision " + proof["reviewed_head"] + " first")
    # `python -m` puts the repository root first on the import path, and git status hides
    # ignored files, so an untracked module there could load in place of a real one.
    if os.environ.get("PYTHONPATH"):
        raise Refused("PYTHONPATH must be unset for the comparison")
    tracked = set(checked(*git, "ls-tree", "--name-only", proof["reviewed_head"]).splitlines())
    for entry in ROOT.iterdir():
        importable = (entry.suffix in (".py", ".pyw", ".pyc", ".pyd", ".so")
                      or (entry.is_dir() and (entry / "__init__.py").exists()))
        if importable and entry.name not in tracked:
            raise Refused("Untracked importable module at the repository root: " + entry.name)
    return proof


def transcript_usage(directory):
    totals = []
    for path in sorted(directory.rglob("agent-*.jsonl")):
        counts = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            message = row.get("message") or {}
            if row.get("type") != "assistant" or "usage" not in message:
                continue
            identity = message.get("id")
            if not isinstance(identity, str) or not identity:
                raise Refused("Missing provider message identity")
            usage = message["usage"]
            keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
            if any(type(usage.get(k)) is not int or usage[k] < 0 for k in keys):
                raise Refused("Subagent transcript has incomplete usage")
            current = {k: usage[k] for k in keys}
            if identity in counts and counts[identity] != current:
                raise Refused("Conflicting usage for one provider response")
            counts[identity] = current
        if not counts:
            raise Refused("Missing subagent usage")
        totals.append({"transcript": path.name, **{k: sum(row[k] for row in counts.values()) for k in keys}})
    if len(totals) != 3:
        raise Refused("Expected three distinct subagent transcripts")
    return totals


def measured_arm(arm, ledger, sender):
    directory = ledger.parent / ("arm-" + arm)
    with transaction(ledger) as db:
        saved = db.execute("SELECT result FROM measurements WHERE arm=?", (arm,)).fetchone()
    if saved:
        measurement = json.loads(saved[0])
        if measurement["usage"] != transcript_usage(directory):
            raise Refused("Completed arm transcript has changed")
        return measurement
    if directory.exists():
        raise Refused("Interrupted arm has no completed measurement; automatic restart refused")
    start_arm(ledger, arm)
    report = run_arm(arm, directory, ledger, sender)
    usage = transcript_usage(directory)
    with transaction(ledger) as db:
        observed = db.execute(
            "SELECT d.role, d.effort, COUNT(*) FROM calls c JOIN dispatched d ON d.call=c.id "
            "WHERE c.arm=? AND c.settled IS NOT NULL GROUP BY d.role,d.effort", (arm,)).fetchall()
        efforts = {role: effort for role, effort, count in observed if count >= (3 if role == "reviewer" else 1)}
        if efforts != {"parent": "max", "reviewer": "max" if arm == "A" else "high"}:
            raise Refused("Missing provider evidence for the parent and three reviewers")
        thinking = {role: sorted({value for (value,) in db.execute(
            "SELECT DISTINCT d.thinking FROM calls c JOIN dispatched d ON d.call=c.id "
            "WHERE c.arm=? AND d.role=? AND c.settled IS NOT NULL", (arm, role))}) for role in efforts}
        measurement = {"usage": usage, "observed_effort": efforts, "observed_thinking": thinking,
                       "cli_reported_cost_usd": report["total_cost_usd"]}
        db.execute("INSERT INTO measurements VALUES(?,?)", (arm, json.dumps(measurement)))
    return measurement


def run(controller, receipt):
    proof = verify(controller, receipt)
    ledger = experiment_ledger(receipt, proof["ledger_commitment"])
    sender = AnthropicSender(controller, receipt)
    summary = {arm: measured_arm(arm, ledger, sender) for arm in ("A", "B")}
    def total(arm):
        return sum(sum(v for k,v in usage.items() if k != "transcript") for usage in summary[arm]["usage"])
    summary["token_delta_b_minus_a"] = total("B") - total("A")
    with transaction(ledger) as db:
        summary["conservative_debit_nano_usd"], = db.execute("SELECT SUM(COALESCE(settled,reserved)) FROM calls").fetchone()
    summary["samples_per_arm"] = 1
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-ledger", action="store_true")
    parser.add_argument("--controller", type=Path)
    parser.add_argument("--receipt")
    args = parser.parse_args()
    try:
        if args.prepare_ledger and not (args.controller or args.receipt):
            print(enroll_ledger())
            return
        if args.prepare_ledger or not (args.controller and args.receipt):
            parser.error("Choose --prepare-ledger or supply --controller and --receipt together")
        print(json.dumps(run(args.controller, args.receipt), indent=2))
    except (OSError, Refused, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Comparison stopped: {error}\n")


if __name__ == "__main__":
    main()
