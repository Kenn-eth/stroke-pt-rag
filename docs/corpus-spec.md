# Corpus specification

**Status:** Draft v0.1 · Owner: clinical curator + engineering

The corpus *is* the product. Retrieval quality cannot exceed corpus quality, and
generation can only cite what is in the index.

---

## 1. Source tiers

| Tier | Examples | Role | Weight in ranking |
| --- | --- | --- | --- |
| **T1 — Current major guidelines** | AHA/ASA adult stroke rehab & recovery (2016), AHA/ASA acute ischemic stroke (current), NICE NG236 stroke rehabilitation (2023), Canadian Stroke Best Practices, APTA CPGs for neuro/vestibular where applicable | Primary recommendations with formal grades | Highest |
| **T2 — Systematic reviews / meta-analyses** | Cochrane reviews (CIMT, treadmill training, FES, repetitive task practice, aphasia-adjacent motor work), high-quality SRs | Effect direction/magnitude, dose ranges | High |
| **T3 — Outcome-measure sources** | Measure manuals/properties papers, MCID/MDC derivation studies, rehabilitation measurement literature | Psychometrics and thresholds | High for J2, structured into `outcome_measures` |
| **T4 — Local / institutional** | Site mobilization protocols, post-tPA/post-thrombectomy precautions, fall policy, documentation templates | Authoritative *for local questions* | Always surfaced when in scope; labelled as policy |
| **T5 — Background/education** | Textbooks, review articles, patient-education handouts | Context and teaching | Lowest; never the sole basis for a recommendation |

**Rule:** a clinical recommendation in an answer must trace to T1/T2/T4 (with
T3 for measure facts). T5 may only support background framing.

---

## 2. Seed source list (v0.1 candidates)

Verify license and current version for each before ingest. Do not assume a PDF
found online is the current one.

- AHA/ASA — *Guidelines for Adult Stroke Rehabilitation and Recovery* (2016) and
  subsequent focused updates.
- AHA/ASA — acute ischemic stroke / ICH management guidelines (for precautions,
  BP limits, mobilization timing questions).
- NICE NG236 — *Stroke rehabilitation for adults* (2023).
- Canadian Stroke Best Practice Recommendations — rehabilitation module.
- Cochrane reviews: CIMT, treadmill/BWS gait training, electromechanical/robotic
  gait training, FES for foot drop, repetitive task training, virtual reality,
  strength training, aerobic training, dual-task.
- Outcome measures: Berg Balance Scale, 10MWT, 6MWT, TUG, FAC, FMA-UE,
  Action Research Arm Test, Barthel Index, Modified Rankin Scale, NIHSS,
  Trunk Impairment Scale, Postural Assessment Scale for Stroke.
- Site protocols (per deployment, not in the public repo).

---

## 3. Manifest schema (`corpus/manifests/sources.yaml`)

```yaml
- id: aha-2016-rehab
  organization: AHA/ASA
  title: Guidelines for Adult Stroke Rehabilitation and Recovery
  doc_type: guideline
  year: 2016
  doi_or_url: https://www.ahajournals.org/doi/10.1161/STR.0000000000000098
  license: "AHA — free access; verify reuse terms"
  permitted_use: internal_reference
  tier: T1
  topics: [gait, ue_motor, adl, spasticity, outcome_measures]
  phases: [acute, early_subacute, late_subacute, chronic]
  supersedes: null
  file: raw/aha-2016-rehab.pdf
  checksum: "sha256:..."
  status: approved          # draft | parsed | in_review | approved | published | retired
  notes: "Grade extraction required for §4–§6"
```

Manifest rules:

- `license` + `permitted_use` are mandatory. `permitted_use` ∈
  `internal_reference` | `citation_only` | `restricted_no_storage`.
  `restricted_no_storage` sources are **not** ingested; the UI links out instead.
