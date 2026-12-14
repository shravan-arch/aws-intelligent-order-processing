import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, RefreshCw } from "lucide-react";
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
      <section className="content-card">
        <button type="button" className="text-button" onClick={() => navigate("/orders")}>
          <ArrowLeft size={15} /> Back to Orders
        </button>
        <p className="empty-state">Loading order {decodedOrderId}...</p>
      </section>
    );
  }

  if (error && !order) {
    return (
      <section className="content-card">
        <button type="button" className="text-button" onClick={() => navigate("/orders")}>
          <ArrowLeft size={15} /> Back to Orders
        </button>
        <div className="banner-error" style={{ marginTop: "16px" }}>
          <span>{error}</span>
          <button type="button" className="text-button" onClick={loadOrder}>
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
    <div className="details-stack">
      <section className="content-card">
        <div className="section-heading">
          <div>
            <button type="button" className="text-button" onClick={() => navigate("/orders")}>
              <ArrowLeft size={15} /> Back to Orders
            </button>
            <h2 className="details-title">{order.orderId}</h2>
            <p>
              {shouldPoll
                ? "Workflow active — polling GET /orders/{orderId} every 3.5s"
                : "Workflow reached terminal state"}
            </p>
          </div>
          <div className="heading-actions">
            <span className={`status ${getStatusBadgeClass(order.status)}`}>
              {formatStatusLabel(order.status)}
            </span>
            {order.workflowStatus && (
              <span className={`status ${getStatusBadgeClass(order.workflowStatus)}`}>
                Workflow: {order.workflowStatus}
              </span>
            )}
            <button type="button" className="secondary-button" onClick={loadOrder} disabled={loading}>
              <RefreshCw size={14} className={loading ? "spin" : ""} /> Refresh
            </button>
          </div>
        </div>

        {pollWarning && <p className="limit-warning">{pollWarning}</p>}

        <div className="details-grid">
          <div className="detail-panel">
            <h3>Customer & Timestamps</h3>
            <dl className="detail-list">
              <div>
                <dt>Customer ID</dt>
                <dd>{order.customerId || "—"}</dd>
              </div>
              <div>
                <dt>Customer Name</dt>
                <dd>{order.customerName || "—"}</dd>
              </div>
              <div>
                <dt>Created At</dt>
                <dd>{formatOrderDateTime(order.createdAt)}</dd>
              </div>
              <div>
                <dt>Updated At</dt>
                <dd>{formatOrderDateTime(order.updatedAt)}</dd>
              </div>
            </dl>
          </div>

          <div className="detail-panel">
            <h3>Order & Workflow Summary</h3>
            <dl className="detail-list">
              <div>
                <dt>Total Amount</dt>
                <dd>
                  {typeof order.totalAmount === "number"
                    ? `₹${order.totalAmount.toLocaleString("en-IN")} ${order.currency || "INR"}`
                    : "Pending calculation"}
                </dd>
              </div>
              <div>
                <dt>Workflow Status</dt>
                <dd>{order.workflowStatus || "UNKNOWN"}</dd>
              </div>
              <div>
                <dt>Execution ARN</dt>
                <dd className="mono-wrap">{order.executionArn || "Not recorded"}</dd>
              </div>
            </dl>
          </div>

          <div className="detail-panel">
            <h3>Payment Summary</h3>
            {order.payment ? (
              <dl className="detail-list">
                <div>
                  <dt>Transaction ID</dt>
                  <dd className="mono-wrap">{order.payment.transactionId || "—"}</dd>
                </div>
                <div>
                  <dt>Status</dt>
                  <dd>{order.payment.status}</dd>
                </div>
                <div>
                  <dt>Amount</dt>
                  <dd>
                    ₹{Number(order.payment.amount || 0).toLocaleString("en-IN")}{" "}
                    {order.payment.currency || "INR"}
                  </dd>
                </div>
                <div>
                  <dt>Mode</dt>
                  <dd>{order.payment.simulated ? "Simulated authorization" : "Standard"}</dd>
                </div>
                {order.payment.reason && (
                  <div>
                    <dt>Reason</dt>
                    <dd>{order.payment.reason}</dd>
                  </div>
                )}
              </dl>
            ) : (
              <p className="muted">No payment transaction recorded yet.</p>
            )}
          </div>
        </div>
      </section>

      <section className="content-card">
        <div className="section-heading">
          <div>
            <h2>Order Items</h2>
            <p>Line items and quantities persisted with this order</p>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>SKU</th>
                <th>PRODUCT</th>
                <th>QUANTITY</th>
                <th>UNIT PRICE</th>
                <th>LINE TOTAL</th>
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
                    <td className="order-id">{item.productId}</td>
                    <td>{product?.name || item.productId}</td>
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
                  <td colSpan="5" className="empty-state">
                    Order items not yet persisted.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="content-card">
        <div className="section-heading">
          <div>
            <h2>Workflow & Status History</h2>
            <p>Actual backend transitions recorded for this order</p>
          </div>
        </div>
        {history.length === 0 ? (
          <p className="muted">No persisted status transitions recorded yet.</p>
        ) : (
          <div className="workflow-list">
            {history.map((entry, idx) => (
              <div className="workflow-step" key={`${entry.status}-${entry.timestamp}-${idx}`}>
                <div className="step-number">{idx + 1}</div>
                <div className="step-info">
                  <strong>{formatStatusLabel(entry.status)}</strong>
                  <span>
                    {formatOrderDateTime(entry.timestamp)}
                    {entry.message ? ` · ${entry.message}` : ""}
                    {entry.details?.message ? ` · ${entry.details.message}` : ""}
                    {entry.details?.payload?.reason ? ` · ${entry.details.payload.reason}` : ""}
                  </span>
                </div>
                <span className={`status ${getStatusBadgeClass(entry.status)}`}>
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
