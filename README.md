# Cashmere

Personal finance, refined.

Cashmere is a personal finance application. The repository
contains a React frontend and a separate FastAPI backend. Frontend registration,
login, session restoration, and logout use the backend. Settings loads
authenticated account balances and active categories. Transactions, budgets, savings goals and dashboard summaries use the authenticated backend.
Cashmere Insights, the deterministic, rule-based assistant, answers read-only questions from your own records.
It uses local Python rules and PostgreSQL, with no model or external service.
Apply the backend migrations through `ab71ca8e1042` before opening Cashmere Insights.

## Current implementation

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, shadcn/ui, and Recharts.
  It has dashboard, transactions, budgets, savings goals, assistant, and
  settings pages. Authentication uses the backend's cookie session.
  Use Settings to create or edit accounts and archive unused non-default accounts.
  Transaction edits and soft deletions retain the original creation key.
  Transaction creation uses real account and
  category IDs plus server-enforced idempotency. Ambiguous outcomes retry with
  the same operation key and payload. The key and user ID are retained in
  tab-scoped `sessionStorage` (no transaction details) and resolved through an
  authenticated operation lookup after reload or same-user reauthentication.
  This survives reloads/provider remounts in the same tab, not tab closure or a
  separate browser session. Only the backend's transaction rejection contract
  (HTTP 422, or HTTP 404 with `Account not found`) proves no transaction was
  created; timeouts, other statuses, and network failures keep the key unresolved.
  Malformed or unsupported markers are retained; a safe same-user key is first
  resolved with the backend, otherwise the UI requires explicit reconciliation
  after history review and warns that duplicate prevention cannot be guaranteed.
  Later list/account refresh failures do not turn a committed create into a
  failure. Transaction dates remain date-only; future
  validation uses the `Asia/Kolkata` financial date, independent of device
  timezone.
  Preferences are stored locally. The UI uses INR and integer paise.
- **Backend:** FastAPI, SQLAlchemy 2.x, PostgreSQL, and Alembic. It has database
  models and migrations for users, accounts, categories, transactions, budgets,
  savings goals and entries, assistant conversations and messages, and
  authentication sessions. Cookie-based registration, login, current-user,
  CSRF-token, and logout endpoints are implemented, along with authenticated
  account, category-selection, and transaction endpoints and health endpoints.
  Tenant-scoped monthly budget APIs and savings-goal/allocation-ledger APIs are
  also available. Transactions can be filtered and paginated, and account
  balances and budget totals use integer-paise arithmetic. Budget API limits are
  JSON integers; potentially large spending, remaining, and basis-point totals
  are returned as exact decimal strings.
- Account recovery remains unavailable.

The current backend is a development foundation, not a production launch
declaration. See the backend guide for security, database, and testing limits.

## Run the frontend

Use Node.js 24 and npm 11. From the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Frontend checks are listed in [frontend/README.md](frontend/README.md).

## Run the backend

The backend setup, local PostgreSQL Compose service, environment configuration,
migrations, authentication behavior, and PostgreSQL test safeguards are
documented in [backend/README.md](backend/README.md). The project’s database
workflow uses Docker Engine and Compose in WSL2 Ubuntu.

## Repository layout

- `frontend/` — React app with backend authentication, account/category reads, transactions, budgets, savings goals, dashboard summaries, and a rule-based assistant.
- `backend/` — FastAPI application, SQLAlchemy models, migrations, and tests.
- `docs/` — product requirements and architecture notes.

## Product constraints

- INR-only launch with money stored as integer paise.
- No direct bank integration in the initial version; transaction imports are
  future work.
- Goal contributions are virtual allocations, separate from income and expense
  transactions.
- Financial data operations are scoped to the authenticated user by the backend.

## Project documentation

- [Backend setup and API details](backend/README.md)
- [Frontend setup and structure](frontend/README.md)
- [Product requirements](docs/requirements.md)
- [System architecture](docs/architecture.md)
