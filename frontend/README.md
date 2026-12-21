# Support dashboard

The React dashboard provides internal staff with ticket workflows, AI
classification review, response-draft approvals, knowledge-base tools, and
ticket analytics. It uses the existing FastAPI API and does not provide staff
registration or customer-facing access.

## Requirements

- Node.js 22 or later
- npm 11 or later
- The FastAPI backend running and reachable from the browser's Vite dev server

## Local development

From the repository root in PowerShell:

```powershell
Set-Location frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

The Vite development server proxies `/api` and `/health` to
`http://127.0.0.1:8000` by default. If FastAPI listens elsewhere, update
`VITE_DEV_API_PROXY_TARGET` in `.env.local`. The frontend API base defaults to
`/api/v1`; local browser requests therefore stay same-origin through the proxy.
Do not put backend secrets, database credentials, or staff passwords in Vite
environment variables; `VITE_` values are public in the built client.

Sign in with an existing active staff account provisioned through the backend.
There is no public registration, password reset, refresh-token, or logout API.
The access token is kept in the current browser tab's `sessionStorage` and
cleared when the API responds with HTTP 401.

## Available workflows

- **Tickets:** browse the API's paginated ticket list, open ticket details,
  create tickets with a server-generated ticket number, and update supported
  ticket fields. Ticket creation requires an existing customer ID; it does not
  look up or create customer records.
- **Classification:** request and inspect ticket classification history.
- **Response approvals:** inspect recent ticket drafts and approve or reject
  drafts. Approval records an internal decision only; it does not send a
  customer message.
- **Knowledge:** search source passages or request a grounded answer. Admins
  can list and upload PDF, DOCX, and TXT documents.
- **Analytics:** view status, priority, and source distributions for the latest
  100 records returned by the ticket API.

The UI deliberately reflects backend API limits. There is no staff customer
directory, server-side ticket search/filter endpoint, global classification
report, or global draft queue. The dashboard's pending-draft count scans only
the latest 10 tickets, and the approvals page scans a bounded recent ticket
set; both disclose incomplete coverage when records are omitted or a request
fails. Ticket category filtering may fetch classification history for the
visible page and is bounded to that page.

## Checks and production build

```powershell
npm run typecheck
npm run lint
npm test
npm run build
```

For a deployed frontend, set `VITE_API_BASE_URL` to the API's public base URL
before building. This is a public URL, not a credential. The current backend
does not configure CORS middleware, so direct cross-origin browser requests
will require an explicitly configured allowlist for the deployed frontend
origin. The Vite proxy is for local development and is not included in the
production bundle.

## Security and operational boundaries

- Staff authentication uses the existing bearer-token API. Role checks in the
  UI are for navigation and usability; FastAPI remains responsible for
  authorization.
- The frontend does not store passwords or include an integration key.
- Draft approval does not deliver messages; all customer communication remains
  outside this dashboard.
- Knowledge-grounded output is AI-generated and should be reviewed against its
  displayed source references before use.
- Upload limits and document processing are enforced by the backend.
