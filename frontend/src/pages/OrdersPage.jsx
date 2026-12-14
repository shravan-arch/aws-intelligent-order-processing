import { Plus, RefreshCw, Search } from "lucide-react";
import OrdersTable from "../components/OrdersTable";
import { ORDER_FILTER_STATUSES, formatStatusLabel } from "../schemas/orderSchema";

export default function OrdersPage({
  orders,
  products,
  search,
  statusFilter,
  loading,
  loadingMore,
  error,
  hasMore,
  onSearchChange,
  onStatusFilterChange,
  onRefresh,
  onLoadMore,
  onOpenCreateOrder,
  onSelectOrder,
}) {
  return (
    <section className="content-card">
      <div className="section-heading">
        <div>
          <h2>Order Management</h2>
          <p>Monitor, filter, and inspect persisted customer orders.</p>
        </div>
        <div className="heading-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? "spin" : ""} /> Refresh
          </button>
          <button type="button" className="primary-button" onClick={onOpenCreateOrder}>
            <Plus size={17} /> New Order
          </button>
        </div>
      </div>

      <div className="orders-toolbar">
        <div className="search-box">
          <Search size={18} />
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search loaded orders by ID, customer or product..."
          />
        </div>
        <select
          aria-label="Filter by status"
          className="status-filter-select"
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value)}
        >
          <option value="ALL">All Statuses</option>
          {ORDER_FILTER_STATUSES.map((status) => (
            <option key={status} value={status}>
              {formatStatusLabel(status)}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="banner-error">
          <span>{error}</span>
          <button type="button" className="text-button" onClick={onRefresh}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      <OrdersTable
        orders={orders}
        products={products}
        onSelectOrder={onSelectOrder}
        emptyMessage={
          loading
            ? "Loading orders from backend..."
            : error
              ? "Unable to load orders."
              : "No orders match the current filter."
        }
      />

      {hasMore && (
        <div className="pagination-bar">
          <button
            type="button"
            className="secondary-button"
            onClick={onLoadMore}
            disabled={loadingMore}
          >
            {loadingMore ? "Loading more..." : "Load more orders"}
          </button>
        </div>
      )}
    </section>
  );
}
