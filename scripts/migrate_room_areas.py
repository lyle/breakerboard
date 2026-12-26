"""Link the rooms in an exported version 1 directory to Home Assistant areas by ID.

Usage: python3 scripts/migrate_room_areas.py /path/backup.json /path/areas.json /path/new-backup.json
The areas file is a copy of Home Assistant's .storage/core.area_registry, or a
JSON object of area IDs to names such as {"lanai": "Lanai"}. A room links only
when its name matches exactly one area name, ignoring case and outer spaces;
other rooms stay as text. BreakerBoard runs the same migration when it loads or
imports an older directory, so this is only needed to convert or check a file.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "breakerboard"))
from model import migrate_document, validate_document  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("input", type=Path)
parser.add_argument("areas", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
backup = json.loads(args.input.read_text())
areas = json.loads(args.areas.read_text())
if isinstance(areas, dict) and isinstance(areas.get("data"), dict):
    areas = {a["id"]: a["name"] for a in areas["data"]["areas"]}
bundle = isinstance(backup, dict) and backup.get("format") == "breakerboard-backup"
document = validate_document(migrate_document(backup["document"] if bundle else backup, areas))
if args.output.exists():
    raise FileExistsError("Choose a new output path; existing backups are not overwritten.")
args.output.write_text(json.dumps(backup | {"document": document} if bundle else document, indent=2) + "\n")
fixtures = [f for p in document["panels"] for c in p["circuits"] for f in c["fixtures"]]
text = sorted({f["room"].strip() for f in fixtures if not f.get("area_id")}, key=str.casefold)
print(f"Linked {sum('area_id' in f for f in fixtures)} of {len(fixtures)} fixtures to areas in {args.output}")
if text:
    print("Left as text (no single matching area): " + ", ".join(text))
