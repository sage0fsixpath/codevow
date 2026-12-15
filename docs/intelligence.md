# Intelligence: deterministic analysis and optional AI

Codevow separates four kinds of statement, and the UI, report and API keep them apart:

| Kind | Where it comes from | Example |
|---|---|---|
| Verified observation | executing the SDKs | 1.0.0 raised `ValidationError[payment_id:string_type]` on 118 cases |
| Deterministic conclusion | fixed rules over observations and contracts | confirmed regression; `$.payment_id` widened and exercised |
| AI hypothesis | a language model, optional | "the 1.0.0 model types payment_id as str" |
| Suggested remediation | a language model, optional | "coerce integer ids to strings" |

## Deterministic analysis (every run, no model)
Stored under `results.intelligence.analysis` and shown in the report and the web app.
- **Contract changes**: every difference between the baseline and candidate response schema
  (type widened or narrowed, nullable added, enum values added or removed, required to optional,
  properties added or removed, bounds relaxed or tightened, unknown fields allowed), with the risk
  each carries for clients.
- **Coverage of changes**: each risky change is marked exercised only if a generated response that
  the baseline did not allow leaves the baseline exactly there. Unexercised risky changes are listed,
  because a clean run says nothing about them.
- **Triggers**: for each failure, the paths where its reduced response leaves the baseline contract.
  None means the baseline already allowed the response, so the contract change is not the cause.
- **Groups**: a failure whose signature combines other findings' signatures (for example
  `payment_id + status`) is linked to them.
- **Priority (experimental)**: `severity_weight x (1 + log10(affected_cases)) x 1.5 if reproducible x 0.5 if combined`.
  An ordering aid only; not a probability and not business impact.

## Optional AI explanations
```powershell
codevow explain RUN_DIR --dry-run                      # print exactly what would be sent
codevow explain RUN_DIR --model llama3.1               # Ollama on localhost:11434
codevow explain RUN_DIR --provider openai --base-url http://localhost:8080 --model qwen2.5   # llama.cpp, vLLM, ...
codevow explain RUN_DIR --audience manager             # plain-language summary
```
- **Local first.** Only localhost servers unless `--allow-remote`; remote servers must use HTTPS.
  An API key for OpenAI-compatible servers comes from `CODEVOW_LLM_API_KEY`.
- **What is sent.** The run's operation and versions, contract changes, related findings, and per
  finding: id, classification, signature, cause, case count, the reduced response (if under 1.5 KB),
  the triggering paths, and a redacted, path-free error message. Never SDK or adapter code, file
  paths, or the generated case set. `--dry-run` shows it.
- **Prompt injection.** Evidence is fenced as untrusted data and the model is told not to follow
  instructions in it. More importantly, nothing the model says is executed or can change a verdict.
- **Validation.** The answer must be one JSON object. Findings with unknown ids are dropped, text is
  stripped of control characters and capped, confidence defaults to low, and suggested example
  responses are checked against the candidate contract (`valid_under_candidate`).
- **Storage.** Saved as `results.intelligence.ai` with a fixed label, and shown in the report and
  web app inside a separate "AI-generated hypotheses, not verified" block. A malformed answer
  saves nothing.

Status: tested against a local fake model server (both protocols, hostile and malformed answers).
Not yet evaluated with real models; answer quality depends entirely on the model you run.

## History insights (web app)
`/organizations/{org}/insights`: recurring findings, open versus resolved, median days from first
upload with a finding to the first later upload without it, findings per SDK version, flaky rate.
Computed from uploaded runs only.
