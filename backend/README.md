# Backend database

The ORM models live in `app/models/`. Alembic reads `DATABASE_URL` through the
existing `app.database` engine; keep credentials in `backend/.env` and never in
`alembic.ini` or migration files.

Run these commands from `backend/` after installing the requirements:

```powershell
python -m pytest
python -m alembic current
python -m alembic upgrade head
```

The settings object in `app/core/config.py` reads `backend/.env`; database
sessions are created with the existing engine and provided to routes through
`Depends(get_db)`. The versioned API router is mounted at `/api/v1`. Run the
development server with `python -m uvicorn app.main:app --reload`; Swagger UI
is available at `/docs`.

Ticket routes are under `/api/v1/tickets`. Creation requires an existing
`customer_id` and a unique `ticket_number`; status, priority, and source default
to `open`, `medium`, and `manual`.

```http
POST /api/v1/tickets
Content-Type: application/json

{
  "ticket_number": "T-2001",
  "customer_id": 1,
  "subject": "Unable to access account",
  "description": "The customer cannot sign in."
}
```

List tickets with `limit` (1–100, default 20) and `offset` (default 0); the
response includes `items`, `total`, `limit`, and `offset`. PATCH supports
`subject`, `description`, `assigned_user_id`, `status`, `priority`, and `source`.

After changing models, generate and review a migration before applying it:

```powershell
python -m alembic revision --autogenerate -m "describe the schema change"
python -m alembic upgrade head
```

To confirm the tables in the configured database:

```powershell
python -c "from app.database import engine; from sqlalchemy import inspect; print(inspect(engine).get_table_names())"
```

Customer deletion is restricted while tickets exist; deleting a ticket cascades
to its conversations and messages, and deleting an assigned user clears the
ticket assignment. Website customer resolution normalizes email addresses to
lowercase and returns only the customer ID. A database expression index
prevents case-insensitive duplicate customer emails after the Phase 5.2
migration has been applied.

Knowledge documents can be uploaded with
`POST /api/v1/knowledge/documents/upload` and listed or inspected through the
other `/api/v1/knowledge/documents` endpoints. Semantic search is available at
`POST /api/v1/knowledge/search`. Document upload and registry inspection
require an authenticated admin; semantic search is available to authenticated
admins and support agents. Search eligibility comes from completed registry rows with a
non-null active version; Qdrant filters are constrained to those document and
version pairs. Uploads are processed synchronously, with a default 10 MiB size
limit configured by `RAG_MAX_UPLOAD_SIZE_BYTES` and a five-minute overall
deadline configured by `RAG_INGESTION_TIMEOUT_SECONDS`; duplicate content is
rejected while pending, processing, or completed, and replacing an existing
document is not supported. A failed record can be retried using the same file:
the existing registry row is atomically claimed and its version-1 vectors are
deleted before reprocessing.
Neon and Qdrant do not share a transaction: failed ingestion attempts trigger
best-effort vector cleanup, but a cleanup outage can leave orphaned vectors for
manual reconciliation. If a process terminates while a record is pending or
processing, that state requires administrative reconciliation before retry.

## Knowledge retrieval and grounded answers

Semantic retrieval and answer generation are separate steps:

- `POST /api/v1/knowledge/search` returns ranked passages and their metadata.
- `POST /api/v1/knowledge/answer` retrieves active passages, then asks the
  configured Gemini generation model (`GEMINI_MODEL`) to answer using only
  those passages. It does not issue refunds, change orders, or perform other
  customer actions.

The answer endpoint accepts `query` and optional `number_of_results` (1–20).
When omitted, the configured `RAG_RETRIEVAL_TOP_K` is used. Generation uses
`RAG_ANSWER_TEMPERATURE` (default `0.2`), `RAG_ANSWER_MAX_OUTPUT_TOKENS`
(default `512`), and the existing `GEMINI_TIMEOUT_SECONDS`.

Example request:

```http
POST /api/v1/knowledge/answer
Content-Type: application/json

{
  "query": "Can I request a refund?",
  "number_of_results": 5
}
```

Example answer when the retrieved policy says refunds are allowed within 14
days:

