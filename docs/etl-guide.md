---
title: Building a MEDS ETL
description: How to define a MEDS ETL for a new dataset, from the first look at the files to a release, with the quirks to rule out at each step.
---

# Building a MEDS ETL

A guide for converting a new EHR dataset to [MEDS](https://medical-event-data-standard.github.io/). It is for ETL
authors. If you want to define a task on an existing build, use the [porting checklist](porting-checklist.md).

Most ETL mistakes do not crash. They give a valid MEDS dataset in which an event sits at the wrong time, a code gives
away the outcome, or a value has lost its unit. The examples below are findings from this site: each links to its
evidence.

**The short version**

1. [Read the documentation and profile the release](#profile) before writing any mapping.
2. [Decide who the subject is](#subject).
3. [Give every event the time at which it was known](#time), and write down the times you had to make up.
4. [Design codes that say one thing](#codes), and keep outcomes out of them.
5. [Keep values as recorded](#values): number, text, unit, censoring.
6. [Describe every code](#metadata) and link it to a standard vocabulary.
7. [Test on synthetic rows, then reconcile counts with the source](#validate).
8. [Document the quirks and release](#release).

## Start from the template { #setup }

The [ETL template](https://github.com/Medical-Event-Data-Standard/ETL_MEDS_Template) generates an installable package
whose ETL is one configuration file, run by [MEDS-Extract](https://github.com/mmcdermott/MEDS_extract):

```bash
uvx copier copy gh:Medical-Event-Data-Standard/ETL_MEDS_Template my_dataset_MEDS
```

Use this command, not GitHub's "Use this template" button, which copies the template's own source. Copier takes the
latest tagged release; add `--vcs-ref HEAD` for the current `main`.

| File | What you write |
|---|---|
| `src/<package>/event_configs.yaml` | The ETL: run settings, one block per raw table, and where the raw data is. |
| `src/<package>/sumeds_rules.yaml` | How codes map to vocabularies, for [suMEDS](https://github.com/rvandewater/suMEDS). |
| `tests/` | Made-up rows in the layout of the release, and what they should become. |
| `README.md` | The events, the decisions, and the quirks. |

Try to stay in configuration: joins, derived columns and conditions cover most datasets. Add a pre-processing stage
only for what they cannot express, such as unpacking archives or reducing several rows to one.

## 1. Profile the release { #profile }

Read the landing page, the data dictionary and the paper first. Then check what they say against the files. Many
datasets [disagree with their documentation](problems/quality/documentation-drift.md).

Credentialed data stays where its data use agreement allows. Write scripts that print only aggregates, withhold small
counts, and never paste rows into an issue, a chat or a test.

| Check | Why |
|---|---|
| Rows, nulls and distinct values per column | Finds constant columns, placeholder text and real keys. |
| Keys: unique, and matched on both sides of every join | A join on a repeated key multiplies events; an unmatched row disappears. |
| Exact duplicate rows | Decide whether they are errors or repeated measurements. |
| Date formats, and the share of times at exactly 00:00 | Reveals [date-only](problems/time/date-only.md) and [placeholder](problems/time/placeholder-timestamps.md) times. |
| Events before admission, after discharge and after death | Shows [events outside the stay](problems/quality/events-outside-stay.md) and wrong links. |
| Units per item, and items without one | Decides the code layout. |
| Text in numeric columns | Finds [censored values](problems/missing/censored-values.md) such as `<5`. |
| Flags against dates, for example "died" against a death date | They often disagree (see [K-MIMIC-L003](findings/K-MIMIC-L003.md)). |

For each column, record one of three answers: extracted, left out with a reason, or unclear. When the meaning is not
documented, say that you inferred it.

## 2. Decide who the subject is { #subject }

`subject_id` should be a person. If it is a stay, one person can end up in both the training and the held-out split
([eICU-L002](findings/eICU-L002.md)). If the release has no person key, say so prominently.

- Keep admission and stay keys as extension columns, and list them under `etl.raw_source_id_columns`.
- State what each [stay](problems/structure/stay-definition.md) means: a hospital admission, an ICU stay, or a bed
  movement.
- Emit one admission and one discharge per admission, even if the source repeats them on every ward row.
- State who is in the cohort and who was [left out](problems/leakage/cohort-selection.md).

## 3. Give every event the right time { #time }

Ask of every event: **when could someone at the bedside have known this?** This one question prevents most leakage.

| Situation | What to do | What goes wrong otherwise |
|---|---|---|
| Several times (ordered, collected, resulted, entered) | Pick one, name it in the README, keep the others if useful. | Labs appear hours before they were known ([MIMIC-III-L009](findings/MIMIC-III-L009.md)). |
| Coded diagnoses and procedures without a time | Place them at discharge. | Billing codes become visible during the stay. Even at discharge they need care ([PICdb-L001](findings/PICdb-L001.md)). |
| Date without a time | Use the end of the day unless you know better. | Midnight puts the event before everything else that day ([CDSL-L002](findings/CDSL-L002.md), [INSPIRE-T004](findings/INSPIRE-T004.md)). |
| Death with a date only | Choose a rule for the order of death, discharge and the last measurements, and test it. | Mortality labels depend on [tie-breaking](problems/time/ties-ordering.md) ([Synthetic-SNUH-L001](findings/Synthetic-SNUH-L001.md)). |
| Relative times only | Use one anchor for the admission, the same for everyone. | An anchor at discharge reveals the length of stay ([eICU-L001](findings/eICU-L001.md)). |
| Shifted dates | Keep them, and say what the shift preserves. | Users read meaning into [years or weekdays](problems/time/date-shifted.md). |
| Totals over the stay (length of stay, worst score) | Place them at the end, or leave them out. | [Future information](problems/leakage/future-info-static.md) at admission. |

Three rules follow:

- **A null time means "always true".** Use it for facts such as sex. An outcome, or a count over the stay, does
  [not belong there](problems/leakage/outcome-in-static.md).
- **Events with one timestamp have no order.** ACES merges them ([MEDS-DEV-T001](findings/MEDS-DEV-T001.md)), so do
  not rely on row order.
- **Do not invent precision silently.** If a time is constructed, the code description and the README say so.

If only an age is known, derive `MEDS_BIRTH` only when the age is precise enough for that. For an
[age band](problems/time/age-capped.md), write the band as an event at admission.

## 4. Design the codes { #codes }

A code is a path from general to specific, separated by `//`: `LAB//<item>//<unit>`,
`DIAGNOSIS//ICD10CM//<code>`.

- **Use the shared names** where they fit: `MEDS_BIRTH`, `MEDS_DEATH`, `HOSPITAL_ADMISSION`, `HOSPITAL_DISCHARGE`,
  `ICU_ADMISSION`, `ICU_DISCHARGE`. Tasks look for them.
- **One meaning per code.** Intake and output under one code make both unusable
  ([HiRID-C005](findings/HiRID-C005.md)); all infusions under one code hide the drug
  ([eICU-C003](findings/eICU-C003.md)).
- **Keep the outcome out of codes.** A discharge code that contains "died" hands the label to any task that predicts
  at discharge ([AUMCdb-L002](findings/AUMCdb-L002.md)). If users need the disposition, document the
  [leak](problems/leakage/label-in-codes.md).
- **Check extension columns too.** A discharge status copied onto each diagnosis leaks just as well
  ([Zigong-L004](findings/Zigong-L004.md)).
- **Name the vocabulary and its variant.** ICD-10-CM, WHO ICD-10 and national editions are
  [different vocabularies](problems/coding/icd-version-mix.md).
- **Write `UNK` when a missing part still leaves a meaningful event.** Otherwise drop the row and report how many
  you dropped.
- **Put categories in the code and numbers in the value**: `VITAL//O2_DEVICE//MASK`, but `VITAL//HEART_RATE` with
  a numeric value.

## 5. Keep values as recorded { #values }

- Numbers go to `numeric_value`, text to `text_value`.
- Keep `<5` as text. Turning it into `5` hides that it is a limit, and dropping a sign changes the result
  ([AUMCdb-M010](findings/AUMCdb-M010.md)).
- Do not convert units or remove outliers in the ETL. Users can do that, and cannot undo it.
- If an item occurs in [several units](problems/missing/mixed-units.md), end its code with the unit. If each item has
  one unit, code metadata is enough.
- If the source gives [no unit](problems/missing/units.md) and you infer it from the values, say so.

## 6. Describe and enrich the codes { #metadata }

`metadata/codes.parquet` is what makes local codes usable by others. Give every code:

- a `description`, in English, that also names the source column. Keep the original-language label in its own column;
- a `unit`, if it has a numeric value with one;
- `parent_codes`, where the source supplies a mapping, for example `LOINC//2160-0`.

Three suMEDS stages finish the job, in this order:

```yaml
etl:
  post_stages:
    - sumeds_link_unit_siblings # one parent for codes that differ only in unit
    - sumeds_normalize_units # units as UCUM; the original spelling is kept
    - sumeds_enrich: { rules: MY-DATASET } # names and ancestors from the vocabularies
```

Validate mapped codes against the vocabulary (`validate: pack`) where a pack exists. A mapping you guessed is worse
than none.

## 7. Validate { #validate }

**On synthetic data, in CI.** Write made-up rows with the exact headers of the release. Include the awkward cases: two
stays in one admission, a death after discharge, a missing code, a censored lab, a duplicate row. Assert the resulting
codes, times and values.

**On the full release, where it is allowed.** Compute the expected numbers from the raw files, separately from the
ETL, and compare:

- [ ] Every raw patient is a subject, or you know why not.
- [ ] Events per family equal the source rows minus documented drops and duplicates.
- [ ] There is at most one `MEDS_DEATH` per subject.
- [ ] There is one admission and one discharge per admission key.
- [ ] Events after death and after discharge are counted and explained.
- [ ] Every code in the data has a description, and numeric codes have a unit or a reason for having none.
- [ ] No code, null-time event or extension column before the outcome gives it away.
- [ ] `dataset.json` records that the enrichment ran.

Then commit a fingerprint of the build with
[meds_summary_stats](https://github.com/Medical-Event-Data-Standard/meds_summary_stats)
(`scripts/summary_stats.sh` in the template). It holds aggregates only, and shows in review what a change did to the
output. Check that the data use agreement allows you to publish it.

As a last test, train a simple model on code presence alone. If it predicts the outcome almost perfectly, look for a
leak first.

## 8. Document and release { #release }

The README should let someone use the build without opening the configuration:

- the dataset version, access route and citation;
- a table of events: code, source table and columns, time, value;
- every time that is constructed, and by which rule;
- what is not extracted, and why;
- what is inferred rather than documented;
- known problems of the source, including the [source and follow-up of deaths](problems/leakage/death-source.md).

Version the ETL. A changed code or time is a breaking change for everyone whose tasks name it, so list it, and pin the
ETL version in any published result ([version drift](problems/etl/version-drift.md)).

## Review questions { #review }

Ask someone who did not write the ETL to answer these from the README alone:

1. Who is a subject, and can one person be two subjects?
2. When was each event known, and which times are made up?
3. Where do deaths come from, and until when are they recorded?
4. What could a model read at admission that it should not know?
5. Which items have mixed, missing or inferred units?
6. What was dropped, and how much?
