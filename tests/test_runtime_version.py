"""Catch drift between the archive image, CI container and local interpreter pin."""
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def test_archive_and_ci_share_the_pinned_python_image():
    version = (ROOT / ".python-version").read_text().strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    dockerfile = (ROOT / "Dockerfile").read_text()
    workflow = (ROOT / ".github/workflows/tests.yaml").read_text()
    image, = re.findall(r"^FROM\s+(python:\S+)", dockerfile, re.M)
    assert image.startswith(f"python:{version}-")
    assert re.fullmatch(r".+@sha256:[0-9a-f]{64}", image)
    assert re.findall(r"^\s*container:\s*(python:\S+)", workflow, re.M) == [image]
