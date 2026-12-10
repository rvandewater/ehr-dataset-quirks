"""Shared paths, constants and YAML helpers.

The data files under ``data/`` are the single source of truth:

- ``data/datasets.yaml``              registry: order of the datasets, groups, excluded candidates
- ``data/datasets/<id>.yaml``         one profile per dataset (identity, versions, ETL, citations, issue log, gaps)
- ``data/findings/<id>.yaml``         the findings of one dataset
- ``data/evidence/<id>.yaml``         the evidence records (sources) that findings refer to by ID
- ``data/task_support/<id>.yaml``     per dataset, the status of each capability an ACES task may need
- ``data/tags.yaml``                  the problem hierarchy (controlled vocabulary of theme tags)
- ``data/capabilities.yaml``          the curated capability vocabulary
- ``data/etls.yaml``                  MEDS ETLs and their releases
- ``data/meds_dev.yaml``              task definitions and dataset predicates extracted from MEDS-DEV
- ``data/links.yaml``                 links between findings of different datasets (same_as / related_to)
- ``data/checklist.yaml``             the task-porting checklist
- ``data/shared_citations.yaml``      citations that are not specific to one dataset
- ``data/gaps.yaml``                  site-wide coverage gaps and deviations
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SCHEMA = ROOT / "schema"
DOCS = ROOT / "docs"

CATEGORY = {
    "L": "Information leakage",
    "M": "Missing data",
    "T": "Time and structure",
    "C": "Coding systems, units and values",
    "Q": "Data quality",
    "E": "ETL particulars",
    "S": "MEDS-DEV status",
    "I": "Identity and versions",
}
CATEGORY_ORDER = ["L", "M", "T", "C", "Q", "E", "S", "I"]
# Where a finding lives: the source data, the MEDS ETL, or the MEDS-DEV entry. Data problems come first.
SCOPE_ORDER = ["dataset", "meds-dev", "etl"]
SCOPE_LABEL = {"dataset": "data", "meds-dev": "MEDS-DEV", "etl": "ETL"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
STATUS_ORDER = {"not-possible": 0, "supported-with-caveat": 1, "unknown": 2, "supported": 3}
EVIDENCE_TYPES = ["docs", "code", "issue", "pr", "discussion", "paper", "release-notes", "landing-page"]


def load_yaml(path: Path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_optional(path: Path, default):
    return (load_yaml(path) or default) if path.exists() else default


def load_json(path: Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def site_url() -> str:
    """Base URL of the site, from zensical.toml; every node IRI is built from it."""
    with open(ROOT / "zensical.toml", "rb") as fh:
        url = tomllib.load(fh)["project"]["site_url"]
    return url if url.endswith("/") else url + "/"


def category_of(finding_id: str) -> str:
    return finding_id.rsplit("-", 1)[1][0]


def finding_sort_key(f: dict):
    return (CATEGORY_ORDER.index(category_of(f["id"])), SEVERITY_ORDER.get(f.get("severity"), 9), f["id"])


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(text)).strip("-")


# ---- YAML writing in a stable, readable style -----------------------------------------------------------------
class _Dumper(yaml.SafeDumper):
    pass


def _str_representer(dumper, data: str):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    if len(data) > 90:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=">")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_Dumper.add_representer(str, _str_representer)


def dump_yaml(obj, path: Path, header: str = "") -> None:
    text = yaml.dump(obj, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=110, default_flow_style=None)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + text, encoding="utf-8")
