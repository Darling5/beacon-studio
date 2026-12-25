"""Package only whitelisted runtime files. No projects, caches, secrets or repository history."""

import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
engine = root / "engine"
if not engine.exists():
    engine = root.parent / "place-location-beacons"
version = (root / "VERSION").read_text().strip()
with zipfile.ZipFile(
    root / f"beacon-studio-v{version}.zip", "w", zipfile.ZIP_DEFLATED
) as z:
    for name in [
        "VERSION",
        "README.md",
        "EVALUATION.md",
        "requirements.txt",
        "studio.py",
        "planner.py",
        "cad.py",
        "views.py",
        "evaluate.py",
        "run.py",
        "accounts.py",
        "reports.py",
        "capture.py",
        "CAPTURE.md",
        "experience.py",
        "compose.yaml",
        "Dockerfile",
        ".dockerignore",
        "db-init.sql",
    ]:
        if (root / name).is_file():
            z.write(root / name, "beacon-studio/" + name)
    for path in (root / "dist").rglob("*"):
        if path.is_file() and path.name not in ("phone.png", "check.png"):
            z.write(path, "beacon-studio/" + path.relative_to(root).as_posix())
    for name in [
        "requirements.txt",
        "schemas/input.schema.json",
        "schemas/response.schema.json",
    ] + ["scripts/" + p.name for p in (engine / "scripts").glob("*.py")]:
        z.write(engine / name, "beacon-studio/engine/" + name)
    assert (
        "beacon-studio/dist/index.html" in z.namelist()
        and "beacon-studio/engine/scripts/run.py" in z.namelist()
    )
