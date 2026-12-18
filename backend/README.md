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
ticket assignment. Email uniqueness is exact-value uniqueness; normalize email
addresses in application input if case-insensitive matching is required.
