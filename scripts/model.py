"""The data model: loads the YAML source of truth and builds the typed graph.

Node types
    Dataset, DatasetVersion, ETL, ETLRelease, Table, Finding, Problem, Evidence, Task, Capability, Reference

Edge types (source -> target)
    about            Finding -> Dataset | DatasetVersion | Table
    instance_of      Finding -> Problem
    supported_by     Finding -> Evidence          (also on `provides` and `not_affected_by` edges, as a property)
    contradicted_by  Finding -> Evidence
    affects          Finding -> Task
    limits           Finding -> Capability
    observed_in      Finding -> ETLRelease
    introduced_by    Finding -> ETLRelease
    mitigated_by     Finding -> ETLRelease
    related_to       Finding -> Finding           (symmetric)
    same_as          Finding -> Finding           (symmetric: the same problem in another dataset)
    broader          Problem -> Problem, Task -> Task (task group)
    has_version      Dataset -> DatasetVersion, ETL -> ETLRelease
    has_table        Dataset -> Table
    converts         ETL -> Dataset
    cited_by         Dataset -> Reference
    provides         Dataset -> Capability        (property `status`: supported | supported-with-caveat | not-possible | unknown)
    not_affected_by  Dataset -> Problem
    requires         Task -> Capability           (property `basis`: predicate | rule)
    listed_for       Task -> Dataset              (property `entry`: the MEDS-DEV dataset entry)

Every node has a page or an anchor on the site; its IRI is the site URL plus that path.
"""

from __future__ import annotations

import re
from collections import defaultdict

from common import (
    CATEGORY,
    DATA,
    SEVERITY_ORDER,
    category_of,
    finding_sort_key,
    load_optional,
    load_yaml,
    site_url,
    slug,
)

NODE_TYPES = ["Dataset", "DatasetVersion", "ETL", "ETLRelease", "Table", "Finding", "Problem", "Evidence", "Task", "Capability", "Reference"]
EDGE_TYPES = {
    "about": "Finding is about a Dataset, a DatasetVersion or a Table.",
    "instance_of": "Finding is an instance of a Problem.",
    "supported_by": "Finding is supported by an Evidence record.",
    "contradicted_by": "An Evidence record disagrees with the Finding.",
    "affects": "Finding threatens the validity of a MEDS-DEV Task (or of every task in a task group).",
    "limits": "Finding limits a Capability on its dataset.",
    "observed_in": "Finding was observed in an ETL release.",
    "introduced_by": "The behaviour was introduced by an ETL release.",
    "mitigated_by": "The problem was fixed or mitigated by an ETL release.",
    "related_to": "Findings are closely related (symmetric).",
    "same_as": "The same problem in another dataset (symmetric).",
    "broader": "Problem or task group one level up in the hierarchy.",
    "has_version": "Dataset has a version; ETL has a release.",
    "has_table": "Dataset has a source table or component.",
    "converts": "ETL converts a Dataset to MEDS.",
    "cited_by": "Dataset or ETL is to be cited by a Reference.",
    "provides": "Dataset provides a Capability, with a status.",
    "not_affected_by": "Dataset was checked and found not affected by a Problem.",
    "requires": "Task requires a Capability.",
    "listed_for": "MEDS-DEV lists the Task as supported for a Dataset entry.",
}


def expr_refs(expr: str) -> list[str]:
    inner = re.sub(r"^\s*(and|or)\s*\(", "", str(expr).strip())
    inner = inner[:-1] if inner.endswith(")") else inner
    return [x.strip() for x in inner.split(",") if x.strip()]


