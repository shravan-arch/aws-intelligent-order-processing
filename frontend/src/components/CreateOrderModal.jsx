import { useState } from "react";
import { CheckCircle2, Plus, RefreshCw, Trash2 } from "lucide-react";
import {
  PAYMENT_TRANSACTION_LIMIT,
  calculateOrderTotal,
} from "../data/catalog";
import {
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
    <div className="modal-backdrop" onClick={submitting ? undefined : onClose}>
      <form
        className="order-modal"
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        noValidate
      >
        <div className="section-heading">
          <div>
            <h2>{createdResult ? "Order Submitted" : "Create New Order"}</h2>
            <p>
              {createdResult
                ? "Your order was accepted by the backend workflow."
                : "Select catalog products and quantities. Backend calculates final pricing."}
            </p>
          </div>
          <button
            type="button"
            className="close-button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close"
          >
            ×
          </button>
        </div>

        {createdResult ? (
          <div className="submission-success">
            <div className="submission-badge-row">
              <CheckCircle2 size={20} className="success-icon" />
              <strong>{createdResult.orderId}</strong>
              <span className={`status ${getStatusBadgeClass(createdResult.status)}`}>
                {formatStatusLabel(createdResult.status)}
              </span>
            </div>
            <div className="submission-meta-grid">
              <div>
                <span>Workflow Status</span>
                <strong>{createdResult.workflowStatus || "RUNNING"}</strong>
              </div>
              <div>
                <span>Authoritative Total</span>
                <strong>
                  ₹{Number(createdResult.totalAmount ?? calculatedTotal).toLocaleString("en-IN")}
                </strong>
              </div>
            </div>
            {createdResult.executionArn && (
              <p className="execution-arn-line">
                Execution: <code>{createdResult.executionArn}</code>
              </p>
            )}
            {createdResult.idempotentReplay && (
              <p className="demo-note">
                Idempotent replay returned the existing order without duplicating execution.
              </p>
            )}
            <div className="modal-actions-row">
              <button
                type="button"
                className="primary-button"
                onClick={() => onViewOrder(createdResult.orderId)}
              >
                View Order Details
              </button>
              <button type="button" className="secondary-button" onClick={handleResetForNewOrder}>
                Create Another
              </button>
            </div>
          </div>
        ) : (
          <>
            {productsError && (
              <div className="form-error-row">
                <span>{productsError}</span>
                <button type="button" className="text-button" onClick={onRetryProducts}>
                  <RefreshCw size={13} /> Retry
                </button>
              </div>
            )}

            <div className="modal-row">
              <div>
                <label htmlFor="orderId">Order ID</label>
                <input
                  id="orderId"
                  required
                  value={orderId}
                  onChange={(e) => {
                    setOrderId(e.target.value);
                    setError("");
                  }}
                  placeholder="ORD-1043"
                />
              </div>
              <div>
                <label htmlFor="customerId">Customer ID</label>
                <input
                  id="customerId"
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

            <div>
              <label htmlFor="customerName">Customer name (optional)</label>
              <input
                id="customerName"
                value={customerName}
                onChange={(e) => {
                  setCustomerName(e.target.value);
                  setError("");
                }}
                placeholder="Enter customer name"
              />
            </div>

            <div className="items-header">
              <label>Order items</label>
              <button
                type="button"
                className="text-button"
                onClick={addItemRow}
                disabled={availableCatalog.length === 0 || submitting}
              >
                <Plus size={14} /> Add item
              </button>
            </div>

            {productsLoading && availableCatalog.length === 0 ? (
              <p className="muted loading-inline">Loading catalog from backend...</p>
            ) : (
              <div className="modal-items-list">
                {effectiveItems.map((item, index) => (
                  <div className="modal-item-row" key={`${item.productId}-${index}`}>
                    <select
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
                        className="icon-button remove-item-button"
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

            <div className="calculated-total-box">
              <span>Estimated total (INR) · Backend authoritative</span>
              <strong>₹{calculatedTotal.toLocaleString("en-IN")}</strong>
            </div>

            {exceedsLimit && (
              <p className="limit-warning">
                Note: Total exceeds the ₹{PAYMENT_TRANSACTION_LIMIT.toLocaleString("en-IN")}{" "}
                simulated payment authorization limit and will trigger payment rejection and
                inventory compensation.
              </p>
            )}

            {error && <p className="form-error">{error}</p>}

            <button
              className="primary-button submit-button"
              type="submit"
              disabled={submitting || availableCatalog.length === 0}
            >
              {submitting ? "Submitting Order..." : "Create Order"}
            </button>
            <p className="demo-note">
              Idempotency-Key: <code>{idempotencyKey}</code> · Submitted to <code>POST /orders</code>.
            </p>
          </>
        )}
      </form>
    </div>
  );
}
