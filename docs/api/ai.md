# AI integration API

Public prefix **`/api/ai`** belongs only to `backend/`. Python's `/api/v1/*` is private service transport. Analysis, reports, surveys and evidence answers support explicit local baseline mode; supplied local models remain quality-unaccepted. Summaries separately select Gemini/Groq/Ollama after reviewed comparison, default disabled. Qwen summaries are comparison-only. The connected assistant uses the owned retrieval API described below; these transient inference operations alone do not provide aggregate analytics or vector search.

## Gemini configuration

In the private AI service environment set `AI_GENERATION_PROVIDER=gemini`,
`AI_GEMINI_API_KEY` and `AI_GEMINI_MODEL` (a Gemini API model ID). Start or
restart the AI service. The same selectors work in Compose. Keep the existing
Node service URL and shared service token. The key belongs to Python.

| Operation          | Data sent to Gemini                                                                 | When available                                             |
| ------------------ | ----------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| Feedback analysis  | Feedback text and its request ID, including batches from the stored-feedback worker | Reviewed profile or explicit `AI_BASELINE_MODE=true`       |
| Answers            | Question and selected feedback excerpts with their request IDs                      | Experimental until its assistant profile has been reviewed |
| Reports            | Supplied feedback excerpts, locale and optional objective                           | Reviewed profile or explicit `AI_BASELINE_MODE=true`       |
| Survey suggestions | Industry, objective, question count and locale                                      | Reviewed profile or explicit `AI_BASELINE_MODE=true`       |
| Summaries          | Supplied feedback excerpts and locale                                               | Matching reviewed summary profile                          |

The single selector defaults all five operations to Gemini. Explicit
`AI_ASSISTANT_PROVIDER` and `AI_SUMMARY_PROVIDER` take precedence, including
`disabled`. Clear old overrides to inherit the selector. Unset or `qwen`
preserves legacy routing with local DeBERTa analysis. In Gemini mode the feedback
worker sends the text it is analyzing to Google. Gemini returns verbatim aspect terms,
polarity labels and two self-reported confidence estimates. Python checks the quoted
terms against each original review, resolves repeated occurrences and Unicode offsets,
and applies `AI_SENTIMENT_THRESHOLD` to both estimates. The service derives mixed
sentiment from accepted positive and negative mentions within that review. With no
accepted mentions it returns `insufficient_evidence`. The confidence values are
uncalibrated. `AI_ANALYSIS_OUTPUT_TOKENS` bounds the analysis response (default 8192).
Provider requests use a fixed Google HTTPS endpoint. Quota, timeouts and invalid
output return errors without resending feedback to another provider. Reports
and survey suggestions use `AI_MAX_OUTPUT_TOKENS`; answers and summaries use
their respective output limits. Approved analysis, report and survey profiles use
`acceptance.json.generation_profiles[profile]` with matching `profile`,
`passed: true` and `reviewed: true` from independent assessment.

## Authentication and inputs

`AI_ASSISTANT_PROVIDER=groq` independently routes `answers` to Groq. Default
`disabled` preserves the existing local answers behavior. Explicit Groq selection
returns baseline provenance until a matching independently reviewed assistant
profile exists; neither local/global baseline mode nor summary acceptance can
enable/accept it. The extractive request/result and source validators remain
unchanged. See [configuration and limits](../development/groq-assistant.md).

Reuse owner cookies or explicit Bearer sessions, including persisted-device/token-version checks. Cookie POSTs require exact `Origin` and `X-CSRF-Token` from `/api/auth/session`. Require owner role and the current owned business (409 if absent). No email-verification gate or caller-selected business/owner/model path is introduced. Evidence IDs are local to the supplied request, not permissions to stored records. Results are transient.

| Method | Suffix                | Body                                           |
| ------ | --------------------- | ---------------------------------------------- |
| GET    | `/capabilities`       | none                                           |
| POST   | `/analyze`            | `{texts:[{id,text}]}`                          |
| POST   | `/summaries`          | `{texts:[{id,text}],locale}`                   |
| POST   | `/reports`            | `{texts:[{id,text}],locale,objective?:string}` |
| POST   | `/survey-suggestions` | `{industry,objective,locale,count?:5}`         |
| POST   | `/answers`            | `{texts:[{id,text}],locale,question}`          |

Locale: `ar` or `en`. Count: integer 5-10, defaults to 5. Lists: 1-10 texts. Text: 1-2,000 Unicode code points. Industry/objective/question: 1-1,000 characters. IDs: unique `[A-Za-z0-9_-]`, 1-64 characters. Unknown fields, duplicate IDs and blank strings are rejected. JSON limit: **64 KiB of UTF-8 including metadata/escaping**. Character-valid inputs can still exceed the byte limit. Excess model tokens are rejected without truncating evidence.

Limits: 30 POSTs per 15 minutes per authenticated owner across operations; 120 capability reads per owner. Python allows one local operation, one external summary, and one Gemini non-summary generation at a time. Groq assistant calls have a separate single-operation limit. Default deadlines: Python 180s, Node 190s, Vite/nginx 200s; adjust together.

