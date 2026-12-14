import { RefreshCw } from "lucide-react";
import {
  EmptyStateIllustration,
  WorkflowStageIndicator,
} from "../components/VisualAssets";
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

function formatDuration(createdAt, updatedAt) {
  if (!createdAt || !updatedAt) return "—";
  const start = Date.parse(createdAt);
  const end = Date.parse(updatedAt);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return "—";
  const ms = end - start;
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function resolveRunnerType(executionArn) {
  if (!executionArn) return "Not recorded";
  if (executionArn.startsWith("local-dev:") || executionArn.startsWith("local-mock:")) {
    return "Local Saga Runner";
  }
  if (executionArn.startsWith("arn:aws:states:")) {
    return "AWS Step Functions";
  }
  return "Workflow Engine";
}

export default function WorkflowMonitorPage({
  orders,
  loading,
  error,
  onRefresh,
  onSelectOrder,
}) {
  return (
    <div className="of-form-grid" style={{ gap: 18 }}>
      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Workflow Executions</h2>
            <p className="of-card-subtitle">
              Real execution statuses, timestamps, compensation outcomes, and failure details.
            </p>
          </div>
          <button
            type="button"
            className="of-btn-secondary"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? "of-spin" : ""} /> Refresh
          </button>
        </div>

        {error && (
          <div className="of-alert error" style={{ marginBottom: 16 }}>
            <span>{error}</span>
            <button type="button" className="of-btn-ghost" onClick={onRefresh}>
              <RefreshCw size={14} /> Retry
            </button>
          </div>
        )}

        <div className="of-table-wrap">
          <table className="of-table">
            <thead>
              <tr>
                <th>Order ID</th>
                <th>Runner</th>
                <th>Order Status</th>
                <th>Workflow Status</th>
                <th>Stages</th>
                <th>Duration</th>
                <th>Compensation / Outcome</th>
                <th>Execution Reference</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order) => {
                const compensated = order.status === "PAYMENT_REJECTED";
                return (
                  <tr
                    key={order.orderId}
                    className="clickable"
                    onClick={() => onSelectOrder(order.orderId)}
                  >
                    <td>
                      <button
                        type="button"
                        className="of-order-link"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectOrder(order.orderId);
                        }}
                      >
                        {order.orderId}
                      </button>
                    </td>
                    <td>
                      <span className="of-badge neutral">
                        {resolveRunnerType(order.executionArn)}
                      </span>
                    </td>
                    <td>
                      <span className={`of-badge ${getStatusBadgeClass(order.status)}`}>
                        {formatStatusLabel(order.status)}
                      </span>
                    </td>
                    <td>
                      <span
                        className={`of-badge ${getStatusBadgeClass(
                          order.workflowStatus || order.status
                        )}`}
                      >
                        {order.workflowStatus || "UNKNOWN"}
                      </span>
                    </td>
                    <td>
                      <WorkflowStageIndicator status={order.status} />
                    </td>
                    <td>{formatDuration(order.createdAt, order.updatedAt)}</td>
                    <td>
                      {compensated
                        ? "Inventory Released"
                        : order.status === "COMPLETED"
                          ? "Payment Authorized"
                          : order.status === "OUT_OF_STOCK"
                            ? "No Stock Reserved"
                            : "—"}
                    </td>
                    <td className="of-mono">{order.executionArn || "—"}</td>
                    <td>{formatOrderDateTime(order.updatedAt || order.createdAt)}</td>
                  </tr>
                );
              })}
              {orders.length === 0 && (
                <tr>
                  <td colSpan="9" className="of-empty-state">
                    <EmptyStateIllustration variant="workflow" />
                    <strong>
                      {loading
                        ? "Loading workflow executions..."
                        : "No order workflow executions recorded yet."}
                    </strong>
                    <span>Create an order to trace live Step Functions Saga states.</span>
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
            <h2>Step Functions Saga Topology (Reference)</h2>
            <p className="of-card-subtitle">
              Configured state machine path defined in{" "}
              <span className="of-mono">step-functions/order-workflow.asl.json</span>. Click any
              order row above to inspect its recorded transition history.
            </p>
          </div>
        </div>
        <div className="of-timeline">
          {SAGA_ARCHITECTURE_STEPS.map(([title, description], i) => (
            <div className="of-timeline-item" key={title}>
              <div className="of-timeline-step">{i + 1}</div>
              <div className="of-timeline-body">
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
