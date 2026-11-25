# Stroke PT — Clinical Support RAG

A clinician-facing **Stroke Rehabilitation Assistant** — think of a super
knowledgeable junior colleague who can read the guidelines, compute recovery
phase and risk flags, draft plans, and answer focused questions about an open
patient case, but always refers to a senior PT (the human clinician) for the
final judgement and input. Answers are grounded in a curated, versioned corpus
of stroke-rehabilitation guidelines, systematic reviews and outcome-measure
references, and every clinical claim is cited. The system abstains when the
evidence base does not support an answer and escalates red-flag scenarios
instead of giving therapy advice.

> **Status: architecture / design phase (v0.2).** Backend platform is Supabase
> (Postgres + pgvector, Auth, Storage, RLS); the RAG pipeline is a Python
> FastAPI engine. No application code yet — this package is the design that
> implementation will be built against.

## Read in this order

| Document | What it settles |
| --- | --- |
| [`docs/architecture.md`](docs/architecture.md) | System context, components, query lifecycle, data model, API surface, NFRs, stack, repo layout, deployment |
| [`docs/clinical-safety.md`](docs/clinical-safety.md) | Clinical safety case, PHI/HIPAA handling, abstention & escalation policy, regulatory posture |
| [`docs/corpus-spec.md`](docs/corpus-spec.md) | Source registry, licensing, chunking, taxonomy/tagging, evidence-grade extraction |
| [`docs/eval-plan.md`](docs/eval-plan.md) | Golden dataset design, metrics, gates, LLM-judge calibration, error taxonomy |
| [`docs/roadmap.md`](docs/roadmap.md) | Phased delivery plan with exit criteria per phase |
| [`docs/open-questions.md`](docs/open-questions.md) | Decisions still needed from the clinical/product owner |
| [`docs/adr/`](docs/adr/) | Point decisions with alternatives and consequences |
| [`docs/stack-and-components.md`](docs/stack-and-components.md) | Optional walkthrough of the whole design plus the intended package for each component |
| [`docs/supabase-platform.md`](docs/supabase-platform.md) | Supabase platform specifics: schema, Auth, RLS, Storage, Edge Functions, hybrid-search SQL |

## One-paragraph summary of the design

A PT opens a **patient case** (complaints, history, vitals, assessments), the
system computes the recovery phase and risk flags, and then the PT asks
**focused questions about that open case**. The assistant works like a
knowledgeable junior colleague: it retrieves evidence, computes facts, and
drafts answers with citations, but every output is presented for the senior PT
to review, edit, and approve — nothing is ordered or prescribed without the
clinician's final judgement. The API runs query understanding (intent, acronym
expansion, clinical entity extraction), then **hybrid retrieval** (BM25 + dense
embeddings over section-aware chunks, metadata filters, reciprocal-rank
fusion), a **cross-encoder rerank**, and **parent-document expansion**. The
generator must answer through a strict schema: recommendations with evidence
grades, claim-level citations, confidence, and explicit `insufficient_evidence`
or `conflict` states. A post-generation grounding verifier checks every cited
span actually supports its claim; a guardrail layer blocks content that would
amount to diagnosis, prescribing, or individualized medical direction.
Retrieval-only mode, a source viewer and clinician feedback are first-class so
the system stays auditable and improvable.

## Non-negotiables baked into the design

1. **Citation or it did not happen** — unsourced clinical claims are removed.
2. **No PHI** — patient context is coarse and de-identified; no identifiers in logs.
3. **Abstain over guess** — a low-confidence answer is worse than "not in the corpus".
4. **Eval-first** — golden dataset and gates exist before the UI is built.
5. **Clinician owns the decision** — the assistant informs and drafts; the senior PT decides. It never orders.

## Not medical advice

This project is a reference aid for licensed clinicians. It is not a medical
device, does not diagnose, and does not replace clinical judgment. The
assistant is a junior colleague — knowledgeable, but always referring to the
senior PT for final input. Any pilot use requires local clinical governance
sign-off.
