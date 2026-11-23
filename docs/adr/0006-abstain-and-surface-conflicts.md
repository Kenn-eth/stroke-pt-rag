# ADR 0006 — Abstain and surface conflicts instead of synthesizing consensus

**Status:** Accepted · 2026-11-22
**Related:** [architecture.md §4.1–4.2](../architecture.md), [clinical-safety.md](../clinical-safety.md)

## Context

Language models are trained to be helpful, which in a clinical tool means
producing a confident answer even when the retrieved evidence is thin,
contradictory, or from the wrong population. Guidelines also genuinely disagree
(AHA/ASA 2016 vs NICE 2023 on mobilization timing and dose), and a blended
"synthesis" hides exactly the disagreement the clinician needs to see.

## Decision

1. If retrieval confidence is below a per-intent floor, or no retrieved passage
   addresses the asked construct, return `insufficient_evidence` with the
   nearest sources and no clinical claim.
2. If current sources conflict, return both positions with organization, year and
   grade in a `conflicts` block; never average them into one recommendation.
3. Local protocol always outranks external guidance for local questions and is
   labelled as institution policy.

## Consequences

- Positive: honest behavior; clinicians see the actual state of the evidence;
  abstentions become a corpus-gap backlog instead of silent hallucination.
- Negative: lower "% answered" metrics; users may perceive the tool as
  unhelpful (mitigated by showing sources and explaining the gap).
- Tuning risk: thresholds can be set too high → over-abstention. Per-intent
  thresholds are tuned on eval data, not guessed.

## Alternatives rejected

- **Always answer with a confidence caveat:** a caveat does not prevent action on
  a wrong recommendation.
- **Model self-reported confidence:** poorly calibrated; confidence is derived
  from retrieval/verifier signals instead.