- `tier` drives ranking priors.
- `status` gates publish; only `approved` versions can be activated.
- Checksums make ingestion idempotent and detect silent re-downloads of changed
  files.

---

## 4. Clinical taxonomy (tagging)

Tags are the filter vocabulary. Keep them closed (enum in code), versioned, and
extended only by the curator.

### 4.1 Stroke phase

| Tag | Definition |
| --- | --- |
| `hyperacute` | < 24 h |
| `acute` | 1–7 days |
| `early_subacute` | 7 days – 3 months |
| `late_subacute` | 3–6 months |
| `chronic` | > 6 months |
| `unspecified` | source does not state |

### 4.2 Impairment / task domain (ICF-aligned)

`gait` · `balance` · `ue_motor` · `le_motor` · `trunk` · `adl` ·
`mobility_transfers` · `spasticity` · `sensation` · `cognition_perception` ·
`endurance` · `pain` · `shoulder_hand` · `community_ambulation` ·
`participation`

### 4.3 Intervention families

`task_specific_practice` · `cimt` · `gait_training` · `bws_treadmill` ·
`fes` · `robotic_gait` · `virtual_reality` · `strength_training` ·
`aerobic_training` · `dual_task` · `balance_training` · `stretching_splinting` ·
`functional_task_retraining` · `caregiver_training` · `seating_wheelchair` ·
`discharge_planning`

### 4.4 Population flags

`ischemic` · `hemorrhagic` · `tia_excluded` · `mild` · `moderate` · `severe` ·
`post_tpa` · `post_thrombectomy` · `with_neglect` · `with_aphasia` ·
`pediatric_excluded_by_default`

> Pediatric content must be explicitly tagged and is **filtered out by default**.
> If a query is pediatric, the system returns `out_of_scope` with a pointer.

### 4.5 Source scope

`guideline` · `systematic_review` · `outcome_measure` · `local_protocol` ·
`background`

---

## 5. Parsing & chunking rules

1. **Text layer first.** If the PDF's text layer yields < 100 chars/page for
   > 20% of pages, route to OCR (Tesseract via OCRmyPDF) and record a
   `parse_quality` score.
2. **Structure, not page numbers, drives sections.** Use heading detection +
   numbering patterns (`4.2`, `Recommendation 3`); store `section_path`.
3. **Never split:**
   - a recommendation statement (including its grade line),
   - a table (keep caption + header row with every row fragment),
   - a numbered list item.
   If a unit exceeds the chunk size, split on sentence boundaries *inside* the
   recommendation and tag both chunks `continued=true` so parent expansion
   restores it.
4. **Chunk size** 350–650 tokens with 10–15% overlap; target ~500.
5. **Table handling:** convert to markdown, preserve header; each row chunk
   carries the table caption and column names. Numeric tables (dose, MCID) get a
   `numeric_table=true` flag for the numeric guard.
6. **Normalization:** strip running headers/footers, fix ligatures (`ﬁ` → `fi`),
   normalize dashes, remove line-break hyphenation, keep bracketed citations
   (they are useful provenance inside a guideline).
7. **Metadata inherited** on every chunk: org, year, tier, section_path, pages,
   phase(s), domains, interventions, population, scope.

---

## 6. Recommendation extraction

For every T1 source, extract each recommendation into a structured atom:

```yaml
id: aha-2016-rehab#rec-4.2
document: aha-2016-rehab
section_path: "4.2 Gait and Mobility"
statement: "Task-specific practice ... is recommended ..."
grade_system: AHA
class_of_recommendation: IIa
level_of_evidence: B-R
population: adults with stroke
phase: [acute, early_subacute, late_subacute, chronic]
topic: gait_training
quote: "…exact sentence(s)…"
chunk_id: ch_...
```

- Extraction is **assisted** (LLM proposes, curator confirms). Nothing enters
  `recommendations` without a human approval flag.
