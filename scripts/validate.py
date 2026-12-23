"""Validate the data files: JSON Schemas, cross-file rules and the integrity of the graph.

Run with ``uv run scripts/validate.py``. Exits non-zero and lists every problem if anything is wrong. Checked:

- every finding, evidence record, dataset profile, task-support file and the tag vocabulary against its JSON Schema;
- IDs are unique and carry the right dataset prefix; every tag, capability, task, ETL release, dataset version,
  finding and evidence ID that is referred to exists (every edge of the graph points to an existing node);
- every finding has at least one evidence record; evidence of type ``code`` on GitHub is a commit permalink;
- every authoring guide (``data/authoring/<dataset>.yaml``) against ``authoring.schema.json``, plus the checks in
  ``authoring.check``: section size budget, non-overlapping version ranges, finding IDs, no count below 10, no
  private path.

``--check-links`` additionally requests every evidence URL (slow, needs network; off by default).
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from collections import Counter

from jsonschema import Draft202012Validator, FormatChecker

import authoring
from common import DATA, SCHEMA, load_json, load_yaml
from model import Model


def schema_errors(validator, doc, where: str) -> list[str]:
    return [f"{where}: {'/'.join(str(p) for p in e.absolute_path) or '.'}: {e.message}" for e in validator.iter_errors(doc)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-links", action="store_true", help="request every evidence URL (slow)")
    args = parser.parse_args()

    def validator(name):
        return Draft202012Validator(load_json(SCHEMA / name), format_checker=FormatChecker())

    finding_v, evidence_v, dataset_v = validator("finding.schema.json"), validator("evidence.schema.json"), validator("dataset.schema.json")
    tags_v, support_v = validator("tags.schema.json"), validator("task_support.schema.json")

    errors: list[str] = []
    warnings: list[str] = []
    errors += schema_errors(tags_v, load_yaml(DATA / "tags.yaml"), "data/tags.yaml")

    m = Model()
    errors += m.errors
    warnings += m.warnings
    errors += [f"dataset {d}: files are in authoring form; run `uv run scripts/normalize.py {d}`" for d in m.unnormalized]
    ids = [d["id"] for d in m.datasets]
    for dup, n in Counter(ids).items():
        if n > 1:
            errors.append(f"data/datasets.yaml: duplicate dataset id {dup}")
    for sub in ("findings", "datasets", "task_support"):
        for path in sorted((DATA / sub).glob("*.yaml")):
            if path.stem not in ids:
                errors.append(f"data/{sub}/{path.name}: no dataset with id {path.stem} in data/datasets.yaml")

    for eid, rec in m.evidence.items():
        rec = dict(rec)
        rec["accessed"] = str(rec.get("accessed"))
        where = f"data/evidence/{m.evidence_file[eid]}.yaml: {eid}"
        errors += schema_errors(evidence_v, rec, where)
        if rec.get("type") == "code" and "github.com" in rec["url"] and "/blob/" in rec["url"] and not re.search(r"/(blob|tree)/[0-9a-f]{7,40}/", rec["url"]):
            warnings.append(f"{where}: code evidence is not a commit permalink: {rec['url']}")
    used = {e for f in m.all_findings for k in ("supported_by", "contradicted_by") for e in f.get(k) or []}
    used |= {e for ed in m.edges for e in ed.get("supported_by") or []}
    for eid in m.evidence:
        if eid not in used:
            warnings.append(f"evidence {eid} is not referred to by any finding or entry")

    all_ids: Counter = Counter()
    for ds in ids:
        where = f"data/findings/{ds}.yaml"
        if not m.findings[ds]:
            warnings.append(f"{where}: no findings")
        for f in m.findings[ds]:
            fid = f.get("id", "<no id>")
            errors += schema_errors(finding_v, {k: v for k, v in f.items() if k != "dataset"}, f"{where}: {fid}")
            all_ids[fid] += 1
            if not str(fid).startswith(ds + "-"):
                errors.append(f"{where}: {fid}: id must start with '{ds}-'")
            if f.get("scope") in ("etl", "meds-dev") and not (f.get("etl_version") or f.get("observed_in")):
                warnings.append(f"{where}: {fid}: scope {f['scope']} without etl_version")
        prof = m.profiles[ds]
        pwhere = f"data/datasets/{ds}.yaml"
        if not prof:
            warnings.append(f"{pwhere}: missing (dataset has no profile)")
        else:
            errors += schema_errors(dataset_v, prof, pwhere)
            if prof.get("id") != ds:
                errors.append(f"{pwhere}: `id` is {prof.get('id')!r}, expected {ds!r}")
            fids = {f["id"] for f in m.findings[ds]}
            for item in prof.get("issue_log") or []:
                for ref in item.get("findings") or []:
                    if ref not in fids:
                        errors.append(f"{pwhere}: issue_log {item.get('url')}: unknown finding {ref}")
            for key, n in Counter(c.get("key") for c in prof.get("citations") or []).items():
                if n > 1:
                    errors.append(f"{pwhere}: duplicate citation key {key}")
            for c in prof.get("citations") or []:
                if not c.get("bibtex"):
                    warnings.append(f"{pwhere}: citation {c.get('key')}: no bibtex")
                elif c.get("key") and c["key"] not in c["bibtex"]:
                    errors.append(f"{pwhere}: citation {c['key']}: key does not appear in its bibtex")
            for x in prof.get("not_affected") or []:
                if not x.get("supported_by"):
                    warnings.append(f"{pwhere}: not_affected {x.get('tag')}: no evidence")
        sup = m.support[ds]
        if sup:
            errors += schema_errors(support_v, sup, f"data/task_support/{ds}.yaml")
            for cap, n in Counter(c.get("capability") for c in sup.get("capabilities") or []).items():
                if n > 1:
                    errors.append(f"data/task_support/{ds}.yaml: capability {cap} appears {n} times")
        else:
            warnings.append(f"data/task_support/{ds}.yaml: missing")
    for fid, n in all_ids.items():
        if n > 1:
            errors.append(f"finding id {fid} is used {n} times")
    for ln in m.links:
        for end in ("from", "to"):
            if ln.get(end) not in m.finding_by_id:
                errors.append(f"data/links.yaml: unknown finding {ln.get(end)}")

    guide_v = validator("authoring.schema.json")
    guides = authoring.load_guides()
    for stem, doc in guides.items():
        errors += schema_errors(guide_v, doc, f"data/authoring/{stem}.yaml")
    resolved = {f["id"] for f in m.resolved}
    every_finding = {f["id"] for f in m.all_findings} | resolved
    entries = set(m.entries)
    g_err, g_warn = authoring.check(guides, set(ids), every_finding, resolved, entries)
    errors += g_err
    warnings += g_warn

    if args.check_links:
        urls = sorted({r["url"] for r in m.evidence.values()})
        print(f"checking {len(urls)} URLs ...")
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "ehr-dataset-quirks-link-check"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    if resp.status >= 400:
                        warnings.append(f"link {url}: HTTP {resp.status}")
            except Exception as exc:  # noqa: BLE001 - report every failure kind
                warnings.append(f"link {url}: {exc}")

    errors = list(dict.fromkeys(errors))
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    print(f"{len(ids)} datasets, {len(m.all_findings)} findings, {len(m.evidence)} evidence records, {len(m.nodes)} nodes, "
          f"{len(m.edges)} edges, {len(authoring.guide_records(guides))} authoring guides: {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
