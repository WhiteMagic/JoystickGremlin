# SPDX-License-Identifier: GPL-3.0-only

"""Converts a Joystick Gremlin R13 profile (version 9) to the current format.

convert_r13_profile.exe R13-profile.xml [-o R13-profile-R16.xml]
    [--report R13-profile-R16.report.txt]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gremlin import profile_converter


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert a Joystick Gremlin R13 profile (v9) to the current format."
    )
    parser.add_argument("xml_file", type=Path, help="R13 profile, e.g. R13-profile.xml")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="profile to write (default: <name>-R<release>.xml next to the input)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="report file to write (default: <output name>.report.txt)",
    )
    parser.add_argument(
        "--no-block-uninherited",
        action="store_true",
        help="only report, instead of blocking with empty action sequences, inputs the "
        "global mode tree would inherit but R13's per-device inheritance did not",
    )
    args = parser.parse_args()

    src_path: Path = args.xml_file.resolve()
    if not src_path.is_file():
        print(f"error: no such file {src_path}", file=sys.stderr)
        return 2
    version = profile_converter.profile_version(src_path)
    if version != profile_converter.LEGACY_VERSION:
        print(
            f"error: expected profile version {profile_converter.LEGACY_VERSION}, "
            f"got {version}",
            file=sys.stderr,
        )
        return 2
    out_path: Path = (
        args.output or profile_converter.converted_path(src_path)
    ).resolve()
    report_file: Path = args.report or profile_converter.report_path(out_path)
    for path in (out_path, report_file):
        if not path.parent.is_dir():
            print(f"error: no such directory {path.parent}", file=sys.stderr)
            return 2

    report = profile_converter.convert_file(
        src_path, out_path, block_uninherited=not args.no_block_uninherited
    )
    print(f"wrote {out_path}")
    print("created: " + ", ".join(f"{k}={v}" for k, v in sorted(report.counts.items())))
    report.write(report_file)
    print(f"report: {report_file} ({len(report)} issue(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
