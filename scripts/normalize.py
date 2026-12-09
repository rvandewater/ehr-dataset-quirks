"""Bring the data files into canonical form. Run after adding or editing findings: ``uv run scripts/normalize.py``
(or ``uv run scripts/normalize.py <dataset id> ...`` to touch only some datasets).

Findings, task-support entries and ``not_affected`` entries may be *written* with inline evidence, which is easier
for an author:

    evidence:
      - url: https://github.com/o/r/issues/12
        type: issue
        title: Title of the source
        source_date: "2024-03-18"
        note: What the source says that supports the statement.

This script turns each inline item into a first-class record in ``data/evidence/<dataset>.yaml`` with a stable
``EV-nnnn`` ID (re-using the record if the URL is already known) and replaces the inline list by
``supported_by: [EV-nnnn, ...]`` (``contradicted_by`` likewise). It also

- derives ``observed_in`` / ``introduced_by`` / ``mitigated_by`` (ETL release IDs of ``data/etls.yaml``) from the
  free-text ``etl_version`` and the authoring fields ``etl_introduced_in`` / ``etl_fixed_in``;
- turns ``related: [ID]`` into ``related: [{id, relation: related_to}]``;
- normalises evidence types and rewrites the files in a stable YAML style.

It is idempotent: running it on canonical files changes nothing. It never invents content.
"""

from __future__ import annotations

import re
import sys
from urllib.parse import urlparse

from common import DATA, EVIDENCE_TYPES, dump_yaml, load_optional, load_yaml

TYPE_ALIASES = {
    "release-note": "release-notes", "release_notes": "release-notes", "release": "release-notes", "changelog": "release-notes",
    "pull-request": "pr", "pull_request": "pr", "landing_page": "landing-page", "landing": "landing-page",
    "doc": "docs", "documentation": "docs", "readme": "docs", "wiki": "docs", "website": "docs", "web": "docs",
    "config": "code", "commit": "code", "repo": "code", "article": "paper", "preprint": "paper",
}
# Tags that were renamed or merged; old names are rewritten on normalisation.
TAG_ALIASES = {
    "time:midnight-timestamps": "time:placeholder-timestamps",
    "time:zero-offset-placeholder": "time:placeholder-timestamps",
    "leakage:discharge-disposition": "leakage:label-in-codes",
    "quality:duplicate-measurements": "quality:known-errors",
    "missing:era-dependent": "quality:source-system-change",
    "structure:events-after-death": "quality:events-outside-stay",
    "meds-dev:version-pin": "etl:version-drift",
    "identity:access-and-citation": "identity:access",
}
ROLE_WORDS = [("platform", "platform"), ("etl", "etl"), ("software", "etl"), ("paper", "paper"), ("article", "paper"), ("dataset", "dataset"), ("demo", "dataset")]


def as_text(value) -> str:
    """Profiles sometimes give a mapping where text is expected; render it as 'key: value' lines."""
    if isinstance(value, dict):
        return "\n".join(f"- **{str(k).replace('_', ' ')}**: {as_text(v) if not isinstance(v, dict) else '; '.join(f'{a}: {b}' for a, b in v.items())}" for k, v in value.items())
    if isinstance(value, list):
        return "; ".join(str(x) for x in value)
    return str(value)


FINDING_KEY_ORDER = ["id", "title", "statement", "scope", "dataset_version", "etl_version", "observed_in", "introduced_by",
                     "mitigated_by", "tables", "tags", "severity", "affects_tasks", "mitigation", "supported_by",
                     "contradicted_by", "related", "verification", "date_checked"]
HEADER_F = "# Findings of one dataset. Schema: schema/finding.schema.json. Evidence records: data/evidence/. See AGENTS.md.\n"
HEADER_E = "# Evidence records (sources that were opened). Schema: schema/evidence.schema.json. IDs are stable and global.\n"
HEADER_T = "# Task support: status of each capability an ACES task may need. Schema: schema/task_support.schema.json.\n"


