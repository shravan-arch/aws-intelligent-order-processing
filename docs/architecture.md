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
│       │   └── repository_factory.py   # Explicit storage backend selection (fail-closed)
│       ├── validate_order.py           # Schema validation & catalog pricing calculation
│       ├── create_order.py             # Idempotent order creation (PROCESSING)
│       ├── check_inventory.py          # Atomic inventory reservation / availability check
│       ├── release_inventory.py        # Idempotent Saga compensation (release reserved stock)
│       ├── process_payment.py          # Simulated payment authorization + idempotent records
│       └── update_order_status.py      # Order status transition & audit history persistence
├── docs/
│   ├── schemas/
│   │   ├── catalog.json
│   │   └── order.schema.json
│   ├── api-contract.md
│   └── architecture.md
├── frontend/                           # React + Vite dashboard
├── step-functions/
│   └── order-workflow.asl.json         # AWS Step Functions Saga state machine
├── tests/
│   ├── sample-orders.json
│   ├── test_order_processing.py        # Validation, pricing, inventory & payment unit tests
│   └── test_persistence_and_saga.py    # Persistence, concurrency, compensation & ASL Saga tests
└── infrastructure/                     # Reserved for Phase 3 IaC (SAM/CDK/Terraform)
```

---

## DynamoDB Data Model (Production Target)

The persistence layer separates business logic (`backend/lambda/*.py`) from database access (`OrderFlowRepository`). Four DynamoDB tables are defined for Phase 3 provisioning:

| Table | Partition Key (PK) | Sort Key (SK) | Key Attributes & Access Patterns |
| :--- | :--- | :--- | :--- |
| `ORDERS_TABLE` | `orderId` (`S`) | `recordType` (`S`, `"METADATA"`) | `customerId`, `items`, `totalAmount`, `currency`, `status`, `requestHash`, `history`, `createdAt`, `updatedAt`. Recommended GSIs: `CustomerOrdersIndex` (`customerId`, `createdAt`), `StatusOrdersIndex` (`status`, `updatedAt`). |
| `INVENTORY_TABLE` | `productId` (`S`) | `warehouseId` (`S`, `"DEFAULT"`) | `availableStock`, `reservedStock`, `updatedAt`. Updated atomically via `TransactWriteItems` with `ConditionExpression: attribute_exists(productId) AND availableStock >= :qty`. |
| `PAYMENTS_TABLE` | `transactionId` (`S`) | `orderId` (`S`) | `amount`, `currency`, `status`, `reason`, `simulated`, `idempotencyKey`, `createdAt`. Recommended GSI: `OrderPaymentsIndex` (`orderId`, `createdAt`). |
| `IDEMPOTENCY_TABLE` | `idempotencyKey` (`S`) | `scope` (`S`) | Keys: `ORDER#<orderId>` (`ORDER_CREATE`), `INV_RESERVE#<orderId>` (`INVENTORY`), `PAYMENT#<orderId>` (`PAYMENT`). Stores `requestHash`, `reservationStatus` (`RESERVED`/`RELEASED`), and cached `responsePayload`. |

---

## Step Functions Saga Workflow & Transitions

Defined in [order-workflow.asl.json](../step-functions/order-workflow.asl.json) with parameterized Lambda ARNs (`${...LambdaArn}`):

1. **`ValidateOrder` → `CheckValidation`**: Validates payload, SKUs, and quantities; calculates `totalAmount` from catalog. Invalid orders end at `OrderRejected`.
2. **`CreateOrder` → `CheckOrderCreated`**: Persists order with `status = "PROCESSING"` and checks idempotency. Duplicate payloads end at `DuplicateOrderRejected`; conflicting payloads end at `OrderConflictRejected`.
3. **`ReserveInventory` → `CheckInventoryResult`**: Atomically reserves aggregated SKU quantities.
   - `OUT_OF_STOCK` → `PersistOutOfStockStatus` → `OrderRejected`.
   - Unexpected error → `PersistTechnicalFailure` → `WorkflowTechnicalFailure`.
4. **`ProcessPayment` → `CheckPayment`**: Runs simulated payment authorization with idempotency and unique `TXN-...` generation.
   - `PAYMENT_REJECTED` → `ReleaseInventoryOnPaymentFailure` (compensation) → `PersistPaymentFailedStatus` → `PaymentFailed`.
   - Exhausted retries / technical error → `CompensateInventoryOnTechnicalFailure` (compensation) → `PersistTechnicalFailure` → `WorkflowTechnicalFailure`.
5. **`CompleteOrder` → `OrderConfirmed`**: Persists `status = "COMPLETED"` with payment metadata and succeeds.

---

## Storage Backends & Environment Variables

| Variable | Values / Default | Purpose |
| :--- | :--- | :--- |
| `ORDERFLOW_STORAGE_BACKEND` | `memory` (default locally), `sqlite`, `dynamodb` (default in AWS Lambda) | Explicit repository selection. `dynamodb` fails closed if `boto3` or table names are missing; it never falls back silently to local memory. |
| `ORDERFLOW_SQLITE_PATH` | `./.local/orderflow.db` | File path when `ORDERFLOW_STORAGE_BACKEND=sqlite`. |
| `ORDERS_TABLE` | Required for `dynamodb` | DynamoDB Orders table name. |
| `INVENTORY_TABLE` | Required for `dynamodb` | DynamoDB Inventory table name. |
| `PAYMENTS_TABLE` | Required for `dynamodb` | DynamoDB Payments table name. |
| `IDEMPOTENCY_TABLE` | Required for `dynamodb` | DynamoDB Idempotency table name. |
| `AWS_REGION` | Optional | AWS region for `boto3` DynamoDB client. |

## Future AWS Deployment Requirements (Phase 3)

- IaC template (AWS SAM or CDK in `infrastructure/`) provisioning the 4 DynamoDB tables, seed inventory items, 6 Lambda functions, Step Functions state machine, and least-privilege IAM roles (`dynamodb:GetItem`, `PutItem`, `UpdateItem`, `ConditionCheckItem`, `lambda:InvokeFunction`).
- API Gateway HTTP/REST API exposing order submission and query endpoints.
