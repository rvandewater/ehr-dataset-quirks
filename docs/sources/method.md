---
title: Method
description: What was read, how a finding is recorded and verified, and what the site does not claim.
---

# Sources and method

## What the site is

A catalogue of sourced statements ("findings") about EHR datasets that have an ETL to MEDS or an entry in
MEDS-DEV. It was compiled in December 2026 by reading public material only. No dataset was opened: no row of
patient data was read, queried or summarised to produce any statement here. Numbers are quoted only where a
public source reports them, with that source.

## What was read, per dataset

1. The MEDS ETL repository at its default branch and latest release: README, event configuration, pre-MEDS code,
   tests, release notes, and every issue and pull request, open and closed.
2. The host's landing page (PhysioNet, Redivis, DANS, KHDP, the dataset's own site) for the latest version, and
   its version history.
3. The dataset's official documentation and code repository.
4. The describing papers.
5. Issues, pull requests and discussions that mention the dataset in MEDS-DEV, MEDS, MEDS-Transforms,
   MEDS-Extract, ACES and meds_etl, and in the dataset's own repositories.
6. Harmonisation projects that document dataset behaviour (ricu, YAIB, BlendedICU) where they cover the dataset.

Every source that supports a statement is an [evidence record](../evidence/index.md) with its URL, type, date
and a paraphrase of what it says. Code is cited by permalink to a commit. The full reading list per dataset is on
[Sources read](sources.md), and what could not be read is on [Coverage and gaps](coverage.md).

## What a finding is

One statement, about one dataset, with:

- a stable ID (`<dataset>-<category letter><number>`) and its own page;
- a `scope`: the source `dataset`, the `etl`, or the `meds-dev` entry. The distinction matters: a dataset property
  holds for every user of the data; an ETL property holds for one version of one conversion;
- the dataset version, and the ETL release, it was checked against;
- one or more problems from a [two-level hierarchy](../problems/index.md);
- a severity: `high` (silently invalidates a common task or cross-dataset comparison), `medium` (biases results
  or needs handling), `low`, `info`;
- at least one evidence record, and the sources that disagree where there are any;
- a verification status.

## Verification status

- `verified`: the statement is made in a source that was opened.
- `inferred`: the statement is a conclusion from reading code or configuration. Nobody states it. Typical case:
  "the ETL stamps this table at the discharge time, so these codes are visible to a model that predicts at
  discharge". The code is cited; the consequence is the inference.
- `unverified`: reported second-hand (for example in an unanswered issue) or not confirmed.

Inferred findings are hypotheses with a traceable basis. Confirm them on data you are entitled to use before
acting on them.

## Not affected, and not assessed

For each problem and dataset the site records one of three states: affected (there is a finding), checked and
found not affected (with evidence), or not assessed. Not assessed means nobody looked or nothing was found in the
sources read. It does not mean the dataset is free of the problem.

## Task definitions

The pages on [tasks](../tasks/index.md) and [capabilities](../capabilities/index.md) combine three things:
the task and predicate definitions copied from MEDS-DEV at a stated commit; per-dataset capability records
written from the ETL configuration and the MEDS-DEV predicates, each with evidence; and requirements that this
site infers from a task's windows and label by fixed rules, which are marked `rule`. Code patterns were taken
from public configuration only. Whether a pattern matches events in a given build was not tested.

## How the research was done

The reading was done by AI agents (Claude) working from a written brief, one dataset at a time, with the rule
that no statement may be recorded without a source opened in that session. The agents wrote structured records;
a script generates every page from those records. Errors are possible in both directions: a source can be
misread, and a real problem can be missing. Each finding links to its sources so that it can be checked in
minutes, and the repository's `AGENTS.md` describes how to verify or correct one.

## Dates and versions

Findings were checked on the date they carry. Datasets and ETLs move: several ETLs had releases in the weeks
before the check, and MEDS-DEV pins older ETL versions than the latest for some datasets. The
[ETLs and releases](../etls.md) page ties findings to releases.
