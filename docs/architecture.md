# OrderFlow Architecture Overview

## Repository Structure

```text
aws-intelligent-order-processing/
├── backend/
│   └── lambda/
│       ├── shared/
│       │   ├── __init__.py
│       │   ├── catalog.py          # Authoritative catalog, pricing & simulated stock
│       │   └── validation.py       # Shared type-safe validation & SKU aggregation
│       ├── validate_order.py       # Order schema validation + server-side pricing
│       ├── check_inventory.py      # Aggregated stock verification
│       └── process_payment.py      # Simulated payment authorization
├── docs/
│   ├── schemas/
│   │   ├── catalog.json            # Canonical catalog specification
│   │   └── order.schema.json       # JSON Schema (2020-12) for OrderFlow orders
│   ├── api-contract.md             # Lambda & planned REST API contracts
│   └── architecture.md             # System architecture & directory guide
├── frontend/
│   └── src/
│       ├── components/             # Reusable UI components (Sidebar, Topbar, Modal, Table, Chart)
│       ├── data/                   # Canonical catalog & local sample dataset
│       ├── pages/                  # Page views (Overview, Orders, Workflow Monitor, Analytics)
│       ├── schemas/                # Frontend canonical order builder & validation
│       ├── App.jsx                 # Root layout & state orchestration
│       └── main.jsx
├── step-functions/
│   └── order-workflow.asl.json     # AWS Step Functions state machine definition
├── tests/
│   ├── sample-orders.json          # Canonical sample order fixture
│   └── test_order_processing.py    # Python unittest suite
└── infrastructure/                 # Reserved for Phase 3 IaC (SAM/CDK/Terraform)
```

## Step Functions Workflow Flow

`ValidateOrder` (`validate_order.py`)
→ `CheckValidation` (`status == "VALIDATED"`)
→ `CheckInventory` (`check_inventory.py`)
→ `CheckInventoryResult` (`status == "AVAILABLE"`)
→ `ProcessPayment` (`process_payment.py`)
→ `CheckPayment` (`status == "PAYMENT_SUCCESS"`)
→ `OrderConfirmed` (`Succeed`)

Transient Lambda service errors retry up to 3 times with exponential backoff (`IntervalSeconds: 2`, `BackoffRate: 2`). Uncaught task failures route to `WorkflowTechnicalFailure`.
