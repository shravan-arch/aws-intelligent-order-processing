import {
  ShoppingCart,
  CheckCircle2,
  Clock3,
  XCircle,
  ArrowUpRight,
  Activity,
  RefreshCw,
} from "lucide-react";
import StatCard from "../components/StatCard";
import OrdersChart from "../components/OrdersChart";
import OrdersTable from "../components/OrdersTable";
import {
  computeDashboardMetrics,
  computeOrderTimeline,
  computeStatusDistribution,
} from "../utils/analytics";

export default function OverviewPage({
  orders,
  products,
  loading,
  error,
  hasMore,
  onRefresh,
  onViewAllOrders,
  onSelectOrder,
}) {
  const metrics = computeDashboardMetrics(orders);
  const timeline = computeOrderTimeline(orders);
  const distribution = computeStatusDistribution(orders);

  return (
    <>
      {error && (
        <div className="banner-error">
          <span>{error}</span>
          <button type="button" className="text-button" onClick={onRefresh}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      <div className="stats-grid">
        <StatCard
          title="Total Orders"
          value={metrics.totalOrders}
          change={hasMore ? "Loaded page subset" : "Persisted orders"}
          icon={ShoppingCart}
        />
        <StatCard
          title="Completed Orders"
          value={metrics.completedOrders}
          change={`₹${metrics.completedOrderValue.toLocaleString("en-IN")} settled`}
          icon={CheckCircle2}
        />
        <StatCard
          title="Processing"
          value={metrics.processingOrders}
          change="Active workflows"
          icon={Clock3}
        />
        <StatCard
          title="Failed Orders"
          value={metrics.failedOrders}
          change="Rejected or compensated"
          icon={XCircle}
        />
      </div>

      <div className="dashboard-grid">
        <section className="content-card chart-card">
          <div className="section-heading">
            <div>
              <h2>Order Activity</h2>
              <p>
                {timeline.hasDatedOrders
                  ? "Orders grouped by creation date (persisted data)"
                  : "Awaiting persisted order data"}
              </p>
            </div>
            <span className="chart-period">
              Total ₹{metrics.totalOrderValue.toLocaleString("en-IN")}
            </span>
          </div>
          <div className="chart-container">
            <OrdersChart data={timeline.series} />
          </div>
        </section>

        <section className="content-card workflow-card">
          <div className="section-heading">
            <div>
              <h2>Status Distribution</h2>
              <p>Live breakdown from backend orders</p>
            </div>
            <Activity size={20} className="muted-icon" />
          </div>
          {distribution.length === 0 ? (
            <p className="empty-state">
              {loading ? "Loading status metrics..." : "No orders recorded yet."}
            </p>
          ) : (
            distribution.map((row) => (
              <div className="pipeline-row" key={row.status}>
                <div className="pipeline-text">
                  <strong>{row.label}</strong>
                  <span>
                    {row.count} {row.count === 1 ? "order" : "orders"} · {row.percentage}%
                  </span>
                </div>
                <span className={`status ${row.badgeClass}`}>{row.count}</span>
              </div>
            ))
          )}
          {hasMore && (
            <p className="demo-note">
              Showing metrics for currently loaded orders. Load more on the Orders page for full
              totals.
            </p>
          )}
        </section>
      </div>

      <section className="content-card recent-orders">
        <div className="section-heading">
          <div>
            <h2>Recent Orders</h2>
            <p>Latest persisted customer orders</p>
          </div>
          <button type="button" className="text-button" onClick={onViewAllOrders}>
            View all <ArrowUpRight size={16} />
          </button>
        </div>
        <OrdersTable
          orders={orders.slice(0, 5)}
          products={products}
          onSelectOrder={onSelectOrder}
          emptyMessage={loading ? "Loading recent orders..." : "No persisted orders yet."}
        />
      </section>
    </>
  );
}
