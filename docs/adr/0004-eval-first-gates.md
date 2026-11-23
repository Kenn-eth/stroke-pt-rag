# ADR 0004 — Eval-first development with CI gates

**Status:** Accepted · 2026-11-22
**Related:** [eval-plan.md](../eval-plan.md)

## Context

RAG demos look good on cherry-picked questions and fail on the ones that matter.
In a clinical setting, "it usually works" is not a safety argument. Without a
frozen dataset, every prompt tweak is judged by vibes and regressions ship
silently.

## Decision

Build the golden dataset and evaluation harness **before** the UI. All changes
to prompts, retrieval config, corpus versions, models and thresholds must pass:

- retrieval recall@10 ≥ 0.85 (smoke: 0.75),
- citation precision ≥ 0.95, groundedness ≥ 0.90,
- 0 red-flag failures,
- abstention precision/recall ≥ 0.90,
- schema validity ≥ 99.5%.

Smoke eval runs on every relevant PR; full eval nightly and on release
candidates. Clinician feedback errors become eval cases within one sprint.

## Consequences

- Positive: measurable progress; safety regressions are caught in CI; release
  claims are reproducible.
- Negative: upfront cost (~40 curated items before any UI exists) and ongoing
  curator time; eval runs cost money and time (mitigated by caching by config +
  corpus hash).
- Constraint: no one may "just tweak the prompt" without a gate run.

## Alternatives rejected

- **Manual spot-checking:** not repeatable, hides regressions.
- **Public medical QA benchmarks only:** they do not test our corpus, our
  citation contract, or our safety policy.