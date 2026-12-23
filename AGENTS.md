# AGENTS.md

Instructions for AI agents (and people) who read, extend or verify this repository.

## What this is

A knowledge base about quirks of EHR datasets that have MEDS ETLs. `data/*.yaml` is the single source of truth;
`scripts/generate.py` derives every page under `docs/` and every export under `docs/api/` from it. Never edit a
generated file (they start with a `GENERATED` comment). The generated pages and exports are git-ignored: run
`uv run scripts/generate.py` to create them locally, and commit only `data/` (plus `references.bib` and the
`zensical.toml` nav when they change). Never commit on the user's behalf unless asked.

## Hard rules

1. **No patient data.** Never put raw EHR data, row excerpts, identifiers or values read from a credentialed
   dataset into any file here. Do not open or query local copies of credentialed datasets to write a finding.
   Sources are public: code, documentation, landing pages, papers, issues. A number may be quoted only if a
   public source reports it, with that source.
2. **No claim without a source you opened.** Each finding needs at least one evidence record. Do not invent issue
   numbers, DOIs, versions or statistics. If you could not open a source, do not cite it; record the gap in the
   dataset profile (`gaps`) or `data/gaps.yaml`.
3. **Say how you know.** `verification` is `verified` (a source states it), `inferred` (your conclusion from code
   or configuration; the consequence is not stated anywhere) or `unverified` (second-hand, unconfirmed).
4. **Dataset or ETL.** `scope` is `dataset` (property of the source data), `etl` (property of one conversion) or
   `meds-dev` (property of the benchmark entry). State the dataset version and the ETL version or commit read.
5. **Permalinks.** Code evidence is a GitHub permalink with a commit SHA and line range. Issues and pull requests
   are cited by URL.
6. Unknown is a valid answer. Do not guess.

## Finding record (`data/findings/<dataset>.yaml`, schema `schema/finding.schema.json`)

```yaml
dataset: eICU
findings:
  - id: eICU-L001                 # <dataset id>-<letter><3 digits>; never reuse or renumber
    title: One line.
    statement: What is true, for which version, and why it matters. Plain prose.
    scope: etl                    # dataset | etl | meds-dev
    dataset_version: '2.0'        # must be a version declared in the profile's version_history
    etl_version: '0.5.0 (commit 1aebe3d)'   # free text; normalize.py resolves it to observed_in
    tags: ['leakage:deid-artefact', 'time:relative-time']   # from data/tags.yaml only
    severity: high                # high | medium | low | info
    tables: [patient]             # source tables or components
    affects_tasks: [mortality/in_hospital]  # exact MEDS-DEV task names or task-group prefixes
    mitigation: What a user can do.
    etl_introduced_in: '0.5.0'    # optional; resolved to introduced_by
    etl_fixed_in: '0.5.1'         # optional; resolved to mitigated_by
    related: [eICU-T001]          # optional; or {id, relation: related_to|same_as, note}
    verification: verified        # verified | inferred | unverified
    date_checked: '2026-12-08'
    evidence:                     # authoring form; normalize.py moves these to data/evidence/
      - url: https://github.com/<org>/<repo>/blob/<sha>/<path>#L10-L20
        type: code                # docs | code | issue | pr | discussion | paper | release-notes | landing-page
        title: Short name of the source
        source_date: '2026-12-04' # date of the source, if known
        note: Paraphrase of what the source says. Never data.
    contradicted_by: []           # same form; sources that disagree
```

ID letters: `L` leakage, `M` missing data, `T` time and structure, `C` coding and units, `Q` data quality,
`E` ETL, `S` MEDS-DEV status, `I` identity and versions. Severity: `high` silently invalidates a common task or a
cross-dataset comparison; `medium` biases results or needs handling; `low` minor; `info` context.

