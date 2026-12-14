import { formatItemsSummary } from "../data/catalog";
import {
  formatOrderDate,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema";
import { EmptyStateIllustration } from "./VisualAssets";

export default function OrdersTable({ orders, products, onSelectOrder, emptyMessage }) {
  return (
    <div className="of-table-wrap">
      <table className="of-table">
        <thead>
          <tr>
            <th>Order ID</th>
            <th>Customer</th>
            <th>Items</th>
            <th>Amount</th>
            <th>Date</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((order) => (
            <tr
              key={order.orderId}
              className={onSelectOrder ? "clickable" : ""}
              onClick={onSelectOrder ? () => onSelectOrder(order.orderId) : undefined}
            >
              <td>
                {onSelectOrder ? (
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
                ) : (
                  <strong>{order.orderId}</strong>
                )}
              </td>
              <td>{order.customerName || order.customerId || "—"}</td>
              <td>{formatItemsSummary(order.items, products)}</td>
              <td>
                {typeof order.totalAmount === "number"
                  ? `₹${order.totalAmount.toLocaleString("en-IN")}`
                  : "—"}
              </td>
              <td>{formatOrderDate(order.createdAt) || order.date || "—"}</td>
              <td>
                <span className={`of-badge ${getStatusBadgeClass(order.status)}`}>
                  {formatStatusLabel(order.status)}
                </span>
              </td>
            </tr>
          ))}
          {orders.length === 0 && (
            <tr>
              <td colSpan="6" className="of-empty-state">
                <EmptyStateIllustration variant="orders" />
                <strong>{emptyMessage || "No matching orders found."}</strong>
                <span>Orders submitted through the workspace will appear here automatically.</span>
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