## Results

Node wraps success in `{data: ...}`. Capabilities contain `schema_version:"1"` and an exact operation map. Entries contain `ready`, `reason`, safe model aliases and an acceptance `profile` (SHA-256). Reasons: `service_not_configured`, `package_unavailable`, `inference_dependencies_missing`, `unverified_input_format`, `unassessed`. Accepted entries have null reason. Unconfigured Node transport returns empty aliases and zero profiles. Process liveness is not acceptance.

Entries also contain `quality_status:"accepted"|"baseline"|"unavailable"`,
`quality_accepted` and `warnings`. `AI_BASELINE_MODE=true` enables model- and
dependency-valid operations without assessment acceptance: ready=true, reason=null,
quality_status=baseline, quality_accepted=false, with `experimental_baseline` and
`quality_not_accepted` warnings. Missing/unverified/tampered packages stay blocked.
Baseline is server configuration. It also permits experimental Gemini feedback analysis, reports and survey suggestions when that provider is selected.
It cannot enable production summaries. `AI_SUMMARY_PROVIDER` selects only the
summary operation; missing credentials/model yields `service_not_configured`,
and a missing/mismatched reviewed profile yields `unassessed`. Accepted provider
summaries use `extractive-v1` and a safe provider/model alias; actual configured
model IDs and comparison token usage stay in private evaluation artifacts.
See [setup, comparison and promotion](../development/summary-providers.md).

Inference data contains `schema_version`, `operation`, `request_id`, `provenance`, `result`. Provenance includes aliases, acceptance profile, prompt/method versions and `scores:"uncalibrated"`, never local paths/secrets.

Provenance repeats the quality status/acceptance/warnings on every successful
result. Node rejects contradictory flags. Baseline compact prompts are versioned
as `baseline-extractive-v2`; strict-mode assessment keeps `extractive-v1`.
Liveness returns analysis_available=null, baseline_enabled and capabilities_url;
it does not hash/load models or compute readiness.

- Analysis: `{items:[{id,sentiment,reason,method:"aspect_derived",coverage:"partial_aspects",mentions,contributing_ids,excluded_count}]}`. Mentions contain `{id,text,start,end,sentiment,score,extraction_score,accepted}`. Mention sentiment is positive/negative/neutral. Overall sentiment adds mixed or null.
- Summaries: `{items:[{text,citations:[{id,quote}]}]}`.
- Reports: `{strengths:[claim],problems:[claim],suggested_actions:[{suggestion,citations}]}`.
- Answers: `{status:"answered"|"insufficient_evidence",items:[claim]}`; abstention has no items.
- Survey suggestions: `{questions:[{text,type:"text"|"rating"}]}`; normalized labels must be distinct. Nothing is published/imported automatically.

Offsets are end-exclusive Unicode code-point positions in the original text. JavaScript consumers use `[...text].slice(start,end).join('')` for emoji safety. Mixed requires accepted positive and negative mentions within the **same review**. Neutral is not uncertainty: no accepted mentions yields null and `insufficient_evidence`. The default 0.7 extraction/polarity threshold is operational, not calibration. Coverage includes only found aspects; no fourth-class softmax or calibrated overall confidence is returned.

Claims are extractive: factual `text` must be part of its cited verbatim quote, which must occur in this request's evidence. Quotes preserve source language; locale governs generated questions/recommendation prose. Quotes are not translated in this version. Recommendations are labelled qualitative suggestions, not numerical forecasts/established causes. Reports are drafts over supplied text, not stored business analytics. Answers do not perform vector retrieval.

## Errors and contracts

AI transport errors: `{message,error:{code,message},request_id}` plus `X-Request-ID`. Input validation preserves `{message,errors:[{field,message}]}` (400). Existing auth/CSRF/body-parser errors retain their shapes. Node validates upstream schemas, source spans, mixed derivation, evidence membership and exact quotations before returning success. Upstream bodies and model exceptions are never relayed.

| Status    | Meaning                                                                               |
| --------- | ------------------------------------------------------------------------------------- |
| 400       | Invalid request fields                                                                |
| 401 / 403 | Invalid/revoked session / role or CSRF                                                |
| 409       | No current owned business                                                             |
| 413       | Byte or token bound exceeded                                                          |
| 429       | Owner rate limit or model busy                                                        |
| 502       | Invalid/redirected upstream or rejected model output                                  |
| 503       | Missing configuration, dependency/model, unaccepted capability or storage unavailable |
| 504       | Deadline exceeded                                                                     |

Cancellation aborts transport and retires the owned inference worker. No automatic costly retry or canned successful fallback exists. Internal service calls require private `X-AI-Service-Token`; browsers use Node, not that token.

The [internal OpenAPI](ai-openapi.json) defines exact request/result schemas. Node uses generated `backend/src/integrations/ai-service/contracts.json`; export with `uv run --directory apps/ai-service python -m scripts.export_contracts` and format JSON with Prettier. Public DTOs live in `packages/shared-types`.

See [setup/replacement](../../apps/ai-service/README.md) and [actual validation](../development/local-ai-validation.md).
