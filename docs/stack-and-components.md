# Project walkthrough & intended stack

**Status:** explanatory companion to the design package. This document summarizes
the existing docs; where it disagrees with them, they are authoritative.

**Scope:** what the system is, how a query and a corpus document flow through it,
and which packages each component is intended to use.

> **No code exists yet.** The repository contains documentation, the corpus
> manifest, and `.gitignore` — no `pyproject.toml`, no `package.json`, and no
> application code. The packages below are the intended stack, not installed
> dependencies.

**Companion documents:** [architecture.md](architecture.md) ·
[clinical-safety.md](clinical-safety.md) · [corpus-spec.md](corpus-spec.md) ·
[eval-plan.md](eval-plan.md) · [roadmap.md](roadmap.md) ·
[open-questions.md](open-questions.md) · [adr/](adr/)

**Package status legend:**

- ✅ **named in the design**
- ◐ **implied by a named choice** (you cannot use the named tool without it)
- ○ **not decided yet**

---

## 1. What the project is

A **Stroke Rehabilitation Assistant** -- think of a super knowledgeable junior
colleague who can read the guidelines, compute recovery phase and risk flags,
draft plans, and answer focused questions about an open patient case, but always
refers to a senior PT (the human clinician) for the final judgement and input.

The PT opens a **patient case** (complaints, history, vitals, assessments), the
system computes the recovery phase and risk flags, and then the PT asks
**focused questions about that open case** -- "what dose of task-specific gait
training is supported in early subacute stroke?", "what's the MCID for the Berg
Balance Scale?", "does our protocol allow standing after a hemorrhagic stroke on
day 3?". The assistant retrieves the relevant passages from a curated, licensed,
versioned corpus, then produces a structured answer where **every clinical claim
carries a citation**.

It is deliberately **not**:

- a diagnostic system
- a prescribing or ordering system
- a patient-facing chatbot
- a general-purpose medical LLM
- something that gives individualized medical direction

The intended users are inpatient rehab PTs, outpatient neuro PTs, home-health
PTs, PT students under supervision, and a clinical curator who approves corpus
content.

The six jobs in v1 are:

1. **Intervention selection & dose** -- assistant drafts task-specific practice,
   CIMT, gait training, BWS treadmill, FES, robotics, VR, strength, aerobic,
   dual-task; frequency/intensity/duration where guidelines state it. Senior PT
   reviews, edits, and approves.
2. **Outcome measures** -- measure choice, psychometrics, MCID/MDC, cutoffs,
   administration notes. Assistant suggests; PT confirms.
3. **Prognosis and trajectory** -- framed with uncertainty and time windows,
   never as a promise. Assistant drafts; PT owns the prognosis.
4. **Local protocol and precautions** -- institution-specific overlays,
   contraindications, post-tPA/post-thrombectomy mobilization rules. Assistant
   surfaces; PT confirms against local policy.
5. **Documentation / HEP drafting support** -- evidence-linked phrasing the PT
   edits before use. Assistant drafts; PT revises and signs off.
6. **Conflict surfacing** -- where AHA/ASA, NICE, Cochrane and local protocol
   disagree, show both with year and grade. Assistant presents conflicts; PT
   resolves.