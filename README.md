# OrderFlow — Intelligent Order Processing System

An intelligent order processing and Saga workflow automation system built using React, Vite, Python AWS Lambda functions, API Gateway HTTP API, DynamoDB, AWS Step Functions, and AWS SAM.

## Documentation

- [Architecture, IaC & Data Model](docs/architecture.md)
- [API Routes, Lambda & Workflow Contracts](docs/api-contract.md)
- [Canonical Order JSON Schema](docs/schemas/order.schema.json)
- [Product Catalog Definition](docs/schemas/catalog.json)

## Local End-to-End Development (No AWS Account Required)

### 1. Configure Environment Variables

Copy the example environment files (never commit real `.env` files):

```bash
# PowerShell
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
```

`frontend/.env` sets `VITE_API_BASE_URL=http://127.0.0.1:8000`.

### 2. Start the Local Backend API Server

```bash
python backend/local_server.py
```

This runs all OrderFlow API handlers (`/auth/*`, `/products`, `/products/{productId}/adjust-stock`, `/orders`, `/orders/{orderId}`, `/customers`, `/notifications`, `/activity`, `/profile`, `/settings`) and the local Step Functions Saga runner backed by local SQLite persistence (`./.local/orderflow.db`) with authentication enabled (`ORDERFLOW_AUTH_MODE=local`, `ORDERFLOW_AUTH_REQUIRED=true`).

> Register an account from `/register` in the UI (or via `POST /auth/register`) before creating orders, managing inventory, or viewing activity/notifications in authenticated local mode.

### 3. Start the React Frontend

```bash
cd frontend
npm run dev
```

## Automated Verification Commands

### Backend & Local Server Tests

```bash
python -B -m unittest discover -s tests -v
```

### Frontend Tests, Lint & Build

```bash
cd frontend
npm test
npm run lint
npm run build
```

## AWS SAM Validation & Deployment (Future Cloud Deployment)

Infrastructure is defined in [infrastructure/template.yaml](infrastructure/template.yaml) (no AWS resources are deployed during local development):

```bash
sam validate --lint --template-file infrastructure/template.yaml
sam build --template-file infrastructure/template.yaml
sam deploy --guided
```
