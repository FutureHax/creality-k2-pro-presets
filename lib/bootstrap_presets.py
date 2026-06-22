#!/usr/bin/env python3
"""Generate K2 Pro system presets from K2 Plus 0.2 templates."""

from __future__ import annotations

import json
import re
from pathlib import Path

CREALITY_SYSTEM = Path.home() / "Library/Application Support/Creality/Creality Print/7.0/system/Creality"
REPO = Path(__file__).resolve().parent.parent
SYSTEM_OUT = REPO / "presets/system"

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

PROCESS_LAYERS = ["0.06", "0.08", "0.10", "0.12", "0.14"]


def adapt_k2_plus_to_k2_pro(content: str) -> str:
    return content.replace("K2 Plus", "K2 Pro")


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.write("\n")


def adapt_preset_file(src: Path, dst: Path) -> None:
    text = src.read_text(encoding="utf-8")
    dst.write_text(adapt_k2_plus_to_k2_pro(text), encoding="utf-8")


def build_machine_preset() -> None:
    k2_pro_04 = load_json(CREALITY_SYSTEM / "machine/Creality K2 Pro 0.4 nozzle.json")
    k2_plus_02 = load_json(CREALITY_SYSTEM / "machine/Creality K2 Plus 0.2 nozzle.json")

    machine = dict(k2_pro_04)
    machine.update(
        {
            "name": "Creality K2 Pro 0.2 nozzle",
            "printer_variant": "0.2",
            "nozzle_diameter": ["0.2"],
            "max_layer_height": "0.14",
            "min_layer_height": "0.04",
            "retraction_length": "0.5",
            "retract_lift_below": "299",
            "default_print_profile": "0.06mm Standard @Creality K2 Pro 0.2 nozzle",
            "default_filament_profile": ["Hyper PLA @Creality K2 Pro 0.2 nozzle"],
            "setting_id": "244887",
        }
    )
    save_json(SYSTEM_OUT / "machine/Creality K2 Pro 0.2 nozzle.json", machine)


def build_process_presets() -> None:
    for layer in PROCESS_LAYERS:
        src = CREALITY_SYSTEM / f"process/{layer}mm Standard @Creality K2 Plus 0.2 nozzle.json"
        dst = SYSTEM_OUT / f"process/{layer}mm Standard @Creality K2 Pro 0.2 nozzle.json"
        adapt_preset_file(src, dst)


def build_filament_presets() -> None:
    for name in FILAMENT_NAMES:
        src = CREALITY_SYSTEM / f"filament/{name} @Creality K2 Plus 0.2 nozzle.json"
        dst = SYSTEM_OUT / f"filament/{name} @Creality K2 Pro 0.2 nozzle.json"
        adapt_preset_file(src, dst)

    wood_src = CREALITY_SYSTEM / "filament/CR-Wood @Creality K2 Plus 0.4 nozzle.json"
    wood = load_json(wood_src)
    wood["name"] = "CR-Wood @Creality K2 Pro 0.4 nozzle"
    wood["compatible_printers"] = ["Creality K2 Pro 0.4 nozzle"]
    save_json(SYSTEM_OUT / "filament/CR-Wood @Creality K2 Pro 0.4 nozzle.json", wood)


def build_patches() -> None:
    k2_pro_04_list = next(
        e
        for e in json.loads((CREALITY_SYSTEM / "machineList.json").read_text())["printerList"]
        if e["name"] == "K2 Pro" and e["nozzleDiameter"] == ["0.4"]
    )

    machine_list_entry = {
        "descriptionI18n": "K2 Pro 0.2mm nozzle (community preset)",
        "engineVersion": "3.0.0",
        "name": "K2 Pro",
        "nozzleDiameter": ["0.2"],
        "printerIntName": "F012",
        "seriesId": 9,
        "showVersion": "V3.10.0",
        "sliceDisplayVersions": k2_pro_04_list["sliceDisplayVersions"],
        "supMaterialType": k2_pro_04_list["supMaterialType"],
        "thumbnail": k2_pro_04_list["thumbnail"],
        "type": 1,
        "version": "",
        "xSize": 300,
        "ySize": 300,
        "zSize": 300,
        "zipUrl": "",
    }

    profile_version_entry = {
        "name": "Creality K2 Pro",
        "nozzleDiameter": ["0.2"],
        "showVersion": "V3.10.0",
        "updating": False,
    }

    creality_entries = {
        "machine": [
            {
                "name": "Creality K2 Pro 0.2 nozzle",
                "sub_path": "machine/Creality K2 Pro 0.2 nozzle.json",
            }
        ],
        "filament": [
            {
                "name": f"{name} @Creality K2 Pro 0.2 nozzle",
                "sub_path": f"filament/{name} @Creality K2 Pro 0.2 nozzle.json",
            }
            for name in FILAMENT_NAMES
        ]
        + [
            {
                "name": "CR-Wood @Creality K2 Pro 0.4 nozzle",
                "sub_path": "filament/CR-Wood @Creality K2 Pro 0.4 nozzle.json",
            }
        ],
        "process": [
            {
                "name": f"{layer}mm Standard @Creality K2 Pro 0.2 nozzle",
                "sub_path": f"process/{layer}mm Standard @Creality K2 Pro 0.2 nozzle.json",
            }
            for layer in PROCESS_LAYERS
        ],
    }

    patches_dir = SYSTEM_OUT / "patches"
    save_json(patches_dir / "machineList_k2_pro_0.2.json", machine_list_entry)
    save_json(patches_dir / "profile_version_k2_pro_0.2.json", profile_version_entry)
    save_json(patches_dir / "creality_json_entries.json", creality_entries)


def build_manifest() -> None:
    system_files = []
    for category in ("machine", "process", "filament"):
        for path in sorted((SYSTEM_OUT / category).glob("*.json")):
            system_files.append(
                {
                    "category": category,
                    "filename": path.name,
                    "repo_path": f"presets/system/{category}/{path.name}",
                }
            )

    user_files = []
    for category in ("machine", "process", "filament"):
        for path in sorted((REPO / "presets/user" / category).iterdir()):
            if path.is_file():
                user_files.append(
                    {
                        "category": category,
                        "filename": path.name,
                        "repo_path": f"presets/user/{category}/{path.name}",
                    }
                )

    manifest = {
        "version": 1,
        "printer": "Creality K2 Pro",
        "system_files": system_files,
        "user_files": user_files,
        "patches": {
            "machineList": "presets/system/patches/machineList_k2_pro_0.2.json",
            "profile_version": "presets/system/patches/profile_version_k2_pro_0.2.json",
            "creality_json": "presets/system/patches/creality_json_entries.json",
        },
        "machineList_match": {
            "name": "K2 Pro",
            "nozzleDiameter": ["0.2"],
            "printerIntName": "F012",
        },
        "profile_version_match": {
            "name": "Creality K2 Pro",
            "nozzleDiameter": ["0.2"],
        },
        "user_id": "2094037694",
        "creality_conf_model": {
            "model": "Creality K2 Pro",
            "nozzle_diameter": "0.2;0.4;0.6;0.8",
        },
        "profile_zip_name": "F012-0.2.zip",
    }

    save_json(REPO / "manifest.json", manifest)


def main() -> None:
    build_machine_preset()
    build_process_presets()
    build_filament_presets()
    build_patches()
    build_manifest()
    print(f"Generated {len(list(SYSTEM_OUT.rglob('*.json')))} system/patch files")


if __name__ == "__main__":
    main()
