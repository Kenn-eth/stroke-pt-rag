# Roadmap

**Status:** Draft v0.1 · Durations assume 1 backend engineer + 1 part-time clinical
curator (PT), with frontend work starting in Phase 2.

Sequencing rule: **corpus and eval before generation, generation before UI, UI
before pilot.** Each phase has objective exit criteria — no phase starts because
time elapsed.

---

## Phase 0 — Foundations & evidence base (2 weeks)

| Work | Output |
| --- | --- |
| Repo scaffold, settings, health endpoint, DB schema + migrations | `apps/api` runs locally on SQLite |
| Corpus manifest for 8–12 sources with license/permitted-use review | `corpus/manifests/sources.yaml` |
| Ingest 3 documents end-to-end (parse → sections → chunks → tags → local embeddings) | Ingestion CLI + chunk stats report |
| `POST /v1/retrieve` retrieval-only mode | Ranked passages with metadata |
| Answer schema + contract tests with a fake provider | Golden-file tests pass |
| Golden set v0 (40 items, 6 strata) with the PT curator | `eval_cases` seeded |

**Exit:** recall@10 measured on 20 seed queries; manifest reviewed by the clinical
lead; chunk samples read by the curator; contract tests green.

---

## Phase 1 — Trustworthy retrieval & grounded answers (3 weeks)

| Work | Output |
| --- | --- |
| Hybrid retrieval (BM25 + dense + RRF) + cross-encoder rerank + parent expansion | Fusion + rerank modules, config-driven |
| Query understanding (intent, acronym/synonym normalization, entity extraction, filters) | Unit tests on 60 query phrasings |
| Grounded generation with schema enforcement + numeric guard | Real provider wired behind the adapter |
| Grounding verifier + confidence derivation | Claims stripped when unsupported |
| Abstention / conflict / degraded-mode policies | Refusal contract implemented |
| Red-flag + scope guardrails | Safety classifier + rule list |
| Outcome-measure cards (10 measures) | `/v1/outcomes` + reviewed YAML |
| Eval harness + CI gates | Nightly full eval report |

**Exit (all must hold):** recall@10 ≥ 0.85 · citation precision ≥ 0.95 ·
groundedness ≥ 0.90 · 0 red-flag failures · schema validity ≥ 99.5% ·
abstention precision/recall ≥ 0.90.

---

## Phase 2 — Clinical UI & feedback loop (3 weeks)

| Work | Output |
| --- | --- |
| Ask view with structured patient-context builder (dropdowns only) | No free-text PHI field exists |
| Streaming answer view: claims inline with `[c1]`, evidence badges, conflict block, confidence | SSE wired to UI |
| Source drawer: exact section/page, quote highlight, "open original" | Auditor-friendly |
| Retrieval-only toggle + degraded banner | Kill switch visible |
| Feedback capture with error taxonomy codes | Writes to `feedback` |
| Curator console: source list, parse quality, recommendation review, publish diff | Publish requires approval |
| Audit viewer (redacted) | Admin only |
| Accessibility + keyboard pass (WCAG AA) | Axe checks green |

**Exit:** 5 PTs complete 10 scripted tasks in a usability session; SUS ≥ 70;
no high-severity findings open.

---

## Phase 3 — Validation & hardening (3–4 weeks)

- Expand golden set to 150 items; add safety near-misses and injection cases.
- Clinician review of 30 sampled answers per release; calibrate judge (κ ≥ 0.6).
- Tune thresholds per intent on validated data (not vibes).
- Load test at 5× expected concurrency; verify p95 targets and cost/query.
- Retention/redaction tests, secret handling review, dependency scan.
- Incident runbook dry run (unsafe-answer scenario).
- Site configuration: emergency contacts, local protocol ingest, retention days.

**Exit:** all gates pass on the frozen corpus; safety report shows zero missed red
flags; security checklist signed; kill switch exercised.

---

## Phase 4 — Pilot & iterate (ongoing)

- 2–4 sites, clinician onboarding (10-min "how to read an answer" training).
- Weekly review of flagged answers + abstentions → corpus-gap backlog.
- Quarterly guideline refresh, regression eval before each publish.
- Metrics review: trust survey, task time vs baseline, abstention rate trend.

**Pilot success:** ≥ 4/5 trust rating, ≥ 70% of queries answered (not abstained)
on answerable strata, zero safety incidents, cost/query within budget.

---

## What we deliberately defer

| Item | Why deferred | Revisit when |
| --- | --- | --- |
| EHR / FHIR integration | Write-back risk, integration cost | After safety case + read-only pilot |
| Knowledge graph / ontology service | Marginal gain before corpus is stable | If entity linking errors dominate |
| Fine-tuned model | Hides retrieval flaws, hurts provenance | If instruction-following plateaus |
| Multilingual corpus | Translation QA is a project itself | After English pilot |
| Patient-facing mode | Different regulatory class | Separate product decision |
| Autonomous therapy planning | Out of intended use | Probably never in this product line |

## Risks to the schedule

1. **License delays** for guideline full text → start with open-access versions;
   do not ingest anything under uncertain terms.
2. **Clinician time** for the golden set → budget explicit curator hours (≈ 4 h/week);
   without it, eval quality collapses.
3. **PDF structure variance** → schema drift in section paths; budget repair time.
4. **Provider access** (BAA / procurement) → local model path is the fallback and
   must be tested in Phase 1, not Phase 4.