# Clinical safety, privacy & regulatory posture

**Status:** Draft v0.2 · Must be reviewed by the clinical lead and legal/compliance
before any pilot. · Positioned as a **junior colleague** that drafts and suggests
but always refers to the senior PT for final judgement and input.

---

## 1. Intended use

>A **Stroke Rehabilitation Assistant** — a junior colleague that can read guidelines,
> compute phase and risk flags, draft plans, and answer focused questions about an
> open patient case, but always refers to a senior PT (the human clinician) for
> the final judgement and input. It retrieves and summarizes published
> stroke-rehabilitation evidence and institution-approved protocols, with citations,
> to support — not replace — clinical reasoning.

**Intended users:** licensed PTs and PTAs under PT supervision; PT students under
supervision; clinical educators. The assistant is used under senior PT oversight.

**Intended setting:** inpatient rehab, outpatient neuro rehab, home health.

### 1.1 Not intended for

- Diagnosis, triage, or emergency decision-making.
- Medication, dosing, or ordering of any therapy.
- Use by patients, families, or unlicensed staff.
- Any use where a single wrong answer could cause immediate harm without a
  clinician in the loop.
- Replacement of institutional policy, medical direction, or state practice acts.

The tool **informs**; the clinician **decides** and documents.

---

## 2. Why this matters more here than in a generic chatbot

Stroke rehab questions look deceptively simple but have sharp edges:

| Question type | Failure mode if unmanaged | Assistant role |
| --- | --- | --- |
| "Can I mobilize this patient today?" | Answer ignores post-tPA/post-thrombectomy window, BP limits, or instability → harm | Assistant flags; senior PT decides |
| "What's the dose of CIMT?" | Model invents a protocol from a different population (pediatric, chronic) → wrong dose | Assistant suggests evidence; PT decides dose |
| "What's the MCID for the Berg?" | Confabulated number presented with confidence → wrong interpretation of progress | Assistant cites source; PT interprets |
| "Should we start FES?" | Model drifts from evidence summary into an individualized order → scope violation | Assistant surfaces evidence; PT decides |
| "Is this a new stroke?" | Model gives reassurance → delayed emergency care | Assistant flags; senior PT evaluates |

The design therefore assumes **the model will sometimes be wrong** and builds
containment around it rather than trusting it.

---

## 3. Safety controls (layered)

### 3.1 Corpus-level

- Only curated, licensed, versioned sources enter the index.
- Superseded guidelines are demoted (retrievable for history, ranked below the
  current version, and flagged `superseded`).
- Local protocols are authoritative for local questions and are tagged as such.
- No crowd-sourced or unreviewed content in v1.

### 3.2 Retrieval-level

- Metadata filters prevent population mismatches (pediatric excluded by default;
  phase mismatch penalized).
- If the top reranked score is below threshold, the pipeline returns
  `insufficient_evidence` **before generation** rather than letting the model
  "be helpful".
- Conflicting evidence is not averaged away: retrievals from multiple
  organizations with divergent recommendations trigger a conflict-aware answer.

### 3.3 Generation-level

- Answer schema (see [architecture.md](architecture.md)) with mandatory citation
  IDs, evidence grade, and confidence state.
- System prompt forbids: diagnosis, prescribing, individualized orders, emergency
  triage, fabricated citations, and numeric facts absent from context.
- Numeric guard: MCID/MDC/dose numbers must appear verbatim in a cited passage or
  they are rejected.

### 3.4 Post-generation verification

- **Claim-level grounding check:** each sentence with a citation must be entailed
  by the cited span (NLI model or judge call); unsupported claims are removed and
  the answer is downgraded to `low` confidence.
- **Citation existence check:** every cited `source_id` was in the retrieved set
  and exists in the corpus version used.
- **Contradiction check:** answer must not contradict a cited recommendation's
  class/level or the local protocol in scope.

### 3.5 Guardrails

- **Red-flag classifier** on the user turn. Categories: suspected new/acute
  stroke, deteriorating neuro status, chest pain/dyspnea, syncope, uncontrolled
  BP relative to local protocol, suspected fracture/fall with injury, DVT/PE
  signs, suicidal ideation. Trigger → **stop**, return escalation message with
  local emergency contact + protocol pointer; no therapy advice.
- **Scope refusals:** medication questions, imaging interpretation, "what would
  you do for my patient", prognosis-as-certainty.
- **Prompt-injection defense:** retrieved documents are data, never instructions;
  instruction-like text in a source is quoted, not executed.
- **No tool execution** from model output in v1 (no ordering, no EHR actions).

---

## 4. PHI & privacy by design

### 4.1 Rule: no identifiers, ever

The patient-context object is **typed and coarse**. The API rejects unknown or
free-text fields. There is no field for name, MRN, DOB, exact date of onset,
address, phone, or free-text notes.