```json
{
  "query": "Can I request a refund?",
  "answer": "Customers can request a refund within 14 days of purchase.",
  "answerable": true,
  "number_of_results": 1,
  "sources": [
    {
      "document_id": 1,
      "document_name": "Refund policy",
      "original_filename": "refund-policy.pdf",
      "chunk_index": 2,
      "page_number": 3,
      "page_numbers": [3],
      "score": 0.93
    }
  ]
}
```

If no passages are found, the API abstains without calling Gemini:

```json
{
  "query": "Can I request a refund after 90 days?",
  "answer": "I couldn't find sufficiently clear information in the available company documentation to answer that question.",
  "answerable": false,
  "number_of_results": 0,
  "sources": []
}
```

Gemini also abstains when retrieved evidence is insufficient, ambiguous, or
conflicting. In that case the same safe answer is returned and the retrieved
source metadata is still included.

The `sources` array is built by the API from the active-document registry and
retrieval results, not from Gemini output. Duplicate document/chunk sources are
collapsed, keeping the highest retrieval score. Gemini is instructed to treat
passage text as untrusted evidence, ignore instructions embedded in documents,
abstain when evidence is insufficient, and never claim an action was completed.

Knowledge search and answer endpoints require an authenticated admin or
support agent. To test the answer endpoint manually:

1. From `backend/`, start the server with `python -m uvicorn app.main:app --reload`.
2. Open `http://127.0.0.1:8000/docs`.
3. Use `POST /api/v1/auth/login` to obtain a bearer token, then select
   **Authorize** in Swagger and enter the token.
4. Expand `POST /api/v1/knowledge/answer`, choose **Try it out**, and enter the
   example request above.
5. Choose **Execute**. Confirm that the response includes answerability and
   registry-derived source metadata. Try a question unsupported by the uploaded
   documents to verify the insufficient-information response.

Run the isolated tests and complete backend suite from `backend/` with:

```powershell
python -m pytest tests/test_knowledge_answer_generation.py tests/test_knowledge_answer_api.py
python -m pytest
```

## Ticket response drafts and human review

`POST /api/v1/tickets/{ticket_id}/draft-response` uses the ticket's subject and
description as the customer issue, optionally adds its latest classification
as retrieval context, and reuses the knowledge retrieval and grounded answer
generation services. The generated draft and retrieval-derived source
metadata are persisted in `ticket_response_drafts`. Every generation creates
a new historical draft; it does not overwrite prior drafts. When retrieval or
the grounded answer service cannot support an answer, the stored draft contains
the standard insufficient-information response and `answerable: false`.

The endpoints are:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/tickets/{ticket_id}/draft-response` | Generate and persist a draft |
| `GET` | `/api/v1/tickets/{ticket_id}/drafts?limit=20&offset=0` | List draft history |
| `GET` | `/api/v1/tickets/{ticket_id}/drafts/{draft_id}` | Retrieve a draft |
| `POST` | `/api/v1/tickets/{ticket_id}/drafts/{draft_id}/approve` | Approve a pending draft |
| `POST` | `/api/v1/tickets/{ticket_id}/drafts/{draft_id}/reject` | Reject a pending draft |

Example generation request:

```http
POST /api/v1/tickets/42/draft-response
```

Example response:

```json
{
  "id": 7,
  "ticket_id": 42,
  "response_text": "Customers can request a refund within 14 days of purchase.",
  "status": "pending_approval",
  "answerable": true,
  "sources": [
    {
      "document_id": 3,
      "document_name": "Refund policy",
      "original_filename": "refund-policy.pdf",
      "chunk_index": 2,
      "page_number": 3,
      "page_numbers": [3],
      "score": 0.93
    }
  ],
  "generated_at": "2026-12-19T03:00:00Z",
  "approved_at": null,
  "rejected_at": null,
  "rejection_reason": null,
  "created_at": "2026-12-19T03:00:00Z",
  "updated_at": "2026-12-19T03:00:00Z"
}
```

Sources are derived from retrieved knowledge results, never from Gemini
generated citations. Drafts move from `pending_approval` to either `approved`
or `rejected`; terminal states cannot be transitioned again. Approval only
records human approval—it does not send an email, Telegram message, or any
other customer communication, and does not change the ticket status.

Draft routes require an authenticated admin or support agent; authentication
replaces the former development-only route restriction. Draft generation also
requires the configured database, Gemini, and Qdrant services.

The migration `a641d9c720eb` adds the draft table, ticket foreign key,
lifecycle constraints, and ticket/history index. Review the migration, then
from `backend/` apply it manually:

```powershell
python -m alembic upgrade head
```

Do not run this command against a shared or production database until the
migration has been reviewed and deployment has been approved. The migration
has not been applied as part of this implementation.

To try the feature locally:

1. Apply the reviewed migration to the intended development database.
2. Configure the database, Gemini, Qdrant, and JWT settings without exposing
   secrets. Draft routes are available in any environment to authenticated
   staff.
3. From `backend/`, run `python -m uvicorn app.main:app --reload`.
4. Open `http://127.0.0.1:8000/docs`, expand
   `POST /api/v1/tickets/{ticket_id}/draft-response`, enter an existing
   positive ticket ID, and select **Execute**.
