# OrderFlow API & Data Contracts

This document defines the canonical data contracts shared across the OrderFlow frontend, planned API Gateway endpoints, AWS Lambda handlers, persistence layer, and AWS Step Functions Saga workflow.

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

## 2. AWS Lambda Contracts

### 2.1 `validate_order` (`backend/lambda/validate_order.py`)
Validates schema, rejects booleans/`NaN`/`Infinity`/empty identifiers/unknown SKUs, and computes `totalAmount` from catalog prices.
- **Success**: `{ "status": "VALIDATED", "orderId", "customerId", "items", "totalAmount", "currency": "INR", "message" }`
- **Failure**: `{ "status": "REJECTED", "reason", ... }`

### 2.2 `create_order` (`backend/lambda/create_order.py`)
Persists validated order in `PROCESSING` status with SHA-256 request hash idempotency.
- **New Order**: `{ "status": "CREATED", "orderId", "orderStatus": "PROCESSING", "totalAmount", "currency", "createdAt", "idempotentReplay": false, "storageBackend" }`
- **Duplicate Replay**: `{ "status": "DUPLICATE_ORDER", "orderId", "orderStatus", "idempotentReplay": true, ... }`
- **Payload Conflict**: `{ "status": "IDEMPOTENCY_CONFLICT", "orderId", "orderStatus", "reason" }`

### 2.3 `check_inventory` (`backend/lambda/check_inventory.py`)
Aggregates duplicate `productId` entries. When `orderId` is provided, atomically reserves stock with idempotency; without `orderId`, performs a read-only availability check.
- **Available / Reserved**: `{ "status": "AVAILABLE", "reservationStatus": "RESERVED" | "ALREADY_RESERVED", "orderId", "checkedItems", "idempotentReplay", "storageBackend" }`
- **Insufficient Stock**: `{ "status": "OUT_OF_STOCK", "unavailableItems", "checkedItems" }`

### 2.4 `release_inventory` (`backend/lambda/release_inventory.py`)
Saga compensation handler that releases reserved stock at most once per `orderId`.
- **Outcomes**: `"RELEASED"` | `"ALREADY_RELEASED"` | `"NO_RESERVATION"` | `"REJECTED"`, with `releasedItems` and `idempotentReplay`.

### 2.5 `process_payment` (`backend/lambda/process_payment.py`)
**Simulated payment authorization** (no real money or external payment gateway). Generates unique `TXN-<12HEX>` identifiers and persists idempotent transaction records.
- **Success (`<= 100000 INR`)**: `{ "status": "PAYMENT_SUCCESS", "orderId", "amount", "currency", "transactionId", "simulated": true, "idempotentReplay", "createdAt" }`
- **Rejected (`> 100000 INR` or invalid)**: `{ "status": "PAYMENT_REJECTED", "orderId", "amount", "currency", "transactionId", "simulated": true, "reason", "idempotentReplay" }`

### 2.6 `update_order_status` (`backend/lambda/update_order_status.py`)
Persists canonical order status updates (`COMPLETED`, `OUT_OF_STOCK`, `PAYMENT_REJECTED`, `REJECTED`, `FAILED`) and appends timestamped audit history entries.
- **Success**: `{ "status": "UPDATED", "orderId", "orderStatus", "updatedAt", "storageBackend" }`
- **Missing Order**: `{ "status": "NOT_FOUND", "orderId", "reason" }`

---

## 3. Planned REST API Contract (Phase 3 Target)

These endpoints are defined for Phase 3 API Gateway + AWS deployment (not yet deployed):

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/products` | List canonical product catalog & stock |
| `POST` | `/orders` | Validate & start Step Functions Saga execution |
| `GET` | `/orders` | List persisted orders |
| `GET` | `/orders/{orderId}` | Retrieve order status, history, and payment transaction |
