# Product API

The sole backend is `backend/`. Prefix **`/api`**; JSON, ObjectId resource IDs and UTC timestamps. The previous `/api/v1` account/workspace API has been removed; it is not a compatibility route.

Browser auth uses protected cookies. GET `/auth/session` returns `{user,workspace,csrfToken}` with null identity when anonymous; browser mutations send exact `Origin` and `X-CSRF-Token`. Bearer JWT authentication remains available for API clients. Do not store browser tokens/passwords in local storage. Registration signs in directly. Address verification uses a separate mail proof and preserves the current session.

| Method           | Path                                                                       | Purpose                                                                |
| ---------------- | -------------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| GET              | `/auth/session`, `/auth/me`                                                | Session context / authenticated profile                                |
| POST             | `/auth/register`                                                           | `{name,email,password,passwordConfirmation,phone?,preferredLanguage?}` |
| POST             | `/auth/login`, `/auth/logout`                                              | Sign in / revoke browser access                                        |
| POST             | `/auth/forgot-password`                                                    | Generic recovery response for `{email}`                                |
| POST             | `/auth/verify-reset-token`                                                 | Check `{token}`                                                        |
| POST             | `/auth/reset-password`                                                     | `{token,password,passwordConfirmation}`                                |
| GET              | `/onboarding/status`                                                       | Saved onboarding progress                                              |
| PUT              | `/onboarding/business`                                                     | Save `{name,type}` business information                                |
| PUT              | `/onboarding/setup`                                                        | Save `{hasMultipleBranches,primaryBranchName?}`                        |
| POST             | `/onboarding/complete`                                                     | Complete setup                                                         |
| GET/PUT          | `/business`                                                                | Read/edit owner business profile                                       |
| GET              | `/branches/summary`, `/branches`, `/branches/:id`, `/branches/:id/history` | Branch reads and survey history                                        |
| POST             | `/branches`, `/branches/:id/archive`                                       | Create/archive branch                                                  |
| PUT              | `/branches/:id`                                                            | Update branch                                                          |
| GET              | `/survey-templates`                                                        | Available survey templates                                             |
| GET/POST         | `/surveys`                                                                 | List/create survey                                                     |
| GET/PATCH/DELETE | `/surveys/:id`                                                             | Read/edit/delete survey                                                |
| GET              | `/surveys/summary`, `/surveys/export`                                      | Survey management summary/CSV                                          |
| PATCH            | `/surveys/:id/status`                                                      | Change status                                                          |
| POST             | `/surveys/:id/duplicate`, `/surveys/:id/publish`                           | Duplicate / publish validated survey state                             |
| POST             | `/surveys/:id/questions`                                                   | Add a validated survey question                                        |
| PUT              | `/surveys/:id/questions/reorder`                                           | Reorder questions                                                      |
| PATCH/DELETE     | `/surveys/:id/questions/:questionId`                                       | Edit/delete question                                                   |
| POST             | `/surveys/:id/questions/:questionId/duplicate`                             | Duplicate question                                                     |
| GET              | `/surveys/:id/share`                                                       | Public link and eligible branch links for an owned live survey         |
| GET              | `/surveys/:id/qr`                                                          | PNG attachment for an owned live survey                                |
| GET              | `/health/live`, `/health/ready`                                            | Process / database readiness                                           |

Request validation and business errors follow the backend route/service contracts in `backend/src`. Business/branch/survey resources are scoped through the authenticated owner's business. Role checks are present; a team membership management product is not implemented. Browser adapters translate backend fields into the existing screen model. Public DTO declarations/constants live in `packages/shared-types`.

Publishing persists survey status. The connected public form collects responses through the versioned submission contract below. Survey management CSV is separate from feedback export. [AI integration APIs](ai.md) exist under `/api/ai`, with authenticated FastAPI transport and independent capability/quality gates. The connected owner assistant uses the retrieval contract below.

Share metadata returns `{data:{survey:{id,name},link,branches:[{id,name,slug,link}]}}`.
Links use the configured app origin and the `/#/public-survey` route. Branch links require
an active assigned branch with a stored slug. QR downloads accept optional `branchId` and
`format=png` and return a 512-pixel PNG attachment. Both routes return 404 for foreign
surveys and 409 if the survey is unavailable for sharing. A branch that cannot receive
its own link returns 404 on the QR endpoint. Both results use `Cache-Control: no-store`.
Previously shared links still use the survey's current public availability state.