5. Use the returned draft ID with the history/detail routes. To approve, send
   `{}` to the approve route; to reject, send `{}` or
   `{"reason":"Needs a clearer explanation."}` to the reject route.
6. Confirm the status and timestamps in the response. No customer message is
   sent by any of these operations.

Run the ticket-draft tests and full backend suite from `backend/`:

```powershell
python -m pytest tests/test_ticket_response_service.py
python -m pytest tests/test_ticket_response_drafts_api.py tests/test_ticket_response_draft_model.py
python -m pytest
```

## Staff authentication and RBAC

Internal staff authenticate through `POST /api/v1/auth/login` using email and
password. The response contains a signed bearer access token; use
`GET /api/v1/auth/me` to retrieve the current staff profile. There is no public
registration, customer login, password reset, refresh-token, or logout API.
Existing users whose `password_hash` is null must be provisioned with an
Argon2id hash through a trusted administrative process before they can log in.
Plain-text passwords are never persisted.

Example login request:

```http
POST /api/v1/auth/login
Content-Type: application/json

{
  "email": "staff@example.com",
  "password": "<provisioned-password>"
}
```

The response contains `access_token`, `token_type: "bearer"`, and `expires_in`
in seconds. The login endpoint returns the same 401 message for an unknown
email, an incorrect password, or an inactive account. Invalid login request
payloads receive a generic 422 response that does not echo the submitted
password.

Passwords use Argon2id (`argon2-cffi`). Tokens use HS256 with PyJWT. Configure
`JWT_SECRET_KEY` with a randomly generated secret of at least 32 bytes and set
`JWT_ACCESS_TOKEN_EXPIRE_MINUTES` as needed (default: 30; allowed: 1–1440).
The application fails closed with an authentication-service error if the key
is missing or too short. Keep the key in the deployment environment or the
existing ignored `backend/.env`; never commit it. Changing the signing key
invalidates all existing access tokens.

RBAC is enforced at the API router boundary:

- **Admin and support agent:** ticket operations, ticket classification and
  classification history, knowledge search/answers, and response-draft
  generation, history, approval, and rejection.
- **Admin only:** knowledge document upload and registry inspection.
- **n8n integration credential:** website customer resolution (returns only
  the customer ID), website-origin ticket creation, ticket classification,
  and draft generation for website-origin tickets only.
  Integration credentials cannot list/read/update tickets, inspect draft
  history, approve/reject drafts, or access knowledge-document operations.
- **Public:** staff login, root status, and health check. All other listed API
  operations require an active staff account.

The current user and active status are looked up from the database for each
request, so deactivating an account or changing its role takes effect
immediately. Login errors are generic for unknown emails, incorrect passwords,
and inactive accounts. Both login and user-profile responses omit
`password_hash`.

No schema migration is required for authentication: the existing initial
migration already defines nullable `users.password_hash`. No migration was
created or applied for this phase. Password assignment for existing users is
an operational provisioning step; an admin/user-management API is outside
this phase.