class Model:
    def __init__(self) -> None:
        self.base = site_url()
        self.registry = load_yaml(DATA / "datasets.yaml")
        self.datasets = self.registry["datasets"]
        self.ds_by_id = {d["id"]: d for d in self.datasets}
        self.tags_doc = load_yaml(DATA / "tags.yaml")
        self.tags = self.tags_doc["tags"]
        self.tag_by_name = {t["tag"]: t for t in self.tags}
        self.caps_doc = load_yaml(DATA / "capabilities.yaml")
        self.etls = load_yaml(DATA / "etls.yaml")["etls"]
        self.meds_dev = load_yaml(DATA / "meds_dev.yaml")
        self.tasks = self.meds_dev["tasks"]
        self.entries = self.meds_dev["datasets"]
        self.shared = load_optional(DATA / "shared_citations.yaml", {})
        self.site_gaps = load_optional(DATA / "gaps.yaml", {})
        self.links = load_optional(DATA / "links.yaml", {}).get("links") or []
        self.checklist = load_optional(DATA / "checklist.yaml", {})
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.unnormalized: list[str] = []

        self.profiles, self.findings, self.support, self.evidence = {}, {}, {}, {}
        self.evidence_file: dict[str, str] = {}
        for path in sorted((DATA / "evidence").glob("*.yaml")):
            for r in (load_yaml(path) or {}).get("evidence") or []:
                if r["id"] in self.evidence:
                    self.errors.append(f"data/evidence/{path.name}: duplicate evidence id {r['id']}")
                self.evidence[r["id"]] = r
                self.evidence_file[r["id"]] = path.stem
        for d in self.datasets:
            did = d["id"]
            self.profiles[did] = load_optional(DATA / "datasets" / f"{did}.yaml", {})
            fs = []
            for f in load_optional(DATA / "findings" / f"{did}.yaml", {}).get("findings") or []:
                f = dict(f)
                f["dataset"] = did
                f["date_checked"] = str(f.get("date_checked", ""))
                fs.append(f)
            fs.sort(key=finding_sort_key)
            self.findings[did] = fs
            self.support[did] = load_optional(DATA / "task_support" / f"{did}.yaml", {})
            # Files still in authoring form (inline evidence) are left out until normalize.py has been run.
            raw = any("evidence" in f or "supported_by" not in f for f in fs)
            raw = raw or any("evidence" in c for c in self.support[did].get("capabilities") or [])
            raw = raw or any("evidence_url" in x for x in self.profiles[did].get("not_affected") or [])
            if raw:
                self.unnormalized.append(did)
                self.profiles[did], self.findings[did], self.support[did] = {}, [], {}
        # Findings fixed upstream are pruned from pages and graph; references to them are dropped.
        self.resolved = [f for d in self.datasets for f in self.findings[d["id"]] if f.get("status") == "resolved"]
        gone = {f["id"] for f in self.resolved}
        if gone:
            for d in self.datasets:
                did = d["id"]
                self.findings[did] = [f for f in self.findings[did] if f["id"] not in gone]
                for f in self.findings[did]:
                    if f.get("related"):
                        f["related"] = [r for r in f["related"] if r["id"] not in gone]
                for c in self.support[did].get("capabilities") or []:
                    if c.get("findings"):
                        c["findings"] = [x for x in c["findings"] if x not in gone]
                for it in self.profiles[did].get("issue_log") or []:
                    if it.get("findings"):
                        it["findings"] = [x for x in it["findings"] if x not in gone]
            self.links = [ln for ln in self.links if not ({ln.get("from"), ln.get("to")} & gone)]
            for step in self.checklist.get("steps") or []:
                if step.get("findings"):
                    step["findings"] = [x for x in step["findings"] if x not in gone]
        self.all_findings = [f for d in self.datasets for f in self.findings[d["id"]]]
        self.finding_by_id = {f["id"]: f for f in self.all_findings}
        self.date = max([f["date_checked"] for f in self.all_findings] or [str(self.registry.get("enumerated_on", ""))])
        self.entry_dataset = {e: d["id"] for d in self.datasets for e in d.get("meds_dev_entries") or []}

        # task groups: every folder prefix of a task name
        self.task_groups = sorted({"/".join(t.split("/")[:i]) for t in self.tasks for i in range(1, len(t.split("/")))})
        self.curated_caps = {c["id"]: c for c in self.caps_doc["capabilities"]}
        self.task_reqs = {t: self.task_requirements(t) for t in self.tasks}
        pred_names = {c for reqs in self.task_reqs.values() for c, basis, _ in reqs}
        for e in self.entries.values():
            pred_names |= set(e["predicates"])
        self.capabilities = dict(self.curated_caps)
        for name in sorted(pred_names):
            self.capabilities.setdefault(name, {"id": name, "kind": "predicate", "title": name,
                                                "description": "MEDS-DEV predicate of this name."})
        self.nodes: dict[str, dict] = {}
        self.edges: list[dict] = []
        self.build_graph()

    # ------------------------------------------------------------------------------------------------------
    # MEDS-DEV tasks
    # ------------------------------------------------------------------------------------------------------
    def base_predicates(self, task: str, name: str, seen=None) -> set[str]:
        """Resolve a predicate used in a task to the dataset-level predicates it is built from."""
        seen = seen or set()
        if name in seen:
            return set()
        seen.add(name)
        t = self.tasks[task]
        d = t["defined_in_task"].get(name)
        if d is None:
            return {name}
        if isinstance(d, dict) and "expr" in d:
            out = set()
            for ref in expr_refs(d["expr"]):
                out |= self.base_predicates(task, ref, seen) if ref != name else {ref}
            return out
        return {name}

    def task_requirements(self, task: str) -> list[tuple[str, str, str]]:
        """(capability, basis, reason) for one task. basis `predicate`: named in the task configuration;
        basis `rule`: inferred from trigger, windows and label by the rules written out below."""
        t = self.tasks[task]
        req: dict[str, tuple[str, str]] = {}
        for p in t["placeholders"]:
            req[p] = ("predicate", "Placeholder predicate that the dataset must define.")
        for name, d in t["defined_in_task"].items():
            if isinstance(d, dict) and "expr" in d:
                continue
            m = re.match(r"abnormally_(?:low|high)_(.+)$", name)
            target = m.group(1) if m and m.group(1) in t["defined_in_task"] else name
            if target == "death":
                req.setdefault("death", ("predicate", "The task defines `death` as the `MEDS_DEATH` code."))
            elif target == "birth":
                req.setdefault("birth", ("predicate", "The task defines `birth` as the `MEDS_BIRTH` code."))
            else:
                req.setdefault(target, ("predicate", "Predicate whose code the dataset must supply."))

        def rule(cap: str, reason: str) -> None:
            if cap not in req or req[cap][0] == "rule":
                req.setdefault(cap, ("rule", reason))

        windows = t["windows"] or {}
        trigger = t["trigger"]["predicate"] if isinstance(t["trigger"], dict) else t["trigger"]
        every = t["trigger"].get("every") if isinstance(t["trigger"], dict) else None
        label_bases: set[str] = set()
        for wname, label in (t["label"] or {}).items():
            bases = self.base_predicates(task, label)
            label_bases |= bases
            end = str((windows.get(wname) or {}).get("end") or "")
            fixed = bool(re.search(r"\+\s*\d", end))
            if "death" in bases:
                if fixed:
                    rule("post_discharge_death", "The label is a death in a window of fixed length, which can extend past discharge; "
                                                 "deaths outside the hospital must be recorded for the label to be complete.")
                rule("in_hospital_death", "The label is a death; a death during the stay must be identifiable.")
            if "hospital_admission" in bases and trigger != "hospital_admission":
                rule("readmission_linkage", "The label is a later hospital admission of the same subject within a fixed interval.")
                rule("subject_is_person", "A later admission can only be found if stays of one person share a subject.")
            pheno = {b for b in bases if self.is_phenotype(b)}
            if pheno:
                rule("diagnosis_codes", "The label is a diagnosis-code predicate.")
                rule("diagnosis_codes_timestamped", "The label is a diagnosis-code predicate; its time must mean when the diagnosis became known.")
        if self.is_phenotype(str(trigger)):
            rule("diagnosis_codes", "The cohort is entered at a diagnosis-code event.")
            rule("diagnosis_codes_timestamped", "The prediction time is the time of a diagnosis code.")
        days = t.get("longest_fixed_duration_days") or 0
        if days >= 30:
            rule("end_of_record", f"A window of {days:g} days needs a defined end of each subject's record to handle censoring.")
            rule("subject_is_person", f"A window of {days:g} days spans several encounters of one person.")
        if days >= 90 or any(self.is_phenotype(str(k)) for w in windows.values() for k in ((w or {}).get("has") or {})):
            rule("longitudinal_history", "The task uses history or follow-up outside a single stay.")
        texts = " ".join(str((w or {}).get(k) or "") for w in windows.values() for k in ("start", "end")) + " " + str(every or "")
        if re.search(r"\d+\s*(h|hour|hours|m|min|minutes)\b", texts):
            rule("time_of_day_resolution", "Window bounds are given in hours or minutes.")
        return [(c, b, r) for c, (b, r) in req.items()]

    def is_phenotype(self, name: str) -> bool:
        """A MEDS-DEV predicate that is not one of the curated capabilities (in practice: a diagnosis phenotype)."""
        return name not in self.curated_caps and not name.startswith("_") and name not in ("outcome",)

    def resolve_task_ref(self, ref: str) -> str | None:
        ref = ref.strip().rstrip("/*").removesuffix(".yaml")
        if ref in self.tasks:
            return f"task:{ref}"
        if ref in self.task_groups:
            return f"taskgroup:{ref}"
        return None

    def findings_affecting_task(self, task: str, dataset: str) -> list[dict]:
        """Findings of a dataset that affect a task: directly, through a task group, or through a required capability."""
        targets = {f"task:{task}"} | {f"taskgroup:{g}" for g in self.task_groups if task.startswith(g + "/")}
        out = {}
        for f in self.findings[dataset]:
            if any(self.resolve_task_ref(r) in targets for r in f.get("affects_tasks") or []):
                out[f["id"]] = (f, "affects the task")
        req = {c for c, _, _ in self.task_reqs[task]}
        for c in (self.support[dataset].get("capabilities") or []):
            if c["capability"] in req:
                for fid in c.get("findings") or []:
                    if fid in self.finding_by_id and fid not in out:
                        out[fid] = (self.finding_by_id[fid], f"limits `{c['capability']}`")
        return sorted(out.values(), key=lambda x: (SEVERITY_ORDER[x[0]["severity"]], x[0]["id"]))

    def support_entry(self, dataset: str, cap: str) -> dict | None:
        for c in self.support[dataset].get("capabilities") or []:
            if c["capability"] == cap:
                return c
        return None

    def predicate_def(self, entry: str, name: str, depth: int = 0) -> str | None:
        """A dataset entry's definition of a predicate as a compact string, expanding `expr` references one level."""
        preds = self.entries[entry]["predicates"]
        d = preds.get(name)
        if d is None:
            return None
        if isinstance(d, dict) and "expr" in d and depth < 2:
            parts = []
            for ref in expr_refs(d["expr"]):
                sub = self.predicate_def(entry, ref, depth + 1) if ref in preds else ref
                parts.append(sub or ref)
            op = "or" if str(d["expr"]).strip().startswith("or") else "and"
            return f" {op.upper()} ".join(dict.fromkeys(parts))
        if isinstance(d, dict):
            code = d.get("code")
            code = f"regex {code['regex']}" if isinstance(code, dict) and "regex" in code else (f"any of {code['any']}" if isinstance(code, dict) and "any" in code else str(code))
            extra = []
            if d.get("value_min") is not None:
                extra.append(f"value {'>=' if d.get('value_min_inclusive') else '>'} {d['value_min']}")
            if d.get("value_max") is not None:
                extra.append(f"value {'<=' if d.get('value_max_inclusive') else '<'} {d['value_max']}")
            return code + (f" [{', '.join(extra)}]" if extra else "")
        return str(d)

    def portability(self, task: str, entry: str) -> dict:
        """Status of a task on a MEDS-DEV dataset entry, from MEDS-DEV metadata and this site's records."""
        t = self.tasks[task]
        dataset = self.entry_dataset.get(entry)
        preds = self.entries[entry]["predicates"]
        missing = [p for p in t["placeholders"] if p not in preds]
        listed = entry in t["supported_datasets"]
        blocked, caveat = [], []
        threats = []
        if dataset:
            for c, _, _ in self.task_reqs[task]:
                s = self.support_entry(dataset, c)
                if s and s.get("status") == "not-possible":
                    blocked.append(c)
                elif s and s.get("status") == "supported-with-caveat":
                    caveat.append(c)
            threats = self.findings_affecting_task(task, dataset)
        if listed:
            status = "listed"
        elif missing:
            status = "missing-predicates"
        else:
            status = "predicates-defined"
        return {"task": task, "entry": entry, "dataset": dataset, "status": status, "listed": listed, "missing_predicates": missing,
                "blocked_capabilities": blocked, "caveat_capabilities": caveat,
                "threats": [f["id"] for f, _ in threats], "n_high_threats": sum(f["severity"] == "high" for f, _ in threats)}

    # ------------------------------------------------------------------------------------------------------
    # graph
    # ------------------------------------------------------------------------------------------------------
    def versions_of(self, did: str) -> list[dict]:
        prof = self.profiles[did]
        ident = prof.get("identity") or {}
        out, seen = [], set()
        latest = str(ident.get("latest_version") or self.ds_by_id[did].get("latest_version") or "")
        for v in [{"version": latest, "date": ident.get("latest_version_date"), "latest": True}] + list(prof.get("version_history") or []):
            ver = str(v.get("version") or "").strip()
            if ver and ver not in seen:
                seen.add(ver)
                out.append({"version": ver, "date": v.get("date"), "changes": v.get("changes"), "source": v.get("source"), "latest": ver == latest})
        return out

    def match_versions(self, did: str, text: str) -> list[str]:
        """Declared versions named by a finding's free-text ``dataset_version`` (exact match, else every
        declared version that occurs in the text as a whole token)."""
        declared = [v["version"] for v in self.versions_of(did)]
        text = str(text).strip()
        if text in declared:
            return [text]
        # a declared version may carry a remark in brackets ("X (ETL's label)"); match on the part before it
        core = {v: v.split(" (")[0].strip() for v in declared}
        hits = [v for v in declared if core[v] and re.search(r"(?<![\w.])" + re.escape(core[v]) + r"(?![\w]|\.\d)", text)]
        # drop versions that are substrings of another hit ("1.4" inside "CareVue subset 1.4")
        return [v for v in hits if not any(v != w and v in w for w in hits)]

    def node(self, nid: str, ntype: str, label: str, path: str, anchor: str | None = None, **props) -> None:
        if nid in self.nodes:
            return
        iri_path = re.sub(r"(^|/)index\.md$", r"\1", path)
        iri_path = re.sub(r"\.md$", "/", iri_path)
        self.nodes[nid] = {"id": nid, "type": ntype, "label": label, "path": path, "anchor": anchor,
                           "iri": self.base + iri_path + (f"#{anchor}" if anchor else ""),
                           **{k: v for k, v in props.items() if v not in (None, "", [])}}

    def edge(self, source: str, relation: str, target: str, **props) -> None:
        self.edges.append({"source": source, "relation": relation, "target": target, **{k: v for k, v in props.items() if v not in (None, "", [])}})

    def build_graph(self) -> None:
        err = self.errors.append
        # problems
        for ns, meta in self.tags_doc["namespaces"].items():
            self.node(f"problem:{ns}", "Problem", meta["title"], f"problems/{ns}/index.md", description=meta["description"], level="group")
        for t in self.tags:
            ns, name = t["tag"].split(":")
            self.node(f"problem:{t['tag']}", "Problem", t["title"], f"problems/{ns}/{name}.md", description=t["definition"], notation=t["tag"], level="problem")
            if f"problem:{ns}" not in self.nodes:
                err(f"data/tags.yaml: tag {t['tag']} uses an undeclared namespace")
            self.edge(f"problem:{t['tag']}", "broader", f"problem:{ns}")
        # capabilities
        for cid, c in self.capabilities.items():
            if c["kind"] == "predicate":
                self.node(f"capability:{cid}", "Capability", cid, "capabilities/predicates.md", slug(cid), kind="predicate", description=c["description"])
            else:
                self.node(f"capability:{cid}", "Capability", c["title"], f"capabilities/{cid}.md", kind=c["kind"], description=c["description"], notation=cid)
        # tasks
        for g in self.task_groups:
            self.node(f"taskgroup:{g}", "Task", g, "tasks/index.md", slug(g), kind="group")
        for g in self.task_groups:
            if "/" in g:
                self.edge(f"taskgroup:{g}", "broader", f"taskgroup:{g.rsplit('/', 1)[0]}")
        for name, t in self.tasks.items():
            self.node(f"task:{name}", "Task", name, f"tasks/{name}.md", kind="task", description=t["description"],
                      source=f"{self.meds_dev['source']}/tasks/{name}.yaml")
            if "/" in name:
                self.edge(f"task:{name}", "broader", f"taskgroup:{name.rsplit('/', 1)[0]}")
            for cap, basis, reason in self.task_reqs[name]:
                self.edge(f"task:{name}", "requires", f"capability:{cap}", basis=basis, reason=reason)
            for e in t["supported_datasets"]:
                if e in self.entry_dataset:
                    self.edge(f"task:{name}", "listed_for", f"dataset:{self.entry_dataset[e]}", entry=e)
                else:
                    self.warnings.append(f"MEDS-DEV entry {e} (task {name}) has no dataset in data/datasets.yaml")
        # ETLs
        for e in self.etls:
            self.node(f"etl:{e['id']}", "ETL", e["id"], "etls.md", slug(e["id"]), repo=e["repo"], url=e["url"])
            for r in e["releases"] + [{"version": "HEAD", "date": None, "url": e["url"]}]:
                rid = f"release:{e['id']}@{r['version']}"
                self.node(rid, "ETLRelease", f"{e['id']} {r['version']}", "etls.md", slug(f"{e['id']}-{r['version']}"),
                          version=r["version"], date=r.get("date"), url=r.get("url"))
                self.edge(f"etl:{e['id']}", "has_version", rid)
        # shared references
        for c in self.shared.get("citations") or []:
            self.node(f"ref:{c['key']}", "Reference", c.get("label") or c["key"], "cite.md", c["key"], text=c["text"], role=c.get("role"), source=c.get("source"))
        # evidence
        for eid, r in self.evidence.items():
            self.node(f"evidence:{eid}", "Evidence", r["title"], f"evidence/{self.evidence_file[eid]}.md", eid, evidence_type=r["type"], url=r["url"],
                      source=r["source"], source_date=r.get("source_date"), accessed=str(r["accessed"]), description=r["summary"])
        # datasets
        for d in self.datasets:
            did = d["id"]
            prof = self.profiles[did]
            ident = prof.get("identity") or {}
            self.node(f"dataset:{did}", "Dataset", d["title"], f"datasets/{did}.md", name=prof.get("name") or d["name"],
                      description=prof.get("summary"), url=ident.get("landing_page"), doi=ident.get("doi"), group=d["group"],
                      latest_version=str(ident.get("latest_version") or d.get("latest_version") or ""))
            for v in self.versions_of(did):
                vid = f"version:{did}@{slug(v['version'])}"
                self.node(vid, "DatasetVersion", f"{d['title']} {v['version']}", f"datasets/{did}.md", f"version-{slug(v['version'])}",
                          version=v["version"], date=v.get("date"), description=v.get("changes"), source=v.get("source"))
                self.edge(f"dataset:{did}", "has_version", vid)
            for e in self.etls:
                if did in e["datasets"]:
                    self.edge(f"etl:{e['id']}", "converts", f"dataset:{did}")
            for c in prof.get("citations") or []:
                self.node(f"ref:{c['key']}", "Reference", c["key"], "cite.md", c["key"], text=c["text"], role=c.get("role"), source=c.get("source"))
                self.edge(f"dataset:{did}", "cited_by", f"ref:{c['key']}", role=c.get("role"), required=c.get("required"))
            for x in prof.get("not_affected") or []:
                self.edge(f"dataset:{did}", "not_affected_by", f"problem:{x.get('tag')}", statement=x.get("statement"), supported_by=x.get("supported_by"))
        # findings
        for f in self.all_findings:
            did, fid = f["dataset"], f["id"]
            self.node(f"finding:{fid}", "Finding", f["title"], f"findings/{fid}.md", notation=fid, description=f.get("statement"),
                      severity=f.get("severity"), scope=f.get("scope"), verification=f.get("verification"), date_checked=f.get("date_checked"),
                      category=CATEGORY.get(category_of(fid)), mitigation=f.get("mitigation"), etl_version=f.get("etl_version"))
            self.edge(f"finding:{fid}", "about", f"dataset:{did}")
            matched = self.match_versions(did, f.get("dataset_version", ""))
            if not matched:
                self.warnings.append(f"{fid}: dataset_version {f.get('dataset_version')!r} names no version declared in the profile")
            for ver in matched:
                self.edge(f"finding:{fid}", "about", f"version:{did}@{slug(ver)}")
            for tb in f.get("tables") or []:
                tid = f"table:{did}/{slug(tb)}"
                if tid not in self.nodes:
                    self.node(tid, "Table", tb, f"datasets/{did}.md", f"table-{slug(tb)}")
                    self.edge(f"dataset:{did}", "has_table", tid)
                self.edge(f"finding:{fid}", "about", tid)
            for tg in f.get("tags") or []:
                self.edge(f"finding:{fid}", "instance_of", f"problem:{tg}")
            for rel in ("supported_by", "contradicted_by"):
                for e in f.get(rel) or []:
                    self.edge(f"finding:{fid}", rel, f"evidence:{e}")
            for ref in f.get("affects_tasks") or []:
                target = self.resolve_task_ref(ref)
                if target is None:
                    err(f"{fid}: affects_tasks entry {ref!r} is neither a MEDS-DEV task nor a task folder")
                else:
                    self.edge(f"finding:{fid}", "affects", target)
            for rel in ("observed_in", "introduced_by", "mitigated_by"):
                for r in f.get(rel) or []:
                    self.edge(f"finding:{fid}", rel, f"release:{r}")
            for r in f.get("related") or []:
                self.edge(f"finding:{fid}", r["relation"], f"finding:{r['id']}", note=r.get("note"))
        for ln in self.links:
            self.edge(f"finding:{ln['from']}", ln["relation"], f"finding:{ln['to']}", note=ln.get("note"))
        # capabilities provided
        for d in self.datasets:
            did = d["id"]
            done = set()
            for c in self.support[did].get("capabilities") or []:
                cid = c.get("capability")
                if cid not in self.capabilities:
                    err(f"data/task_support/{did}.yaml: capability {cid!r} is not in data/capabilities.yaml and is not a MEDS-DEV predicate")
                    continue
                done.add(cid)
                self.edge(f"dataset:{did}", "provides", f"capability:{cid}", status=c.get("status"), code_pattern=c.get("code_pattern"),
                          caveats=c.get("caveats"), verification=c.get("verification"), supported_by=c.get("supported_by"), basis="task_support")
                for fid in c.get("findings") or []:
                    if fid not in self.finding_by_id:
                        err(f"data/task_support/{did}.yaml: {cid}: unknown finding {fid}")
                    else:
                        self.edge(f"finding:{fid}", "limits", f"capability:{cid}")
            for e in d.get("meds_dev_entries") or []:
                for pname in self.entries.get(e, {}).get("predicates", {}):
                    if pname not in done and pname in self.capabilities:
                        done.add(pname)
                        self.edge(f"dataset:{did}", "provides", f"capability:{pname}", status="supported", basis="meds-dev-predicates", entry=e,
                                  code_pattern=self.predicate_def(e, pname))
        # every edge must point to existing nodes
        for e in self.edges:
            for end in ("source", "target"):
                if e[end] not in self.nodes:
                    err(f"edge {e['source']} -{e['relation']}-> {e['target']}: node {e[end]} does not exist")
            for ev in e.get("supported_by") or []:
                if f"evidence:{ev}" not in self.nodes:
                    err(f"edge {e['source']} -{e['relation']}-> {e['target']}: evidence {ev} does not exist")
        for f in self.all_findings:
            if not f.get("supported_by"):
                err(f"{f['id']}: no evidence (supported_by is empty)")

    # ---- neighbourhood helpers -------------------------------------------------------------------------------
    def out_edges(self, nid: str, relation: str | None = None) -> list[dict]:
        return [e for e in self.edges if e["source"] == nid and (relation is None or e["relation"] == relation)]

    def in_edges(self, nid: str, relation: str | None = None) -> list[dict]:
        return [e for e in self.edges if e["target"] == nid and (relation is None or e["relation"] == relation)]

    def index_edges(self) -> None:
        self.by_source, self.by_target = defaultdict(list), defaultdict(list)
        for e in self.edges:
            self.by_source[e["source"]].append(e)
            self.by_target[e["target"]].append(e)

    def status(self, did: str, tag: str) -> tuple[str, list]:
        hits = [f for f in self.findings[did] if tag in f["tags"]]
        if hits:
            return "affected", hits
        na = [x for x in (self.profiles[did].get("not_affected") or []) if x.get("tag") == tag]
        if na:
            return "not-affected", na
        return "not-assessed", []