After `uv run scripts/normalize.py` the inline `evidence` list becomes `supported_by: [EV-0001, ...]`, the
records live in `data/evidence/<dataset>.yaml` (schema `schema/evidence.schema.json`: `id`, `type`, `url`,
`title`, `source`, `source_date`, `accessed`, `summary`), and `etl_version` is resolved to `observed_in`
(`<etl id>@<version>`, see `data/etls.yaml`). Evidence is deduplicated by URL; IDs are global and never reused.
Both forms are accepted as input; the normalised form is what is stored.

## Other records

- **Dataset profile** `data/datasets/<id>.yaml` (`schema/dataset.schema.json`): `identity`, `version_history`,
  `tables`, `structure_time`, `coding_systems`, `etl`, `meds_dev`, `citations` (`key`, `role`, `text`, `bibtex`),
  `issue_log` (dated issues and pull requests with the findings they bear on), `not_affected` (problems checked
  and found absent, with evidence), `sources_read`, `gaps`.
- **Task support** `data/task_support/<id>.yaml` (`schema/task_support.schema.json`): one entry per capability
  in `data/capabilities.yaml` or per MEDS-DEV predicate: `capability`, `status` (`supported`,
  `supported-with-caveat`, `not-possible`, `unknown`), `code_pattern` (from public ETL configuration or MEDS-DEV
  `predicates.yaml` only, never from data), `caveats`, `findings`, `verification`, `evidence`.
- **Problems** `data/tags.yaml`: two levels, `<namespace>:<name>`. Each has `title`, `definition`, `explanation`,
  `check`. Add a tag only when no existing one fits, with all four fields; put renames into `TAG_ALIASES` in
  `scripts/normalize.py`.
- **Cross-dataset links** `data/links.yaml`: `{from, to, relation: same_as | related_to, note}`.

## Authoring guides (`data/authoring/<dataset>.yaml`, schema `schema/authoring.schema.json`)

A guide tells an agent that defines ACES or MEDS-DEV tasks how one dataset's MEDS build behaves, without reading
data. There is one guide per ETL package (PyPI name, no extras) and version range (`versions`, a specifier such as
`'>=0.4.0,<0.6.0'`; `label` is its path segment). A range covers a version only where the ETL changelog shows that
the facts did not change; say why in `version_notes` (`checked`, `pin`, `carried-over`). A pin whose events differ
gets its own guide (`status: partial`, or `stub` if nothing was checked). Sections are fixed: `identity`,
`structure`, `timing`, `spellings`, `predicates` (recipes named `hospital_discharge`, `death`, `died_by_discharge`,
`index_discharge`, `history`), `framings`, `pitfalls` (finding IDs with one line each: link, never copy),
`aggregates` and `open`. Each names the build it was verified on (`verified_on`, inherited from the guide).

Rules, enforced by `validate.py`: each section stays under about 1,500 tokens (compact JSON characters / 4);
ranges of one package do not overlap; every finding ID exists; no count below 10 (write "fewer than 10" or `'<10'`);
no private path or workspace term. Figures are allowed only as aggregate checks of a full build that someone
entitled to the data ran with counts below 10 suppressed; the `aggregates.label` says so
("aggregate check of a full <dataset> build with <package> <version> (counts below 10 withheld)"), as in the
findings that quote such checks. `generate.py` publishes `authoring/<dataset>.md`, `api/authoring/index.json` and
one JSON file per section (`api/authoring/<dataset>/<package>/<label>/<section>.json`).

## Graph

Nodes: `Dataset`, `DatasetVersion`, `ETL`, `ETLRelease`, `Table`, `Finding`, `Problem`, `Evidence`, `Task`,
`Capability`, `Reference`. Every node has an IRI: `site_url` from `zensical.toml` plus its page path and anchor.

