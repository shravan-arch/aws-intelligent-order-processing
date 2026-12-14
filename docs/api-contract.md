# OrderFlow API & Data Contracts

This document defines the canonical data contracts and HTTP API specification shared across the OrderFlow frontend, API Gateway HTTP API, AWS Lambda handlers, persistence layer, and AWS Step Functions Saga workflow.

## 1. Canonical Order Schema

JSON Schema: [order.schema.json](schemas/order.schema.json)  
Catalog Definition: [catalog.json](schemas/catalog.json)

### Order Input Payload

| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `orderId` | `string` | Yes | Non-empty, non-whitespace | Unique order identifier (e.g., `ORD-1043`) |
| `customerId` | `string` | Yes | Non-empty, non-whitespace | Unique customer identifier (e.g., `CUST-101`) |
| `customerName` | `string` | No | Non-empty string | Optional customer display name |
| `items` | `array` | Yes | `minItems: 1` | Line items in the order |
| `items[].productId` | `string` | Yes | Must exist in catalog | Product SKU (`LAPTOP001`, `MONITOR001`, `KEYBOARD001`, `HEADPHONE001`, `MOUSE001`) |
| `items[].quantity` | `integer` | Yes | Strictly integer `>= 1` | Requested unit count |
| `totalAmount` | `number` | No | Finite number `> 0` | Optional client display amount; always overridden server-side from catalog prices |

---

## 2. HTTP API Gateway Endpoints

### 2.1 `GET /products` (`api_products.py`)

Returns the canonical product catalogue (`INR`) and persisted `availableStock`.

**Response `200 OK`**:
```json
{
  "currency": "INR",
  "paymentTransactionLimit": 100000,
  "products": [
    {
      "productId": "LAPTOP001",
      "name": "Laptop",
      "unitPrice": 65000,
      "currency": "INR",
      "availableStock": 10
    }
  ]
}
```
**Errors**: `503 Service Unavailable` if inventory repository is unavailable.

---

### 2.2 `POST /orders` (`api_create_order.py`)

Validates the canonical payload, calculates authoritative `totalAmount` from catalog prices, checks order idempotency, and starts the Step Functions Saga workflow.

**Request Body**:
```json
{
  "orderId": "ORD-1043",
  "customerId": "CUST-501",
  "customerName": "Aarav Nair",
  "items": [
    { "productId": "LAPTOP001", "quantity": 1 },
    { "productId": "MOUSE001", "quantity": 2 }
  ]
}
```

**Responses**:
- **`202 Accepted`** (New Saga execution started):
  ```json
  {
    "orderId": "ORD-1043",
    "executionArn": "arn:aws:states:...:execution:...",
    "status": "PROCESSING",
    "workflowStatus": "RUNNING",
    "totalAmount": 67400,
    "currency": "INR",
    "idempotentReplay": false
  }
  ```
- **`200 OK`** (Idempotent replay for identical `orderId` + payload):
  Includes `"idempotentReplay": true`, current `status`, `workflowStatus`, and `executionArn`.
- **`400 Bad Request`**: Malformed JSON, non-object body, missing fields, empty IDs, unknown SKUs, invalid quantities, or invalid `totalAmount` (`bool`/`NaN`/`Infinity`/`<= 0`).
- **`409 Conflict`**: Same `orderId` submitted with different order items/details.
- **`502 Bad Gateway`**: Step Functions failed to start execution (safe error message; no stack traces or internal ARNs exposed).
- **`503 Service Unavailable`**: Missing `STATE_MACHINE_ARN` or persistence service unavailable.

---

### 2.3 `GET /orders` (`api_get_orders.py`)

Lists persisted orders sorted newest-first, omitting internal persistence fields (`requestHash`, `recordType`).

**Query Parameters**:
- `status` (optional): One of `PENDING`, `VALIDATED`, `PROCESSING`, `COMPLETED`, `REJECTED`, `OUT_OF_STOCK`, `PAYMENT_REJECTED`, `FAILED`.
- `limit` (optional): Integer `1`–`100` (default `50`).
- `nextToken` (optional): Opaque base64 pagination cursor returned by a previous page.

**Response `200 OK`**:
```json
{
  "orders": [
    {
      "orderId": "ORD-1043",
      "customerId": "CUST-501",
      "items": [{ "productId": "LAPTOP001", "quantity": 1 }],
      "totalAmount": 65000,
      "currency": "INR",
      "status": "COMPLETED",
      "workflowStatus": "SUCCEEDED",
      "executionArn": "...",
      "createdAt": "2026-12-14T09:00:00Z",
      "updatedAt": "2026-12-14T09:00:01Z"
    }
  ],
  "count": 1,
  "nextToken": "..."
}
```
`nextToken` is omitted when there are no further pages.
**Errors**: `400 Bad Request` on invalid `status`, `limit`, or `nextToken`; `503 Service Unavailable` on storage failure.

