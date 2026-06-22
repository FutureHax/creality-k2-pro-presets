# Creality K2 Pro Preset Restore

Restores missing Creality Print presets for the **K2 Pro** on macOS:

- **0.2mm nozzle** system bundle (machine, 5 process presets, 12 filament presets)
- **CR-Wood @ K2 Pro 0.4 nozzle** system filament profile
- **User presets**: HoHansen 0.04mm fine, Dungeons & Derps HQ 2.0, support filaments

Creality Print updates overwrite system presets and index files. This tool re-applies everything in one command.

## Quick start

Creality Print **removes** the K2 Pro 0.2 `machineList` entry on every launch (cloud sync). Use this workflow:

```bash
# Quit Creality Print first
apply-k2-pro-presets apply
open -a "Creality Print"
# After the app finishes loading (~10 seconds):
apply-k2-pro-presets fix-ui
```

Or one command (apply → open app → auto fix-ui):

```bash
apply-k2-pro-presets launch
```

Then restart Creality Print once if 0.2mm still does not appear in the Diameter list.

## Install CLI shortcut

```bash
chmod +x ~/Workspace/creality-k2-pro-presets/apply-k2-pro-presets
ln -sf ~/Workspace/creality-k2-pro-presets/apply-k2-pro-presets ~/bin/apply-k2-pro-presets
```

## Commands

| Command | Description |
|---------|-------------|
| `check` | List missing files, index entries, or broken inherit chains |
| `apply` | Copy presets + patch indices + Creality.conf (quit app first) |
| `fix-ui` | Re-add K2 Pro 0.2 to machineList after cloud sync stripped it |
| `reload` | Quit app, rebuild presets, lock files, relaunch, verify |
| `launch` | apply, open Creality Print, wait, then fix-ui |
| `export` | Pull live presets from Application Support back into this repo |

Set `"user_id"` in `manifest.json` if you have multiple Creality Print accounts; otherwise the tool auto-detects your numeric user folder.

## After Creality Print updates

```bash
apply-k2-pro-presets apply
open -a "Creality Print"
apply-k2-pro-presets fix-ui
```

## Layout

```
presets/system/   Canonical system JSON files (source of truth)
presets/user/     User presets (HoHansen, D&D HQ, support filaments)
presets/system/patches/   Index patch fragments
manifest.json     File manifest used by apply/check
backups/          Timestamped backups of index files before each apply
```

## Regenerate system presets from K2 Plus templates

If you need to rebuild the 0.2 system bundle from live K2 Plus reference files:

```bash
python3 lib/bootstrap_presets.py
```

## Config location

Creality Print 7.x stores configs under:

`~/Library/Application Support/Creality/Creality Print/7.0/`

The tool auto-detects the newest version folder.
