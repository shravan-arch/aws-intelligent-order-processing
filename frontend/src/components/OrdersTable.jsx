import { formatItemsSummary } from "../data/catalog";
import { formatStatusLabel, getStatusBadgeClass } from "../schemas/orderSchema";

export default function OrdersTable({ orders }) {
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
            <tr key={order.orderId}>
              <td className="order-id">{order.orderId}</td>
              <td>{order.customerName}</td>
              <td>{formatItemsSummary(order.items)}</td>
              <td>₹{order.totalAmount.toLocaleString("en-IN")}</td>
              <td>{order.date}</td>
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
                No matching orders found.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