Reset links are single-use and bound to the original owner, email and credential version. A password change or global sign-out invalidates outstanding links. Links issued before owner binding require a fresh recovery request. Development file mail writes private `{text}` messages directly to root `.local/mail` without a worker. SMTP requires explicit configuration and testing. Old UUID account/workspace data is not automatically migrated into the ObjectId backend. Read [backend operations](../development/backend.md) before choosing a database.

## Signup email verification

POST `/auth/resend-verification` accepts `{email}`. With mail configured, it
returns a generic 202 for requests that pass validation and IP rate limiting.
A verified or unknown address receives the same response. Per-owner cooldown
is ten minutes. An unconfigured delivery service returns 503
`MAIL_UNAVAILABLE`. Registration requests a proof when mail is configured and
still completes sign-in if sending fails.

POST `/auth/verify-email` accepts `{token}` and returns
`{data:{emailVerified:true}}`. The hashed proof expires after 24 hours and
verifies only the address it was issued for. Invalid, expired, or already used
tokens return 400 `INVALID_TOKEN`. Verification creates no session. A browser
needs the same Origin and CSRF controls as other public account mutations.

## Settings and security

All `/settings` endpoints require the same owner-scoped cookie or explicit Bearer session. Browser writes, including raw avatar uploads, require the exact Origin and CSRF token. New access tokens require a persisted, unexpired `sid` plus the owner's current `tokenVersion`; pre-session tokens must sign in again. Onboarding retains the originating session, so refreshed tokens cannot bypass device revocation. Logout/global sign-out and password recovery revoke all devices. Password change keeps the calling device by returning a replacement token/cookie and revoking other devices.

| Method         | Path                                       | Body / result                                                                                                 |
| -------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------- |
| GET/PATCH      | `/settings/account`                        | `{name?,phone?,country?,jobTitle?}`; country is a two-letter code                                             |
| GET/PUT/DELETE | `/settings/avatar`                         | PUT raw PNG/JPEG, at most 2 MB; owner-only, no shared caching                                                 |
| GET/PUT        | `/settings/language`                       | `{displayLanguage?,region?,timeZone?,dateFormat?,timeFormat?}`; GET includes display-language options         |
| GET/PUT        | `/settings/notifications`                  | Partial `{channels,email,inApp}` preferences; no notification delivery worker is implemented                  |
| GET            | `/settings/security`                       | Email, verification state, password-change date, 2FA and active-device count                                  |
| POST           | `/settings/security/password`              | `{currentPassword,newPassword,confirmPassword}`; new password 12–64 characters with letter, number and symbol |
| POST           | `/settings/security/2fa/setup`             | Returns enrollment secret/URI/QR SVG; no factor enabled yet                                                   |
| POST           | `/settings/security/2fa/enable`            | `{code}`; returns ten recovery codes once                                                                     |
| POST           | `/settings/security/2fa/disable`           | `{password,code}`; code is an authenticator or recovery code                                                  |
| GET            | `/settings/security/sessions`              | Active, unexpired devices and `isCurrent`                                                                     |
| DELETE         | `/settings/security/sessions/:sessionId`   | Revoke another owned device                                                                                   |
| POST           | `/settings/security/sessions/sign-out-all` | Revoke all devices, including caller                                                                          |
| POST           | `/settings/security/email`                 | `{newEmail,currentPassword}`; mail a one-use 24-hour confirmation link                                        |
| GET/DELETE     | `/settings/security/email/pending`         | Read/cancel pending change                                                                                    |
| POST           | `/auth/login/2fa`                          | `{twoFactorToken,code}`; sets session cookie only after successful factor                                     |
| POST           | `/auth/confirm-email`                      | `{token}`; atomically consumes link, changes email and revokes previous credentials                           |
| GET            | `/public/surveys/:shortCode?branch=slug`   | Anonymous read of public survey state/questions; drafts/foreign branches are hidden                           |

When 2FA is enabled, password login returns `{data:{requiresTwoFactor:true,twoFactorToken}}` without an access cookie. The five-minute challenge is bound to the credential version and cannot authenticate protected routes. TOTP follows RFC 6238 (SHA-1, six digits, 30 seconds, one-step skew); each accepted step/recovery code is consumed atomically. Recovery/sign-out invalidate pending login challenges. Keep recovery codes private.

