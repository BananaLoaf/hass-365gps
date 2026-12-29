import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_version_matches_tag():
    ref = os.environ.get("GITHUB_REF", "")
    if ref.startswith("refs/tags/"):
        tags = [ref.removeprefix("refs/tags/")]
    else:
        tags = subprocess.check_output(
            ["git", "tag", "--points-at", "HEAD"], cwd=ROOT, text=True
        ).splitlines()

    if not tags:
        pytest.skip("No tags on HEAD")

    manifest = ROOT / "custom_components" / "365gps" / "manifest.json"
    version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
    assert f"v{version}" in tags, (
        f"manifest.json expects v{version}, found tags: {', '.join(tags)}"
    )
