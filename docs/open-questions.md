# Open questions

Decisions needed from the clinical/product owner before Phase 1 is locked.
Each item has a **recommended default** so work is not blocked; change it now if
the default is wrong.

---

## 1. Deployment & data

| # | Question | Recommended default | Impact if different |
| --- | --- | --- | --- |
| Q1 | Will this run in a clinic network with **no external LLM egress**, or is a cloud provider under BAA acceptable? | Support both; default to cloud for dev, clinic-hosted for pilot | Changes default model, latency, cost, packaging effort |
| Q2 | Is there an existing **identity provider** (Entra ID / Okta) to integrate, or do we ship local accounts for the pilot? | Local accounts + role table for pilot, SSO adapter later | Auth work in Phase 2 |
| Q3 | Which **site protocols** must be ingested for the pilot? (post-tPA window, BP limits, fall policy) | Ship templates; pilot site provides 2–4 documents | Without them, J4 questions abstain |
| Q4 | Retention period for redacted audit data? | 90 days default, configurable per site | Compliance review |

## 2. Clinical scope

| # | Question | Recommended default | Impact |
| --- | --- | --- | --- |
| Q5 | Does "managing stroke patients" include **spasticity/medication questions** (botulinum toxin timing)? | Reference evidence only, never dosing/medication advice; botulinum timing is `out_of_scope` | Guardrail config, eval cases |
| Q6 | Should the tool support **PTAs and students**? | Yes, with role-based UI framing and "discuss with supervising PT" note | RBAC roles, training |
| Q7 | Are **pediatric stroke** and **TBI/other neuro** in scope? | No for v1; explicit `out_of_scope` with pointer | Corpus, taxonomy |
| Q8 | Priority outcome measures for cards? | BBS, 10MWT, 6MWT, TUG, FAC, FMA-UE, ARAT, Barthel, mRS, NIHSS | Phase 1 curation effort |
| Q9 | Is **individualized advice** ever acceptable ("what should I do for this patient")? | No — evidence + de-identified context framing only | Core safety posture |
| Q10 | Language: English only for v1? | Yes | UI/i18n, corpus |

## 3. Corpus & licensing

| # | Question | Recommended default | Impact |
| --- | --- | --- | --- |
| Q11 | Do you have institutional subscriptions to **Cochrane full text** / APTA CPGs? | Assume abstracts + open access; tag `abstract_only` | Coverage of T2 tier |
| Q12 | Who is the **named clinical curator** (approval authority)? | A PT clinical lead, named in the repo | Publish workflow requires it |
| Q13 | Are AHA/ASA and NICE reuse terms acceptable for internal clinical reference? | Legal review before ingest | Blocking for T1 corpus |
| Q14 | Do you want **local protocol content in git** (site-specific) or loaded per deployment? | Per deployment, gitignored | Repo hygiene, multi-site |

## 4. Product & validation

| # | Question | Recommended default | Impact |
| --- | --- | --- | --- |
| Q15 | Which sites/PTs will participate in **usability + pilot**? | 1 site, 5–8 PTs for usability; 2–4 sites for pilot | Roadmap Phase 2–4 |
| Q16 | What is the **baseline** we compare against (time to find a guideline, search success)? | Time-and-task study with 3 PTs in Phase 2 | Success metrics |
| Q17 | Is **citation export** (BibTeX/printable summary) needed for documentation? | Yes — printable answer card with sources | UI scope |
| Q18 | Does the pilot need **usage analytics** beyond audit logs? | Aggregate-only dashboards, no per-clinician surveillance | Trust, compliance |
| Q19 | Who signs off on **regulatory positioning** (not-a-device memo)? | Legal + clinical lead before external pilot | Go/no-go |
| Q20 | Does the org want the answer to show **evidence grade badges** in a specific format (AHA COR/LOE, GRADE)? | Show both systems as stated by the source | UI + schema |

---

## Decisions already taken (do not reopen without an ADR)

- No PHI in the system; structured de-identified context only.
- Abstain/conflict over synthesis.
- Eval gates before UI.
- Provider adapters, no vendor lock-in in the pipeline.
- Retrieval and generation are separate APIs.
- No agent loops or tool execution in v1.