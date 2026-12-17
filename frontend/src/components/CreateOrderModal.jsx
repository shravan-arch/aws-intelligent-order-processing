import { useState } from "react";
import { CheckCircle2, Plus, RefreshCw, Trash2, X } from "lucide-react";
import {
  PAYMENT_TRANSACTION_LIMIT,
  calculateOrderTotal,
} from "../data/catalog";
import {
  findStockWarnings,
  formatStatusLabel,
  getStatusBadgeClass,
  validateOrderDraft,
} from "../schemas/orderSchema";

function generateOrderId() {
  const randomSuffix = Math.floor(100000 + Math.random() * 900000);
  return `ORD-${randomSuffix}`;
}

function generateIdempotencyKey() {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function CreateOrderModal({
  products,
  productsLoading,
  productsError,
  onRetryProducts,
  onClose,
  onSubmitOrder,
  onViewOrder,
}) {
  const availableCatalog = Array.isArray(products) ? products : [];
  const defaultProductId =
    availableCatalog.find((p) => (p.availableStock ?? 0) > 0)?.productId ??
    availableCatalog[0]?.productId ??
    "";

  const [orderId, setOrderId] = useState(generateOrderId);
  const [customerName, setCustomerName] = useState("");
  const [customerId, setCustomerId] = useState("CUST-101");
  const [selectedItems, setSelectedItems] = useState(() =>
    defaultProductId ? [{ productId: defaultProductId, quantity: 1 }] : []
  );
  const [idempotencyKey, setIdempotencyKey] = useState(generateIdempotencyKey);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [createdResult, setCreatedResult] = useState(null);

  const effectiveItems =
    selectedItems.length > 0
      ? selectedItems
      : defaultProductId
        ? [{ productId: defaultProductId, quantity: 1 }]
        : [];

  const calculatedTotal = calculateOrderTotal(effectiveItems, availableCatalog);
  const exceedsLimit = calculatedTotal > PAYMENT_TRANSACTION_LIMIT;
  const stockWarnings = findStockWarnings({
    items: effectiveItems,
    products: availableCatalog,
  });

  function updateItem(index, field, value) {
    setSelectedItems(() => {
      const base = [...effectiveItems];
      base[index] = {
        ...base[index],
        [field]: field === "quantity" ? Number(value) : value,
      };
      return base;
    });
    setError("");
  }

  function addItemRow() {
    if (!defaultProductId) return;
    setSelectedItems([
      ...effectiveItems,
      { productId: availableCatalog[0]?.productId ?? defaultProductId, quantity: 1 },
    ]);
    setError("");
  }

  function removeItemRow(index) {
    if (effectiveItems.length <= 1) return;
    setSelectedItems(effectiveItems.filter((_, i) => i !== index));
    setError("");
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (submitting || createdResult) return;

    if (availableCatalog.length === 0) {
      setError("Product catalog is not loaded yet. Please retry loading products.");
      return;
    }

    const validationError = validateOrderDraft({
      orderId,
      customerName,
      customerId,
      items: effectiveItems,
      products: availableCatalog,
    });
    if (validationError) {
      setError(validationError);
      return;
    }

    const payload = {
      orderId: orderId.trim(),
      customerId: customerId.trim(),
      items: effectiveItems.map((item) => ({
        productId: item.productId.trim(),
        quantity: Number(item.quantity),
      })),
    };
    if (customerName.trim()) {
      payload.customerName = customerName.trim();
    }

    setSubmitting(true);
    setError("");
    try {
      const result = await onSubmitOrder(payload, { idempotencyKey });
      setCreatedResult(result);
    } catch (err) {
      setError(err?.message || "Failed to submit order.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleResetForNewOrder() {
    setCreatedResult(null);
    setOrderId(generateOrderId());
    setIdempotencyKey(generateIdempotencyKey());
    setError("");
  }

  return (
    <div className="of-modal-backdrop" onClick={submitting ? undefined : onClose}>
      <form
        className="of-modal"
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        noValidate
      >
        <div className="of-modal-header">
          <div>
            <h2>{createdResult ? "Order Submitted" : "Create New Order"}</h2>
            <p>
              {createdResult
                ? "Your order was accepted by the OrderFlow workflow."
                : "Select catalog products and quantities. Backend calculates authoritative totals."}
            </p>
          </div>
          <button
            type="button"
            className="of-icon-btn"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close modal"
          >
            <X size={16} />
          </button>
        </div>

        {createdResult ? (
          <div className="of-form-grid">
            <div className="of-alert success">
              <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <CheckCircle2 size={18} />
                <strong>{createdResult.orderId}</strong>
              </span>
              <span className={`of-badge ${getStatusBadgeClass(createdResult.status)}`}>
                {formatStatusLabel(createdResult.status)}
              </span>
            </div>

            <div className="of-form-row-2">
              <div className="of-card" style={{ padding: 12 }}>
                <span className="of-card-subtitle">Workflow Status</span>
                <div style={{ fontWeight: 700, marginTop: 4 }}>
                  {createdResult.workflowStatus || "RUNNING"}
                </div>
              </div>
              <div className="of-card" style={{ padding: 12 }}>
                <span className="of-card-subtitle">Authoritative Total</span>
                <div style={{ fontWeight: 700, marginTop: 4 }}>
                  ₹{Number(createdResult.totalAmount ?? calculatedTotal).toLocaleString("en-IN")}
                </div>
              </div>
            </div>

            {createdResult.executionArn && (
              <div className="of-alert info">
                <span className="of-mono">Execution: {createdResult.executionArn}</span>
              </div>
            )}

            {createdResult.idempotentReplay && (
              <div className="of-alert warning">
                <span>Idempotent replay returned the existing order without duplicate execution.</span>
              </div>
            )}

            <div className="of-form-row-2">
              <button
                type="button"
                className="of-btn-primary"
                onClick={() => onViewOrder(createdResult.orderId)}
              >
                View Order Details
              </button>
              <button type="button" className="of-btn-secondary" onClick={handleResetForNewOrder}>
                Create Another
              </button>
            </div>
          </div>
        ) : (
          <div className="of-form-grid">
            {productsError && (
              <div className="of-alert error">
                <span>{productsError}</span>
                <button type="button" className="of-btn-ghost" onClick={onRetryProducts}>
                  <RefreshCw size={13} /> Retry
                </button>
              </div>
            )}

            <div className="of-form-row-2">
              <div className="of-field">
                <label htmlFor="orderId">Order ID</label>
                <input
                  id="orderId"
                  className="of-input"
                  required
                  value={orderId}
                  onChange={(e) => {
                    setOrderId(e.target.value);
                    setError("");
                  }}
                  placeholder="ORD-1043"
                />
              </div>
              <div className="of-field">
                <label htmlFor="customerId">Customer ID</label>
                <input
                  id="customerId"
                  className="of-input"
                  required
                  value={customerId}
                  onChange={(e) => {
                    setCustomerId(e.target.value);
                    setError("");
                  }}
                  placeholder="e.g. CUST-101"
                />
              </div>
            </div>

            <div className="of-field">
              <label htmlFor="customerName">Customer name (optional)</label>
              <input
                id="customerName"
                className="of-input"
                value={customerName}
                onChange={(e) => {
                  setCustomerName(e.target.value);
                  setError("");
                }}
                placeholder="Enter customer name"
              />
            </div>

            <div className="of-field">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <label>Order items</label>
                <button
                  type="button"
                  className="of-btn-ghost"
                  onClick={addItemRow}
                  disabled={availableCatalog.length === 0 || submitting}
                >
                  <Plus size={14} /> Add item
                </button>
              </div>

              {productsLoading && availableCatalog.length === 0 ? (
                <p className="of-card-subtitle">Loading catalog from backend...</p>
              ) : (
                <div style={{ display: "grid", gap: 8 }}>
                  {effectiveItems.map((item, index) => (
                    <div
                      key={`${item.productId}-${index}`}
                      style={{
                        display: "grid",
                        gridTemplateColumns: "1fr 84px auto",
                        gap: 8,
                        alignItems: "center",
                      }}
                    >
                      <select
                        className="of-select"
                        aria-label={`Product ${index + 1}`}
                        value={item.productId}
                        disabled={submitting}
                        onChange={(e) => updateItem(index, "productId", e.target.value)}
                      >
                        {availableCatalog.map((product) => (
                          <option key={product.productId} value={product.productId}>
                            {product.name} — ₹{product.unitPrice.toLocaleString("en-IN")} (
                            {typeof product.availableStock === "number"
                              ? `${product.availableStock} in stock`
                              : "stock unknown"}
                            )
                          </option>
                        ))}
                      </select>
                      <input
                        className="of-input"
                        aria-label={`Quantity ${index + 1}`}
                        type="number"
                        min="1"
                        step="1"
                        disabled={submitting}
                        value={item.quantity}
                        onChange={(e) => updateItem(index, "quantity", e.target.value)}
                      />
                      {effectiveItems.length > 1 && (
                        <button
                          type="button"
                          className="of-icon-btn"
                          onClick={() => removeItemRow(index)}
                          disabled={submitting}
                          aria-label="Remove item"
                        >
                          <Trash2 size={15} />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div
              className="of-card"
              style={{
                padding: "12px 14px",
                background: "#FAFAFA",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
              }}
            >
              <span style={{ fontSize: 12.5, color: "#737373", fontWeight: 500 }}>
                Estimated total (INR) · Backend authoritative
              </span>
              <strong style={{ fontSize: 16 }}>
                ₹{calculatedTotal.toLocaleString("en-IN")}
              </strong>
            </div>

            {stockWarnings.length > 0 && (
              <div className="of-alert warning">
                <span>{stockWarnings.join(" ")}</span>
              </div>
            )}

            {exceedsLimit && (
              <div className="of-alert warning">
                <span>
                  Total exceeds ₹{PAYMENT_TRANSACTION_LIMIT.toLocaleString("en-IN")} simulated
                  payment limit and will trigger payment rejection and inventory compensation.
                </span>
              </div>
            )}

            {error && (
              <div className="of-alert error">
                <span>{error}</span>
              </div>
            )}

            <button
              className="of-btn-primary"
              type="submit"
              disabled={submitting || availableCatalog.length === 0}
              style={{ width: "100%", padding: "11px 16px" }}
            >
              {submitting ? "Submitting Order..." : "Create Order"}
            </button>
            <div className="of-card-subtitle" style={{ fontSize: 11.5 }}>
              Idempotency-Key: <span className="of-mono">{idempotencyKey}</span>
            </div>
          </div>
        )}
      </form>
    </div>
  );
}
