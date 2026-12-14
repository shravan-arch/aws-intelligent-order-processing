# OrderFlow API & Data Contracts

This document defines the canonical data contracts shared across the OrderFlow frontend, planned API Gateway endpoints, AWS Lambda handlers, and AWS Step Functions workflow.

## 1. Canonical Order Schema

JSON Schema: [order.schema.json](schemas/order.schema.json)  
Catalog Definition: [catalog.json](schemas/catalog.json)

### Order Input Payload (Client → API / `ValidateOrder`)

| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `orderId` | `string` | Yes | Non-empty, non-whitespace | Unique order identifier (e.g., `ORD-1043`) |
| `customerId` | `string` | Yes | Non-empty, non-whitespace | Unique customer identifier (e.g., `CUST-101`) |
| `customerName` | `string` | No | Non-empty string | Optional customer display name (UI metadata) |
| `items` | `array` | Yes | `minItems: 1` | Line items in the order |
| `items[].productId` | `string` | Yes | Must exist in catalog | Product SKU (`LAPTOP001`, `MONITOR001`, `KEYBOARD001`, `HEADPHONE001`, `MOUSE001`) |
| `items[].quantity` | `integer` | Yes | Strictly integer `>= 1` (booleans rejected) | Requested unit count |
| `totalAmount` | `number` | No | Finite number `> 0` (booleans/NaN/Infinity rejected) | Optional client-side display amount. **Never trusted**: `validate_order` recalculates the authoritative total from catalog prices. |

### Product Catalog (`INR`)

| `productId` | Name | Unit Price (`INR`) | Simulated Initial Stock |
| :--- | :--- | ---: | ---: |
| `LAPTOP001` | Laptop | 65,000 | 10 |
| `MONITOR001` | Monitor | 18,000 | 5 |
| `KEYBOARD001` | Keyboard | 3,500 | 15 |
| `HEADPHONE001` | Headphones | 4,500 | 20 |
| `MOUSE001` | Mouse | 1,200 | 25 |

- Currency: `INR`
- Simulated payment transaction limit: `100,000 INR` (`PAYMENT_TRANSACTION_LIMIT`)

---

## 2. AWS Lambda Contracts

### 2.1 `validate_order` (`backend/lambda/validate_order.py`)

**Input**: Canonical order input payload.

**Success Response (`VALIDATED`)**:
```json
{
  "status": "VALIDATED",
  "orderId": "ORD001",
  "customerId": "CUST001",
  "items": [
    { "productId": "LAPTOP001", "quantity": 1 },
    { "productId": "MOUSE001", "quantity": 3 }
  ],
  "totalAmount": 68600,
  "currency": "INR",
  "message": "Order validation successful"
}
```

**Rejection Response (`REJECTED`)**:
```json
{
  "status": "REJECTED",
  "reason": "Missing required fields",
  "missingFields": ["customerId", "items"]
}
```
Validation rejects non-object events, missing fields, empty/whitespace IDs, invalid item objects, unknown `productId`s, non-integer/boolean/non-positive quantities, and boolean/`NaN`/`Infinity`/non-positive `totalAmount`.

---

### 2.2 `check_inventory` (`backend/lambda/check_inventory.py`)

**Input**: `{ "items": [{ "productId": "...", "quantity": 1 }] }` (receives `$.validation.Payload` in Step Functions).  
Duplicate `productId` entries across line items are **aggregated** before checking available stock.

**Available Response (`AVAILABLE`)**:
```json
{
  "status": "AVAILABLE",
  "checkedItems": [
    { "productId": "LAPTOP001", "requestedQuantity": 1, "availableQuantity": 10 }
  ],
  "message": "All requested products are available"
}
```

**Out of Stock Response (`OUT_OF_STOCK`)**:
```json
{
  "status": "OUT_OF_STOCK",
  "unavailableItems": ["LAPTOP001"],
  "checkedItems": [
    { "productId": "LAPTOP001", "requestedQuantity": 12, "availableQuantity": 10 }
  ]
}
```

**Malformed Input Response (`REJECTED`)**:
```json
{
  "status": "REJECTED",
  "reason": "Invalid product ID or quantity"
}
```

---

### 2.3 `process_payment` (`backend/lambda/process_payment.py`)

**Input**: `{ "orderId": "...", "totalAmount": 68600 }` (receives `$.validation.Payload` in Step Functions).

**Success Response (`PAYMENT_SUCCESS`)**:
```json
{
  "status": "PAYMENT_SUCCESS",
  "orderId": "ORD001",
  "amount": 68600,
  "currency": "INR",
  "transactionId": "TXN-ORD001",
  "message": "Payment authorized successfully"
}
```

**Rejection Response (`PAYMENT_REJECTED`)**:
```json
{
  "status": "PAYMENT_REJECTED",
  "orderId": "ORD001",
  "reason": "Payment amount exceeds transaction limit"
}
```

---

## 3. Planned REST API Contract (Phase 3 Target)

These endpoints are defined as the integration contract for Phase 2/3 API Gateway + DynamoDB + Step Functions implementation (not yet deployed):

| Method | Path | Purpose | Request / Response |
| :--- | :--- | :--- | :--- |
| `GET` | `/products` | List canonical product catalog | Returns `catalog.json` products |
| `POST` | `/orders` | Submit a new order & start workflow | Accepts canonical Order Input (`orderId` optional if server-generated); returns `202 Accepted` with `orderId`, `executionArn`, `totalAmount`, `status: "PROCESSING"` |
| `GET` | `/orders` | List orders for dashboard | Supports optional `?status=` and `?q=` filters |
| `GET` | `/orders/{orderId}` | Retrieve single order & workflow state | Returns order details + latest Step Functions stage status |