| Edge | From → to | Meaning |
|---|---|---|
| `about` | Finding → Dataset, DatasetVersion, Table | what the finding is about |
| `instance_of` | Finding → Problem | the finding's tags |
| `supported_by`, `contradicted_by` | Finding → Evidence | sources for and against |
| `affects` | Finding → Task | threatens the task's validity on that dataset |
| `limits` | Finding → Capability | restricts a capability on its dataset |
| `observed_in`, `introduced_by`, `mitigated_by` | Finding → ETLRelease | ETL handling |
| `related_to`, `same_as` | Finding ↔ Finding | symmetric |
| `broader` | Problem → Problem, Task → Task group | hierarchy |
| `has_version`, `has_table` | Dataset → DatasetVersion, Table; ETL → ETLRelease | |
| `converts` | ETL → Dataset | |
| `cited_by` | Dataset, ETL → Reference | |
| `provides` | Dataset → Capability | with `status` |
| `not_affected_by` | Dataset → Problem | checked, with evidence |
| `requires` | Task → Capability | `basis`: `predicate` (in the task file) or `rule` (inferred by `Model.task_requirements`) |
| `listed_for` | Task → Dataset | MEDS-DEV `supported_datasets` |

Exports: `docs/api/graph.json` (plain), `graph.jsonld` (schema.org `Dataset`, `SoftwareSourceCode`,
`ScholarlyArticle`; SKOS for problems; PROV and Dublin Core for evidence; own terms under `q:` only where none of
these fits; `provides`, `requires` and `not_affected_by` are reified because they carry a status), `graph.nt`,
`context.jsonld`. `validate.py` and `generate.py` fail if an edge points to a missing node or a finding has no
evidence.

## Adding a finding

1. Open the source. Read it; do not rely on memory of it.
2. Check `data/findings/<dataset>.yaml` for an existing finding on the point; extend it instead of duplicating.
3. Append a record in the authoring form above with the next free number for its letter.
4. If it bears on task definition, add its ID to the relevant entries of `data/task_support/<dataset>.yaml`.
5. Run `uv run scripts/normalize.py <dataset>`, `uv run scripts/validate.py`, `uv run scripts/generate.py`,
   `uv run zensical build`. Fix every error; read the warnings.

## Verifying or correcting a finding

1. Open each URL in `supported_by` (via `data/evidence/`). Confirm the source says what `summary` says, at the
   version stated.
2. If confirmed, set `date_checked`; raise `verification` only if a source now states the point.
3. If wrong, correct the statement or delete the finding (IDs are not reused). If sources disagree, keep both and
   use `contradicted_by`.
4. If the ETL changed, do not rewrite history: set `etl_fixed_in` and state in which release the behaviour holds.
   If the ETL's (or MEDS-DEV's) current default branch has fixed it, set `status: resolved`, `resolved_by` (PR,
   commit or release URLs) and `resolved_note`. Resolved findings are pruned from the pages and the graph and
   listed on `sources/resolved` (`docs/api/resolved.json`), so the site describes what is still wrong.
5. Verification against data is allowed only on data you are entitled to use, with aggregate output only, and
   the result is recorded as a statement about what was found, never as rows.

## Using the site to check a task (the main use)

Given an ACES task configuration and a target dataset (read `docs/api/` after `uv run scripts/generate.py`, or
from the published site under `api/`):

1. Task: `docs/api/tasks.json` → `tasks[<name>]` (`requires`, `windows`, `label`, `portability[<entry>]`).
2. Dataset capabilities: `docs/api/datasets/<id>.json` → `task_support.capabilities[]` for every required
   capability (`status`, `code_pattern`, `caveats`, `findings`). No entry means unknown.
3. Predicates: same file, `meds_dev.entries[<entry>].predicates`, valid for the ETL version in `requirements`.
4. Threats: the finding IDs from steps 1 and 2, plus all `leakage:*` findings of the dataset with severity `high`
   or `medium` (`docs/api/findings.json`).
5. Problem matrix: `docs/api/matrix.json`; `not-assessed` is unknown.
6. Report per step of `docs/porting-checklist.md`, with finding IDs, marking inference and unknowns.

The same recipe is on the built site at `agents/` and in `llms.txt`.
