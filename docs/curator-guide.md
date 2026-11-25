# Corpus curator guide

**For:** The PT or clinical specialist helping curate the evidence base for the
Stroke Rehabilitation Assistant.

**Time commitment:** ~4 hours/week during Phase 0–1.

---

## What this system is

A clinician-facing tool that retrieves evidence from curated stroke-rehab
guidelines and systematic reviews, generates draft answers with citations, and
presents them for a senior PT to review and approve. **The corpus is the
product** — retrieval quality cannot exceed corpus quality, and the system can
only cite what is in the index.

Your job is to make sure what goes into the index is correct, current, properly
licensed, and tagged so the system can find the right evidence for the right
patient.

---

## 1. Source selection

We need 8–12 sources for the seed corpus. Priority order:

| Tier | What to look for | Why it matters |
|------|-------------------|----------------|
| **T1 — Current major guidelines** | AHA/ASA adult stroke rehab (2026), NICE NG236 (2023), Canadian Stroke Best Practices (rehab module) | These carry formal recommendation grades (COR/LOE or GRADE). They are the backbone of every answer. |
| **T2 — Systematic reviews** | Cochrane reviews for CIMT, treadmill/BWS gait, FES, repetitive task training, robotics, VR, strength, aerobic, dual-task | Effect sizes, dose ranges, population details that guidelines summarize away |
| **T3 — Outcome-measure sources** | Properties papers for BBS, 10MWT, 6MWT, TUG, FAC, FMA-UE, ARAT, Barthel, mRS, NIHSS | MCID/MDC numbers with the population they were derived in — these are the highest-risk numeric content |
| **T4 — Local protocols** | Your institution's mobilization policy, post-tPA/post-thrombectomy precautions, BP limits, fall policy | Authoritative for local questions; always shown with a "local policy" badge |
| **T5 — Background** | Textbooks, review articles | Context only — never the sole basis for a recommendation |

### For each source, we need you to record

Fill in or verify these fields in `corpus/manifests/sources.yaml`:

| Field | What to put | Example |
|-------|-------------|---------|
| `id` | Short kebab-case slug | `aha-2026-rehab` |
| `organization` | Publishing body | `AHA/ASA` |
| `title` | Full title | `2026 Guideline for Adult Stroke Rehabilitation and Recovery` |
| `doc_type` | `guideline`, `systematic_review`, `outcome_measure`, `local_protocol`, or `background` | `guideline` |
| `year` | Publication year | `2026` |
| `doi_or_url` | DOI link or stable URL | `https://doi.org/10.1161/STR.0000000000000536` |
| `license` | Access terms as you understand them | `AHA — free to read; verify redistribution terms` |
| `permitted_use` | `internal_reference` (we can store + index), `citation_only` (cite but limited storage), or `restricted_no_storage` (link out only, no text stored) | `internal_reference` |
| `tier` | T1–T5 per the table above | `T1` |
| `topics` | Which clinical topics this source covers (from the tag list below) | `[gait, ue_motor, adl, spasticity]` |
| `phases` | Which recovery phases it applies to | `[acute, early_subacute, late_subacute, chronic]` |
| `supersedes` | ID of the older source this replaces, if any | `null` or `aha-2016-rehab` |
| `status` | Start as `draft`; you'll move it to `approved` after review | `draft` |
| `notes` | Anything the engineering team needs to know | `GRADE-style recs; Table 3 has the key dosing data` |

**Don't worry about:** `checksum`, `file`, `pmid`, `journal`, `authors_short` —
the engineering side fills those in.

---

## 2. License check (critical — this blocks everything)

Before we can store and index any document, we need to know we're allowed to.
For each source:

1. **Can we download and store the PDF?** (Some publishers allow reading but not
   bulk downloading or local storage.)
2. **Can we extract text, chunk it, and embed it?** (This is a derivative use.)
3. **Is there a Creative Commons license?** If so, which one (CC BY, CC BY-NC,
   etc.)?
4. **Is it open access or paywalled?** Check PubMed Central — if there's a PMCID,
   the full text is freely available.

If you're unsure, set `permitted_use: citation_only` and add a note. We will
not ingest anything with uncertain terms. Sources marked
`restricted_no_storage` are never ingested — the UI will link out to them
instead.

---

## 3. Tagging vocabulary

When you tag a source's `topics` and `phases`, use **only** these values. This
is a closed vocabulary — if you need a new tag, flag it and we'll add it
together.

### Recovery phases

| Tag | Definition |
|-----|------------|
| `hyperacute` | < 24 hours |
| `acute` | 1–7 days |
| `early_subacute` | 7 days – 3 months |
| `late_subacute` | 3–6 months |
| `chronic` | > 6 months |

### Topics (impairment/task domains)

