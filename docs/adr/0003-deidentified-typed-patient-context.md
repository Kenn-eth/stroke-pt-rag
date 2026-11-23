# ADR 0003 — De-identified, typed patient context

**Status:** Accepted · 2026-11-22
**Related:** [clinical-safety.md §4](../clinical-safety.md)

## Context

Clinicians will want to ask questions "about this patient". Free-text patient
descriptions are the fastest route to PHI entering prompts, logs and third-party
APIs, and they make evaluation impossible (every query is unique). At the same
time, context changes the correct answer: the same CIMT question has different
answers in acute vs chronic stroke.

## Decision

Patient context is a **typed, closed struct** of coarse attributes: phase,
days-post-stroke band, stroke type, side, impairment domains, function/assist
level, comorbidities, setting, precautions. Dropdowns only; no free text; no
identifiers; no exact dates. The API rejects unknown fields. The struct is used
to derive metadata filters and is echoed back as `patient_context_used`.

## Consequences

- Positive: no PHI by construction; auditable; reproducible eval with a fixed
  context per case; filters become precise.
- Negative: less expressive than free text; some questions need the PT to
  translate findings into the taxonomy (mitigated by the synonym layer and
  "unspecified" options).
- Follow-up: version the context schema and keep backward compatibility in the
  API; every added field needs a privacy review.

## Alternatives rejected

- **Free-text notes with redaction:** redaction is lossy, error-prone, and
  impossible to prove; do not build a PHI pipeline you do not need.
- **Full EHR integration:** out of scope, high risk, slow.