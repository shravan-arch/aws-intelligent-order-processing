# OrderFlow Architecture Overview

## Repository Structure

```text
aws-intelligent-order-processing/
├── backend/
│   └── lambda/
│       ├── shared/
│       │   ├── __init__.py
│       │   ├── catalog.py              # Authoritative catalog, pricing & simulated initial stock
│       │   ├── validation.py           # Type-safe input validation & SKU aggregation
│       │   ├── repository.py           # Abstract persistence interface & domain exceptions
│       │   ├── dynamodb_repository.py  # Production DynamoDB adapter (conditional writes & tx)
│       │   ├── local_repository.py     # Explicit local adapters (InMemory & SQLite)
│       │   ├── repository_factory.py   # Explicit storage backend selection (fail-closed)
│       │   ├── http.py                 # API Gateway event parsing, response & DTO sanitization
│       │   └── step_functions.py       # Step Functions client wrapper & execution naming
│       ├── api_products.py             # GET /products API Gateway handler
│       ├── api_create_order.py         # POST /orders API Gateway handler (starts Saga)
│       ├── api_get_orders.py           # GET /orders & GET /orders/{orderId} handlers
│       ├── validate_order.py           # Saga: Schema validation & catalog pricing calculation
│       ├── create_order.py             # Saga: Idempotent order creation (PROCESSING)
│       ├── check_inventory.py          # Saga: Atomic inventory reservation / availability check
│       ├── release_inventory.py        # Saga: Idempotent compensation (release reserved stock)
│       ├── process_payment.py          # Saga: Simulated payment authorization + idempotent records
│       └── update_order_status.py      # Saga: Order status transition & audit history persistence
├── docs/
│   ├── schemas/
│   │   ├── catalog.json
│   │   └── order.schema.json
│   ├── api-contract.md
│   └── architecture.md
├── frontend/                           # React + Vite dashboard
├── infrastructure/
│   └── template.yaml                   # AWS SAM template (DynamoDB, Lambdas, SFN, HTTP API)
├── step-functions/
│   └── order-workflow.asl.json         # AWS Step Functions Saga state machine
└── tests/
    ├── sample-orders.json
    ├── test_order_processing.py        # Validation, pricing, inventory & payment unit tests
    ├── test_persistence_and_saga.py    # Persistence, concurrency, compensation & ASL Saga tests
    └── test_api_and_template.py        # API Gateway, SFN mock, and SAM static validation tests
```

---

## AWS SAM Infrastructure (`infrastructure/template.yaml`)

- **API Gateway HTTP API (`OrderFlowHttpApi`)**: Exposes `GET /products`, `POST /orders`, `GET /orders`, and `GET /orders/{orderId}` with parameterized CORS configuration (`CorsAllowOrigin`).
- **3 API Lambda Functions**:
  - `GetProductsFunction` (`api_products.lambda_handler`) — Read-only `InventoryTable` access.
  - `CreateOrderApiFunction` (`api_create_order.lambda_handler`) — `OrdersTable` (`GetItem`), `IdempotencyTable` (`GetItem`, `PutItem`), and `states:StartExecution` on `OrderProcessingStateMachine`.
  - `GetOrdersApiFunction` (`api_get_orders.lambda_handler`) — Read-only `OrdersTable` (`GetItem`, `Query`, `Scan` including GSIs), `IdempotencyTable` (`GetItem`), and `states:DescribeExecution`.
- **6 Saga Lambda Functions**: `ValidateOrderFunction`, `CreateOrderFunction`, `CheckInventoryFunction`, `ReleaseInventoryFunction`, `ProcessPaymentFunction`, `UpdateOrderStatusFunction`, each scoped with least-privilege DynamoDB permissions.
- **Step Functions State Machine (`OrderProcessingStateMachine`)**: `STANDARD` workflow loaded from `step-functions/order-workflow.asl.json` with `DefinitionSubstitutions` binding the 6 Saga Lambda ARNs and `LambdaInvokePolicy` permissions.
- **4 DynamoDB Tables (`PAY_PER_REQUEST`)**:

| Table | Partition Key (PK) | Sort Key (SK) | GSIs |
| :--- | :--- | :--- | :--- |
| `OrdersTable` | `orderId` (`S`) | `recordType` (`S`) | `CustomerOrdersIndex` (`customerId`, `createdAt`), `StatusOrdersIndex` (`status`, `updatedAt`) |
| `InventoryTable` | `productId` (`S`) | `warehouseId` (`S`) | — |
| `PaymentsTable` | `transactionId` (`S`) | `orderId` (`S`) | `OrderPaymentsIndex` (`orderId`, `createdAt`) |
| `IdempotencyTable` | `idempotencyKey` (`S`) | `scope` (`S`) | — |

---

## Environment Variables

| Variable | Values / Default | Purpose |
| :--- | :--- | :--- |
| `ORDERFLOW_STORAGE_BACKEND` | `memory` (local default), `sqlite`, `dynamodb` (SAM / Lambda default) | Explicit repository selection; `dynamodb` fails closed without silent fallback. |
| `ORDERFLOW_SQLITE_PATH` | `./.local/orderflow.db` | Local SQLite file path when `ORDERFLOW_STORAGE_BACKEND=sqlite`. |
| `ORDERS_TABLE` | SAM `!Ref OrdersTable` | DynamoDB Orders table name. |
| `INVENTORY_TABLE` | SAM `!Ref InventoryTable` | DynamoDB Inventory table name. |
| `PAYMENTS_TABLE` | SAM `!Ref PaymentsTable` | DynamoDB Payments table name. |
| `IDEMPOTENCY_TABLE` | SAM `!Ref IdempotencyTable` | DynamoDB Idempotency table name. |
| `STATE_MACHINE_ARN` | SAM `!Ref OrderProcessingStateMachine` | Step Functions state machine ARN for API handlers. |
| `AWS_REGION` | Lambda runtime default | Optional AWS region override for `boto3` clients. |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` (local dev) | Base URL used by [apiClient.js](../frontend/src/services/apiClient.js) to call `/products` and `/orders`. |

---

## Post-Deployment Note

After deploying `infrastructure/template.yaml` in a real AWS environment, `InventoryTable` must be seeded with the initial product stock items (`warehouseId = "DEFAULT"`) matching [catalog.json](schemas/catalog.json) before placing orders.