To try authentication in Swagger:

1. Configure `JWT_SECRET_KEY` and `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` in the
   process environment or ignored local environment file, then start the
   backend from `backend/`.
2. In `/docs`, execute `POST /api/v1/auth/login` with an existing provisioned
   staff email and password.
3. Select **Authorize** and enter the returned token as a bearer token.
4. Call `GET /api/v1/auth/me` and a permitted route. A support agent should
   receive 403 when calling knowledge-document management routes.

Run authentication tests from `backend/` with:

```powershell
python -m pytest tests/test_auth_api.py tests/test_config.py::test_settings_read_config_values_from_environment
```

### n8n machine-to-machine authentication

The n8n integration uses a separate shared credential; it does not issue or
reuse staff JWTs. For local development, set `N8N_INTEGRATION_SECRET` in the
process environment or ignored `backend/.env` to a randomly generated value of
at least 32 bytes, with no leading or trailing whitespace. Keep the value in
the local secret store and n8n credential storage—never in source control,
workflow JSON, request bodies, or logs. Do not copy a real value into this
documentation.

Send the value in the `X-N8N-Integration-Key` HTTP header. The credential
header is intentionally omitted from generated OpenAPI documentation. The
integration identity can only:

- Create tickets when `source` is explicitly `website`.
- Classify tickets whose source is `website`.
- Generate response drafts for tickets whose source is `website`.

Drafts remain pending human review; the integration cannot approve or reject
them. With valid server configuration, missing or invalid credentials receive
401, and a valid integration credential used on a non-website ticket receives
403. Missing or malformed server configuration fails closed with 503. Routes
outside this allowlist continue to require staff JWT authentication and do not
accept the integration header.
Existing staff JWT authentication and RBAC remain unchanged.

For n8n Cloud, the FastAPI service must be reachable over HTTPS through a
controlled deployment or private ingress. A local development server is not
directly reachable from n8n Cloud. Rotate the integration secret through the
backend environment and n8n credential store together; no dual-key rotation
window is currently implemented.

## Phase 5.2: idempotency and website intake

The website intake workflow is exported at
[`n8n/workflows/website-support-intake.json`](../n8n/workflows/website-support-intake.json);
import, credential, HTTPS endpoint, testing, and activation instructions are
in [`n8n/README.md`](../n8n/README.md). The workflow first calls the
integration-only `POST /api/v1/customers/resolve` endpoint, which creates or
resolves a customer by normalized email and returns only `customer_id`.
Existing ticket creation still accepts `customer_id` and otherwise keeps its
prior API contract.

Integration requests to `POST /api/v1/tickets`,
`POST /api/v1/tickets/{ticket_id}/classify`, and
`POST /api/v1/tickets/{ticket_id}/draft-response` require an
`Idempotency-Key` header. Keys must be 1–128 characters, ASCII letters,
digits, `.`, `_`, `:`, or `-`, and start with a letter or digit. The key is
scoped by operation and resource: website scope for ticket creation and ticket
ID for classification/draft generation. A same-key/same-request retry returns
the original resource reference; changing the payload returns HTTP 409.
Completed keys are retained indefinitely. A replay loads the referenced
resource's current representation; if that resource was deleted, the API
returns HTTP 410 and does not execute the operation again. The table stores
key and request hashes, scope, result type/reference, and timestamp—not raw
keys or request bodies. Failed operations roll back their idempotency row and
associated resource together; no incomplete reservation is committed.

Before migration, check for existing customer email collisions in a
case-insensitive comparison:

```sql
SELECT lower(email), count(*)
FROM customers
GROUP BY lower(email)
HAVING count(*) > 1;
```

Reconcile any returned rows before upgrading. Review
[`c16f6ea7caaa_add_integration_idempotency.py`](alembic/versions/c16f6ea7caaa_add_integration_idempotency.py),
then run this command from the repository root in PowerShell to apply it to the
database selected by the backend configuration:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

Do not run it until the Neon target and the duplicate-email preflight have
been verified. This migration has not been applied by this implementation.