```json
{
  "phase": "early_subacute",
  "days_post_stroke_band": "8-14",
  "stroke_type": "ischemic|hemorrhagic|unknown",
  "side": "left|right|bilateral",
  "impairment_domains": ["gait", "balance", "ue_motor"],
  "function": { "ambulation": "supervised_10m", "assist_level": "min_assist" },
  "comorbidities": ["hypertension"],
  "setting": "inpatient_rehab",
  "precautions": ["post_tpa_window"]
}
```

- Dropdowns only; no free text in patient context.
- The UI shows a "no identifiers" reminder and a lint that rejects
  date-like/identifier-like input if it ever becomes free-text.
- Prompts are built from **structured attributes**, not from typed notes.
- If a user types identifiers into the *question*, the redaction layer removes
  them before logging and before the provider call; the UI warns.

### 4.2 Data handling

| Data | Where | Retention |
| --- | --- | --- |
| Question text | audit store, identifier-redacted | 90 days (configurable) |
| Patient context | request-scoped only; not persisted | not stored (unless opt-in study mode) |
| Retrieved passages | audit store (IDs + scores only) | 90 days |
| Answers | audit store (hashes + answer text) | 90 days |
| Feedback | linked to answer hash, no user free text by default | 1 year |
| Raw documents | object store, encrypted | per license |

- No training on user queries or answers. Provider APIs configured for
  zero-retention / no-training where available.
- Logs are structured with a redaction filter at the logger boundary; a test
  asserts no PHI-shaped patterns survive.
- Encryption in transit (TLS 1.2+) and at rest.
- RBAC: `viewer` < `clinician` < `curator` < `admin`. Corpus publish is
  curator-only; audit export is admin-only.

### 4.3 Vendor posture

- Any cloud LLM/embedding provider requires a **BAA** for production use, even
  though the design intends no PHI. If a BAA is not obtainable, deploy with
  local models (Ollama / vLLM) in a clinic-controlled network.
- Provider adapter records which provider/model answered, for incident response.

---

## 5. Regulatory posture

- Positioned as **clinical decision support software for licensed clinicians**:
  the clinician can independently review the *basis* (citations) for each
  recommendation, and the tool does not issue a directive for a specific
  patient. Document this design intent against the FDA CDS guidance criteria
  before any external pilot.
- **Not** marketed as a medical device, not patient-facing, no autonomous
  action. If the product later provides patient-specific time-critical
  direction, a regulatory pathway decision (e.g., 510(k)) is required — this
  is explicitly out of scope for v1.
- Claims about accuracy must be traceable to the eval report; marketing copy
  must not imply diagnostic accuracy.

---

## 6. Residual risks and mitigations

| Risk | Likelihood | Impact | Mitigation | Owner |
| --- | --- | --- | --- | --- |
| Confident wrong answer | Med | High | Grounding verifier, numeric guard, abstention, visible citations | Eng + clinical |
| Outdated guideline cited | Med | High | Version registry, superseded demotion, refresh SLA per source | Curator |
| Wrong population/phase applied | Med | High | Hard metadata filters, context echo in answer, eval strata | Eng |
| Missed red flag | Low | Very high | Classifier + rule list, escalation eval set, clinician review of misses | Clinical |
| Misuse for prescribing | Low | High | Scope refusal, UI framing, audit | Product |
| PHI leaked into logs/provider | Low | Very high | Typed context, redaction, zero-retention config, BAA, log tests | Eng + compliance |
| Over-reliance / automation bias | Med | Med | "Reference only" framing, confidence display, source-first UI, training | Clinical |
| Corpus licensing violation | Low | High | License field + permitted-use enforcement, legal review | Legal |

---

## 7. Monitoring & incident response

- Dashboards: abstention rate, escalation rate, citation-precision drift, verifier
  rejection rate, p95 latency, provider error rate, feedback sentiment.
- **Kill switch:** feature flag to disable generation (retrieval-only mode) without
  redeploying.
- Incident path for a reported unsafe answer: freeze corpus version, capture
  trace, clinical review, add regression case to eval set, fix, re-run gates,
  publish new version, post-mortem.
- Any change to prompt, corpus, model or thresholds requires the regression eval
  gate to pass (see [eval-plan.md](eval-plan.md)).

---

## 8. Sign-off checklist before pilot

- [ ] Clinical lead approves intended-use statement and guardrail lists
- [ ] Legal approves source licenses and BAA/DPA with providers
- [ ] Security review: RBAC, secrets, logging redaction, retention
- [ ] Eval gates pass on the frozen corpus version
- [ ] Usability session with 5–8 PTs completed; top-5 errors triaged
- [ ] Escalation contacts and local protocol configured per site
- [ ] Kill switch and incident runbook tested
- [ ] **Assistant drafts reviewed by senior PT ≥ 95% of cases before use**