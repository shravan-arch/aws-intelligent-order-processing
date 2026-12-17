# OrderFlow — Intelligent Order Processing System

An enterprise-grade intelligent order processing and Saga workflow orchestration platform built with **React**, **Vite**, **Python AWS Lambda**, **API Gateway HTTP API**, **Amazon DynamoDB**, **AWS Step Functions**, and **AWS SAM**.

---

## Key Capabilities

- **Public Brand Landing & Split-Screen Authentication**: Dedicated landing page (`/`), split-screen registration and sign-in (`/register`, `/login`) backed by PBKDF2-HMAC-SHA256 salted password hashes and server-side Bearer sessions (`AuthMode=local`), plus preserved Cognito JWT authorizer support (`ORDERFLOW_AUTH_MODE=cognito`).
- **Step Functions Saga Workflow**: Multi-step ASL state machine (`step-functions/order-workflow.asl.json`) handling schema validation, authoritative INR catalog pricing, idempotent order creation, conditional inventory reservation, simulated payment authorization, retries (`TransientStorageError` + AWS `Lambda.*`), and single-execution stock compensation (`PAYMENT_REJECTED`).
- **Authoritative Backend Stock & Idempotency**: Over-stock orders pass through to `POST /orders` (with non-blocking UI warnings) so API Gateway, Lambda, and Step Functions reject insufficient inventory authoritatively (`OUT_OF_STOCK`). Duplicate `orderId` + payload submissions replay the original order (`200 OK`, `idempotentReplay: true`) without reserving inventory or creating transactions twice, while conflicting payloads return `409 Conflict`.
- **Full Operational Workspace (10 Protected Modules)**:
  - **Overview** (`/`) — KPIs, status/payment distribution, area charts, workflow watch, and recent activity.
  - **Orders & Order Details** (`/orders`, `/orders/:orderId`) — search, status/date filters, `nextToken` pagination, line items, and controlled status polling.
  - **Products & Inventory** (`/products`) — SKU catalog, stock thumbnails, stock adjustments, movement audit history, and low-stock alerts.
  - **Customers** (`/customers`) — owner-scoped customer directory aggregated with order counts and INR spend.
  - **Workflow Monitor** (`/workflow`) — execution status, runner type (`Local Saga Runner` vs `AWS Step Functions`), duration, compensation status, and step stages.
  - **Analytics & Reports** (`/analytics`) — volume/revenue metrics, top SKUs, inventory breakdown, and filterable CSV export.
  - **Notifications & Activity Log** (`/notifications`, `/activity`) — real persisted alerts and owner-scoped operational audit trail.
  - **My Profile & Settings** (`/profile`, `/settings`) — editable profile details, local password updates, and persisted workspace preferences.

---

## Documentation

- [Architecture, IaC & Data Model](docs/architecture.md)
- [API Routes, Lambda & Workflow Contracts](docs/api-contract.md)
- [Canonical Order JSON Schema](docs/schemas/order.schema.json)
- [Product Catalog Definition](docs/schemas/catalog.json)

---

## Local End-to-End Development (No AWS Account Required)

### 1. Configure Environment Variables

Copy the example environment files (never commit real `.env` files):

```powershell
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
```

`frontend/.env` sets `VITE_API_BASE_URL=http://127.0.0.1:8000`.

### 2. Start the Local Backend API Server

```bash
python backend/local_server.py
```

This runs all API Gateway handlers (`/auth/*`, `/products`, `/products/{productId}/adjust-stock`, `/orders`, `/orders/{orderId}`, `/customers`, `/notifications`, `/activity`, `/profile`, `/settings`) and the local Step Functions ASL Saga runner backed by local SQLite persistence (`./.local/orderflow.db`) with authentication enabled (`ORDERFLOW_AUTH_MODE=local`, `ORDERFLOW_AUTH_REQUIRED=true`).

> Register an account from `/register` in the UI (or via `POST /auth/register`) before creating orders, managing inventory, or viewing activity/notifications.

### 3. Start the React Frontend

```bash
cd frontend
npm install   # first time only
npm run dev
```

---

## AWS SAM Deployment (`AuthMode=local`)

Infrastructure is defined in [infrastructure/template.yaml](infrastructure/template.yaml), provisioning:
- **5 DynamoDB Tables (`PAY_PER_REQUEST`)**: `OrdersTable` (with `CustomerOrdersIndex` and `StatusOrdersIndex`), `InventoryTable`, `PaymentsTable` (`OrderPaymentsIndex`), `IdempotencyTable`, and `AppDataTable`.
- **15 Python 3.12 Lambda Functions**: 6 Saga workflow Lambdas, 8 API handlers, and `LocalTokenAuthorizerFunction` (`authorizer.py`, HTTP API v2.0 simple responses with `ReauthorizeEvery: 0`).
- **Step Functions State Machine (`OrderProcessingStateMachine`)** (`STANDARD` workflow with `TransientStorageError` retries and CloudWatch execution logging with `IncludeExecutionData: false`).
- **API Gateway HTTP API (`OrderFlowHttpApi`)** protected by `DefaultAuthorizer: LocalTokenAuthorizer` (`POST /auth/register` and `POST /auth/login` explicitly public; all other 20 routes including `POST /auth/logout` authenticated) plus CloudWatch access logs.

### Validate, Build & Deploy

```bash
sam validate --lint --template-file infrastructure/template.yaml
sam build --template-file infrastructure/template.yaml

sam deploy \
  --stack-name orderflow-dev \
  --resolve-s3 \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides \
    EnvironmentName=dev \
    CorsAllowOrigin=http://localhost:5173 \
    AuthMode=local \
    AuthRequired=true \
    LogRetentionDays=14
```

### Seed Initial DynamoDB Inventory (Optional / Idempotent)

Missing catalog SKUs are initialized automatically on first read/reservation (`ensure_catalog_inventory` using `attribute_not_exists(productId)`), or can be pre-seeded explicitly after deployment without overwriting existing stock:

```bash
python scripts/seed_dynamodb_inventory.py --inventory-table <InventoryTableName>
```

Set `VITE_API_BASE_URL` in `frontend/.env` to the CloudFormation `ApiUrl` output (`https://<api-id>.execute-api.<region>.amazonaws.com/dev`) to point the React frontend at your deployed AWS API.

---

## Automated Verification Commands

### Backend & Local Server Tests (61 tests)

```bash
python -B -m unittest discover -s tests -v
```

### Frontend Tests, Lint & Build (11 tests)

```bash
cd frontend
npm test
npm run lint
npm run build
```