- `quote` must be verbatim from the chunk (hash-checked); drift breaks CI.
- GRADE-style sources (NICE) store `grade_system: GRADE` with
  `certainty: high|moderate|low|very_low` and `strength: strong|conditional`.
- If a guideline has no formal grade, store `grade_system: none` and say so in
  the UI rather than inventing one.

---

## 7. Outcome-measure reference cards

These are the highest-risk numeric content, so they are curated data, not
retrieved prose.

```yaml
- acronym: BBS
  name: Berg Balance Scale
  construct: static and dynamic balance, 14 items, 0–56
  population: adults post-stroke (also older adults)
  administration: "14 tasks, ~15–20 min, 5-point ordinal (0–4); cutoffs: <45 increased fall risk (stroke)"
  psychometrics:
    icc: "0.98 (stroke, inter-rater)"
    mdc95: { value: 4.0, unit: points, source: bbs-mdc-2013 }
  mcid: { value: 4.0, unit: points, population: chronic stroke, source: bbs-mcid-2013 }
  licensing: "free for clinical use; cite authors"
  reviewed_by: "PT clinical lead"
  reviewed_at: 2026-11-10
```

Rules:

- Every numeric field carries a `source` with a `source_id` in the registry.
- `population` is mandatory on `mcid`/`mdc` — a number without a population is a
  clinical hazard.
- Cards are shown verbatim by the UI and injected into prompts as canonical
  data; the LLM may reference but not recompute them.
- Unreviewed cards are `status: draft` and excluded from answers.

---

## 8. Publish & versioning

### 8.1 Lifecycle

```
draft → parsed → in_review → approved → published → (retired)
```

- `parsed` requires: parse quality ≥ threshold, chunk stats within expected range,
  no orphaned sections.
- `in_review` requires: recommendation atoms extracted, tags applied, spot-check
  by curator (minimum 10% of chunks read).
- `approved` is a curator action with a timestamp and identity, recorded in the
  audit log.
- `published` activates an immutable corpus version label (`2026.11.1`).

### 8.2 Refresh SLA

| Tier | Review cadence | Trigger |
| --- | --- | --- |
| T1 guidelines | 12 months, or on new release | Guideline update, new AHA/ASA/NICE publication |
| T2 systematic reviews | 18 months | New review superseding current |
| T3 outcome measures | 24 months | New MCID/MDC derivation |
| T4 local protocols | 6 months, or policy change | Site policy revision |
| T5 background | 36 months | — |

A monthly "stale sources" report lists documents past SLA; the curator either
refreshes or documents why not.

### 8.3 Change control

- Adding a new guideline version = new `source_document` + `document_version`,
  `supersedes` link, and a **regression eval** comparing answers for the top 20
  queries touching that topic. Changed recommendations are listed for the
  clinical lead, not silently swapped.
- Removing a source requires a successor or an explicit corpus-gap note so
  abstention remains explainable.

---

## 9. Corpus quality gates (checked automatically in CI)

1. Every published chunk has: org, year, tier, scope, section_path, token_count
   within bounds, non-empty text.
2. Every T1 recommendation has a grade field or `grade_system: none`.
3. All `outcome_measures` numbers resolve to a registered source.
4. No chunk exceeds the embedding model's token limit.
5. Duplicate/near-duplicate chunk rate under 2% (by `chunk_hash` + cosine).
6. Superseded documents are not in the active version.
7. Every source has `license` and `permitted_use`.
8. Retrieval smoke test: 20 canonical queries return ≥ 1 chunk from the expected
   source.

---

## 10. Known corpus gaps to track explicitly (v0.1)

- No licensed access to full Cochrane reviews → use abstracts + open-access
  versions, and mark them `abstract_only` so answers do not over-claim detail.
- Site protocols are site-specific → ship templates, not content; deployments
  must configure their own.
- Pediatric stroke → excluded; escalates `out_of_scope`.
- Aphasia/cognition-specific interventions → thin coverage; expect abstention and
  log as gaps rather than improvising.