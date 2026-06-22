#!/usr/bin/env python3
"""Build F012-0.2.zip local profile package for Creality Print machineList registration."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SYSTEM = REPO / "presets/system"
K2_PLUS_ZIP_URL = (
    "https://file2-cdn.creality.com/slice-profile/package/3.0.0/F008/0.2/1774963539/F008-0.2.zip"
)
PROCESS_LAYERS = ["0.06", "0.08", "0.10", "0.12", "0.14"]
FILAMENT_NAMES = [
    "CR-ABS",
    "CR-PETG",
    "CR-PLA",
    "CR-PLA Fluo",
    "CR-PLA Matte",
    "CR-Silk",
    "ENDER FAST PLA",
    "HP-ASA",
    "Hyper ABS",
    "Hyper PC",
    "Hyper PETG",
    "Hyper PLA",
]


def adapt_text(text: str) -> str:
    return (
        text.replace("K2 Plus", "K2 Pro")
        .replace("F008", "F012")
        .replace("350x0,350x350,0x350", "300x0,300x300,0x300")
        .replace('"printable_height":"350"', '"printable_height":"300"')
        .replace('"retract_lift_below":"349"', '"retract_lift_below":"299"')
        .replace('"preferred_process":"0.10mm Standard@K2 Plus"', '"preferred_process":"0.06mm Standard@K2 Pro"')
        .replace('"default_print_profile":"0.10mm Standard @K2 Plus"', '"default_print_profile":"0.06mm Standard @K2 Pro"')
        .replace("@K2 Plus", "@K2 Pro")
    )


def build_zip(output: Path) -> Path:
    import urllib.request

    staging = REPO / ".zip-staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    src_zip = staging / "source.zip"
    urllib.request.urlretrieve(K2_PLUS_ZIP_URL, src_zip)
    with zipfile.ZipFile(src_zip) as zf:
        zf.extractall(staging / "content")

    content = staging / "content"
    def_src = next(content.glob("F008-0.2.def.json"))
    def_dst = content / "F012-0.2.def.json"
    def_dst.write_text(adapt_text(def_src.read_text(encoding="utf-8")), encoding="utf-8")
    def_src.unlink()

    for path in content.rglob("*.json"):
        if path.name.endswith(".def.json"):
            continue
        path.write_text(adapt_text(path.read_text(encoding="utf-8")), encoding="utf-8")

    for path in list(content.rglob("*.json")):
        if path.name.endswith(".def.json"):
            continue
        new_name = adapt_text(path.name)
        if new_name != path.name:
            path.rename(path.with_name(new_name))

    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(content.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(content).as_posix())

    shutil.rmtree(staging)
    return output


if __name__ == "__main__":
    repo_zip = REPO / "packages/F012-0.2.zip"
    built = build_zip(repo_zip)
    print(f"Built {built} ({built.stat().st_size} bytes)")
