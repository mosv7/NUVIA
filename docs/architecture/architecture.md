# Current architecture

`backend/` is the single public Node/Express/Mongoose API. `apps/api/` has been removed. `apps/web/` is the React/Vite browser client, `packages/shared-types/` contains public contracts only, and `apps/ai-service/` is an optional internal FastAPI model service.

## Runtime ownership

- `backend/app.js` composes Express routes; `backend/server.js` loads root development configuration and starts the database/server. Backend sources are CommonJS `.js`.
- `backend/src/routes`, `controllers`, `services`, `middlewares` and `validations` own public request handling, business behavior and authorization. `backend/src/models` owns Mongoose models.
- Web `app/router` and providers own access and session state. `features/*` owns screens/adapters, with reusable controls/layout/hooks/styles shared by the existing design system.
- Browser requests use same-origin `/api` through Vite/nginx. Cookie sessions require exact Origin and CSRF for mutations; bearer authentication remains for API clients. Credentials never belong in browser storage.
- Registration signs in directly. Verification/resend is unavailable. Password reset uses single-use tokens and development file mail or explicitly configured SMTP; there is no separate mail worker.
- Survey management and public collection use the Node API. Customer submissions are versioned. Owners can browse stored responses and access business-scoped analytics and reports.
- Node `/api/ai` authorizes the current owner/business and calls authenticated FastAPI `/api/v1` operations. Python owns inference and provider adapters, with no MongoDB access or public browser path. A supervised serial child reuses models and enforces timeout/cancellation. Capability contracts are independent of model aliases. Default strict mode gates readiness on assessment; explicit owner-authorized baseline mode enables configured local operations with baseline warnings and quality_accepted=false. Package/hash/dependency/input-format and output/source validation remain mandatory. Connected reports, stored feedback analysis, and the owner assistant reuse this validated transport. See [AI contract](../api/ai.md) and [measured validation](../development/local-ai-validation.md).

## Configuration and data

Summary generation has operation-specific routing inside Python:
`AI_SUMMARY_PROVIDER=disabled|gemini|groq|ollama`. The default is disabled and a
reviewed provider/model profile is required regardless of baseline mode. Qwen
summaries are comparison-only. Gemini handles `/analyze` when the service uses
`AI_GENERATION_PROVIDER=gemini`. The local configuration uses DeBERTa. See
[summary providers](../development/summary-providers.md).

Process environment overrides root `.env` during development; production reads process environment. Require a private MongoDB URI, explicit database selection and a strong `JWT_SECRET`. Legacy private credential files from the removed API are not loaded automatically. Startup/operations must not silently switch databases.

The backend uses ObjectId models for business owners, businesses, branches, surveys, questions, options and password resets. The removed API's UUID account/workspace collections are **not migrated or automatically compatible**. No records, IDs or databases should be deleted as part of this switch. See [models](mongodb-models.md).

`pnpm dev` owns web/backend only. Root scripts own additive index setup and read-only connectivity checks. Compose owns a separate local replica-set volume, never an Atlas import. Root `.local/` remains ignored private runtime space. See [API](../api/README.md), [backend operations](../development/backend.md) and [module boundaries](../development/module-boundaries.md).

## Connected owner assistant

Node `/api/ai/assistant` derives the business from the active owner, validates
branch/date scope, computes whole-scope metrics and retrieves bounded text
evidence. It redacts known respondent names/contact patterns before using the
existing private `answers` operation, then maps only validated current owned
citations to feedback details. Python's selected Gemini or Groq answers adapter has no
MongoDB access and uses the existing source and quality checks.
The existing page/panel share cancellable in-memory conversations; preview
responses remain separate. No write-capable agent or vector database is added.
See [assistant setup](../development/groq-assistant.md).

## Settings and device sessions

Owner settings and encrypted authenticator material remain in BusinessOwner; Session stores owner-scoped expiring/revocable device records; EmailChange holds hashed one-use confirmation tokens with TTL. JWT authentication resolves the active owner/current business, checks credential version and requires an unexpired device session. Browser cookies/CSRF remain canonical. Settings screens use the owner APIs and keep preview actions local. Anonymous response submission follows the contract below. Browser second-factor sign-in and explicit email-change confirmation reuse the existing auth shell.

## Versioned customer submissions

The public GET issues a canonical form snapshot hash bound to the resolved branch identity. POST requires that formVersion, revalidates authoritative state and saves the revision/full form snapshot alongside normalized answers in CustomerResponse. Counter allocates business-scoped feedback numbers. Server IDs/business/branch attribution come from the selected survey, never client business IDs. Anonymous forms discard respondent identity.

An explicit MongoDB transaction writes the existing Business version counter before authoritative reads; relevant survey/question mutations and branch lifecycle writes take the same lock. Conflicting operations retry and reevaluate state, so response acceptance cannot race into a deleted survey or archived branch. Publication changes require clients to refresh stale forms. Stored snapshots preserve what was accepted, while existing survey/branch statistics count persisted responses. Python has no MongoDB access. Protected feedback APIs expose stored responses; a serial Node worker claims pending written responses, calls the existing authenticated and schema/source-validated AI transport, and stores aspect-derived results with unchanged quality provenance. Renewable leases and claim IDs fence recovered work so an expired worker cannot overwrite a newer attempt. The connected feedback screens show owned responses and their analysis state. Aggregate sentiment and aspects require accepted provenance.

Gemini can also serve reports, survey drafts and separately reviewed summaries through the internal service. See [Gemini configuration](../api/ai.md#gemini-configuration).
