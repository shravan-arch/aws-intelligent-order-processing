# OrderFlow — Intelligent Order Processing System

An intelligent order processing and Saga workflow automation system built using React, Python AWS Lambda functions, DynamoDB persistence adapters, and AWS Step Functions.

## Documentation

- [Architecture & Data Model](docs/architecture.md)
- [API, Lambda & Workflow Contracts](docs/api-contract.md)
- [Canonical Order JSON Schema](docs/schemas/order.schema.json)
- [Product Catalog Definition](docs/schemas/catalog.json)

## Local Development & Testing (No AWS Account Required)

### 1. Run Backend & Saga Unit Tests

```bash
python -B -m unittest discover -s tests -v
```

### 2. Local Persistence Modes

By default outside AWS Lambda, handlers use the process-local `InMemoryOrderRepository` (`ORDERFLOW_STORAGE_BACKEND=memory`).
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

> **Note:** No AWS resources are deployed in Phase 2. Production DynamoDB mode (`ORDERFLOW_STORAGE_BACKEND=dynamodb`) requires AWS deployment (planned for Phase 3).
