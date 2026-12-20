"""Dataset authoring guides: loading, size budget, version ranges and the checks validate.py runs.

A guide (``data/authoring/<dataset>.yaml``, schema ``schema/authoring.schema.json``) tells an agent that defines
ACES/MEDS-DEV tasks how one dataset's MEDS build behaves, for one ETL package and a range of its versions, in fixed
sections. ``generate.py`` publishes each section as its own JSON file so an agent fetches only what it needs:

    api/authoring/index.json                                   dataset -> package -> version ranges -> sections
    api/authoring/<dataset>/<package>/<label>/<section>.json   one section of one guide
"""

from __future__ import annotations

import json
import math
import re

from common import DATA, load_yaml

AUTHORING = DATA / "authoring"
SECTIONS = ["identity", "structure", "timing", "spellings", "predicates", "framings", "pitfalls", "aggregates", "open"]
SECTION_TITLES = {
    "identity": "Identity", "structure": "Structure", "timing": "Timing", "spellings": "Code spellings",
    "predicates": "Predicate recipes", "framings": "Framings", "pitfalls": "Pitfalls", "aggregates": "Aggregates",
    "open": "Open questions",
}
SECTION_HELP = {
    "identity": "package, MEDS-DEV pin, build the facts were checked on, MEDS version",
    "structure": "stays per subject, absolute timeline, follow-up, deaths, splits",
    "timing": "per domain, where events sit on the timeline (discharge, own time, date-only)",
    "spellings": "per vocabulary: namespaces, regex template, example, value and unit fields, sentinels, mapping route",
    "predicates": "tested recipes for hospital_discharge, death, died_by_discharge, index_discharge, history",
    "framings": "after-discharge, within-stay, lab, drug and procedure outcomes: verdict and reason",
    "pitfalls": "finding IDs that apply to this version, each with what it does to a task",
    "aggregates": "the few decision-relevant figures, from an aggregate check with counts below 10 withheld",
    "open": "unresolved questions and pending ETL or MEDS-DEV issues",
}
REQUIRED_RECIPES = ["hospital_discharge", "death", "died_by_discharge", "index_discharge", "history"]
BUDGET_TOKENS = 1500
# Words that follow a count of people or records; a number below 10 before one of them is a small count.
COUNT_NOUNS = r"(?:rows?|subjects?|stays?|patients?|events?|deaths?|admissions?|discharges?|decedents?|cases?|visits?|persons?|people|positives?|negatives?|labels?)"
SMALL_COUNT = re.compile(r"(?<![\d.,%<>-])\b([0-9])\s+(?:[\w-]+\s+){0,2}?" + COUNT_NOUNS + r"\b", re.I)
# local paths and working-directory names (``workspace/``, ``summaries/``, ``_name/``) never belong in a guide
PRIVATE = re.compile(r"(/home/|/Users/|~/|[\w-]*workspace/|[\w-]*summaries/|(?<![\w/])_[a-z][\w-]*/)", re.I)


def load_guides() -> dict[str, dict]:
    """``{dataset: document}`` for every ``data/authoring/*.yaml``."""
    if not AUTHORING.exists():
        return {}
    return {p.stem: load_yaml(p) or {} for p in sorted(AUTHORING.glob("*.yaml"))}


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False, default=str)


def approx_tokens(obj) -> int:
    """A deliberately simple size measure: compact JSON characters / 4, rounded up."""
    return math.ceil(len(compact(obj)) / 4)


def section_content(guide: dict, name: str) -> dict | None:
    sec = guide.get(name)
    if sec is None:
        return None
    out = dict(sec)
    out.setdefault("verified_on", guide.get("verified_on"))
    return out


def present_sections(guide: dict) -> list[str]:
    return [s for s in SECTIONS if guide.get(s) is not None]


def section_path(dataset: str, guide: dict, name: str) -> str:
    return f"api/authoring/{dataset}/{guide['package']}/{guide['label']}/{name}.json"


# ---- version ranges ---------------------------------------------------------------------------------------------
def vtuple(v: str) -> tuple:
    parts = []
    for p in re.split(r"[.]", v.strip()):
        m = re.match(r"(\d+)(.*)", p)
        parts.append((int(m.group(1)), m.group(2)) if m else (0, p))
    while len(parts) < 3:
        parts.append((0, ""))
    return tuple(parts)


def parse_spec(spec: str) -> list[tuple[str, tuple]]:
    out = []
    for clause in spec.split(","):
        m = re.match(r"\s*(==|>=|<=|>|<|!=)\s*(\S+)\s*$", clause)
        if not m:
            raise ValueError(f"bad version specifier clause {clause!r}")
        out.append((m.group(1), vtuple(m.group(2))))
    return out


def spec_contains(spec: str, version: str) -> bool:
    v = vtuple(version)
    ops = {"==": v.__eq__, "!=": v.__ne__, ">=": v.__ge__, "<=": v.__le__, ">": v.__gt__, "<": v.__lt__}
    return all(ops[op](bound) for op, bound in parse_spec(spec))


def spec_interval(spec: str) -> tuple:
    """(low, low_inclusive, high, high_inclusive); None for an open end."""
    lo, lo_inc, hi, hi_inc = None, True, None, False
    for op, b in parse_spec(spec):
        if op == "==":
            return (b, True, b, True)
        if op in (">=", ">") and (lo is None or b > lo):
            lo, lo_inc = b, op == ">="
        if op in ("<=", "<") and (hi is None or b < hi):
            hi, hi_inc = b, op == "<="
    return (lo, lo_inc, hi, hi_inc)


