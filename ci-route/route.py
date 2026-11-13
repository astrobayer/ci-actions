#!/usr/bin/env python3
"""route.py - decide WHERE a MATLAB job of this organisation may run, and
whether it may run at all.

WHY ONE DECISION AND NOT TWELVE `if:` EXPRESSIONS
  Before 2026-11-13 every MATLAB job of the organisation said
  `runs-on: [self-hosted, Windows]` - in the seven PUBLIC repositories too,
  triggered by `pull_request`. The runner (A8) holds a licensed MATLAB, the
  data pools and a persistent work folder. Who may put code on it is a
  security decision, and a security decision written twelve times is twelve
  places to get it wrong. This file is the one place (R1).

THE RULES (docs/CI_GUIDE.md section 2 is the prose authority)
  R-1  Events. push, pull_request, workflow_dispatch, schedule, merge_group
       only. pull_request_target and comment triggers are refused: they run
       with the base repository's secrets and a write token.
  R-2  No forks. A pull request whose head lives in another repository is
       refused: external contributions are not accepted.
  R-3  Members only. The author of a pull request must hold write access
       (admin, maintain or write), read from the API at run time. The event
       payload's author_association is NOT used: GitHub reports CONTRIBUTOR
       for members whose organisation membership is private (measured by
       several projects in 2023 and 2026), so it would refuse members and
       could not be the authority.
  R-4  Private repositories: MATLAB exists only on A8 (no licence on
       GitHub-hosted runners for private repositories), so every member's
       job runs there. A request for `hosted` is refused, not degraded.
  R-5  Public repositories: A8 only when BOTH the actor and the triggering
       actor are on the self-hosted allow-list (default: matweigelt). The
       triggering actor matters because a re-run carries the re-runner as
       triggering actor and the original pusher as actor - either one alone
       could be borrowed. Everybody else runs on a GitHub-hosted runner,
       where MATLAB is free for public repositories.
  R-6  Policies (repository variable CI_MATLAB_RUNNER, or the input):
         a8        trusted -> A8, otherwise hosted           (default)
         balanced  pull_request -> hosted, otherwise as a8   (load balance)
         hosted    always hosted, A8 never                   (A8 relief)
         a8-only   trusted -> A8, otherwise refused          (A8-bound suites)
       An unknown policy is refused (R4 of the code rules: never degrade
       silently).
  R-7  A workflow_dispatch input may narrow the choice (a8 or hosted) but
       never widen it: requesting a8 still needs R-5, requesting hosted on
       a private repository is still R-4.

WHAT A REFUSAL DOES
  The route job NEVER fails. A failed `needs:` job makes its dependants
  SKIPPED, and GitHub counts a skipped job as a passing required check - so a
  refused pull request would show a green `matlab` context. Instead the
  refusal travels as runner=none, and:
    the gate job      runs anyway (runs-on falls back to ubuntu-latest) and
                      its first step, matlab-setup, fails with the reason:
                      the required context is RED.
    an optional job   (measurements, fits) carries
                      `if: needs.route.outputs.runner != 'none'` and is
                      skipped; it is not a required context.

USAGE
  Inside the composite action (reads the GITHUB_* environment):
      python3 route.py --emit "$GITHUB_OUTPUT"
  As a library (selftest/run.py):
      from route import decide; decide({...})

Created: 2026-11-13
Author:  Developed by Matthias Weigelt with the help of Anthropic
         Claude Opus 5.5, 2026-11-13
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ALLOWED_EVENTS = {"push", "pull_request", "workflow_dispatch", "schedule",
                  "merge_group"}
WRITE_PERMISSIONS = {"admin", "maintain", "write"}
POLICIES = {"a8", "balanced", "hosted", "a8-only"}
DEFAULT_POLICY = "a8"
DEFAULT_USERS = "matweigelt"
DEFAULT_A8_LABELS = "self-hosted,Windows"
DEFAULT_HOSTED = "windows-latest"


def _users(text: str) -> set:
    return {u.strip().lower() for u in (text or "").split(",") if u.strip()}


def decide(ctx: dict) -> dict:
    """Pure decision. ctx keys (all strings, missing = empty):

    event, private ('true'/'false'), actor, triggering_actor, repository,
    pr_head_repo, author_permission, policy, request, users, a8_labels,
    hosted.

    Returns {runner: 'a8'|'hosted'|'none', runs_on: JSON text,
             trusted: bool, refused: bool, reason: str}.
    """
    g = lambda k: (ctx.get(k) or "").strip()
    event = g("event")
    private_text = g("private").lower()
    private = private_text == "true"
    users = _users(g("users") or DEFAULT_USERS)
    actor, trig = g("actor").lower(), (g("triggering_actor") or g("actor")).lower()
    trusted = bool(actor) and actor in users and trig in users
    policy = (g("policy") or DEFAULT_POLICY).lower()
    request = g("request").lower()
    a8 = [x.strip() for x in (g("a8_labels") or DEFAULT_A8_LABELS).split(",")
          if x.strip()]
    hosted = g("hosted") or DEFAULT_HOSTED

    def out(runner, reason, refused=False):
        runs_on = {"a8": a8, "hosted": hosted, "none": "ubuntu-latest"}[runner]
        return {"runner": runner, "runs_on": json.dumps(runs_on),
                "trusted": trusted, "refused": refused, "reason": reason}

    def refuse(reason):
        return out("none", reason, refused=True)

    # R-1
    if event not in ALLOWED_EVENTS:
        return refuse(f"R-1: event '{event}' is not allowed to start a MATLAB "
                      "job (only push, pull_request, workflow_dispatch, "
                      "schedule, merge_group)")
    # Visibility decides R-4 vs R-5; unknown visibility is not "public".
    if private_text not in ("true", "false"):
        return refuse("R-4: repository visibility unknown in the event "
                      "payload - refusing rather than guessing public")
    # R-6 (validated before anything depends on it)
    if policy not in POLICIES:
        return refuse(f"R-6: CI_MATLAB_RUNNER='{policy}' is not one of "
                      f"{sorted(POLICIES)}")
    if request not in ("", "auto", "a8", "hosted"):
        return refuse(f"R-7: runner request '{request}' is not auto, a8 or "
                      "hosted")
    if event == "pull_request":
        # R-2
        head, repo = g("pr_head_repo").lower(), g("repository").lower()
        if not head or head != repo:
            return refuse(f"R-2: pull request from '{head or '?'}' into "
                          f"'{repo}': external contributions are not accepted "
                          "- push a branch to this repository instead")
        # R-3
        perm = g("author_permission").lower()
        if perm not in WRITE_PERMISSIONS:
            return refuse(f"R-3: the pull request author has permission "
                          f"'{perm or 'unknown'}' - only organisation members "
                          "with write access may run CI")

    # R-4
    if private:
        if request == "hosted" or policy == "hosted":
            return refuse("R-4: private repository - GitHub-hosted runners "
                          "carry no MATLAB licence here; hosted is impossible")
        return out("a8", "R-4: private repository, member -> A8")

    # R-5 / R-6 / R-7, public repository
    if request == "hosted" or policy == "hosted":
        return out("hosted", "R-6: hosted requested or policy 'hosted'")
    if request == "a8":
        if trusted:
            return out("a8", "R-7: a8 requested by an allow-listed user")
        return refuse("R-5: a8 requested, but actor "
                      f"'{actor}'/'{trig}' is not on the self-hosted "
                      "allow-list for public repositories")
    if policy == "balanced" and event == "pull_request":
        return out("hosted", "R-6: policy 'balanced' - pull requests on "
                   "hosted runners, A8 kept for main, schedule and dispatch")
    if trusted:
        return out("a8", f"R-5: allow-listed actor '{actor}' -> A8")
    if policy == "a8-only":
        return refuse(f"R-6: policy 'a8-only' and actor '{actor}'/'{trig}' "
                      "is not on the self-hosted allow-list")
    return out("hosted", f"R-5: actor '{actor}' not allow-listed -> hosted")


def _context_from_env() -> dict:
    """Read what the composite action exported into the environment."""
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    payload = {}
    if event_path and os.path.isfile(event_path):
        with open(event_path, encoding="utf-8") as fh:
            payload = json.load(fh)
    pr = payload.get("pull_request") or {}
    return {
        "event": os.environ.get("GITHUB_EVENT_NAME", ""),
        "private": str((payload.get("repository") or {}).get("private",
                                                              "")).lower(),
        "actor": os.environ.get("GITHUB_ACTOR", ""),
        "triggering_actor": os.environ.get("GITHUB_TRIGGERING_ACTOR", ""),
        "repository": os.environ.get("GITHUB_REPOSITORY", ""),
        "pr_head_repo": ((pr.get("head") or {}).get("repo") or {}).get(
            "full_name", ""),
        "author_permission": os.environ.get("ROUTE_AUTHOR_PERMISSION", ""),
        "policy": os.environ.get("ROUTE_POLICY", ""),
        "request": os.environ.get("ROUTE_REQUEST", ""),
        "users": os.environ.get("ROUTE_USERS", ""),
        "a8_labels": os.environ.get("ROUTE_A8_LABELS", ""),
        "hosted": os.environ.get("ROUTE_HOSTED", ""),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--emit", help="file to append name=value outputs to")
    args = ap.parse_args(argv)
    try:
        d = decide(_context_from_env())
    except Exception as exc:          # fail CLOSED, never crash the route job
        d = {"runner": "none", "runs_on": '"ubuntu-latest"', "trusted": False,
             "refused": True, "reason": f"route.py could not decide: {exc}"}
    reason = d["reason"].replace("\n", " ")
    lines = [f"runner={d['runner']}", f"runs-on={d['runs_on']}",
             f"trusted={'true' if d['trusted'] else 'false'}",
             f"refused={'true' if d['refused'] else 'false'}",
             f"reason={reason}"]
    print("\n".join(lines))
    if args.emit:
        with open(args.emit, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    kind = "warning" if d["refused"] else "notice"
    print(f"::{kind} title=ci-route::{d['runner']} - {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
