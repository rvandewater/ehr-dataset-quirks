# EHR dataset quirks

A documentation site that catalogues the particularities of public and credentialed EHR datasets that have an
ETL to [MEDS](https://medical-event-data-standard.github.io/) or an entry in
[MEDS-DEV](https://github.com/Medical-Event-Data-Standard/MEDS-DEV): information leakage, missing data, time
representation, coding, data quality, ETL behaviour and task support. It is written for people and for AI
agents, with one main use: defining or porting ACES tasks and cohorts without building a leak or a wrong label
into them.

Every statement is a structured record ("finding") with a stable ID, tags, severity, verification status and
links to the sources that support it. The site was compiled from public sources only (code, documentation,
landing pages, papers, issues). No patient data was read to produce it, and none is in this repository.

## Layout

| Path | Content |
|---|---|
| `data/` | The single source of truth, in YAML. Edit here. |
| `data/datasets.yaml` | Registry of datasets covered, and candidates excluded with reasons. |
| `data/findings/<dataset>.yaml` | Findings. |
| `data/evidence/<dataset>.yaml` | Evidence records (`EV-nnnn`), referred to by findings. Written by `normalize.py`. |
| `data/datasets/<dataset>.yaml` | Dataset profile: identity, versions, tables, citations, issue log, gaps. |
| `data/task_support/<dataset>.yaml` | What a task author can rely on: one record per capability. |
| `data/tags.yaml` | The problem hierarchy (controlled tag vocabulary) with general explanations. |
| `data/capabilities.yaml` | Capabilities that tasks require and datasets provide. |
| `data/etls.yaml` | ETL repositories and releases. |
| `data/meds_dev.yaml` | Tasks and per-dataset predicates copied from MEDS-DEV at a stated commit (generated). |
| `data/authoring/<dataset>.yaml` | Authoring guides for task authors: per ETL package and version range, fixed sections (spellings, timing, predicates, framings, pitfalls, ...). |
| `data/checklist.yaml`, `data/links.yaml`, `data/gaps.yaml`, `data/shared_citations.yaml` | Porting checklist, cross-dataset links, site-wide gaps, shared citations. |
| `schema/` | JSON Schemas for findings, evidence, profiles, task support, tags and authoring guides. |
| `scripts/` | `normalize.py`, `validate.py`, `generate.py`, `extract_meds_dev.py` (and `model.py`, `common.py`). |
| `docs/` | The site sources. Everything is generated (and git-ignored) except `docs/sources/method.md`, `docs/graph/visual.md`, `docs/javascripts/` and `docs/stylesheets/`. |
| `zensical.toml` | Site configuration. The `nav` block between the `GENERATED NAV` markers is generated. |
| `AGENTS.md` | Schema, graph vocabulary, and how to add or verify a finding. |

## Build and serve

Requires [uv](https://docs.astral.sh/uv/). The site generator is [Zensical](https://zensical.org/).

```bash
uv sync                          # once: creates .venv with zensical, pyyaml, jsonschema
uv run scripts/normalize.py      # after editing findings: assigns evidence IDs, resolves ETL releases
uv run scripts/validate.py       # schemas, references, graph integrity; non-zero exit on any error
uv run scripts/generate.py       # writes docs/ pages, the nav block, JSON/JSON-LD/N-Triples exports, references.bib
uv run zensical serve            # preview at http://localhost:8000
uv run zensical build --clean    # static site in site/
```

`generate.py` refuses to write if the graph is inconsistent (an edge to a missing node, a finding without
evidence). `uv run scripts/generate.py --check` exits non-zero if the committed outputs (`references.bib`, the
`zensical.toml` nav) are out of date.
`uv run scripts/validate.py --check-links` also requests every evidence URL (slow).

The pages and exports under `docs/` are build products: they are git-ignored and CI regenerates them before every
build, so a change to one dataset's data files touches only those files in a pull request. Run
`uv run scripts/generate.py` before previewing the site or reading `docs/api/` locally. `references.bib` and the
`zensical.toml` nav are still committed. Do not edit generated files: edit `data/` and regenerate.

### Refreshing the MEDS-DEV snapshot

```bash
git clone --depth 1 https://github.com/Medical-Event-Data-Standard/MEDS-DEV /tmp/MEDS-DEV
uv run scripts/extract_meds_dev.py /tmp/MEDS-DEV "$(git -C /tmp/MEDS-DEV rev-parse HEAD)"
```

This rewrites `data/meds_dev.yaml` (task definitions, supported datasets, predicates, ETL pins). It reads YAML
only and runs no MEDS-DEV code.

## Hosting

The built site is static: any web server or static host can serve the `site/` directory.

**GitHub Pages.** `.github/workflows/docs.yml` validates the data, checks that `references.bib` and the nav are
current, generates the pages, builds the site and deploys it. To use it: push the repository to GitHub, then in *Settings > Pages* set
*Source* to *GitHub Actions*. The site appears at `https://<user>.github.io/<repository>/`.

**Site URL.** `site_url` in `zensical.toml` is `https://www.rpvandewater.com/ehr-dataset-quirks/` (GitHub Pages with a custom domain; `rvandewater.github.io/ehr-dataset-quirks/` redirects there).
It is the base of every IRI in the knowledge-graph exports and of the links in `llms.txt`. If you host the site
elsewhere, change it and run `uv run scripts/generate.py` again before publishing.

**Elsewhere.** Run `uv run zensical build --clean` and copy `site/` to the host (GitLab Pages, Netlify, an
institutional server). See <https://zensical.org/docs/publish-your-site/>.

## For AI agents

Read `AGENTS.md` in this repository. On the built site, start at `llms.txt`; the records are under `api/`
(`findings.json`, `evidence.json`, `tasks.json`, `capabilities.json`, `matrix.json`, `datasets/<id>.json`,
`graph.json`, `graph.jsonld`, `graph.nt`).

## Citing

See the "How to cite" page of the site (`docs/cite.md`) and `references.bib`. Cite the datasets and their
papers, not only this site.

## Status and limits

Findings carry the date they were checked and the dataset and ETL versions they refer to. `inferred` findings
are conclusions from reading code, not statements by a source; `unverified` ones are second-hand. A dataset
marked "not assessed" for a problem has not been shown to be free of it. What could not be read is listed on the
"Coverage and gaps" page.