def overlaps(a: str, b: str) -> bool:
    alo, alo_i, ahi, ahi_i = spec_interval(a)
    blo, blo_i, bhi, bhi_i = spec_interval(b)

    def below(hi, hi_i, lo, lo_i) -> bool:  # interval ending at hi lies entirely before one starting at lo
        if hi is None or lo is None:
            return False
        return hi < lo or (hi == lo and not (hi_i and lo_i))

    return not (below(ahi, ahi_i, blo, blo_i) or below(bhi, bhi_i, alo, alo_i))


# ---- checks -----------------------------------------------------------------------------------------------------
def _strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}/{i}")


def check(docs: dict[str, dict], dataset_ids: set[str], finding_ids: set[str], resolved_ids: set[str],
          meds_dev_entries: set[str]) -> tuple[list[str], list[str]]:
    """Cross-file checks beyond the JSON Schema. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    for stem, doc in docs.items():
        where = f"data/authoring/{stem}.yaml"
        if doc.get("dataset") != stem:
            errors.append(f"{where}: `dataset` is {doc.get('dataset')!r}, expected {stem!r}")
        if stem not in dataset_ids:
            errors.append(f"{where}: no dataset with id {stem} in data/datasets.yaml")
        seen: dict[str, list[dict]] = {}
        for g in doc.get("guides") or []:
            gid = f"{where}: {g.get('package')}/{g.get('label')}"
            for other in seen.get(g.get("package"), []):
                if other.get("label") == g.get("label"):
                    errors.append(f"{gid}: label used twice for this package")
                else:
                    try:
                        if overlaps(other["versions"], g["versions"]):
                            errors.append(f"{gid}: versions {g['versions']} overlap {other['label']} ({other['versions']})")
                    except (KeyError, ValueError) as exc:
                        errors.append(f"{gid}: {exc}")
            seen.setdefault(g.get("package"), []).append(g)
            ident = g.get("identity") or {}
            if ident.get("package") and ident["package"] != g.get("package"):
                errors.append(f"{gid}: identity.package {ident['package']!r} differs from the guide's package")
            if g.get("meds_dev_entry") and ident.get("meds_dev_entry") not in (None, g["meds_dev_entry"]):
                errors.append(f"{gid}: identity.meds_dev_entry differs from the guide's meds_dev_entry")
            if g.get("meds_dev_entry") and meds_dev_entries and g["meds_dev_entry"] not in meds_dev_entries:
                warnings.append(f"{gid}: meds_dev_entry {g['meds_dev_entry']!r} is not in the MEDS-DEV snapshot (data/meds_dev.yaml)")
            for v in g.get("version_notes") or []:
                try:
                    if not spec_contains(g["versions"], v["version"]):
                        errors.append(f"{gid}: version_notes {v['version']} lies outside {g['versions']}")
                except (KeyError, ValueError) as exc:
                    errors.append(f"{gid}: {exc}")
            status = g.get("status")
            present = present_sections(g)
            if status == "stub" and present != ["identity"]:
                errors.append(f"{gid}: a stub carries identity only, not {[s for s in present if s != 'identity']}")
            if status == "full":
                missing = [s for s in SECTIONS if s not in present]
                if missing:
                    errors.append(f"{gid}: status full but sections missing: {missing}")
            if status == "partial" and len(present) < 2:
                errors.append(f"{gid}: a partial guide needs at least one section besides identity")
            for name in present:
                n = approx_tokens(section_content(g, name))
                if n > BUDGET_TOKENS:
                    errors.append(f"{gid}: section {name} is about {n} tokens; the budget is {BUDGET_TOKENS}")
            if g.get("predicates"):
                names = {p.get("name") for p in g["predicates"].get("items") or []}
                missing = [r for r in REQUIRED_RECIPES if r not in names]
                if missing:
                    (errors if status == "full" else warnings).append(f"{gid}: predicates lack recipes {missing}")
            refs = [p.get("id") for p in (g.get("pitfalls") or {}).get("items") or []]
            refs += [f for t in (g.get("timing") or {}).get("items") or [] for f in t.get("findings") or []]
            for fid in refs:
                if fid not in finding_ids:
                    errors.append(f"{gid}: unknown finding {fid}")
                elif fid in resolved_ids:
                    warnings.append(f"{gid}: finding {fid} is resolved (pruned from the site)")
            for it in (g.get("aggregates") or {}).get("items") or []:
                val = it.get("value")
                if isinstance(val, int) and not isinstance(val, bool) and val < 10:
                    errors.append(f"{gid}: aggregates {it.get('id')}: count {val} is below 10; write '<10'")
            for path, text in _strings(g):
                m = SMALL_COUNT.search(text)
                if m:
                    errors.append(f"{gid}{path}: count below 10 ({m.group(0)!r}); write 'fewer than 10'")
                m = PRIVATE.search(text)
                if m:
                    errors.append(f"{gid}{path}: private path or workspace term {m.group(0)!r}")
    return errors, warnings


def guide_records(docs: dict[str, dict]) -> list[tuple[str, dict]]:
    return [(stem, g) for stem, doc in docs.items() for g in doc.get("guides") or []]
