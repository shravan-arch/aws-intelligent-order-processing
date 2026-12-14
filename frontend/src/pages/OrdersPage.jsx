import { Plus, Search } from "lucide-react";
import OrdersTable from "../components/OrdersTable";

export default function OrdersPage({
  orders,
  search,
  onSearchChange,
  onOpenCreateOrder,
}) {
  return (
    <section className="content-card">
      <div className="section-heading">
        <div>
          <h2>Order Management</h2>
          <p>Monitor and manage incoming customer orders.</p>
        </div>
        <button type="button" className="primary-button" onClick={onOpenCreateOrder}>
          <Plus size={17} /> New Order
        </button>
      </div>
      <div className="search-box">
        <Search size={18} />
        <input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search orders, customers or products..."
        />
      </div>
      <OrdersTable orders={orders} />
    </section>
  );
}