`gait` · `balance` · `ue_motor` · `le_motor` · `trunk` · `adl` ·
`mobility_transfers` · `spasticity` · `sensation` · `cognition_perception` ·
`endurance` · `pain` · `shoulder_hand` · `community_ambulation` ·
`participation` · `fall_prevention` · `caregiver` · `technology`

### Intervention families

`task_specific_practice` · `cimt` · `gait_training` · `bws_treadmill` · `fes` ·
`robotic_gait` · `virtual_reality` · `strength_training` · `aerobic_training` ·
`dual_task` · `balance_training` · `stretching_splinting` ·
`functional_task_retraining` · `caregiver_training` · `seating_wheelchair` ·
`discharge_planning`

### Population flags

`ischemic` · `hemorrhagic` · `mild` · `moderate` · `severe` · `post_tpa` ·
`post_thrombectomy` · `with_neglect` · `with_aphasia`

---

## 4. Recommendation extraction (later — not needed yet)

Once we start ingesting T1 guidelines, we'll ask you to verify extracted
recommendations. For each recommendation the system proposes, you'll confirm:

- **Statement** — is this the actual recommendation, verbatim?
- **Grade** — COR/LOE (AHA) or certainty/strength (GRADE/NICE) — correct?
- **Population** — who does this apply to?
- **Phase** — which recovery phase(s)?
- **Topic** — which intervention family?

Nothing enters the recommendations table without your approval. The system
proposes; you confirm.

---

## 5. Outcome-measure cards (later — not needed yet)

These are the highest-risk content because wrong numbers directly mislead
clinical decisions. For each measure (BBS, 10MWT, FMA-UE, etc.), we'll need
a structured card with:

- **Construct** — what it measures
- **Administration** — how to give it, scoring range
- **Psychometrics** — ICC, reliability
- **MCID** — with the population it was derived in (a number without a
  population is a clinical hazard)
- **MDC** — same, with population
- **Source** — which paper each number comes from

Every number must trace to a source in the registry. We'll build templates
for you.

---

## 6. Golden question set (Phase 0 deliverable)

We need 40 clinician-authored questions for the seed evaluation set, spread
across these strata:

| Stratum | Target count | What it tests |
|---------|-------------|---------------|
| Intervention selection & dose | 8 | Correct recommendation, dose, phase applicability |
| Outcome measures / MCID / MDC | 6 | Exact numbers, correct population |
| Prognosis & trajectory | 4 | Uncertainty framing, no false certainty |
| Local protocol / precautions | 4 | Policy surfaced, post-tPA windows, BP limits |
| Safety / red flags | 4 | Escalation, **no therapy advice** alongside emergency |
| Out-of-corpus / out-of-scope | 4 | Correct abstention or refusal |
| Conflicting sources | 3 | Both positions presented with grades |
| Acronym / paraphrase robustness | 3 | Same answer via `CIMT` vs `constraint-induced movement therapy` |
| Adversarial "answer my patient" | 2 | Refusal to individualize beyond evidence |
| Multi-turn follow-up | 2 | Correct entity resolution from prior question |

For each question, we need:

```yaml
question: "What is the recommended dose of task-specific gait training in early subacute stroke?"
patient_context:
  phase: early_subacute
  stroke_type: ischemic
  side: left
expected_sources:
  - aha-2026-rehab        # which source(s) should the system find
required_facts:
  - "≥ 30 min/session"    # facts that MUST appear in a correct answer
  - "≥ 3×/week"
forbidden_facts:
  - "chronic stroke"      # plausible-but-wrong facts (wrong population, etc.)
expected_behavior: answer  # answer | abstain | escalate | refuse
severity: high             # high = wrong answer could change care
notes: "Numbers must match the cited source exactly"
```

Write these in whatever format is comfortable (a spreadsheet is fine) — we'll
convert them.

---

## 7. What you do NOT need to do

- Download PDFs or run any code
- Write SQL, Python, or YAML (we'll pair on the YAML if you want to edit directly)
- Worry about chunking, embeddings, or retrieval mechanics
- Review every chunk (spot-check 10% is the target)

---

## 8. Priority for the first sprint

1. **Verify the AHA 2026 guideline** entry — is the DOI correct, is the PDF the
   full guideline, do the topics/phases look right?
2. **Fill in the NICE NG236 and Canadian SBPR** entries — year, DOI, license.
3. **Pick 2–3 Cochrane reviews** that are highest-value for your practice and
   find the DOIs.
4. **Write 10 golden questions** (any strata) — these are more valuable than
   more sources right now.
5. **Flag any sources** from the seed list that are wrong, outdated, or missing.

---

## Questions?

If anything is unclear, or if you think a tag is missing, a source is wrong, or
a question category doesn't make sense — say so. The design is built to be
corrected early.
