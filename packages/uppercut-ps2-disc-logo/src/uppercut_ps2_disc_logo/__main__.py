"""ps2-disc-logo extract | inject | check: the PlayStation 2 boot logo in a PS2 disc image's sectors 0-11."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import LOGO_BYTES, check, default_logo_path, extract, inject, load_logo


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="ps2-disc-logo", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("extract", help="write the decrypted logo of a retail disc you own to a file")
    p.add_argument("iso", type=Path)
    p.add_argument("out", type=Path, nargs="?", help=f"default {default_logo_path()}")
    p = sub.add_parser("inject", help="write a logo into a disc image, encrypted for its serial")
    p.add_argument("iso", type=Path)
    p.add_argument("logo", type=Path, nargs="?", help="default $PS2LOGO or ~/.local/share/ps2logo/ntsc-u.raw")
    p = sub.add_parser("check", help="decrypt a disc image's logo with its own key and report it")
    p.add_argument("iso", type=Path)
    p.add_argument("--sha256", help="fail unless the decrypted logo has this SHA-256")
    args = parser.parse_args(argv)

    try:
        if args.command == "extract":
            logo = extract(args.iso)
            if not any(logo) or len(set(logo)) < 2:
                print(f"{args.iso} has no logo in sectors 0-11", file=sys.stderr)
                return 1
            out = args.out or default_logo_path()
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(logo)
        elif args.command == "inject":
            inject(args.iso, load_logo(args.logo))
        report = check(args.iso)
    except (OSError, ValueError) as error:
        print(f"ps2-disc-logo: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"iso": str(args.iso), "serial": report.serial, "key": f"{report.key:02X}",
                      "logo_sha256": report.sha256, "empty": report.empty, "bytes": LOGO_BYTES}))
    if args.command == "check":
        if report.empty:
            print("sectors 0-11 are empty: the BIOS draws a grey bar where the PlayStation 2 logo goes", file=sys.stderr)
            return 1
        if args.sha256 and report.sha256 != args.sha256.lower():
            print(f"the decrypted logo is {report.sha256}, expected {args.sha256}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
