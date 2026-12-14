import { Plus, RefreshCw, Search } from "lucide-react";
import OrdersTable from "../components/OrdersTable";
import { ORDER_FILTER_STATUSES, formatStatusLabel } from "../schemas/orderSchema";

export default function OrdersPage({
  orders,
  products,
  search,
  statusFilter,
  fromDate,
  toDate,
  loading,
  loadingMore,
  error,
  hasMore,
  onSearchChange,
  onStatusFilterChange,
  onFromDateChange,
  onToDateChange,
  onRefresh,
  onLoadMore,
  onOpenCreateOrder,
  onSelectOrder,
}) {
  return (
    <section className="of-card">
      <div className="of-card-header">
        <div>
          <h2>Order Management</h2>
          <p className="of-card-subtitle">
            Search, filter, paginate, and inspect persisted customer orders.
          </p>
        </div>
        <div className="of-header-actions">
          <button
            type="button"
            className="of-btn-secondary"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? "of-spin" : ""} /> Refresh
          </button>
          <button type="button" className="of-btn-primary" onClick={onOpenCreateOrder}>
            <Plus size={16} /> New Order
          </button>
        </div>
      </div>

      <div className="of-toolbar">
        <div className="of-search-field">
          <Search size={16} />
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search loaded orders by ID, customer or product..."
          />
        </div>
        <select
          aria-label="Filter by status"
          className="of-select"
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
        <input
          type="date"
          aria-label="From date"
          className="of-input"
          value={fromDate}
          onChange={(e) => onFromDateChange(e.target.value)}
          title="Filter from date"
        />
        <input
          type="date"
          aria-label="To date"
          className="of-input"
          value={toDate}
          onChange={(e) => onToDateChange(e.target.value)}
          title="Filter to date"
        />
      </div>

      {error && (
        <div className="of-alert error" style={{ marginBottom: 16 }}>
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={onRefresh}>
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
        <div style={{ display: "flex", justifyContent: "center", marginTop: 18 }}>
          <button
            type="button"
            className="of-btn-secondary"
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
