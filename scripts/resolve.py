"""Mark findings as resolved upstream: ``uv run scripts/resolve.py FINDING-ID URL [URL ...] --note TEXT``.

Sets ``status: resolved``, ``resolved_by`` and ``resolved_note`` on the finding in ``data/findings/<dataset>.yaml``,
keeping the file's header and format. Resolved findings are pruned from pages and graph (see AGENTS.md).
"""

from __future__ import annotations

import argparse

import yaml

from common import DATA, dump_yaml


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("finding")
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--note", required=True)
    a = ap.parse_args()
    for path in sorted((DATA / "findings").glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        header = "".join(line for line in text.splitlines(keepends=True)[:1] if line.startswith("#"))
        doc = yaml.safe_load(text)
        for f in doc.get("findings") or []:
            if f["id"] == a.finding:
                f["status"], f["resolved_by"], f["resolved_note"] = "resolved", a.urls, a.note
                dump_yaml(doc, path, header)
                print(f"{a.finding}: resolved in {path.name}")
                return 0
    print(f"{a.finding}: not found")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
