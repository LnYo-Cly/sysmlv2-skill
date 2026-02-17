#!/usr/bin/env python3
"""Rebuild bundled SysML v2 package index used by sysmlv2_validate.py."""

from __future__ import annotations

import json
from pathlib import Path

from sysmlv2_validate import load_model


def main() -> int:
    skill_root = Path(__file__).resolve().parent.parent
    library_root = skill_root / "assets" / "sysml-library" / "sysml.library"
    output = skill_root / "assets" / "sysml-library" / "package-index.json"

    if not library_root.exists():
        print(f"Library directory not found: {library_root}")
        return 1

    packages: set[str] = set()
    for file in library_root.rglob("*"):
        if file.suffix.lower() not in {".sysml", ".kerml"}:
            continue
        try:
            model = load_model(file)
        except UnicodeDecodeError:
            continue
        packages.update(name for name in model.declared_packages if name and not name.islower())

    output.write_text(json.dumps(sorted(packages), indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {output} with {len(packages)} package names.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