def source_of(url: str) -> str:
    u = urlparse(url)
    host = u.netloc.removeprefix("www.")
    parts = [p for p in u.path.split("/") if p]
    if host in ("github.com", "raw.githubusercontent.com") and len(parts) >= 2:
        return f"{parts[0]}/{parts[1].removesuffix('.git')}"
    return host


def norm_type(t: str | None, url: str) -> str:
    t = (t or "").strip().lower().replace(" ", "-")
    t = TYPE_ALIASES.get(t, t)
    if "github.com" in url:
        if re.search(r"/pull/\d+", url):
            return "pr"
        if re.search(r"/issues/\d+", url) and t not in ("issue",):
            return "issue"
        if "/discussions/" in url:
            return "discussion"
    return t if t in EVIDENCE_TYPES else "docs"


def default_title(url: str) -> str:
    u = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
    m = re.match(r"github\.com/([^/]+/[^/]+)/blob/[0-9a-f]+/(.+)", u)
    if m:
        return f"{m.group(2)} ({m.group(1)})"
    return u


class Evidence:
    """All evidence records, with lookup by URL and allocation of new IDs."""

    def __init__(self) -> None:
        self.files: dict[str, list[dict]] = {}
        self.by_url: dict[str, dict] = {}
        self.max_id = 0
        for path in sorted((DATA / "evidence").glob("*.yaml")):
            recs = (load_yaml(path) or {}).get("evidence") or []
            self.files[path.stem] = recs
            for r in recs:
                self.by_url[r["url"]] = r
                self.max_id = max(self.max_id, int(r["id"].split("-")[1]))
        self.changed: set[str] = set()

    def intern(self, item: dict, dataset: str, accessed: str) -> str:
        url = str(item["url"]).strip()
        note = re.sub(r"\s+", " ", str(item.get("note") or item.get("summary") or "")).strip()
        rec = self.by_url.get(url)
        if rec is None:
            self.max_id += 1
            rec = {
                "id": f"EV-{self.max_id:04d}",
                "type": norm_type(item.get("type"), url),
                "url": url,
                "title": str(item.get("title") or default_title(url)).strip(),
                "source": source_of(url),
                "source_date": str(item["source_date"]) if item.get("source_date") else None,
                "accessed": accessed,
                "summary": note or "Opened as a source; see the findings it supports.",
            }
            self.files.setdefault(dataset, []).append(rec)
            self.by_url[url] = rec
            self.changed.add(dataset)
        else:
            owner = next(k for k, v in self.files.items() if any(r is rec for r in v))
            if note and note not in rec["summary"]:
                rec["summary"] = note if rec["summary"].startswith("Opened as a source") else f"{rec['summary']} {note}"
                self.changed.add(owner)
            if item.get("title") and rec["title"] == default_title(url):
                rec["title"] = str(item["title"]).strip()
                self.changed.add(owner)
            if item.get("source_date") and not rec.get("source_date"):
                rec["source_date"] = str(item["source_date"])
                self.changed.add(owner)
        return rec["id"]

    def save(self) -> None:
        for ds in sorted(self.changed):
            dump_yaml({"dataset": ds, "evidence": self.files[ds]}, DATA / "evidence" / f"{ds}.yaml", HEADER_E)


def release_ids(etls: list[dict], dataset: str) -> dict[str, list[tuple[str, str]]]:
    """version string -> [(etl id, version)] for the ETLs of a dataset, primary ETL first."""
    out: dict[str, list[tuple[str, str]]] = {}
    for e in etls:
        if dataset in e["datasets"]:
            for r in e["releases"]:
                out.setdefault(r["version"].lstrip("v"), []).append((e["id"], r["version"]))
    return out


