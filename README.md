# BANK NOW

BANK NOW is a mobile-first banking progressive web app (PWA) for KES wallets. It combines a responsive Next.js application with a PostgreSQL-backed double-entry ledger, secure customer sessions, MFA, role-gated operations, and provider-facing funding flows for M-Pesa, bank transfer, Visa/Mastercard through Stripe, and PayPal.

It is an engineering foundation, **not a licensed bank or a production payment service by itself**. Before real customers or money are introduced, the production gates in [docs/PRODUCTION_GATES.md](docs/PRODUCTION_GATES.md) must be completed with regulated partners and legal/compliance approval.

## What is included

| Area | Implementation |
| --- | --- |
| Customer access | Argon2id password hashing, e-mail verification, HTTP-only opaque sessions, CSRF and same-origin validation, login lockout, password reset, session revocation, and TOTP MFA with recovery codes. |
| Accounts and money | KES customer wallets, ownership checks, integer minor units, Luhn-style account numbers, database-enforced append-only/balanced journals, payload-bound idempotency, operator-approved limits, serializable locking/retries, recipient confirmation, and CSV statements. |
| Funding | M-Pesa STK Push, bank-transfer instruction and finance reconciliation, Stripe Checkout, and PayPal Orders/capture. A balance is credited only from a verified callback or authorized finance settlement. |
| Controls | RBAC for customer, support, compliance, finance, and platform administration; encrypted provider payloads/references; audit events; replay-safe/retryable webhooks; one-time MFA; request rate limits; trusted-proxy configuration; CSP and browser security headers. |
| Mobile delivery | Responsive interface, web app manifest, installable icon, service worker, and an offline shell that never caches private API data. |
| Operations | Role-gated staff console for KYC queues, maker/checker settlement, reconciliation, and transaction policies; authenticated maintenance; request correlation IDs; Docker/local PostgreSQL; unit and PostgreSQL concurrency tests; Dependabot; and pinned GitHub Actions CI. |

Architecture and data-flow details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The complete current-repository and branch audit is in [docs/REPOSITORY_AUDIT.md](docs/REPOSITORY_AUDIT.md), and the accounting, product-parity, Kenyan-rail, user-permission and market gap analysis is in [docs/BANKING_PRODUCT_GAP_ANALYSIS.md](docs/BANKING_PRODUCT_GAP_ANALYSIS.md); the original source-repository assessment is in [docs/REFERENCE_REPOSITORY_AUDIT.md](docs/REFERENCE_REPOSITORY_AUDIT.md).

## Synthetic Risk Laboratory (portfolio demonstration)

Open [`/risk-lab`](http://localhost:3000/risk-lab) without signing in, or retrieve the read-only [JSON evidence](http://localhost:3000/api/risk-lab). The isolated lab compares calibrated logistic regression and gradient boosting for synthetic credit delinquency and fraud events; actual chronological training, independent calibration and policy validation, frozen test evaluation, feature sensitivities, shift monitoring and human-review recommendations are documented in the [model card](risk_lab/MODEL_CARD.md).

All observations are generated, not customer data. There is no live scoring, automated decision, payment integration or ledger write. The demonstration is not a claim of real-world model or banking performance. Reproduce the run and its checks with:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r risk_lab/requirements.txt
python -m risk_lab.pipeline --verify
python -m unittest risk_lab.test_pipeline
```

The existing app build uses the checked-in metrics artifact and does not need a Python runtime or any paid service. If no authorized live deployment is configured, local release verification is supported by the commands below.

## Run locally

Requirements: Node 24+, npm 11+, and PostgreSQL 17+ (or Docker).

```bash
cp .env.example .env
docker compose up -d postgres
npm ci
npm run prisma:generate
npm run prisma:deploy
SEED_DEMO_DATA=true npm run prisma:seed
npm run dev
```

The optional seed creates a local `PLATFORM_ADMIN` only. Set a unique `SEED_ADMIN_PASSWORD`; never enable seed data in a deployed environment.

Open `http://localhost:3000`. In development, verification and password-reset responses include a local-only link when e-mail credentials are absent. That behavior is disabled in production.

## Configure secrets and providers

Copy `.env.example` and set unique values for `SESSION_PEPPER` and `FIELD_ENCRYPTION_KEY` (a base64-encoded 32-byte key). Store production values in a managed secret store, never in GitHub, build logs, browser-exposed variables, or the database.

Configure each provider only after its production contract, callback URLs, and webhook validation are approved:

- Stripe: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, and `POST /api/webhooks/stripe`.
- PayPal: `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET`, `PAYPAL_WEBHOOK_ID`, and `POST /api/webhooks/paypal`.
- Safaricom Daraja: M-Pesa credentials, a public HTTPS callback URL, and `MPESA_CALLBACK_SECRET` used by `POST /api/webhooks/mpesa`.
- Manual/bank settlement: one finance/platform operator proposes encrypted evidence at `POST /api/admin/payment-intents/:id/settle`; a different operator inspects and approves the persisted review through the role-gated `/operations` console before the ledger can post.
- E-mail: `RESEND_API_KEY` and a verified `EMAIL_FROM` domain.

Provider callbacks are deliberately the settlement authority. A return page, browser redirect, or a provider reference alone cannot increase a wallet balance.

Also configure `TRUSTED_PROXY_HOPS` for the exact production proxy topology, explicit idle/absolute session lifetimes, and a separately rotated `OPERATIONS_SECRET`. Transfers fail closed until a `PLATFORM_ADMIN` stores and enables an approved currency policy through the `/operations` console or `PUT /api/admin/transaction-policies`; no financial limits are assumed by the source code.

## Useful commands

```bash
npm run lint
npm run typecheck
npm test
npm run test:integration
npm run build
npm run prisma:deploy
```

Use `npm run check` for lint, type checking, and unit tests together. Integration tests deliberately require a migrated PostgreSQL database whose name contains `banknow_test`. The application health endpoint is `GET /api/health`; it reports ready only when PostgreSQL is reachable. Operational endpoints and schedules are documented in [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Deploy

1. Provision PostgreSQL with encrypted backups, restricted network access, and a separate application database user.
2. Set all runtime secrets in your deployment platform and configure the canonical public URL.
3. Run `npm ci`, `npm run prisma:generate`, `npm run check`, and the PostgreSQL integration suite, then `npm run prisma:deploy` as a controlled migration step.
4. Build with `docker build -t bank-now .` or your platform equivalent, deploy behind TLS, and confirm `/api/health`.
5. Register the exact production callback URLs with Stripe, PayPal, Safaricom, and the bank partner. Validate signed Stripe/PayPal events and the M-Pesa callback-secret/status flow before enabling a payment method.
6. Configure approved transfer policies, schedule maintenance/reconciliation, and complete every gate in [docs/PRODUCTION_GATES.md](docs/PRODUCTION_GATES.md).

## Security

See [SECURITY.md](SECURITY.md) for reporting and secret-handling guidance. Do not use real customer data in local development, seed data, or test fixtures.
