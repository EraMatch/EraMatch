"""python -m app.utils.factory build --seed 7 --profile story"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import check, expected, files
from .core import move_to
from .generate import PROFILES, build


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.utils.factory")
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("build", help="build a synthetic data set")
    cmd.add_argument("--seed", type=int, default=7)
    cmd.add_argument("--profile", choices=PROFILES, default="story")
    cmd.add_argument("--out", type=Path, default=Path("factory_out"))
    cmd.add_argument("--check", action="store_true", help="run the consistency rules")
    cmd.add_argument("--no-db", action="store_true", help="write files only")
    cmd.add_argument("--replace", action="store_true", help="empty a local database first")
    cmd.add_argument("--allow-remote", action="store_true")
    cmd.add_argument("--today", action="store_true", help="move the timeline so it ends today, for a demo")
    cmd.add_argument("--audio", action="store_true", help="speak the story interviews")
    args = parser.parse_args(argv)

    ds = build(args.seed, args.profile)
    print(f"profile={ds.profile} seed={ds.seed} candidates={len(ds.rows['candidate_profiles'])} checksum={ds.checksum()}")
    if args.check:
        problems = check.run(ds)
        if problems:
            print(f"{len(problems)} consistency problems", *problems[:20], sep="\n  ")
            return 1
        high, mean = check.closest(ds)
        print(f"consistency rules passed; cv lines shared between two people: max {high:.1%}, average {mean:.2%}")

    if args.today:
        move_to(ds, datetime.now(timezone.utc).replace(tzinfo=None))

    if not args.no_db:
        from .load import AlreadyLoaded, load
        from .safety import UnsafeTarget

        try:
            summary = load(ds, os.environ.get("DATABASE_URL", ""), args.replace, args.allow_remote)
        except (UnsafeTarget, AlreadyLoaded) as error:
            print(f"refused: {error}", file=sys.stderr)
            return 2
        print(f"loaded {summary['rows']} rows, {summary['events']} events")
        if not summary["result_columns"]:
            print("result columns are not in this schema yet, only score and passed were written")

    args.out.mkdir(parents=True, exist_ok=True)
    stories = {r["progress_id"]: r["story"] for r in ds.records}
    records = [{**r, "story": stories[r["progress_id"]]} for r in expected.compute(ds)]
    for name, body in (("expected.json", records), ("cases.json", ds.cases), ("github.json", ds.github),
                       ("grading_book.json", expected.grading_book(ds))):
        (args.out / name).write_text(json.dumps(body, indent=1, ensure_ascii=False, default=str))
    print(f"cv files: {files.write_cvs(ds, args.out)}, audio clips: {files.write_audio(ds, args.out) if args.audio else 0}")
    print(f"output in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
