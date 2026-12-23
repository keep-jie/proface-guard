"""Fixed MCPB entry point. No native adapter, package downloads or PRX mode."""
import argparse
from pathlib import Path
import sys


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("Proface Guard needs Python 3.11 or newer.")
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Use the MCPB launch arguments including python -I -S.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    sys.path[:0] = [str(base), str(base / "lib")]
    from proface_guard.mcp import serve
    return serve(args.root, portable=True)


if __name__ == "__main__":
    raise SystemExit(main())
