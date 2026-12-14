import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import {
  PAYMENT_TRANSACTION_LIMIT,
  PRODUCT_CATALOG,
  calculateOrderTotal,
} from "../data/catalog";
import { validateOrderDraft } from "../schemas/orderSchema";

const DEFAULT_ITEM = { productId: "LAPTOP001", quantity: 1 };

export default function CreateOrderModal({ nextOrderNumber, onClose, onCreateOrder }) {
  const [customerName, setCustomerName] = useState("");
  const [customerId, setCustomerId] = useState(`CUST-${nextOrderNumber}`);
  const [items, setItems] = useState([{ ...DEFAULT_ITEM }]);
  const [error, setError] = useState("");

  const calculatedTotal = calculateOrderTotal(items);
  const exceedsLimit = calculatedTotal > PAYMENT_TRANSACTION_LIMIT;

  function updateItem(index, field, value) {
    setItems((prev) =>
      prev.map((item, i) =>
        i === index
          ? {
              ...item,
              [field]: field === "quantity" ? Number(value) : value,
            }
          : item
      )
    );
    setError("");
  }

  function addItemRow() {
    setItems((prev) => [...prev, { productId: "MOUSE001", quantity: 1 }]);
    setError("");
  }

  function removeItemRow(index) {
    if (items.length <= 1) return;
    setItems((prev) => prev.filter((_, i) => i !== index));
    setError("");
  }

  function handleSubmit(e) {
    e.preventDefault();
    const validationError = validateOrderDraft({
      customerName,
      customerId,
      items,
    });
    if (validationError) {
      setError(validationError);
      return;
    }

    onCreateOrder({
      orderId: `ORD-${nextOrderNumber}`,
      customerId,
      customerName,
      items,
    });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form
        className="order-modal"
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        noValidate
      >
        <div className="section-heading">
          <div>
            <h2>Create New Order</h2>
            <p>Enter customer details and select catalog products.</p>
          </div>
          <button type="button" className="close-button" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>

        <div className="modal-row">
          <div>
            <label htmlFor="customerName">Customer name</label>
            <input
              id="customerName"
              required
              value={customerName}
              onChange={(e) => {
                setCustomerName(e.target.value);
                setError("");
              }}
              placeholder="Enter customer name"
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
              placeholder="e.g. CUST-106"
            />
          </div>
        </div>

        <div className="items-header">
          <label>Order items</label>
          <button type="button" className="text-button" onClick={addItemRow}>
            <Plus size={14} /> Add item
          </button>
        </div>

        <div className="modal-items-list">
          {items.map((item, index) => (
            <div className="modal-item-row" key={`${item.productId}-${index}`}>
              <select
                aria-label={`Product ${index + 1}`}
                value={item.productId}
                onChange={(e) => updateItem(index, "productId", e.target.value)}
              >
                {PRODUCT_CATALOG.map((product) => (
                  <option key={product.productId} value={product.productId}>
                    {product.name} (₹{product.unitPrice.toLocaleString("en-IN")})
                  </option>
                ))}
              </select>
              <input
                aria-label={`Quantity ${index + 1}`}
                type="number"
                min="1"
                step="1"
                value={item.quantity}
                onChange={(e) => updateItem(index, "quantity", e.target.value)}
              />
              {items.length > 1 && (
                <button
                  type="button"
                  className="icon-button remove-item-button"
                  onClick={() => removeItemRow(index)}
                  aria-label="Remove item"
                >
                  <Trash2 size={15} />
                </button>
              )}
            </div>
          ))}
        </div>

        <div className="calculated-total-box">
          <span>Catalog-calculated total (INR)</span>
          <strong>₹{calculatedTotal.toLocaleString("en-IN")}</strong>
        </div>

        {exceedsLimit && (
          <p className="limit-warning">
            Note: Total exceeds the ₹{PAYMENT_TRANSACTION_LIMIT.toLocaleString("en-IN")} simulated
            payment authorization limit and would be rejected by payment processing.
          </p>
        )}

        {error && <p className="form-error">{error}</p>}

        <button className="primary-button submit-button" type="submit">
          Create Order
        </button>
        <p className="demo-note">
          Totals are computed from the canonical product catalog. This creates a local session order
          and does not invoke AWS yet.
        </p>
      </form>
    </div>
  );
}