Email links use `APP_ORIGIN/#/confirm-email?token=...`; the browser removes the token from the address and requires an explicit confirmation click. Changing sign-in email verifies only the new address, not arbitrary signup addresses. Connected settings persist preferences. Live notification delivery remains unavailable. Public reads return a form revision for the submission contract below.

## Anonymous customer response submission

`GET /api/public/surveys/:shortCode?branch=slug` returns the existing availability state and, when open, a root `data.formVersion` (64 lowercase hexadecimal characters) plus questions. Preserve that version with the loaded form. Drafts and foreign branches remain hidden; paused/closed/archived forms cannot accept new submissions.

`POST /api/public/surveys/:shortCode/responses` is anonymous, rate-limited and JSON. Browser clients first GET `/api/auth/session` (anonymous identity is valid) to obtain the CSRF cookie/token, then send exact `Origin` and `X-CSRF-Token` with the POST. This does not require account registration. Send:

```json
{
  "formVersion": "<64-character version from GET>",
  "submissionId": "<8-64-character id generated once for this form>",
  "branch": "branch-slug",
  "language": "en",
  "answers": [
    { "questionId": "<ObjectId>", "value": "Written feedback" },
    { "questionId": "<ObjectId>", "value": 4 },
    { "questionId": "<ObjectId>", "value": true },
    { "questionId": "<ObjectId>", "optionIds": ["<option ObjectId>"] }
  ]
}
```

`value` is a string for short/long text, an integer from 1 through the configured star maximum for rating, or a boolean for yes/no. Choice/dropdown answers use optionIds belonging to that question; only allowMultiple choice questions accept several options. Required, unknown, duplicate, invalid-type, option and length checks are enforced by the server. At most 50 answer entries and 10,000 written characters are accepted. Branch may be omitted only when one active branch can be resolved. `language` is optional en/ar. Stored text language uses a character heuristic. Optional respondent `{name,email}` is stored only for non-anonymous forms.

The public form forwards the `qr` parameter from a generated QR link as an optional
`qrToken` (64 lowercase hexadecimal characters). The server verifies the signature
against the survey and branch before storing `channel=qr_code`. Other submissions
are attributed to `short_link`, including older clients that send only `channel`.
Attribution covers submitted responses from an issued link. Opening or scanning a
QR code does not increment a counter.

A new response returns201; repeating the same survey/submissionId returns200 with the original thank-you message and no new row. Generate a fresh ID for a new form; never reuse one for a different customer submission. Invalid shape/version format returns400, unknown/draft form404, and stale formVersion or closed/unavailable form409. On stale409, reload and show the refreshed form; never silently reinterpret an answer against edited questions.

The server retains the version and complete customer-visible form snapshot, including the resolved branch identity, with each response. Reassigning the only branch invalidates an earlier unqualified form; feedback is never silently moved to the new branch. An existing Business write lock and explicit MongoDB transactions coordinate acceptance with survey/question edits, pause/close/delete and branch changes. Whichever operation commits first determines acceptance; a rejected attempt rolls back its response/counter writes. Old snapshots remain intact after later edits.

CustomerResponse/Counter indexes are additive through the normal database setup. Written feedback starts as `analysis.status=pending`; rating/choice-only feedback is `skipped`. A serial Node worker now drains pending responses and stores source-validated aspect results, with renewable leases and per-claim fencing for recovery. Existing protected `/api/ai` operations remain transient. Connected feedback displays stored status and provenance. Aggregate sentiment and aspects require accepted analysis.

## Stored feedback and analysis

All `/feedbacks` routes require a current authenticated owner business. Foreign feedback IDs return404. Browser retry writes require the same exact Origin/CSRF protection as other product writes.

| Method | Path                            | Result                                                                       |
| ------ | ------------------------------- | ---------------------------------------------------------------------------- |
| GET    | `/feedbacks`                    | Stored-response list, pagination and `hasAnyResponses`                       |
| GET    | `/feedbacks/filters`            | Available branches, surveys, languages and aspect categories                 |
| GET    | `/feedbacks/export`             | Formula-safe UTF-8 CSV, at most 5,000 matching responses                     |
| GET    | `/feedbacks/:id`                | Original stored text/question, respondent display and previous/next IDs      |
| GET    | `/feedbacks/:id/analysis`       | Pollable stored status, sentiment, aspect quotes and safe quality provenance |
| POST   | `/feedbacks/:id/analysis/retry` | 202 with pending status; only failed/partial written responses, otherwise409 |

