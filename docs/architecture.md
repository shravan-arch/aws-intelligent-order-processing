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

- **API Gateway HTTP API (`OrderFlowHttpApi`)**: Exposes product/inventory routes, order creation/monitoring routes, customer CRUD routes, notifications, activity log, local auth routes, and profile/settings routes with parameterized CORS (`CorsAllowOrigin`, including `GET,POST,PUT,PATCH,OPTIONS` and `Authorization,Idempotency-Key` headers).
- **8 API Lambda Functions**:
  - `GetProductsFunction` (`api_products.lambda_handler`) — Inventory reads/adjustments (`InventoryTable`), `IdempotencyTable`, `AppDataTable`.
  - `CreateOrderApiFunction` (`api_create_order.lambda_handler`) — `OrdersTable` (`GetItem`), `IdempotencyTable`, `AppDataTable` (session/auth lookup), and `states:StartExecution` on `OrderProcessingStateMachine`.
  - `GetOrdersApiFunction` (`api_get_orders.lambda_handler`) — Owner-scoped reads (`OrdersTable`, `PaymentsTable`, `IdempotencyTable`, `AppDataTable`) and `states:DescribeExecution`.
  - `CustomersApiFunction` (`api_customers.lambda_handler`) — Customer directory/order aggregation (`AppDataTable`, `OrdersTable`).
  - `NotificationsApiFunction` (`api_notifications.lambda_handler`) — Owner-scoped alerts & read state (`AppDataTable`).
  - `ActivityApiFunction` (`api_activity.lambda_handler`) — Owner-scoped audit log (`AppDataTable`).
  - `AuthApiFunction` (`api_auth.lambda_handler`) — Local registration/login/logout & `/auth/me` inspection (`AppDataTable`).
  - `AccountApiFunction` (`api_account.lambda_handler`) — Profile & settings persistence (`AppDataTable`).
- **6 Saga Lambda Functions**: `ValidateOrderFunction`, `CreateOrderFunction`, `CheckInventoryFunction`, `ReleaseInventoryFunction`, `ProcessPaymentFunction`, `UpdateOrderStatusFunction`, each preserving `ownerId` and emitting operational activity/notification records to `AppDataTable`.
- **Step Functions State Machine (`OrderProcessingStateMachine`)**: `STANDARD` workflow loaded from `step-functions/order-workflow.asl.json` with `DefinitionSubstitutions` binding the 6 Saga Lambda ARNs and `LambdaInvokePolicy` permissions.
- **5 DynamoDB Tables (`PAY_PER_REQUEST`)**:

| Table | Partition Key (PK) | Sort Key (SK) | GSIs |
| :--- | :--- | :--- | :--- |
| `OrdersTable` | `orderId` (`S`) | `recordType` (`S`) | `CustomerOrdersIndex` (`customerId`, `createdAt`), `StatusOrdersIndex` (`status`, `updatedAt`) |
| `InventoryTable` | `productId` (`S`) | `warehouseId` (`S`) | — (also stores `MOVEMENT#<timestamp>#<id>` stock audit rows) |
| `PaymentsTable` | `transactionId` (`S`) | `orderId` (`S`) | `OrderPaymentsIndex` (`orderId`, `createdAt`) |
| `IdempotencyTable` | `idempotencyKey` (`S`) | `scope` (`S`) | — |
| `AppDataTable` | `pk` (`S`) | `sk` (`S`) | — (stores `USER#<id>` profiles/customers/notifications/activity/settings, `EMAIL#<email>` lookup, and `SESSION#<token>`) |

---

## Environment Variables

| Variable | Values / Default | Purpose |
| :--- | :--- | :--- |
| `ORDERFLOW_STORAGE_BACKEND` | `memory` (Lambda default unless configured), `sqlite`, `dynamodb` (SAM default) | Explicit repository selection; `dynamodb` fails closed without silent fallback. |
| `ORDERFLOW_SQLITE_PATH` | `./.local/orderflow.db` | Local SQLite file path when `ORDERFLOW_STORAGE_BACKEND=sqlite`. |
| `ORDERFLOW_AUTH_MODE` | `local` (default) \| `cognito` | Controls session resolution (server-side Bearer sessions vs verified API Gateway Cognito JWT claims). |
| `ORDERFLOW_AUTH_REQUIRED` | `false` (unit tests), `true` (`local_server.py` & SAM `AuthRequired` parameter) | Fail-closed enforcement requiring verified auth before serving API routes. |
| `ORDERS_TABLE` | SAM `!Ref OrdersTable` | DynamoDB Orders table name. |
| `INVENTORY_TABLE` | SAM `!Ref InventoryTable` | DynamoDB Inventory table name. |
| `PAYMENTS_TABLE` | SAM `!Ref PaymentsTable` | DynamoDB Payments table name. |
| `IDEMPOTENCY_TABLE` | SAM `!Ref IdempotencyTable` | DynamoDB Idempotency table name. |
| `APP_DATA_TABLE` | SAM `!Ref AppDataTable` | DynamoDB AppData single-table entity store for auth, customers, notifications, activity & settings. |
| `STATE_MACHINE_ARN` | SAM `!Ref OrderProcessingStateMachine` | Step Functions state machine ARN for API handlers. |
| `AWS_REGION` | Lambda runtime default | Optional AWS region override for `boto3` clients. |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` (local dev) | Base URL used by [apiClient.js](../frontend/src/services/apiClient.js). |

### Future AWS Cognito Integration Prerequisites (Prepared, Not Deployed)

- Provision an Amazon Cognito User Pool & App Client, and attach an API Gateway HTTP API `JwtAuthorizer` to protected routes.
- Set SAM parameters `AuthMode=cognito` and `AuthRequired=true` (setting `ORDERFLOW_AUTH_MODE=cognito` on Lambdas).
- Replace local `/auth/register` and `/auth/login` token storage in the frontend with Cognito Hosted UI or Amplify/OAuth2 PKCE tokens passed in `Authorization: Bearer <jwt>`.

---

## Post-Deployment Note

After deploying `infrastructure/template.yaml` in a real AWS environment, `InventoryTable` must be seeded with the initial product stock items (`warehouseId = "DEFAULT"`) matching [catalog.json](schemas/catalog.json) before placing orders.
