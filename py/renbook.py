#!/usr/bin/env python3
"""Rename files in $HOME/<dir> whose names contain <string> to '<title>_<yy>.<ext>'."""
import argparse
import os
import re
import sys

# Title: everything up to the first run of non-alphanumeric, non-space chars followed by a space.
TITLE_RE = re.compile(r"^(.+?)[^A-Za-z0-9\s]+\s")
YEAR_RE = re.compile(r"(?<!\d)20(\d{2})(?!\d)")


def new_name(filename):
    stem, ext = os.path.splitext(filename)
    title = TITLE_RE.search(stem)
    year = YEAR_RE.search(stem)
    if not title or not year:
        return None
    return f"{title.group(1).rstrip()}_{year.group(1)}{ext}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dir", help="directory relative to $HOME")
    parser.add_argument("string", help="substring the file name must contain")
    parser.add_argument("-n", "--dry-run", action="store_true", help="only show what would be renamed")
    args = parser.parse_args()

    directory = os.path.join(os.path.expanduser("~"), args.dir)
    if not os.path.isdir(directory):
        sys.exit(f"Not a directory: {directory}")

    for filename in sorted(os.listdir(directory)):
        src = os.path.join(directory, filename)
        if args.string not in filename or not os.path.isfile(src):
            continue
        target = new_name(filename)
        if target is None:
            print(f"SKIP (no title/year): {filename}")
            continue
        dst = os.path.join(directory, target)
        if os.path.exists(dst):
            print(f"SKIP (exists): {target}")
            continue
        print(f"{filename}\n  -> {target}")
        if not args.dry_run:
            os.rename(src, dst)


if __name__ == "__main__":
    main()
