import { RefreshCw } from "lucide-react";
import {
  formatOrderDateTime,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema";

const SAGA_ARCHITECTURE_STEPS = [
  ["1. ValidateOrder", "Validates canonical schema and computes catalog totalAmount"],
  ["2. CreateOrder", "Persists initial PROCESSING order with SHA-256 idempotency"],
  ["3. ReserveInventory", "Atomically reserves aggregated SKUs via conditional writes"],
  ["4. ProcessPayment", "Executes simulated payment authorization; triggers release on failure"],
  ["5. CompleteOrder", "Persists final COMPLETED or compensated failure status"],
];

export default function WorkflowMonitorPage({
  orders,
  loading,
  error,
  onRefresh,
  onSelectOrder,
}) {
  return (
    <div className="details-stack">
      <section className="content-card">
        <div className="section-heading">
          <div>
            <h2>Live Order Executions</h2>
            <p>Persisted order and workflow execution statuses from the backend API.</p>
          </div>
          <button type="button" className="secondary-button" onClick={onRefresh} disabled={loading}>
            <RefreshCw size={15} className={loading ? "spin" : ""} /> Refresh
          </button>
        </div>

        {error && (
          <div className="banner-error">
            <span>{error}</span>
            <button type="button" className="text-button" onClick={onRefresh}>
              <RefreshCw size={14} /> Retry
            </button>
          </div>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>ORDER ID</th>
                <th>ORDER STATUS</th>
                <th>WORKFLOW STATUS</th>
                <th>EXECUTION ARN</th>
                <th>UPDATED</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order) => (
                <tr
                  key={order.orderId}
                  className="clickable-row"
                  onClick={() => onSelectOrder(order.orderId)}
                >
                  <td className="order-id">
                    <button
                      type="button"
                      className="order-link-button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectOrder(order.orderId);
                      }}
                    >
                      {order.orderId}
                    </button>
                  </td>
                  <td>
                    <span className={`status ${getStatusBadgeClass(order.status)}`}>
                      {formatStatusLabel(order.status)}
                    </span>
                  </td>
                  <td>
                    <span
                      className={`status ${getStatusBadgeClass(order.workflowStatus || order.status)}`}
                    >
                      {order.workflowStatus || "UNKNOWN"}
                    </span>
                  </td>
                  <td className="mono-cell">{order.executionArn || "—"}</td>
                  <td>{formatOrderDateTime(order.updatedAt || order.createdAt)}</td>
                </tr>
              ))}
              {orders.length === 0 && (
                <tr>
                  <td colSpan="5" className="empty-state">
                    {loading
                      ? "Loading workflow executions..."
                      : "No order workflow executions recorded yet."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="content-card">
        <h2>Step Functions Saga Topology (Reference)</h2>
        <p className="muted">
          Configured state machine execution path defined in{" "}
          <code>step-functions/order-workflow.asl.json</code>. Click any order above to inspect its
          persisted transition history.
        </p>
        <div className="workflow-list">
          {SAGA_ARCHITECTURE_STEPS.map(([title, description], i) => (
            <div className="workflow-step" key={title}>
              <div className="step-number">{i + 1}</div>
              <div className="step-info">
                <strong>{title}</strong>
                <span>{description}</span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
