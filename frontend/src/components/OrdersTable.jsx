import { formatItemsSummary } from "../data/catalog";
import {
  formatOrderDate,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema";

export default function OrdersTable({ orders, products, onSelectOrder, emptyMessage }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>ORDER ID</th>
            <th>CUSTOMER</th>
            <th>ITEMS</th>
            <th>AMOUNT</th>
            <th>DATE</th>
            <th>STATUS</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((order) => (
            <tr
              key={order.orderId}
              className={onSelectOrder ? "clickable-row" : ""}
              onClick={onSelectOrder ? () => onSelectOrder(order.orderId) : undefined}
            >
              <td className="order-id">
                {onSelectOrder ? (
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
                ) : (
                  order.orderId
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
                <span className={`status ${getStatusBadgeClass(order.status)}`}>
                  {formatStatusLabel(order.status)}
                </span>
              </td>
            </tr>
          ))}
          {orders.length === 0 && (
            <tr>
              <td colSpan="6" className="empty-state">
                {emptyMessage || "No matching orders found."}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
