"""Classify production inputs in the exact tree the PR would merge."""

import json
import os
import re
import subprocess
import sys

import yaml


SHARED = {
    "root-app.yaml",
    "clusters/prod.yaml",
    ".github/CODEOWNERS",
    ".github/workflows/production-gate.yaml",
    ".github/workflows/validate.yaml",
    "scripts/production_gate.py",
    "scripts/validate.sh",
    "scripts/fleet_check.py",
    "tests/test_production_gate.py",
}


def git(*args):
    return subprocess.check_output(["git", *args])


def reaches_production(path, revisions):
    if path in SHARED or path.startswith("applicationsets/"):
        return True
    if re.fullmatch(r"clusters/[^/]+\.yaml", path):
        # A removed or reclassified production cluster still needs review.
        return any(
            yaml.safe_load(git("show", f"{rev}:{path}")).get("environment") != "dev"
            for rev in revisions
        )
    if path.endswith(".md") and "/overlays/" not in path and "/prod/" not in path:
        return False
    if path.startswith("addons/"):
        # Bases and shared files affect both environments.
        return not path.partition("/overlays/")[2].startswith("dev/")
    if path.startswith("product-deployments/"):
        return not re.fullmatch(r"product-deployments/[^/]+/(?:overlays/)?dev/.*", path)
    # Product declarations also define the shared project and its permissions.
    return path.startswith(("products/", "charts/", "infrastructure/"))


def production_paths(base, head):
    # Report both paths of a move, including moves from prod into a dev folder.
    raw = git("diff", "--name-status", "--no-renames", "-z", base, head, "--")
    fields = os.fsdecode(raw).split("\0")[:-1]
    for i in range(0, len(fields), 2):
        status, path = fields[i:i + 2]
        revisions = {"A": (head,), "D": (base,)}.get(status, (base, head))
        if reaches_production(path, revisions):
            yield path


if __name__ == "__main__":
    paths = list(production_paths(*sys.argv[1:]))
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        if paths:
            print("### Production review required\n", file=summary)
            for path in paths:
                print("    " + json.dumps(path), file=summary)
        else:
            print("No production inputs changed.", file=summary)
    print("production=true" if paths else "production=false")
