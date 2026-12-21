# AI Customer Support & Resolution Agent

An AI-powered customer support automation platform that receives customer queries, creates and manages support tickets, classifies issues using Google Gemini, retrieves relevant information through Retrieval-Augmented Generation (RAG), and generates response drafts for human approval.

The system combines **FastAPI, React, PostgreSQL, Qdrant, Google Gemini, and n8n** to streamline customer support while keeping human agents in control of customer-facing responses.

## Overview

Customer support teams often handle repetitive inquiries, manually categorize tickets, search documentation, and write similar responses. This project automates much of that workflow through AI while maintaining a human approval process.

A customer submits a support request through the public website form. The request is processed by an n8n workflow, which communicates with the FastAPI backend to resolve the customer, create a ticket, classify the issue, retrieve relevant knowledge, and generate a response draft.

Support agents can then review and approve or reject the generated response.

**Important:** The system does not automatically send AI-generated responses to customers or resolve tickets. Human approval remains part of the workflow.

## Key Features

### Customer Support Intake
- Public support submission page accessible without staff authentication.
- Collects customer name, email, phone, subject, and message.
- Generates a unique submission ID.
- Validates incoming submissions.
- Connects directly to the n8n intake workflow.

### Ticket Management
- Create, retrieve, and update support tickets.
- Generate unique ticket numbers.
- Associate tickets with customers.
- Track ticket status and priority.
- Support idempotent operations to prevent duplicate records during retries.

### AI-Powered Ticket Classification
Uses Google Gemini to analyze incoming support requests and identify:

- Customer intent
- Issue category
- Sentiment
- Urgency
- Priority
- Extracted entities
- Suggested next action
- Classification confidence

### Retrieval-Augmented Generation (RAG)
- Upload company knowledge documents in PDF, DOCX, and TXT formats.
- Extract and split document content into searchable chunks.
- Generate embeddings using Google's Gemini embedding model.
- Store and retrieve vector embeddings using Qdrant.
- Retrieve relevant knowledge when generating support responses.
- Include source references with generated drafts.
- Abstain when sufficient supporting information is unavailable.

### AI-Generated Response Drafts
- Generate contextual responses using retrieved knowledge.
- Store drafts for review.
- Track draft status.
- Support approval and rejection.
- Preserve references to retrieved knowledge sources.

### Authentication and Role-Based Access Control
- JWT-based authentication.
- Password hashing using Argon2id.
- Role-based access for administrators and support agents.
- Protected staff endpoints.
- Separate authentication for trusted n8n integration requests.

### Workflow Automation
- n8n orchestrates the website support intake process.
- Validates incoming submissions.
- Resolves or creates customer records.
- Creates support tickets.
- Triggers AI classification.
- Generates response drafts.
- Uses idempotency keys to support safe retries.
- Returns the processing result to the website.

## System Architecture

```mermaid
flowchart TD
    A[Customer] --> B[React Support Form]
    B --> C[n8n Website Support Intake]
    C --> D[FastAPI Backend]

    D --> E[Customer Resolution]
    E --> F[Ticket Creation]
    F --> G[Gemini AI Classification]

    G --> H[RAG Knowledge Retrieval]
    H --> I[Qdrant Vector Database]
    H --> J[Gemini Response Generation]

    D --> K[(Neon PostgreSQL)]
    J --> K

    K --> L[Pending Response Draft]
    L --> M[Support Agent Dashboard]
    M --> N{Human Approval}
    N --> O[Approved Draft]
    N --> P[Rejected Draft]
```

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Database | PostgreSQL, Neon |
| Vector Database | Qdrant Cloud |
| AI Model | Google Gemini |
| Embeddings | Gemini Embedding Model |
| Workflow Automation | n8n |
| Authentication | JWT, Argon2id |
| API Communication | REST APIs, HTTPX |
| Document Processing | PyPDF, python-docx |
| Testing | Pytest, Vitest |
| Version Control | Git, GitHub |

## Project Structure

```text
ai-customer-support-agent/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── v1/
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── main.py
│   │
│   ├── alembic/
│   │   └── versions/
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── .env.example
│   └── package.json
│
├── n8n/
│   ├── workflows/
│   │   └── website-support-intake.json
│   └── README.md
│
└── README.md
```

*The structure above summarizes the main project areas; individual files may differ as development continues.*

## Getting Started

### Prerequisites

Make sure you have the following installed or configured:

- Python 3.11+
- Node.js and npm
- PostgreSQL database (Neon recommended)
- Qdrant Cloud account
- Google Gemini API key
- n8n instance

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/ai-customer-support-agent.git
cd ai-customer-support-agent
```

### 2. Backend Setup

Navigate to the backend:

```powershell
cd backend
```

Create a virtual environment:

```powershell
python -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Configure your backend environment variables using the provided `.env.example` file.