List items include safe `qualityStatus` and `qualityAccepted` for stored analysis. CSV includes analysis quality.

List/export filters: `range=7d|30d|90d|all` (default30d), `from`/`to` as UTC calendar days inclusive, `sentiment`, `language`, `aspect`, `branchId`, `surveyId`, literal `search` (text or feedback number), `sort=newest|oldest`. List adds `page` (default1) and `limit` (default8, maximum50). Detail navigation follows newest-first order across the business, independently of list filters.

Analysis states are pending, processing, completed, partial, failed and skipped. Sentiment stays null when there is insufficient accepted aspect evidence; mixed requires positive and negative accepted mentions. Aspect scores are signed, uncalibrated polarity confidence, not satisfaction ratings. Highlights quote customer text. Summaries are unavailable in this worker. Baseline results retain `qualityStatus=baseline` and `qualityAccepted=false`; no assessed quality is inferred from successful processing. The worker uses the same strict envelope, source-span and quality-consistency validation as `/api/ai`, and does not retry an unavailable service automatically. Owners can retry after configuration/service recovery.

## Connected owner assistant

GET `/ai/assistant/context` accepts optional `branchId`, `from`, `to` (UTC days,
inclusive end). Returns `{data:{branches,metrics}}`. POST `/ai/assistant/answers`
accepts `{question,locale,branchId?,from?,to?,previousQuestion?}` and returns
`{data:{status,items,metrics,coverage,provenance}}`. Locale is `en|ar`; questions
are bounded to 1,000 Unicode code points. Unknown fields/types, impossible or
reversed dates and foreign branches are rejected. Both endpoints require the
current owner/business and active session; POST uses normal Origin/CSRF and owner
rate limits. Client-supplied evidence texts, IDs or business identity are not
accepted by this retrieval API.

Each item contains source-bound `text` and
`citations:[{id,quote,responseId,number}]`. Quoted source retains its language.
No matching textual evidence returns `status=insufficient_evidence` and empty
items without inference. Node revalidates current owned sources before returning
citations; the browser can open `#/feedback-details?id=<responseId>`.

Metrics contain `totalResponses`, `writtenResponses`, `analysisStatuses`,
`sentiments`, `negativeAspects:[{name,count}]`. Scope metrics cover all matching
responses independently of retrieved evidence. Sentiment/aspect counts exclude
unaccepted analysis; lifecycle counts and accepted/baseline/unaccepted totals
remain explicit. Coverage declares `{candidateLimit:500,candidatesScanned,
evidenceCount,sampled:true}`; at most ten 2,000-code-point excerpts are sent to
the private answers operation. Provenance is null when no inference was used,
otherwise the unchanged AI quality metadata. See
[assistant configuration, privacy and limits](../development/groq-assistant.md).

## Analytics and reports

Owner-only analytics routes include GET `/overview/*`, `/sentiment/*`, `/analytics/*`,
`/trends`, `/topics/*`, and `/branch-comparison`. Date filters use UTC calendar days
and an inclusive end date. The overview daily series accepts at most 366 days.
Volume counts persisted responses. Aggregate sentiment and aspects require accepted
analysis provenance. Completion rate, forecasting, anomaly assessment, and risk
assessment remain unavailable. Aspect averages use signed polarity confidence.

All report routes require the current business owner and return `Cache-Control: no-store`.

| Method | Path                | Result                                                                                              |
| ------ | ------------------- | --------------------------------------------------------------------------------------------------- |
| GET    | `/reports`          | Owned reports and pagination. `page` starts at 1 and `limit` defaults to 100 with a maximum of 100. |
| GET    | `/reports/:id`      | Owned report with citations and quality metadata. Unknown or foreign IDs return 404.                |
| POST   | `/reports`          | Generate and save a report. Returns 201 with `{report}`.                                            |
| POST   | `/reports/generate` | Generate a transient per-survey report for a required date range.                                   |

Saved generation accepts optional `locale` (`en` or `ar`), `reportName`, and `objective`.
Supply both `from` and `to` as UTC dates or omit both. A one-day range is valid.
A request that exceeds 100 surveys, 100 written responses, or ten AI batches is
rejected before inference. AI results are validated against the requested source text.
`qualityStatus` is `accepted`, `baseline`, or null for a legacy report without provenance.