---

### 2.4 `GET /orders/{orderId}` (`api_get_orders.py`)

Retrieves a single persisted order, its workflow status (from Step Functions `DescribeExecution` when available, or derived safely from order status), status history, and sanitized payment summary.

**Responses**:
- **`200 OK`**: `{ "order": { ... } }` (returns `status: "PENDING"` / `workflowStatus: "RUNNING"` if execution was started and `CreateOrder` has not yet committed).
- **`400 Bad Request`**: Whitespace-only `orderId`.
- **`404 Not Found`**: `{ "error": "Order not found", "orderId": "..." }`.

---

### 2.5 Extended Operational, Account & Inventory Endpoints

When `ORDERFLOW_AUTH_REQUIRED=true`, protected routes require either:
- **Local mode (`ORDERFLOW_AUTH_MODE=local`)**: `Authorization: Bearer <token>` issued by `POST /auth/register` or `POST /auth/login`.
- **Cognito mode (`ORDERFLOW_AUTH_MODE=cognito`)**: Verified API Gateway HTTP API JWT authorizer claims (`requestContext.authorizer.jwt.claims.sub`). User identity is never trusted from client request bodies.

| Method | Path | Handler | Purpose |
|---|---|---|---|
| `GET` | `/products/{productId}` | `api_products.py` | Product details and recent stock movements |
| `POST` | `/products/{productId}/adjust-stock` | `api_products.py` | Atomic stock adjustment (`delta`, `reason`), records movement, activity, and `LOW_STOCK` notification |
| `GET` | `/customers` | `api_customers.py` | Owner-scoped customer directory aggregated with order counts & spending |
| `POST` | `/customers` | `api_customers.py` | Create owner-scoped customer (`customerId`, `name`, optional contact fields) |
| `GET` | `/customers/{customerId}` | `api_customers.py` | Customer profile + owner-scoped order history |
| `PUT` | `/customers/{customerId}` | `api_customers.py` | Update owner-scoped customer record |
| `GET` | `/notifications` | `api_notifications.py` | List owner-scoped notifications + `unreadCount` (`unreadOnly`, `limit`) |
| `POST` | `/notifications/{notificationId}/read` | `api_notifications.py` | Mark single notification as read |
| `POST` | `/notifications/read-all` | `api_notifications.py` | Mark all owner notifications as read |
| `GET` | `/activity` | `api_activity.py` | Owner-scoped operational audit feed (`eventType`, `limit`) |
| `POST` | `/auth/register` | `api_auth.py` | Local user registration (PBKDF2-HMAC-SHA256 + opaque session token) |
| `POST` | `/auth/login` | `api_auth.py` | Local user sign-in |
| `POST` | `/auth/logout` | `api_auth.py` | Revoke Bearer session token |
| `GET` | `/auth/me` | `api_auth.py` | Inspect authenticated user context (`user`, `authMode`) |
| `GET` / `PUT` | `/profile` | `api_account.py` | Read or update authenticated user profile (`name`, `jobTitle`, `company`, `phone`) |
| `POST` | `/profile/password` | `api_account.py` | Update password in `local` mode (Cognito handles passwords externally in `cognito` mode) |
| `GET` / `PUT` | `/settings` | `api_account.py` | Read or persist density, pagination, workflow polling, and notification preferences |

---

## 3. Internal Saga Lambda Contracts

- **`validate_order`**: Validates payload & computes catalog `totalAmount`.
- **`create_order`**: Persists order in `PROCESSING` status with SHA-256 `requestHash` idempotency (`CREATED`, `DUPLICATE_ORDER`, `IDEMPOTENCY_CONFLICT`).
- **`check_inventory`**: Aggregates duplicate SKUs and atomically reserves stock when `orderId` is provided (`AVAILABLE`/`RESERVED` or `OUT_OF_STOCK`).
- **`release_inventory`**: Idempotent Saga compensation releasing reserved stock at most once (`RELEASED`, `ALREADY_RELEASED`, `NO_RESERVATION`).
- **`process_payment`**: **Simulated** payment authorization (`<= 100000 INR`) generating unique `TXN-<12HEX>` IDs with idempotent transaction persistence (`PAYMENT_SUCCESS` / `PAYMENT_REJECTED`, `simulated: true`).
- **`update_order_status`**: Persists terminal/intermediate order status transitions and history entries (`UPDATED` / `NOT_FOUND`).
