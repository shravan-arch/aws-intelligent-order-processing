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

## 3. Internal Saga Lambda Contracts

- **`validate_order`**: Validates payload & computes catalog `totalAmount`.
- **`create_order`**: Persists order in `PROCESSING` status with SHA-256 `requestHash` idempotency (`CREATED`, `DUPLICATE_ORDER`, `IDEMPOTENCY_CONFLICT`).
- **`check_inventory`**: Aggregates duplicate SKUs and atomically reserves stock when `orderId` is provided (`AVAILABLE`/`RESERVED` or `OUT_OF_STOCK`).
- **`release_inventory`**: Idempotent Saga compensation releasing reserved stock at most once (`RELEASED`, `ALREADY_RELEASED`, `NO_RESERVATION`).
- **`process_payment`**: **Simulated** payment authorization (`<= 100000 INR`) generating unique `TXN-<12HEX>` IDs with idempotent transaction persistence (`PAYMENT_SUCCESS` / `PAYMENT_REJECTED`, `simulated: true`).
- **`update_order_status`**: Persists terminal/intermediate order status transitions and history entries (`UPDATED` / `NOT_FOUND`).