```powershell
Copy-Item .env.example .env
```

Update the required database, AI provider, vector database, authentication, and integration settings in `.env`.

Run database migrations:

```powershell
python -m alembic upgrade head
```

Start the backend:

```powershell
python -m uvicorn app.main:app --reload --reload-dir app
```

Backend API:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

### 3. Frontend Setup

Open another terminal:

```powershell
cd frontend
```

Install dependencies:

```powershell
npm install
```

Configure the frontend environment:

```powershell
Copy-Item .env.example .env.local
```

Set the public support webhook URL in `.env.local`:

```env
VITE_SUPPORT_WEBHOOK_URL=https://YOUR_N8N_INSTANCE/webhook/website-support-intake
```

Start the development server:

```powershell
npm run dev
```

The frontend will be available at:

```text
http://localhost:5173
```

Public support page:

```text
http://localhost:5173/support
```

### 4. n8n Workflow Setup

1. Open your n8n instance.
2. Import `n8n/workflows/website-support-intake.json`.
3. Configure the FastAPI backend base URL.
4. Configure the HTTP Header Auth credential.
5. Set the integration header name to `X-N8N-Integration-Key`.
6. Ensure the integration credential matches the backend's configured secret.
7. Verify the webhook response configuration.
8. Activate the workflow.

For local backend development with n8n Cloud, use a secure HTTPS tunnel to expose the local API. A temporary Cloudflare Quick Tunnel can be used for development and testing.

**Never expose backend credentials or integration secrets in frontend environment variables.**

## API Endpoints

The backend exposes versioned REST API endpoints under `/api/v1`.

| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/login` | Staff login |
| GET | `/auth/me` | Get authenticated user |
| POST | `/tickets` | Create a ticket |
| GET | `/tickets` | Retrieve tickets |
| GET | `/tickets/{ticket_id}` | Retrieve ticket details |
| PATCH | `/tickets/{ticket_id}` | Update ticket |
| POST | `/tickets/{ticket_id}/classify` | Classify a ticket |
| GET | `/tickets/{ticket_id}/classifications` | Retrieve classifications |
| POST | `/tickets/{ticket_id}/draft-response` | Generate a response draft |
| GET | `/tickets/{ticket_id}/drafts` | Retrieve response drafts |
| GET | `/tickets/{ticket_id}/drafts/{draft_id}` | Retrieve a specific draft |
| POST | `/knowledge/answer` | Generate a knowledge-grounded answer |

Additional endpoints support knowledge document management, customer resolution, idempotency, and draft approval/rejection.

Refer to the interactive Swagger documentation at `/docs` for request schemas and complete endpoint details.

## Security

Security is an important part of the system:

- Staff endpoints are protected by JWT authentication.
- Passwords are hashed using Argon2id.
- Role-based permissions restrict administrative operations.
- n8n integration endpoints use a separate shared integration credential.
- Integration credentials are validated securely.
- Idempotency keys prevent duplicate operations during workflow retries.
- Environment files containing credentials are excluded from version control.
- AI-generated responses remain pending until human approval.

## Current Implementation Status

| Component | Status |
|---|---|
| FastAPI backend foundation | Completed |
| Ticket management APIs | Completed |
| Gemini AI classification | Completed |
| RAG document ingestion | Completed |
| Qdrant vector search | Completed |
| AI response generation | Completed |
| Human approval and rejection | Completed |
| JWT authentication and RBAC | Completed |
| n8n integration authentication | Completed |
| Customer resolution | Completed |
| Idempotency and retry handling | Completed |
| Website support intake workflow | Implemented and tested |
| Public React support form | Implemented |
| Production deployment | In progress |

## Future Enhancements

- Email and Telegram support integrations.
- Advanced support analytics and reporting.
- Ticket assignment and team management.
- SLA monitoring and escalation automation.
- Improved AI evaluation and response-quality monitoring.
- Production deployment and monitoring.
- OCR support for scanned knowledge documents.

## Design Principles

1. **Human-in-the-loop:** AI assists support agents rather than independently making customer-facing decisions.
2. **Grounded AI:** Generated answers should be supported by retrieved company knowledge.
3. **Reliability:** Idempotency and controlled retries help prevent duplicate operations.
4. **Security:** Authentication and authorization are enforced at the backend.
5. **Modularity:** AI processing, workflow orchestration, persistence, and frontend responsibilities remain separated.

## Author

**Tayyaba Akhter**

Computer Science Graduate | AI-Focused Software Developer

- GitHub: https://github.com/tayyabaakh
- LinkedIn: Add your LinkedIn profile URL

---

*Built to make customer support workflows smarter, faster, and more reliable through AI-assisted automation.*
