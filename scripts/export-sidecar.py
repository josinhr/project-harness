#!/usr/bin/env python3
"""Pack project-harness into a .zip with its SHA-256, to install it without internet access.

Python 3.11+ standard library only. Same files in, same .zip out.

Usage:
  python3 scripts/export-sidecar.py --out <directory> [--date YYYYMMDD]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import sys
import zipfile
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parent.parent

INCLUDE_FILES = [
    "AGENTS.md",
    "LICENSE",
    "docs/OFFLINE_GUIDE.md",
    "scripts/adopt.py",
    "scripts/check-harness.py",
    "scripts/check-roadmap.py",
]

INCLUDE_DIRS = [
    ".agents/skills",
    "templates",
]

EXCLUDED_PARTS = {".git", "__pycache__", ".pytest_cache", ".DS_Store"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def collect_payload_files(root: Path = HARNESS_ROOT) -> list[Path]:
    files: list[Path] = []
    for rel in INCLUDE_FILES:
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(f"Required file not found: {path}")
        files.append(path)

    for rel_dir in INCLUDE_DIRS:
        base = root / rel_dir
        if not base.is_dir():
            raise FileNotFoundError(f"Required directory not found: {base}")
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(root).parts
            if any(part in EXCLUDED_PARTS for part in rel_parts):
                continue
            if path.suffix in EXCLUDED_SUFFIXES:
                continue
            files.append(path)

    return sorted(set(files), key=lambda p: p.relative_to(root).as_posix())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_sidecar(
    out_dir: Path,
    root: Path = HARNESS_ROOT,
    date_tag: str | None = None,
) -> tuple[Path, Path, str, int]:
    tag = date_tag or dt.date.today().strftime("%Y%m%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"project-harness-sidecar-{tag}.zip"
    sha_path = out_dir / f"project-harness-sidecar-{tag}.zip.sha256"

    payload = collect_payload_files(root)
    for path in (zip_path, sha_path):
        path.unlink(missing_ok=True)  # it could be a link to another file
    with zipfile.ZipFile(zip_path, "x", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in payload:
            arcname = path.relative_to(root).as_posix()
            # Fixed date and permissions keep the .zip identical on every machine
            info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            zf.writestr(info, path.read_bytes())

    digest = sha256_file(zip_path)
    with sha_path.open("x", encoding="utf-8") as fh:
        fh.write(f"{digest}  {zip_path.name}\n")
    return zip_path, sha_path, digest, len(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pack project-harness for offline installation")
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument("--date", default=None, help="Date tag for the file name (default: today)")
    args = parser.parse_args(argv)

    zip_path, sha_path, digest, count = export_sidecar(args.out.resolve(), date_tag=args.date)
    print(f"[OK] Created {zip_path} ({count} files)")
    print(f"[OK] SHA-256 ({sha_path.name}): {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
