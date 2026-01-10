# Finvela – AI-Powered Invoice Intelligence Platform

Finvela is a Flask-based, AI-native expense and invoice assurance platform. It ingests invoices, extracts structured data with Gemini, benchmarks prices, runs compliance and risk checks, and provides a web experience for finance teams, vendors, and admins.

## Table of Contents
- Project Overview
- Key Features
- System Architecture & Stack
- Technical Deep Dive
- Installation & Setup
- Usage Guide
- Environment Variables
- Screens & Flows
- Security & Privacy
- Performance Notes
- Limitations & Known Issues
- Future Enhancements
- Business Value
- Contribution Guidelines
- License
- Conclusion

## Project Overview
Finvela is a SaaS-style web application for accounts payable and vendor oversight. Users upload invoices (PDF/JPEG/PNG), the system extracts fields (GST, totals, items) via Gemini, normalizes and persists them, benchmarks line-item pricing, evaluates compliance (GST/HSN), and computes risk scores. Target audiences:
- Finance/AP teams needing high-accuracy invoice validation.
- Compliance/risk teams tracking GST validity, HSN alignment, arithmetic integrity, and price outliers.
- Vendor managers coordinating workspaces and contractor submissions.
- Developers integrating ingestion, background parsing, and analysis pipelines.

## Key Features
### Core
- Invoice upload with server-side validation and thumbnails (routes.py).
- AI-powered parsing via Gemini with JSON-only prompts and pagination controls (gemini_client.py).
- Background parsing worker that queues invoices and persists extracted fields and line items (parser_service.py).
- Contract workspaces to group invoices by vendor/contract context with stats (routes.py).
- Risk pipeline combining benchmarking, compliance, and composite scoring (orchestrator.py).

### Major
- OTP-based authentication with rate limits, hashed OTPs, and session logging (otp_service.py, routes.py).
- Organization management, invites, role-based access, admin dashboards (services.py, routes.py).
- Market price benchmarking with Google Search grounding and JSON extraction (market_price.py).
- Compliance hooks for GST validation and HSN rate checks (config-driven in config.py; orchestrator in risk/compliance modules).

### Minor / Supporting
- Email notifications via SMTP templates for OTP, confirmations, contact forms (email.py, routes.py).
- Internationalization via Flask-Babel with locale selector (i18n.py).
- Structured logging with JSON/plain modes and request context (logging.py).
- Rate limiting, CSRF, CSP, HTTPS hardening via Talisman (security.py).
- Admin ingest controls (watcher/email polling) (routes.py).

