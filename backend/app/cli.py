"""JobPilot data commands. Run from backend/ with the backend stopped:

    uv run python -m app.cli import <workspace folder | .zip> [--force]
    uv run python -m app.cli export [destination.zip]
    uv run python -m app.cli init
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from app.core.config import settings
from app.core.errors import AppError
from app.workspace import bundle


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m app.cli", description="Import / export JobPilot data")
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="replaces the workspace (and the database, if the package carries one)")
    imp.add_argument("source", type=Path, help="carpeta de un workspace ai-job-search, o un .zip exportado")
    imp.add_argument("--force", action="store_true", help="replaces the current workspace (kept as .bak-<date>)")
    exp = sub.add_parser("export", help="packs workspace/ and the database into a .zip")
    exp.add_argument("dest", type=Path, nargs="?", help="path of the .zip (by default, in the project root)")
    sub.add_parser("init", help="creates the workspace from engine/ if it does not exist")
    args = ap.parse_args()

    try:
        if args.cmd == "import":
            result = bundle.import_data(args.source, force=args.force)
            print(f"Importados {result['files']} archivos en {result['workspace']}")
            for key, label in (("workspace_backup", "Workspace anterior"), ("database", "Base de datos"), ("db_backup", "Base de datos anterior")):
                if key in result:
                    print(f"{label}: {result[key]}")
        elif args.cmd == "export":
            dest = args.dest or settings.workspace_path.parent / f"jobpilot-datos-{datetime.now():%Y%m%d-%H%M}.zip"
            print(f"Exportado: {bundle.export_data(dest.resolve())}")
        else:
            created = bundle.bootstrap(background=False)
            print(f"Workspace {'created' if created else 'already existed'} at {settings.workspace_path}")
    except AppError as e:
        print(f"Error: {e.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
