# OrderFlow — Intelligent Order Processing System

An intelligent order processing and Saga workflow automation system built using React, Python AWS Lambda functions, API Gateway HTTP API, DynamoDB, AWS Step Functions, and AWS SAM.

## Documentation

- [Architecture, IaC & Data Model](docs/architecture.md)
- [API Routes, Lambda & Workflow Contracts](docs/api-contract.md)
- [Canonical Order JSON Schema](docs/schemas/order.schema.json)
- [Product Catalog Definition](docs/schemas/catalog.json)

## Local Development & Testing (No AWS Account Required)

### 1. Run Complete Backend, Saga, API & Template Tests

```bash
python -B -m unittest discover -s tests -v
```

### 2. Local Persistence Modes

Outside AWS Lambda, handlers default to `InMemoryOrderRepository` (`ORDERFLOW_STORAGE_BACKEND=memory`).
To test durable local persistence across invocations using SQLite:

```bash
# PowerShell
$env:ORDERFLOW_STORAGE_BACKEND="sqlite"
$env:ORDERFLOW_SQLITE_PATH="./.local/orderflow.db"
```

### 3. Frontend Lint & Build

```bash
cd frontend
npm run lint
npm run build
```

## AWS SAM Validation & Deployment (When Ready for Cloud)

Infrastructure is defined in [infrastructure/template.yaml](infrastructure/template.yaml). To validate and deploy with AWS SAM CLI (not executed automatically in local dev):

```bash
sam validate --lint --template-file infrastructure/template.yaml
sam build --template-file infrastructure/template.yaml
sam deploy --guided
```
