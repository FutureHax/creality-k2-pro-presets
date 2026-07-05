#!/usr/bin/env python3
"""Core logic for apply-k2-pro-presets."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CREALITY_ROOT = Path.home() / "Library/Application Support/Creality/Creality Print"


@dataclass
class CheckResult:
    missing_system: list[str] = field(default_factory=list)
    missing_user: list[str] = field(default_factory=list)
    missing_index: list[str] = field(default_factory=list)
    broken_inherits: list[str] = field(default_factory=list)
    invalid_json: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(
            [
                self.missing_system,
                self.missing_user,
                self.missing_index,
                self.broken_inherits,
                self.invalid_json,
                self.mismatched,
            ]
        )


def load_manifest() -> dict:
    with (REPO / "manifest.json").open(encoding="utf-8") as f:
        return json.load(f)


def find_config_root() -> Path:
    candidates = sorted(CREALITY_ROOT.glob("*/system/Creality"), reverse=True)
    if not candidates:
        raise SystemExit(f"No Creality Print config found under {CREALITY_ROOT}")
    return candidates[0]


def find_user_id(config_root: Path) -> str:
    manifest = load_manifest()
    if manifest.get("user_id"):
        user_dir = config_root.parent.parent / "user" / manifest["user_id"]
        if user_dir.is_dir():
            return manifest["user_id"]

    user_root = config_root.parent.parent / "user"
    ids = sorted(p.name for p in user_root.iterdir() if p.is_dir() and p.name.isdigit())
    if not ids:
        raise SystemExit(f"No numeric user ID directory found under {user_root}")
    if len(ids) > 1:
        print(f"Warning: multiple user IDs found ({', '.join(ids)}); using {ids[-1]}", file=sys.stderr)
    return ids[-1]


def is_creality_running() -> bool:
    try:
        result = subprocess.run(
            ["pgrep", "-x", "CrealityPrint"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False


def read_json(path: Path) -> dict | list:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: dict | list) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.write("\n")


def validate_json_file(path: Path, invalid: list[str]) -> None:
    try:
        read_json(path)
    except json.JSONDecodeError as exc:
        invalid.append(f"{path}: {exc}")


def files_match(a: Path, b: Path) -> bool:
    if not a.exists() or not b.exists():
        return False
    return a.read_bytes() == b.read_bytes()


def index_has_machine_list_entry(data: dict, match: dict) -> bool:
    for entry in data.get("printerList", []):
        if (
            entry.get("name") == match["name"]
            and entry.get("printerIntName") == match["printerIntName"]
            and entry.get("nozzleDiameter") == match["nozzleDiameter"]
        ):
            return True
    return False


def profile_version_entries(data: dict | list) -> list:
    if isinstance(data, dict):
        return data.get("Creality", [])
    return data


def index_has_profile_version_entry(data: dict | list, match: dict) -> bool:
    for entry in profile_version_entries(data):
        if entry.get("name") == match["name"] and entry.get("nozzleDiameter") == match["nozzleDiameter"]:
            return True
    return False


def index_has_creality_entry(data: dict, section: str, name: str) -> bool:
    return any(item.get("name") == name for item in data.get(section, []))


SKIP_MERGE_KEYS = frozenset(
    {
        "name",
        "inherits",
        "from",
        "setting_id",
        "filament_id",
        "base_id",
        "print_settings_id",
        "filament_settings_id",
        "type",
    }
)


def find_preset_path(config_root: Path, user_id: str, preset_name: str) -> Path | None:
    candidates = [
        config_root / "process" / f"{preset_name}.json",
        config_root / "filament" / f"{preset_name}.json",
        config_root / "machine" / f"{preset_name}.json",
        config_root.parent.parent / "user" / user_id / "process" / f"{preset_name}.json",
        config_root.parent.parent / "user" / user_id / "filament" / f"{preset_name}.json",
        config_root.parent.parent / "user" / user_id / "machine" / f"{preset_name}.json",
    ]
    return next((p for p in candidates if p.exists()), None)


def flatten_preset(config_root: Path, user_id: str, preset_path: Path) -> dict:
    data = read_json(preset_path)
    merged: dict = {}
    seen: set[str] = set()
    inherit = data.get("inherits")
    while inherit and inherit not in seen:
        seen.add(inherit)
        parent_path = find_preset_path(config_root, user_id, inherit)
        if parent_path is None:
            break
        parent = read_json(parent_path)
        for key, value in parent.items():
            if key not in SKIP_MERGE_KEYS:
                merged[key] = value
        inherit = parent.get("inherits")

    flattened = dict(merged)
    flattened.update(data)
    flattened.pop("inherits", None)
    flattened["from"] = data.get("from", "User")
    return flattened


DEFAULT_USER_VERSION = "25.12.4.14"
MACHINE_0_2 = "Creality K2 Pro 0.2 nozzle"
USER_MACHINE_0_2 = "Stock Creality K2 Pro 0.2 nozzle"
LEGACY_USER_MACHINE_0_2 = "E3D HF Creality K2 Pro 0.2 nozzle"
PROCESS_BASE_0_2 = "0.06mm Standard @Creality K2 Pro 0.2 nozzle - Custom"
HOHANSEN_0_2 = "0.04mm Fine@Creality K2 Pro 0.2 nozzle - HOHansen"
DD_HQ_0_2 = "Dungeons and Derps HQ 2.0@Creality K2 Pro 0.2 nozzle"
HPLA_SYS_0_2 = "Hyper PLA @Creality K2 Pro 0.2 nozzle"
HPLA_CUSTOM_0_2 = "Hyper PLA @Creality K2 Pro 0.2 nozzle - Custom"
HPETG_SYS_0_2 = "Hyper PETG @Creality K2 Pro 0.2 nozzle"
HPETG_CUSTOM_0_2 = "Hyper PETG @Creality K2 Pro 0.2 nozzle - Custom"
SUPPORT_HPLA_0_2 = "Support Hyper PLA @Creality K2 Pro 0.2 nozzle"
SUPPORT_HPETG_0_2 = "Support Hyper PETG @Creality K2 Pro 0.2 nozzle"
LEGACY_PROCESS_BASE_0_2 = "0.06mm Standard @Creality K2 Pro 0.2 nozzle"

METADATA_KEYS = frozenset(
    {
        "base_id",
        "from",
        "name",
        "print_settings_id",
        "version",
        "type",
        "compatible_printers",
        "compatible_printers_condition",
        "instantiation",
        "inherits",
        "is_custom_defined",
        "filament_settings_id",
        "filament_id",
        "printer_settings_id",
        "setting_id",
    }
)

THIN_INHERIT_PROCESS = frozenset({HOHANSEN_0_2, DD_HQ_0_2})
THIN_INHERIT_FILAMENT = frozenset({SUPPORT_HPLA_0_2, SUPPORT_HPETG_0_2})
FILAMENT_CUSTOM_0_2 = frozenset({HPLA_CUSTOM_0_2, HPETG_CUSTOM_0_2})
STANDALONE_USER_0_2 = THIN_INHERIT_PROCESS | THIN_INHERIT_FILAMENT | FILAMENT_CUSTOM_0_2 | {PROCESS_BASE_0_2}
LEGACY_USER_MACHINE_NAME = "Creality K2 Pro 0.2 nozzle"

EXPECTED_USER_0_2_PRESETS: tuple[tuple[str, str], ...] = (
    ("machine", USER_MACHINE_0_2),
    ("process", PROCESS_BASE_0_2),
    ("process", HOHANSEN_0_2),
    ("process", DD_HQ_0_2),
    ("filament", HPLA_CUSTOM_0_2),
    ("filament", HPETG_CUSTOM_0_2),
    ("filament", SUPPORT_HPLA_0_2),
    ("filament", SUPPORT_HPETG_0_2),
)


def merge_standalone_preset(
    base: dict,
    delta: dict,
    name: str,
    category: str,
    base_id: str | None = None,
    version: str | None = None,
) -> dict:
    merged = {key: value for key, value in base.items() if key not in METADATA_KEYS}
    merged.update({key: value for key, value in delta.items() if key not in METADATA_KEYS})
    merged["name"] = name
    merged["from"] = "User"
    merged["is_custom_defined"] = "0"
    merged["type"] = category
    merged["version"] = version or base.get("version") or DEFAULT_USER_VERSION
    merged.pop("inherits", None)
    if category == "process":
        merged["base_id"] = base_id or base.get("base_id") or "GP004"
        merged["print_settings_id"] = name
    elif category == "filament":
        merged["base_id"] = base_id or base.get("base_id") or "GFSA04"
        merged["filament_settings_id"] = [name]
    return merged


def extract_preset_delta(override: dict, parent: dict) -> dict:
    return {
        key: value
        for key, value in override.items()
        if key not in METADATA_KEYS and parent.get(key) != value
    }


def flatten_user_0_2_presets(config_root: Path, user_id: str) -> int:
    """Flatten base user presets only; standalone overrides are rebuilt separately."""
    user_root = config_root.parent.parent / "user" / user_id
    skip_names = STANDALONE_USER_0_2 | {USER_MACHINE_0_2}
    count = 0
    for category in ("process", "filament", "machine"):
        for preset_path in user_root.joinpath(category).glob("*K2 Pro 0.2*.json"):
            if preset_path.stem in skip_names:
                continue
            flattened = flatten_preset(config_root, user_id, preset_path)
            write_json(preset_path, flattened)
            count += 1
    return count


def create_user_filament_custom_0_2(
    config_root: Path,
    user_id: str,
    system_name: str,
    custom_name: str,
    overrides: dict | None = None,
) -> bool:
    """Standalone user filament preset (system 0.2 filaments are not loaded in-memory)."""
    user_root = config_root.parent.parent / "user" / user_id
    src = config_root / "filament" / f"{system_name}.json"
    dst = user_root / "filament" / f"{custom_name}.json"
    if overrides is not None:
        data = dict(overrides)
    elif src.exists():
        data = flatten_preset(config_root, user_id, src)
    else:
        return False

    data["name"] = custom_name
    data["from"] = "User"
    data["filament_settings_id"] = [custom_name]
    data.pop("inherits", None)
    write_json(dst, data)
    register_user_preset(dst, user_id)
    return True


def restore_user_0_2_standalone_presets(config_root: Path, user_id: str) -> int:
    """Rebuild HoHansen, D&D, and support filaments as standalone user presets."""
    user_root = config_root.parent.parent / "user" / user_id
    base_path = user_root / "process" / f"{PROCESS_BASE_0_2}.json"
    if not base_path.exists():
        return 0

    base_data = read_json(base_path)
    count = 0

    plus_hoh = user_root / "process" / "0.04mm Fine@Creality K2 Plus 0.2 nozzle - HOHansen.json"
    hoh_path = user_root / "process" / f"{HOHANSEN_0_2}.json"
    if plus_hoh.exists():
        hoh_delta = {key: value for key, value in read_json(plus_hoh).items() if key not in METADATA_KEYS}
        hoh_version = read_json(plus_hoh).get("version", DEFAULT_USER_VERSION)
    elif hoh_path.exists():
        current = read_json(hoh_path)
        if current.get("inherits") or len(current) < 40:
            hoh_delta = {key: value for key, value in current.items() if key not in METADATA_KEYS}
        else:
            hoh_delta = extract_preset_delta(current, base_data)
        hoh_version = current.get("version", DEFAULT_USER_VERSION)
    else:
        hoh_delta = {}
        hoh_version = DEFAULT_USER_VERSION

    write_json(
        hoh_path,
        merge_standalone_preset(base_data, hoh_delta, HOHANSEN_0_2, "process", version=hoh_version),
    )
    register_user_preset(hoh_path, user_id)
    count += 1

    dnd_path = user_root / "process" / f"{DD_HQ_0_2}.json"
    if dnd_path.exists():
        current = read_json(dnd_path)
        if current.get("inherits") or len(current) < 40:
            dnd_delta = {key: value for key, value in current.items() if key not in METADATA_KEYS}
        else:
            dnd_delta = extract_preset_delta(current, base_data)
        write_json(
            dnd_path,
            merge_standalone_preset(
                base_data,
                dnd_delta,
                DD_HQ_0_2,
                "process",
                version=current.get("version", DEFAULT_USER_VERSION),
            ),
        )
        register_user_preset(dnd_path, user_id)
        count += 1

    hpla_custom_path = user_root / "filament" / f"{HPLA_CUSTOM_0_2}.json"
    if hpla_custom_path.exists():
        hpla_custom = read_json(hpla_custom_path)
        support_pla_path = user_root / "filament" / f"{SUPPORT_HPLA_0_2}.json"
        if support_pla_path.exists():
            current = read_json(support_pla_path)
            if current.get("inherits") or len(current) < 40:
                support_delta = {key: value for key, value in current.items() if key not in METADATA_KEYS}
            else:
                support_delta = extract_preset_delta(current, hpla_custom)
            write_json(
                support_pla_path,
                merge_standalone_preset(
                    hpla_custom,
                    support_delta,
                    SUPPORT_HPLA_0_2,
                    "filament",
                    base_id="GFSA05",
                    version=current.get("version", DEFAULT_USER_VERSION),
                ),
            )
            register_user_preset(support_pla_path, user_id)
            count += 1

    hpetg_custom_path = user_root / "filament" / f"{HPETG_CUSTOM_0_2}.json"
    if hpetg_custom_path.exists():
        hpetg_custom = read_json(hpetg_custom_path)
        support_petg_path = user_root / "filament" / f"{SUPPORT_HPETG_0_2}.json"
        if support_petg_path.exists():
            current = read_json(support_petg_path)
            if current.get("inherits") or len(current) < 40:
                support_delta = {key: value for key, value in current.items() if key not in METADATA_KEYS}
            else:
                support_delta = extract_preset_delta(current, hpetg_custom)
            if "default_filament_colour" not in support_delta:
                support_delta["default_filament_colour"] = ["#000000"]
            write_json(
                support_petg_path,
                merge_standalone_preset(
                    hpetg_custom,
                    support_delta,
                    SUPPORT_HPETG_0_2,
                    "filament",
                    version=current.get("version", DEFAULT_USER_VERSION),
                ),
            )
            register_user_preset(support_petg_path, user_id)
            count += 1

    return count


def remove_legacy_user_process_0_2(user_root: Path) -> None:
    legacy = user_root / "process" / f"{LEGACY_PROCESS_BASE_0_2}.json"
    if legacy.exists():
        subprocess.run(["chflags", "nouchg", str(legacy)], check=False)
        legacy.unlink()
    legacy_info = user_root / "process" / f"{LEGACY_PROCESS_BASE_0_2}.info"
    if legacy_info.exists():
        subprocess.run(["chflags", "nouchg", str(legacy_info)], check=False)
        legacy_info.unlink()


def restore_user_0_2_preset_chain(config_root: Path, user_id: str) -> dict[str, int | bool]:
    promoted = promote_system_presets_to_user(config_root, user_id)
    flattened = flatten_user_0_2_presets(config_root, user_id)
    hpla_custom = create_user_filament_custom_0_2(config_root, user_id, HPLA_SYS_0_2, HPLA_CUSTOM_0_2)

    repo_petg = REPO / f"presets/user/filament/{HPETG_CUSTOM_0_2}.json"
    legacy_petg = REPO / f"presets/user/filament/{HPETG_SYS_0_2}.json"
    petg_source = repo_petg if repo_petg.exists() else legacy_petg
    if petg_source.exists():
        petg_overrides = read_json(petg_source)
        petg_overrides["name"] = HPETG_CUSTOM_0_2
        petg_overrides["filament_settings_id"] = [HPETG_CUSTOM_0_2]
        petg_overrides.pop("inherits", None)
        hpetg_custom = create_user_filament_custom_0_2(
            config_root,
            user_id,
            HPETG_SYS_0_2,
            HPETG_CUSTOM_0_2,
            overrides=petg_overrides,
        )
    else:
        hpetg_custom = create_user_filament_custom_0_2(
            config_root,
            user_id,
            HPETG_SYS_0_2,
            HPETG_CUSTOM_0_2,
        )

    thin = restore_user_0_2_standalone_presets(config_root, user_id)
    return {
        "promoted": promoted,
        "flattened": flattened,
        "hpla_custom": hpla_custom,
        "hpetg_custom": hpetg_custom,
        "thin": thin,
    }


def sidecar_path(preset_path: Path) -> Path:
    return preset_path.with_suffix(".info")


def read_sidecar(preset_path: Path) -> dict[str, str]:
    info_path = sidecar_path(preset_path)
    if not info_path.exists():
        return {}
    values: dict[str, str] = {}
    for line in info_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def write_sidecar(preset_path: Path, values: dict[str, str]) -> None:
    lines = [f"{key} = {value}" for key, value in values.items()]
    sidecar_path(preset_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def setting_id_for(name: str) -> str:
    return hashlib.sha1(name.encode("utf-8")).hexdigest()[:24]


def register_user_preset(preset_path: Path, user_id: str) -> None:
    """Ensure user preset JSON + .info sidecar match what Creality Print expects."""
    data = read_json(preset_path)
    name = data.get("name") or preset_path.stem
    data["name"] = name
    data["from"] = "User"

    category = preset_path.parent.name
    if category == "machine":
        data.setdefault("base_id", "244887")
        data.setdefault("version", DEFAULT_USER_VERSION)
        data["type"] = "machine"
        data["printer_settings_id"] = name
    elif category == "process":
        data.setdefault("base_id", "GP004")
        data.setdefault("version", DEFAULT_USER_VERSION)
        data.setdefault("type", "process")
        data.setdefault("is_custom_defined", "0")
        data["print_settings_id"] = name
        if data.get("inherits"):
            data.pop("compatible_printers", None)
        else:
            compat = data.get("compatible_printers") or []
            if not compat or MACHINE_0_2 in compat or LEGACY_USER_MACHINE_0_2 in compat:
                data["compatible_printers"] = [USER_MACHINE_0_2, MACHINE_0_2]
    elif category == "filament":
        data.setdefault("base_id", "GFSA04")
        data.setdefault("version", DEFAULT_USER_VERSION)
        data.setdefault("type", "filament")
        data.setdefault("is_custom_defined", "0")
        data.setdefault(
            "filament_settings_id",
            [name] if isinstance(data.get("filament_settings_id"), list) else name,
        )
        if isinstance(data["filament_settings_id"], list):
            data["filament_settings_id"] = [name]
        else:
            data["filament_settings_id"] = name
        if data.get("inherits"):
            data.pop("compatible_printers", None)
        else:
            compat = data.get("compatible_printers") or []
            if not compat or MACHINE_0_2 in compat or LEGACY_USER_MACHINE_0_2 in compat:
                data["compatible_printers"] = [USER_MACHINE_0_2, MACHINE_0_2]

    write_json(preset_path, data)

    sidecar = read_sidecar(preset_path)
    sidecar["sync_info"] = ""
    sidecar["user_id"] = user_id
    sidecar.setdefault("setting_id", setting_id_for(name))
    sidecar.setdefault("base_id", data.get("base_id", ""))
    sidecar["updated_time"] = str(int(time.time()))
    write_sidecar(preset_path, sidecar)


def register_user_0_2_presets(config_root: Path, user_id: str) -> int:
    user_root = config_root.parent.parent / "user" / user_id
    count = 0
    for category in ("machine", "process", "filament"):
        patterns = ("*K2 Pro 0.2*.json", f"{USER_MACHINE_0_2}.json")
        for pattern in patterns:
            for preset_path in user_root.joinpath(category).glob(pattern):
                register_user_preset(preset_path, user_id)
                count += 1
    return count


def remove_legacy_user_machine_0_2(config_root: Path, user_id: str) -> None:
    user_root = config_root.parent.parent / "user" / user_id / "machine"
    legacy_names = {LEGACY_USER_MACHINE_0_2, LEGACY_USER_MACHINE_NAME, MACHINE_0_2}
    legacy_names.discard(USER_MACHINE_0_2)
    for legacy_name in legacy_names:
        for suffix in (".json", ".info"):
            path = user_root / f"{legacy_name}{suffix}"
            if path.exists():
                subprocess.run(["chflags", "nouchg", str(path)], check=False)
                path.unlink()


def create_user_machine_0_2(config_root: Path, user_id: str) -> bool:
    """Create a cloud-safe user machine preset for the stock Creality 0.2 unicorn nozzle."""
    user_root = config_root.parent.parent / "user" / user_id
    dst = user_root / "machine" / f"{USER_MACHINE_0_2}.json"
    src = config_root / "machine" / f"{MACHINE_0_2}.json"
    if not src.exists():
        return False

    remove_legacy_user_machine_0_2(config_root, user_id)

    data = flatten_preset(config_root, user_id, src)
    data["name"] = USER_MACHINE_0_2
    data["from"] = "User"
    data["printer_settings_id"] = USER_MACHINE_0_2
    data["base_id"] = "244887"
    data["version"] = DEFAULT_USER_VERSION
    data["printer_select_mac"] = "FCEE280DA882"
    data["default_print_profile"] = PROCESS_BASE_0_2
    data.pop("inherits", None)
    write_json(dst, data)
    register_user_preset(dst, user_id)
    return True


def promote_system_presets_to_user(config_root: Path, user_id: str) -> int:
    """Promote the 0.2 process base under a cloud-safe custom name."""
    promoted = [
        ("process", "0.06mm Standard @Creality K2 Pro 0.2 nozzle.json"),
    ]
    count = 0
    user_root = config_root.parent.parent / "user" / user_id
    remove_legacy_user_process_0_2(user_root)
    for category, filename in promoted:
        src = config_root / category / filename
        if not src.exists():
            continue
        dst = user_root / category / f"{PROCESS_BASE_0_2}.json"
        flattened = flatten_preset(config_root, user_id, src)
        flattened["name"] = PROCESS_BASE_0_2
        flattened["print_settings_id"] = PROCESS_BASE_0_2
        flattened["from"] = "User"
        flattened.pop("inherits", None)
        write_json(dst, flattened)
        register_user_preset(dst, user_id)
        count += 1
    return count


def activate_0_2_selection(config_root: Path, user_id: str | None = None) -> None:
    machine = USER_MACHINE_0_2
    process = HOHANSEN_0_2
    filament = HPLA_CUSTOM_0_2

    conf_path = config_version_root(config_root) / "Creality.conf"
    if conf_path.exists():
        conf = read_json(conf_path)
        conf.setdefault("presets", {})
        conf["presets"]["machine"] = machine
        conf["presets"]["process"] = process
        conf["presets"]["filaments"] = [filament]
        conf.setdefault("app", {})
        conf["app"]["sync_system_preset"] = False
        conf["app"]["sync_user_preset"] = False
        write_json(conf_path, conf)

    version_root = config_root.parent.parent
    for sync_path in (
        version_root / "user/Temp/sync_data.json",
        version_root / f"user/{user_id}/sync_data/sync_data.json" if user_id else None,
    ):
        if sync_path is None or not sync_path.exists():
            continue
        sync = read_json(sync_path)
        sync["current_machine"] = machine
        write_json(sync_path, sync)


def lock_user_0_2_presets(config_root: Path, user_id: str, locked: bool) -> int:
    user_root = config_root.parent.parent / "user" / user_id
    flag = "uchg" if locked else "nouchg"
    count = 0
    seen: set[Path] = set()
    patterns = ("*K2 Pro 0.2*", f"{USER_MACHINE_0_2}*")
    for category in ("machine", "process", "filament"):
        for pattern in patterns:
            for path in user_root.joinpath(category).glob(pattern):
                if path in seen:
                    continue
                seen.add(path)
                subprocess.run(["chflags", flag, str(path)], check=False)
                count += 1
    return count


def resolve_inherit_chain(config_root: Path, user_id: str, preset_path: Path) -> list[str]:
    broken: list[str] = []
    seen: set[str] = set()
    current = preset_path

    while current.suffix == ".json":
        try:
            data = read_json(current)
        except json.JSONDecodeError:
            broken.append(f"{preset_path.name}: invalid JSON")
            break

        inherit = data.get("inherits")
        if not inherit:
            break
        if inherit in seen:
            broken.append(f"{preset_path.name}: inherit cycle at {inherit}")
            break
        seen.add(inherit)

        parent_candidates = [
            config_root / "process" / f"{inherit}.json",
            config_root / "filament" / f"{inherit}.json",
            config_root / "machine" / f"{inherit}.json",
            config_root.parent.parent / "user" / user_id / "process" / f"{inherit}.json",
            config_root.parent.parent / "user" / user_id / "filament" / f"{inherit}.json",
            config_root.parent.parent / "user" / user_id / "machine" / f"{inherit}.json",
        ]
        parent = next((p for p in parent_candidates if p.exists()), None)
        if parent is None:
            broken.append(f"{preset_path.name}: missing inherit parent '{inherit}'")
            break
        current = parent

    return broken


def check(config_root: Path | None = None, user_id: str | None = None, compare_content: bool = False) -> CheckResult:
    manifest = load_manifest()
    config_root = config_root or find_config_root()
    user_id = user_id or find_user_id(config_root)
    result = CheckResult()

    for item in manifest["system_files"]:
        live = config_root / item["category"] / item["filename"]
        repo = REPO / item["repo_path"]
        if not live.exists():
            result.missing_system.append(str(live))
        elif compare_content and not files_match(repo, live):
            result.mismatched.append(str(live))
        validate_json_file(live if live.exists() else repo, result.invalid_json)

    for item in manifest["user_files"]:
        live = config_root.parent.parent / "user" / user_id / item["category"] / item["filename"]
        repo = REPO / item["repo_path"]
        if not live.exists():
            result.missing_user.append(str(live))
        elif compare_content and live.suffix == ".json" and not files_match(repo, live):
            result.missing_user.append(f"{live} (content differs)")

    machine_list_path = config_root / "machineList.json"
    profile_version_path = config_root / "profile_version.json"
    creality_json_path = config_root.parent / "Creality.json"

    machine_list = read_json(machine_list_path)
    if not index_has_machine_list_entry(machine_list, manifest["machineList_match"]):
        result.missing_index.append("machineList.json: K2 Pro 0.2 entry")

    profile_version = read_json(profile_version_path)
    if not index_has_profile_version_entry(profile_version, manifest["profile_version_match"]):
        result.missing_index.append("profile_version.json: K2 Pro 0.2 entry")

    conf_path = config_version_root(config_root) / "Creality.conf"
    if conf_path.exists():
        conf = read_json(conf_path)
        target = manifest["creality_conf_model"]["nozzle_diameter"]
        model_entry = next((m for m in conf.get("models", []) if m.get("model") == "Creality K2 Pro"), None)
        if not model_entry or model_entry.get("nozzle_diameter") != target:
            result.missing_index.append(f"Creality.conf: models nozzle_diameter missing 0.2 (have {model_entry.get('nozzle_diameter') if model_entry else 'none'})")

    machine_model_path = config_root / "machine" / manifest["machine_model"]["filename"]
    if machine_model_path.exists():
        machine_model = read_json(machine_model_path)
        target_mm = manifest["machine_model"]["nozzle_diameter"]
        if machine_model.get("nozzle_diameter") != target_mm:
            result.missing_index.append(
                f"machine model: nozzle_diameter missing 0.2 (have {machine_model.get('nozzle_diameter')})"
            )
    else:
        result.missing_index.append(f"machine model missing: {machine_model_path}")

    zip_path = profile_zip_path(config_root)
    if not zip_path.exists():
        result.missing_index.append(f"profile package missing: {zip_path}")

    creality_json = read_json(creality_json_path)
    patch_entries = read_json(REPO / manifest["patches"]["creality_json"])
    for section, entries in patch_entries.items():
        for entry in entries:
            if not index_has_creality_entry(creality_json, section, entry["name"]):
                result.missing_index.append(f"Creality.json: {entry['name']}")

    user_root = config_root.parent.parent / "user" / user_id
    for category, name in EXPECTED_USER_0_2_PRESETS:
        preset_path = user_root / category / f"{name}.json"
        info_path = sidecar_path(preset_path)
        if not preset_path.exists():
            result.missing_user.append(str(preset_path))
            continue
        try:
            preset_data = read_json(preset_path)
        except json.JSONDecodeError as exc:
            result.invalid_json.append(f"{preset_path}: {exc}")
            continue
        if preset_data.get("inherits"):
            result.broken_inherits.append(f"{name}: user 0.2 preset must be standalone (still has inherits)")
        if not preset_data.get("type"):
            result.broken_inherits.append(f"{name}: missing type field")
        if info_path.exists():
            sidecar = read_sidecar(preset_path)
            if sidecar.get("sync_info") not in ("", None):
                result.missing_index.append(f"{name}: sidecar sync_info should be empty (have {sidecar.get('sync_info')!r})")

    conf_path = config_version_root(config_root) / "Creality.conf"
    if conf_path.exists():
        conf = read_json(conf_path)
        app = conf.get("app", {})
        if app.get("sync_user_preset") is not False:
            result.missing_index.append("Creality.conf: sync_user_preset should be false")
        if app.get("sync_system_preset") is not False:
            result.missing_index.append("Creality.conf: sync_system_preset should be false")
        presets = conf.get("presets", {})
        if presets.get("machine") != USER_MACHINE_0_2:
            result.missing_index.append(
                f"Creality.conf: presets.machine should be {USER_MACHINE_0_2!r} (have {presets.get('machine')!r})"
            )

    for category in ("process", "filament", "machine"):
        for preset in user_root.joinpath(category).glob("*K2 Pro 0.2*.json"):
            if preset.stem in STANDALONE_USER_0_2 | {USER_MACHINE_0_2}:
                continue
            result.broken_inherits.extend(resolve_inherit_chain(config_root, user_id, preset))

    return result


def config_version_root(config_root: Path) -> Path:
    return config_root.parent.parent


def profile_zip_path(config_root: Path) -> Path:
    manifest = load_manifest()
    return config_root / "packages" / manifest["profile_zip_name"]


def deploy_profile_zip(config_root: Path) -> Path:
    from build_profile_zip import build_zip

    manifest = load_manifest()
    repo_zip = REPO / "packages" / manifest["profile_zip_name"]
    if not repo_zip.exists():
        build_zip(repo_zip)

    dst = profile_zip_path(config_root)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo_zip, dst)
    legacy = config_version_root(config_root) / "packages" / manifest["profile_zip_name"]
    if legacy != dst:
        legacy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_zip, legacy)
    return dst


def local_profile_zip_url(config_root: Path) -> str:
    return profile_zip_path(config_root).as_uri()


def set_machine_list_locked(config_root: Path, locked: bool) -> None:
    path = config_root / "machineList.json"
    if not path.exists():
        return
    flag = "uchg" if locked else "nouchg"
    subprocess.run(["chflags", flag, str(path)], check=False)


def mark_profile_needs_update(config_root: Path) -> None:
    manifest = load_manifest()
    data = read_json(config_root / "profile_version.json")
    entries = profile_version_entries(data)
    for entry in entries:
        if (
            entry.get("name") == manifest["profile_version_match"]["name"]
            and entry.get("nozzleDiameter") == manifest["profile_version_match"]["nozzleDiameter"]
        ):
            entry["updating"] = True
            break
    if isinstance(data, dict):
        data["Creality"] = entries
    else:
        data = entries
    write_json(config_root / "profile_version.json", data)


def backup_indices(config_root: Path) -> Path:
    backup_dir = REPO / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir.mkdir(parents=True, exist_ok=True)
    for name in ("machineList.json", "profile_version.json"):
        src = config_root / name
        shutil.copy2(src, backup_dir / name)
    shutil.copy2(config_root.parent / "Creality.json", backup_dir / "Creality.json")
    conf = config_version_root(config_root) / "Creality.conf"
    if conf.exists():
        shutil.copy2(conf, backup_dir / "Creality.conf")
    return backup_dir


def merge_machine_list(config_root: Path) -> bool:
    manifest = load_manifest()
    set_machine_list_locked(config_root, locked=False)
    patch = read_json(REPO / manifest["patches"]["machineList"])
    patch["zipUrl"] = local_profile_zip_url(config_root)
    patch["version"] = str(int(datetime.now().timestamp()))
    data = read_json(config_root / "machineList.json")

    for entry in data["printerList"]:
        if (
            entry.get("name") == manifest["machineList_match"]["name"]
            and entry.get("printerIntName") == manifest["machineList_match"]["printerIntName"]
            and entry.get("nozzleDiameter") == manifest["machineList_match"]["nozzleDiameter"]
        ):
            changed = entry.get("zipUrl") != patch["zipUrl"]
            entry.update(patch)
            if changed:
                write_json(config_root / "machineList.json", data)
                set_machine_list_locked(config_root, locked=True)
            return changed

    insert_at = None
    for i, entry in enumerate(data["printerList"]):
        if entry.get("name") == "K2 Pro" and entry.get("nozzleDiameter") == ["0.4"]:
            insert_at = i + 1
            break
    if insert_at is None:
        data["printerList"].append(patch)
    else:
        data["printerList"].insert(insert_at, patch)
    write_json(config_root / "machineList.json", data)
    set_machine_list_locked(config_root, locked=True)
    return True


def merge_machine_model(config_root: Path) -> bool:
    manifest = load_manifest()
    target = manifest["machine_model"]
    dst = config_root / "machine" / target["filename"]
    src = REPO / target["repo_path"]
    if dst.exists():
        data = read_json(dst)
        if data.get("nozzle_diameter") == target["nozzle_diameter"]:
            return False
        data["nozzle_diameter"] = target["nozzle_diameter"]
        write_json(dst, data)
        return True

    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def merge_creality_conf(config_root: Path) -> bool:
    manifest = load_manifest()
    target = manifest["creality_conf_model"]
    conf_path = config_version_root(config_root) / "Creality.conf"
    if not conf_path.exists():
        return False

    data = read_json(conf_path)
    models = data.get("models", [])
    changed = False
    for model in models:
        if model.get("model") != target["model"]:
            continue
        if model.get("nozzle_diameter") == target["nozzle_diameter"]:
            return False
        model["nozzle_diameter"] = target["nozzle_diameter"]
        changed = True
        break

    if not changed:
        models.append(
            {
                "model": target["model"],
                "nozzle_diameter": target["nozzle_diameter"],
                "vendor": "Creality",
            }
        )
        data["models"] = models
        changed = True

    if changed:
        write_json(conf_path, data)
    return changed


def merge_profile_version(config_root: Path) -> bool:
    manifest = load_manifest()
    patch = read_json(REPO / manifest["patches"]["profile_version"])
    data = read_json(config_root / "profile_version.json")
    if index_has_profile_version_entry(data, manifest["profile_version_match"]):
        return False

    entries = profile_version_entries(data)
    insert_at = None
    for i, entry in enumerate(entries):
        if entry.get("name") == "Creality K2 Pro" and entry.get("nozzleDiameter") == ["0.4"]:
            insert_at = i + 1
            break
    if insert_at is None:
        entries.append(patch)
    else:
        entries.insert(insert_at, patch)

    if isinstance(data, dict):
        data["Creality"] = entries
    else:
        data = entries
    write_json(config_root / "profile_version.json", data)
    return True


def merge_creality_json(config_root: Path) -> int:
    manifest = load_manifest()
    patch_entries = read_json(REPO / manifest["patches"]["creality_json"])
    data = read_json(config_root.parent / "Creality.json")
    added = 0

    for section, entries in patch_entries.items():
        data.setdefault(section, [])
        existing = {item["name"] for item in data[section]}
        for entry in entries:
            if entry["name"] in existing:
                continue
            data[section].append(entry)
            added += 1

    if added:
        write_json(config_root.parent / "Creality.json", data)
    return added


def copy_presets(config_root: Path, user_id: str) -> tuple[int, int]:
    manifest = load_manifest()
    system_count = 0
    user_count = 0

    for item in manifest["system_files"]:
        src = REPO / item["repo_path"]
        dst = config_root / item["category"] / item["filename"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        system_count += 1

    for item in manifest["user_files"]:
        src = REPO / item["repo_path"]
        dst = config_root.parent.parent / "user" / user_id / item["category"] / item["filename"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        subprocess.run(["chflags", "nouchg", str(dst)], check=False)
        user_count += 1

    return system_count, user_count


def apply(force: bool = False) -> int:
    if is_creality_running() and not force:
        print("Error: Creality Print is running. Quit the app before applying.", file=sys.stderr)
        return 1

    config_root = find_config_root()
    user_id = find_user_id(config_root)
    lock_user_0_2_presets(config_root, user_id, locked=False)
    print(f"Config root: {config_root}")
    print(f"User ID: {user_id}")

    backup_dir = backup_indices(config_root)
    print(f"Backed up index files to {backup_dir}")

    zip_path = deploy_profile_zip(config_root)
    print(f"Deployed profile package: {zip_path}")

    system_count, user_count = copy_presets(config_root, user_id)
    print(f"Copied {system_count} system preset files")
    print(f"Copied {user_count} user preset files")

    mm = merge_machine_model(config_root)
    ml = merge_machine_list(config_root)
    pv = merge_profile_version(config_root)
    mark_profile_needs_update(config_root)
    cj = merge_creality_json(config_root)
    cc = merge_creality_conf(config_root)
    machine = create_user_machine_0_2(config_root, user_id)
    chain = restore_user_0_2_preset_chain(config_root, user_id)
    registered = register_user_0_2_presets(config_root, user_id)
    activate_0_2_selection(config_root, user_id)
    locked = lock_user_0_2_presets(config_root, user_id, locked=True)
    print(
        "Index patches: "
        f"machine_model={'updated' if mm else 'ok'}, "
        f"machineList={'updated' if ml else 'ok'}, "
        f"profile_version={'added' if pv else 'ok'}, "
        f"Creality.json +{cj}, "
        f"Creality.conf={'updated' if cc else 'ok'}, "
        f"user machine={'yes' if machine else 'no'}, "
        f"chain promoted={chain['promoted']} standalone={chain['thin']}, registered {registered}, locked {locked}"
    )

    result = check(config_root, user_id)
    print_check_result(result)
    return 0 if result.ok else 2


def patch_indices(config_root: Path) -> dict[str, bool]:
    deploy_profile_zip(config_root)
    return {
        "machine_model": merge_machine_model(config_root),
        "machineList": merge_machine_list(config_root),
        "profile_version": merge_profile_version(config_root),
        "creality_json": merge_creality_json(config_root) > 0,
        "creality_conf": merge_creality_conf(config_root),
    }


def quit_creality(timeout: float = 15.0) -> bool:
    if not is_creality_running():
        return True
    subprocess.run(["osascript", "-e", 'tell application "Creality Print" to quit'], check=False)
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_creality_running():
            return True
        time.sleep(0.5)
    subprocess.run(["killall", "CrealityPrint"], check=False)
    time.sleep(1)
    return not is_creality_running()


def latest_debug_log(config_root: Path) -> Path | None:
    log_dir = config_root.parent.parent / "log"
    logs = sorted(log_dir.glob("debug_*.log*"), key=lambda p: p.stat().st_mtime, reverse=True)
    return logs[0] if logs else None


def log_has_preset_errors(log_path: Path | None) -> list[str]:
    if log_path is None or not log_path.exists():
        return ["no debug log found"]
    issues: list[str] = []
    text = log_path.read_text(encoding="utf-8", errors="replace")
    for needle in (
        "Hyper PLA @Creality K2 Pro 0.2 nozzle not existed",
        "can not find parent for config",
        "0.04mm Fine@Creality K2 Pro 0.2 nozzle - HOHansen",
    ):
        if needle in text:
            issues.append(needle)
    return issues


def fix_ui(force: bool = False) -> int:
    """Patch machineList and related index files. Quit Creality Print first for presets to load."""
    if is_creality_running() and not force:
        print("Error: Creality Print is running. Quit the app first, then run fix-ui again.", file=sys.stderr)
        print("Or use: apply-k2-pro-presets reload", file=sys.stderr)
        return 1

    config_root = find_config_root()
    changes = patch_indices(config_root)
    if changes["machine_model"]:
        print("Updated machine model Creality K2 Pro.json to include 0.2 nozzle.")
    if changes["machineList"]:
        print("Updated machineList.json with K2 Pro 0.2 entry.")
    elif not index_has_machine_list_entry(read_json(config_root / "machineList.json"), load_manifest()["machineList_match"]):
        print("Warning: machineList.json still missing K2 Pro 0.2 entry.", file=sys.stderr)
    else:
        print("machineList.json already has K2 Pro 0.2 entry.")
    if changes["creality_conf"]:
        print("Updated Creality.conf models entry.")
    print("Open Creality Print (or run reload) so 0.2 system/user presets load at startup.")
    return 0


def reload() -> int:
    """Quit Creality Print, patch indices, flatten user presets, relaunch."""
    import time

    config_root = find_config_root()
    user_id = find_user_id(config_root)
    print("Quitting Creality Print...")
    if not quit_creality():
        print("Error: could not quit Creality Print.", file=sys.stderr)
        return 1

    lock_user_0_2_presets(config_root, user_id, locked=False)

    deploy_profile_zip(config_root)
    mark_profile_needs_update(config_root)
    changes = patch_indices(config_root)
    machine = create_user_machine_0_2(config_root, user_id)
    chain = restore_user_0_2_preset_chain(config_root, user_id)
    registered = register_user_0_2_presets(config_root, user_id)
    activate_0_2_selection(config_root, user_id)
    locked = lock_user_0_2_presets(config_root, user_id, locked=True)
    print(
        "Patched indices: "
        + ", ".join(f"{key}={'yes' if val else 'no'}" for key, val in changes.items())
        + f"; user machine={'yes' if machine else 'no'}; chain promoted={chain['promoted']} standalone={chain['thin']}; registered {registered}; locked {locked} files"
    )

    before_log = latest_debug_log(config_root)
    before_mtime = before_log.stat().st_mtime if before_log else 0

    print("Launching Creality Print...")
    subprocess.run(["open", "-a", "Creality Print"], check=False)
    time.sleep(14)

    after_log = latest_debug_log(config_root)
    if after_log and (before_log is None or after_log.stat().st_mtime > before_mtime):
        issues = log_has_preset_errors(after_log)
        if issues:
            print("Note: some 0.2 preset warnings may remain until you pick a user preset:")
            for issue in issues[:4]:
                print(f"  - {issue}")

    print("Look under User presets for:")
    print(f"  Machine: {USER_MACHINE_0_2} (stock Creality 0.2 unicorn nozzle)")
    print(f"  Process: {HOHANSEN_0_2} (and {DD_HQ_0_2})")
    print(f"  Filament: {HPLA_CUSTOM_0_2}, {SUPPORT_HPLA_0_2}, {SUPPORT_HPETG_0_2}")

    result = check(config_root, user_id)
    print_check_result(result)
    return 0 if result.ok else 2


def launch() -> int:
    """Apply presets, open Creality Print, then fix machineList after cloud sync."""
    code = apply(force=False)
    if code != 0:
        return code
    subprocess.run(["open", "-a", "Creality Print"], check=False)
    print("Waiting for Creality Print startup sync...")
    import time

    time.sleep(8)
    return fix_ui(force=True)


def export_presets() -> int:
    """Snapshot live Creality Print presets from Application Support into this repo."""
    config_root = find_config_root()
    user_id = find_user_id(config_root)
    manifest = load_manifest()
    exported = 0
    missing = 0

    for item in manifest["system_files"]:
        src = config_root / item["category"] / item["filename"]
        dst = REPO / item["repo_path"]
        if not src.exists():
            missing += 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        exported += 1

    for item in manifest["user_files"]:
        src = config_root.parent.parent / "user" / user_id / item["category"] / item["filename"]
        dst = REPO / item["repo_path"]
        if not src.exists():
            missing += 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        exported += 1

    print(f"Exported {exported} files into {REPO}")
    if missing:
        print(f"Warning: {missing} manifest entries were not found on disk.", file=sys.stderr)
    return 0 if missing == 0 else 2


def print_check_result(result: CheckResult) -> None:
    if result.ok:
        print("OK: all K2 Pro presets and index entries are present.")
        return

    sections = [
        ("Missing system files", result.missing_system),
        ("Missing user files", result.missing_user),
        ("Missing index entries", result.missing_index),
        ("Broken inherit chains", result.broken_inherits),
        ("Invalid JSON", result.invalid_json),
        ("Content mismatches", result.mismatched),
    ]
    for title, items in sections:
        if items:
            print(f"{title}:")
            for item in items:
                print(f"  - {item}")