def resolve_release(text: str, etls: list[dict], dataset: str) -> list[str]:
    """Find the ETL releases named in a free-text version string such as '0.5.1 (commit abc123)'."""
    if not text:
        return []
    found = []
    mine = [e for e in etls if dataset in e["datasets"]]
    # explicit "<etl id> <version>" mentions first
    for e in mine:
        names = {e["id"], e["id"].replace("_", "-"), e["id"].replace("_", " ")}
        for name in names:
            for m in re.finditer(re.escape(name) + r"[\s=@v]*([0-9]+(?:\.[0-9]+)+)", text, flags=re.I):
                for r in e["releases"]:
                    if r["version"].lstrip("v") == m.group(1):
                        found.append(f"{e['id']}@{r['version']}")
    if found:
        return sorted(set(found))
    table = release_ids(etls, dataset)
    for m in re.finditer(r"(?<![0-9a-f.])v?([0-9]+\.[0-9]+(?:\.[0-9]+)?)(?![0-9])", text):
        if m.group(1) in table:
            etl, ver = table[m.group(1)][0]
            found.append(f"{etl}@{ver}")
    if not found and mine and re.search(r"\b(HEAD|main|commit|[0-9a-f]{7,40})\b", text):
        found.append(f"{mine[0]['id']}@HEAD")
    return sorted(set(found))