## System Architecture & Stack
- **Frontend**: Server-rendered Flask templates (Jinja2) with forms for upload, auth, dashboards, workspaces, admin analytics.
- **Backend**: Flask app factory (__init__.py) wiring blueprints for web, auth, invoices, chat, compliance, benchmark, vendor, ingest, risk.
- **AI/ML**: Gemini for parsing, chat, embeddings, and grounded market price search (expenseai_ai/*).
- **Data**: SQLAlchemy ORM models (in expenseai_models) with Flask-Migrate; SQLite default, configurable via `DATABASE_URL`.
- **Async/Background**: Celery wired via `expenseai.celery_app.make_celery` plus in-process threads for parser and risk pipelines.
- **Caching / Rate Limit**: Flask-Caching (SimpleCache default) and Flask-Limiter.
- **Security**: CSRF (Flask-WTF), session security flags, rate limits, CSP/HTTPS via Talisman, idempotency middleware for POSTs (idempotency.py).
- **Email/SMS**: SMTP transactional email; Twilio/WhatsApp placeholders in config.
- **Ingestion**: Config placeholders for filesystem/email watchers (see `INGEST_*` settings).

### Data Flow (high level)
1. User uploads invoice → validated (extension/MIME/size) → stored under uploads → thumbnail generated for images.
2. Invoice queued for background parse → Gemini upload + structured JSON extraction → normalized and persisted as header fields + line items.
3. Auto-analysis triggers: compliance checks, price benchmarking, risk scoring → events recorded → statuses updated.
4. Users view dashboards/workspaces, download files, review anomalies; admins manage orgs, invites, analytics.
5. Optional ingestion watcher and email fetcher can enqueue files without UI.

## Technical Deep Dive
- **App factory**: `create_app` wires logging, i18n, errors, DB, security, auth, cache, Celery, blueprints, middleware, background services (__init__.py).
- **Parsing**: `parser_service.parse_and_persist` uploads to Gemini, enforces max pages, validates Pydantic schema (schemas.py), normalizes GST/currency/decimals, updates invoice state, records events, triggers auto-analysis.
- **AI prompts**: Strict JSON system prompt for extraction with per-field confidences, analysis sections (duplicates, GST validity, HSN rate, arithmetic, price outliers) (gemini_client.py).
- **Embeddings**: Deterministic normalization + remote Gemini embeddings with retries/backoff; fallback LSH vector if remote disabled/fails (embeddings.py).
- **Market price**: Uses Google Search tool; robust JSON extraction with currency/number parsing and delta computation (market_price.py).
- **Risk pipeline**: Benchmarks ingestion, contributor collection, composite score, waterfall, events, audit logging (orchestrator.py).
- **Auth**: Flask-Login with strong session protection, OTP lifecycle (issue, resend throttle, hashed codes, attempt limits), invites, org limits, role checks (expenseai_auth/*).
- **Web routes**: Landing, privacy/terms, about, contact (with email notification), dashboard, workspaces CRUD, payments placeholders, admin analytics data endpoints (routes.py).
- **Invoices**: Extensive routes for upload, listing, detail, download, assignment, manual duplicate checks, vendor drift refresh, workspace association, price benchmarking triggers, compliance hooks, idempotent POSTs (routes.py).

## Installation & Setup
### Requirements
- Python 3.10+ (Flask/Celery stack)
- Redis (for Celery broker/result) unless running eager mode
- A database (SQLite default; PostgreSQL/MySQL via `DATABASE_URL`)
- Gemini API key for AI features
- Optional: SMTP server, Twilio, Razorpay

### Steps
1. Clone repository and create a virtualenv.
2. Install deps: `pip install -r requirements.txt`.
3. Create `.env` (or set environment vars) overriding defaults in config.py.
4. Initialize database (inside app context): `flask db upgrade` or `python -c "from expenseai_ext import create_app; app=create_app(create_db=True)"`.
5. Run the app for development: `python app.py` (binds 0.0.0.0:8000).
6. Optional: start Celery worker/beat if using asynchronous tasks; otherwise enable `CELERY_EAGER=true` for inline execution.
7. Ensure uploads and thumbnails exist and are writable.

### Troubleshooting
- Missing Gemini key → configure `GEMINI_API_KEY`.
- Rate limits/quota → reduce concurrency or enable `EMBEDDING_DISABLE_REMOTE`/fallbacks.
- SMTP issues → check `SMTP_HOST/PORT/USER/PASS`, TLS/SSL flags.
- Database locked (SQLite) → use PostgreSQL/MySQL for concurrency.
- Large files rejected → adjust `MAX_UPLOAD_MB` and allowed MIME types.

## Usage Guide
- **Register/Login**: Self or invite-based; OTP verification required.
- **Dashboard**: Upload invoices, see recent activity, statuses, last upload card.
- **Workspaces**: Create contractor workspace (admins), upload invoices scoped to workspace, view stats and contact info.
- **Invoices**: Upload (PDF/PNG/JPG), view parsed fields, line items, risk/compliance status, download original/thumbnail, trigger re-parse or analysis (depending on routes).
- **Admin**: Analytics dashboard (org-level metrics), ingest admin ping/scan, invites management via auth services.
- **Contact/About/Legal**: Public informational pages.

## Environment Variables (key ones)
- **Security & App**: `SECRET_KEY`, `APP_NAME`, `LOG_LEVEL`, `LOG_FORMAT`, `SESSION_MAX_AGE_HOURS`.
- **Database**: `DATABASE_URL`, `SQLALCHEMY_ENGINE_OPTIONS`.
- **AI/Gemini**: `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_REQUEST_TIMEOUT`, `GEMINI_MAX_RETRIES`, `EMBEDDING_MODEL`, `EMBEDDING_DISABLE_REMOTE`, `PARSER_MAX_PAGES`, `AUTO_PARSE_ON_UPLOAD`.
- **Celery/Redis**: `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_TASK_ALWAYS_EAGER`.
- **Uploads**: `MAX_UPLOAD_MB`, `UPLOAD_ALLOWED_EXTENSIONS`, `UPLOAD_ALLOWED_MIME_TYPES`, `UPLOAD_STORAGE_DIR`, `THUMBNAIL_DIR`.
- **Chat/WhatsApp**: `CHAT_UPLOAD_DIR`, `CHAT_HISTORY_LIMIT`, `WHATSAPP_*`, `TWILIO_*`.
- **Rate Limits**: `GLOBAL_RATE_LIMIT`, `RATE_LIMIT_LOGIN`, `RATE_LIMIT_REGISTER`, `RATE_LIMIT_OTP_SEND`, etc.
- **Compliance/GST**: `GST_PROVIDER`, `GST_API_BASE_URL`, `GST_API_KEY`, `GST_TEST_MODE_ENABLED`, `GST_TEST_FIXTURE_PATH`, `HSN_RATES_SOURCE`.
- **Risk/Bandit**: `RISK_WEIGHTS`, `BANDIT_ENABLED`, `BANDIT_ALPHA`, `BANDIT_MIN_BATCH`.
- **Email/SMTP**: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_USE_TLS/SSL`, `EMAIL_FROM`, `ADMIN_EMAIL`.
- **Org/Invites**: `ALLOW_SELF_REGISTRATION`, `ALLOW_INVITE_REGISTRATION`, `INVITE_CODE_LENGTH/EXPIRY/USES`, `ORG_FREE_USER_LIMIT`.

(Full list and defaults in config.py. Replace placeholder API keys immediately—never use defaults in production.)

## Screens & Flows
- **Landing/About/Privacy/Terms**: Public informational pages.
- **Contact**: Form posting to `/contact/submit`, stores `ContactMessage`, emails admin.
- **Dashboard**: Recent invoices/events, upload form with size limit display.
- **Workspaces**: List, detail with contract metadata, stats, contact, overdue email notice.
- **Admin Analytics**: Org metrics JSON feed (counts, trends) for dashboards.
- **Ingest Admin**: Ping and scan-now endpoints for watcher/email services.

## Security & Privacy
- CSRF protection on forms; session cookies HTTPOnly, optional Secure/SameSite.
- Rate limiting per route + global limit; user/IP-aware limiter helper.
- Talisman enforces CSP, referrer policy; HTTPS flags in production config.
- OTPs hashed with PBKDF2, attempt throttling, resend throttle, expiry.
- Idempotency keys for POST to prevent double-processing.
- Secrets in config have non-secure defaults—must be overridden.
- Logs redact configured keys; request IDs attached; retry headers on 429/503/504.
- Uploaded files stored under uploads; MIME/extension checks applied.

## Performance Notes
- Background threads for parsing and risk; Celery optional for scaling.
- Caching via SimpleCache; SQLAlchemy pre-ping pools.
- Embedding and Gemini calls have retry/backoff; fallback embeddings to avoid blocking.
- Market price lookups limited (`MARKET_PRICE_MAX_ITEMS`) to control latency.
- Rate-limit backoff in parser to avoid quota storms.

## Limitations & Known Issues
- Defaults include placeholder API keys and SMTP creds; must be replaced.
- SQLite default is not ideal for concurrent workers.
- Many routes assume organization context; contractor flow restrictions may need more UI cues.
- Market price and compliance paths depend on external APIs; failures fall back or skip, potentially leaving gaps.
- Background worker threads may not run in some WSGI hosts; prefer Celery for production.

## Future Enhancements
1. Add comprehensive frontend UI for compliance findings and risk waterfalls.
2. Switch background tasks fully to Celery/Beat with observability.
3. Harden storage (S3/Blob) and presigned URLs; add virus scanning.
4. Expand ingestion: email polling and filesystem watcher enablement with UI toggles.
5. Add unit/integration tests and CI pipelines.
6. Implement configurable RBAC and audit exports.
7. Improve multi-tenant isolation and per-org rate limits.

## Business Value
- Reduces manual invoice QA with AI extraction and automated checks.
- Lowers fraud and overbilling risk via duplicate detection, HSN/GST validation, and price benchmarking.
- Speeds vendor onboarding and contract tracking through workspaces and invites.
- Provides admins visibility into processing readiness, compliance, and risk posture.

## Contribution Guidelines
- Use feature branches; open PRs with description and testing notes.
- Follow Flask/SQLAlchemy patterns already in the code; keep routes thin and services/models cohesive.
- Add/adjust migrations when changing models.
- Keep security defaults strict (CSP, CSRF, rate limits); document new env vars in config.py.
- 
## Conclusion
Finvela delivers an AI-driven invoice assurance workflow: ingest, parse, benchmark, comply, and score risk, all within a Flask-based, multi-tenant web experience. Configure real secrets, run the background workers, and extend the blueprints to fit your organization’s AP and compliance needs.