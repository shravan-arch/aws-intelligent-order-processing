import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { SkeletonLines, WorkflowStageIndicator } from "../components/VisualAssets";
import { getProductById } from "../data/catalog";
import {
  formatOrderDateTime,
  formatStatusLabel,
  getStatusBadgeClass,
  isOrderTerminal,
} from "../schemas/orderSchema";
import { startOrderPolling } from "../utils/orderPoller";

export default function OrderDetailsPage({ api, products, onOrderUpdated }) {
  const { orderId } = useParams();
  const navigate = useNavigate();
  const decodedOrderId = orderId ? decodeURIComponent(orderId) : "";

  const [order, setOrder] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pollWarning, setPollWarning] = useState("");

  const loadOrder = useCallback(async () => {
    if (!decodedOrderId) return;
    setLoading(true);
    setError("");
    try {
      const fetched = await api.fetchOrderById(decodedOrderId);
      setOrder(fetched);
      setPollWarning("");
      onOrderUpdated?.(fetched);
    } catch (err) {
      setError(err?.message || "Failed to load order details.");
    } finally {
      setLoading(false);
    }
  }, [api, decodedOrderId, onOrderUpdated]);

  useEffect(() => {
    if (!decodedOrderId) return undefined;
    let cancelled = false;
    api
      .fetchOrderById(decodedOrderId)
      .then((fetched) => {
        if (!cancelled) {
          setOrder(fetched);
          setError("");
          setPollWarning("");
          onOrderUpdated?.(fetched);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err?.message || "Failed to load order details.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [api, decodedOrderId, onOrderUpdated]);

  const terminal = isOrderTerminal(order);
  const shouldPoll = Boolean(order && !terminal);

  useEffect(() => {
    if (!shouldPoll || !decodedOrderId) return undefined;

    const poller = startOrderPolling({
      orderId: decodedOrderId,
      fetchOrder: (id) => api.fetchOrderById(id),
      intervalMs: 3500,
      onUpdate: (updatedOrder) => {
        setOrder(updatedOrder);
        setPollWarning("");
        onOrderUpdated?.(updatedOrder);
      },
      onError: (err) => {
        setPollWarning(
          err?.message || "Temporary error refreshing workflow status. Retrying..."
        );
      },
    });

    return () => {
      poller.stop();
    };
  }, [api, decodedOrderId, shouldPoll, onOrderUpdated]);

  if (loading && !order) {
    return (
      <section className="of-card">
        <button type="button" className="of-btn-ghost" onClick={() => navigate("/orders")}>
          <ArrowLeft size={15} /> Back to Orders
        </button>
        <div style={{ marginTop: 18 }}>
          <p className="of-card-subtitle" style={{ marginBottom: 14 }}>
            Loading order {decodedOrderId}...
          </p>
          <SkeletonLines rows={4} />
        </div>
      </section>
    );
  }

  if (error && !order) {
    return (
      <section className="of-card">
        <button type="button" className="of-btn-ghost" onClick={() => navigate("/orders")}>
          <ArrowLeft size={15} /> Back to Orders
        </button>
        <div className="of-alert error" style={{ marginTop: 16 }}>
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={loadOrder}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      </section>
    );
  }

  if (!order) return null;

  const items = Array.isArray(order.items) ? order.items : [];
  const history = Array.isArray(order.history) ? order.history : [];

  return (
    <div className="of-form-grid" style={{ gap: 18 }}>
      <section className="of-card">
        <div className="of-card-header">
          <div>
            <button type="button" className="of-btn-ghost" onClick={() => navigate("/orders")}>
              <ArrowLeft size={15} /> Back to Orders
            </button>
            <h2 style={{ fontSize: 20, marginTop: 8 }}>{order.orderId}</h2>
            <p className="of-card-subtitle">
              {shouldPoll
                ? "Workflow active — polling GET /orders/{orderId} every 3.5s"
                : "Workflow reached terminal state"}
            </p>
            <div style={{ marginTop: 8 }}>
              <WorkflowStageIndicator status={order.status} />
            </div>
          </div>
          <div className="of-header-actions">
            <span className={`of-badge ${getStatusBadgeClass(order.status)}`}>
              {formatStatusLabel(order.status)}
            </span>
            {order.workflowStatus && (
              <span className={`of-badge ${getStatusBadgeClass(order.workflowStatus)}`}>
                Workflow: {order.workflowStatus}
              </span>
            )}
            <button
              type="button"
              className="of-btn-secondary"
              onClick={loadOrder}
              disabled={loading}
            >
              <RefreshCw size={14} className={loading ? "of-spin" : ""} /> Refresh
            </button>
          </div>
        </div>

        {pollWarning && (
          <div className="of-alert warning" style={{ marginBottom: 16 }}>
            <span>{pollWarning}</span>
          </div>
        )}

        <div className="of-kpi-grid-3">
          <div className="of-card" style={{ background: "#FAFAFA", padding: 16 }}>
            <h3 className="of-card-title" style={{ marginBottom: 12 }}>
              Customer & Timestamps
            </h3>
            <div style={{ display: "grid", gap: 8, fontSize: 13 }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span style={{ color: "#737373" }}>Customer ID</span>
                <strong>{order.customerId || "—"}</strong>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span style={{ color: "#737373" }}>Customer Name</span>
                <strong>{order.customerName || "—"}</strong>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span style={{ color: "#737373" }}>Created</span>
                <span>{formatOrderDateTime(order.createdAt)}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span style={{ color: "#737373" }}>Updated</span>
                <span>{formatOrderDateTime(order.updatedAt)}</span>
              </div>
            </div>
          </div>

          <div className="of-card" style={{ background: "#FAFAFA", padding: 16 }}>
            <h3 className="of-card-title" style={{ marginBottom: 12 }}>
              Order & Workflow Reference
            </h3>
            <div style={{ display: "grid", gap: 8, fontSize: 13 }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span style={{ color: "#737373" }}>Total Amount</span>
                <strong>
                  {typeof order.totalAmount === "number"
                    ? `₹${order.totalAmount.toLocaleString("en-IN")} ${order.currency || "INR"}`
                    : "Pending calculation"}
                </strong>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span style={{ color: "#737373" }}>Workflow Status</span>
                <strong>{order.workflowStatus || "UNKNOWN"}</strong>
              </div>
              <div>
                <span style={{ color: "#737373", display: "block", marginBottom: 2 }}>
                  Execution Reference
                </span>
                <span className="of-mono">{order.executionArn || "Not recorded"}</span>
              </div>
            </div>
          </div>

          <div className="of-card" style={{ background: "#FAFAFA", padding: 16 }}>
            <h3 className="of-card-title" style={{ marginBottom: 12 }}>
              Payment Summary
            </h3>
            {order.payment ? (
              <div style={{ display: "grid", gap: 8, fontSize: 13 }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "#737373" }}>Transaction ID</span>
                  <span className="of-mono">{order.payment.transactionId || "—"}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "#737373" }}>Status</span>
                  <strong>{order.payment.status}</strong>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "#737373" }}>Amount</span>
                  <strong>
                    ₹{Number(order.payment.amount || 0).toLocaleString("en-IN")}{" "}
                    {order.payment.currency || "INR"}
                  </strong>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "#737373" }}>Mode</span>
                  <span>{order.payment.simulated ? "Simulated authorization" : "Standard"}</span>
                </div>
                {order.payment.reason && (
                  <div style={{ color: "#DC2626", fontSize: 12 }}>
                    Reason: {order.payment.reason}
                  </div>
                )}
              </div>
            ) : (
              <p className="of-card-subtitle">No payment transaction recorded yet.</p>
            )}
          </div>
        </div>
      </section>

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Order Items</h2>
            <p className="of-card-subtitle">Line items and quantities persisted with this order</p>
          </div>
        </div>
        <div className="of-table-wrap">
          <table className="of-table">
            <thead>
              <tr>
                <th>SKU</th>
                <th>Product</th>
                <th>Quantity</th>
                <th>Unit Price</th>
                <th>Line Total</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item, idx) => {
                const product = getProductById(item.productId, products);
                const unitPrice = product?.unitPrice;
                const lineTotal =
                  typeof unitPrice === "number" ? unitPrice * Number(item.quantity || 0) : null;
                return (
                  <tr key={`${item.productId}-${idx}`}>
                    <td className="of-mono">{item.productId}</td>
                    <td>
                      <div className="of-product-cell">
                        {product?.imageUrl && (
                          <img
                            src={product.imageUrl}
                            alt={product.name}
                            className="of-product-thumb"
                            onError={(e) => {
                              e.currentTarget.style.display = "none";
                            }}
                          />
                        )}
                        <strong>{product?.name || item.productId}</strong>
                      </div>
                    </td>
                    <td>{item.quantity}</td>
                    <td>
                      {typeof unitPrice === "number"
                        ? `₹${unitPrice.toLocaleString("en-IN")}`
                        : "—"}
                    </td>
                    <td>
                      {typeof lineTotal === "number"
                        ? `₹${lineTotal.toLocaleString("en-IN")}`
                        : "—"}
                    </td>
                  </tr>
                );
              })}
              {items.length === 0 && (
                <tr>
                  <td colSpan="5" className="of-empty-state">
                    Order items not yet persisted.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Workflow & Status Timeline</h2>
            <p className="of-card-subtitle">
              Actual backend state transitions recorded for this order
            </p>
          </div>
        </div>
        {history.length === 0 ? (
          <p className="of-card-subtitle">No persisted status transitions recorded yet.</p>
        ) : (
          <div className="of-timeline">
            {history.map((entry, idx) => (
              <div className="of-timeline-item" key={`${entry.status}-${entry.timestamp}-${idx}`}>
                <div className="of-timeline-step">{idx + 1}</div>
                <div className="of-timeline-body">
                  <strong>{formatStatusLabel(entry.status)}</strong>
                  <span>
                    {formatOrderDateTime(entry.timestamp)}
                    {entry.message ? ` · ${entry.message}` : ""}
                    {entry.details?.message ? ` · ${entry.details.message}` : ""}
                    {entry.details?.payload?.reason ? ` · ${entry.details.payload.reason}` : ""}
                  </span>
                </div>
                <span className={`of-badge ${getStatusBadgeClass(entry.status)}`}>
                  {entry.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