def main() -> int:
    registry = load_yaml(DATA / "datasets.yaml")
    etls = load_yaml(DATA / "etls.yaml")["etls"]
    ev = Evidence()
    report: list[str] = []

    only = set(sys.argv[1:])
    for entry in registry["datasets"]:
        ds = entry["id"]
        if only and ds not in only:
            continue
        # ---- findings
        fpath = DATA / "findings" / f"{ds}.yaml"
        if fpath.exists():
            doc = load_yaml(fpath) or {}
            out = []
            for f in doc.get("findings") or []:
                f = dict(f)
                f["date_checked"] = str(f.get("date_checked") or registry["enumerated_on"])
                f["dataset_version"] = str(f.get("dataset_version", ""))
                for src_key, dst_key in (("evidence", "supported_by"), ("contradicted_by", "contradicted_by")):
                    items = f.pop(src_key, None) if src_key == "evidence" else f.get(src_key)
                    ids = list(f.get(dst_key) or []) if src_key == "evidence" else []
                    for it in items or []:
                        if isinstance(it, str) and it.startswith("EV-"):
                            ids.append(it)
                        elif isinstance(it, dict) and it.get("url"):
                            ids.append(ev.intern(it, ds, f["date_checked"]))
                    ids = list(dict.fromkeys(ids))
                    if ids:
                        f[dst_key] = ids
                    elif dst_key in f:
                        del f[dst_key]
                if f.get("etl_version") is not None:
                    f["etl_version"] = str(f["etl_version"])
                if f.get("etl_version") and not f.get("observed_in"):
                    rel = resolve_release(f["etl_version"], etls, ds)
                    if rel:
                        f["observed_in"] = rel
                for src_key, dst_key in (("etl_introduced_in", "introduced_by"), ("etl_fixed_in", "mitigated_by")):
                    val = f.pop(src_key, None)
                    if val:
                        vals = val if isinstance(val, list) else [val]
                        rel = sorted({r for v in vals for r in resolve_release(str(v), etls, ds) if not r.endswith("@HEAD")})
                        if rel:
                            f[dst_key] = sorted(set(f.get(dst_key) or []) | set(rel))
                        else:
                            report.append(f"{ds}: {f['id']}: {src_key}={val!r} matches no release in data/etls.yaml (dropped)")
                if f.get("related"):
                    f["related"] = [r if isinstance(r, dict) else {"id": r, "relation": "related_to"} for r in f["related"]]
                f["tags"] = list(dict.fromkeys(TAG_ALIASES.get(t, t) for t in f.get("tags") or []))
                if f.get("tables"):
                    f["tables"] = list(dict.fromkeys(str(t).strip() for t in f["tables"] if str(t).strip()))
                for k in ("tables", "affects_tasks", "related", "observed_in", "introduced_by", "mitigated_by"):
                    if k in f and not f[k]:
                        del f[k]
                unknown = [k for k in f if k not in FINDING_KEY_ORDER]
                if unknown:
                    report.append(f"{ds}: {f['id']}: unknown keys {unknown} (kept; the validator will reject them)")
                out.append({k: f[k] for k in FINDING_KEY_ORDER if k in f} | {k: f[k] for k in unknown})
            dump_yaml({"dataset": ds, "findings": out}, fpath, HEADER_F)

        # ---- task support
        tpath = DATA / "task_support" / f"{ds}.yaml"
        if tpath.exists():
            doc = load_yaml(tpath) or {}
            caps = []
            for c in doc.get("capabilities") or []:
                c = dict(c)
                ids = list(c.get("supported_by") or [])
                for it in c.pop("evidence", None) or []:
                    if isinstance(it, dict) and it.get("url"):
                        ids.append(ev.intern(it, ds, registry["enumerated_on"]))
                    elif isinstance(it, str) and it.startswith("EV-"):
                        ids.append(it)
                c["supported_by"] = list(dict.fromkeys(ids))
                if isinstance(c.get("code_pattern"), list):
                    c["code_pattern"] = " | ".join(str(x) for x in c["code_pattern"])
                if c.get("code_pattern") is not None:
                    c["code_pattern"] = str(c["code_pattern"])
                caps.append(c)
            doc["capabilities"] = caps
            doc["dataset"] = ds
            if doc.get("etl_release") is not None:
                doc["etl_release"] = str(doc["etl_release"])
            dump_yaml(doc, tpath, HEADER_T)

        # ---- profile: not_affected evidence
        ppath = DATA / "datasets" / f"{ds}.yaml"
        if ppath.exists():
            prof = load_yaml(ppath) or {}
            changed = False
            ident = prof.get("identity") or {}
            for k, v in list(ident.items()):
                if isinstance(v, (dict, list)):
                    ident[k] = "; ".join(f"{a.replace('_', ' ')}: {b}" for a, b in v.items() if not isinstance(b, (dict, list))) if isinstance(v, dict) else as_text(v)
                    changed = True
                elif v is not None and not isinstance(v, str):
                    ident[k] = str(v)
                    changed = True
            for k in ("structure_time", "coding_systems"):
                if isinstance(prof.get(k), (dict, list)):
                    prof[k] = as_text(prof[k])
                    changed = True
            for v in prof.get("version_history") or []:
                for k in ("version", "date"):
                    if v.get(k) is not None and not isinstance(v[k], str):
                        v[k] = str(v[k])
                        changed = True
            for c in prof.get("citations") or []:
                # the BibTeX entry key must be the citation key
                bib = c.get("bibtex")
                if bib and c.get("key") and c["key"] not in bib:
                    c["bibtex"] = re.sub(r"^(\s*@\w+\s*\{)[^,]*,", lambda m: m.group(1) + c["key"] + ",", bib, count=1)
                    changed = True
                role = str(c.get("role") or "related").lower()
                if role not in ("dataset", "paper", "platform", "etl", "related"):
                    c["role"] = next((r for w, r in ROLE_WORDS if w in role), "related")
                    changed = True
            for it in prof.get("issue_log") or []:
                if it.get("date") is not None and not isinstance(it["date"], str):
                    it["date"] = str(it["date"])
                    changed = True
                st = str(it.get("state") or "").lower()
                if st and st != it.get("state"):
                    it["state"] = st
                    changed = True
            for x in prof.get("not_affected") or []:
                if x.get("tag") in TAG_ALIASES:
                    x["tag"] = TAG_ALIASES[x["tag"]]
                    changed = True
            for x in prof.get("not_affected") or []:
                if x.get("evidence_url"):
                    item = {"url": x.pop("evidence_url"), "type": x.pop("evidence_type", None), "title": x.pop("evidence_title", None),
                            "note": x.get("statement")}
                    if str(item["url"]).startswith("http"):
                        x["supported_by"] = list(dict.fromkeys((x.get("supported_by") or []) + [ev.intern(item, ds, registry["enumerated_on"])]))
                    changed = True
                for k in ("evidence_type", "evidence_title"):
                    if k in x:
                        del x[k]
                        changed = True
            if changed:
                dump_yaml(prof, ppath, "# Dataset profile. Schema: schema/dataset.schema.json. See AGENTS.md.\n")

    ev.save()
    for line in report:
        print("note:", line)
    print(f"evidence records: {len(ev.by_url)}; files rewritten: {sorted(ev.changed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
