import { RefreshCw } from "lucide-react";
import OrdersChart from "../components/OrdersChart";
import {
  computeDashboardMetrics,
  computeOrderTimeline,
  computeStatusDistribution,
} from "../utils/analytics";

export default function AnalyticsPage({
  orders,
  error,
  hasMore,
  loadingMore,
  onLoadMore,
  onRefresh,
}) {
  const metrics = computeDashboardMetrics(orders);
  const timeline = computeOrderTimeline(orders);
  const distribution = computeStatusDistribution(orders);

  return (
    <div className="details-stack">
      {error && (
        <div className="banner-error">
          <span>{error}</span>
          <button type="button" className="text-button" onClick={onRefresh}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}
      <section className="content-card">
        <div className="section-heading">
          <div>
            <h2>Order Analytics</h2>
            <p>
              Metrics computed directly from persisted backend orders
              {hasMore ? " (currently loaded pages)" : ""}.
            </p>
          </div>
          <div className="heading-actions">
            {hasMore && (
              <button
                type="button"
                className="secondary-button"
                onClick={onLoadMore}
                disabled={loadingMore}
              >
                {loadingMore ? "Loading..." : "Load more orders"}
              </button>
            )}
            <button type="button" className="secondary-button" onClick={onRefresh}>
              <RefreshCw size={15} /> Refresh
            </button>
          </div>
        </div>

        <div className="large-chart">
          <OrdersChart data={timeline.series} />
        </div>

        <div className="analytics-summary">
          <div>
            <strong>{metrics.totalOrders}</strong>
            <span>Total loaded orders</span>
          </div>
          <div>
            <strong>{metrics.completedOrders}</strong>
            <span>Completed orders</span>
          </div>
          <div>
            <strong>{metrics.processingOrders}</strong>
            <span>Processing orders</span>
          </div>
          <div>
            <strong>{metrics.failedOrders}</strong>
            <span>Failed / compensated orders</span>
          </div>
          <div>
            <strong>₹{metrics.totalOrderValue.toLocaleString("en-IN")}</strong>
            <span>Total order value (INR)</span>
          </div>
          <div>
            <strong>₹{metrics.completedOrderValue.toLocaleString("en-IN")}</strong>
            <span>Completed order value (INR)</span>
          </div>
        </div>
      </section>

      <section className="content-card">
        <h2>Status Distribution</h2>
        <p className="muted">Percentage breakdown across all loaded orders.</p>
        {distribution.length === 0 ? (
          <p className="empty-state">No orders available for distribution analysis.</p>
        ) : (
          <div className="distribution-list">
            {distribution.map((item) => (
              <div className="distribution-row" key={item.status}>
                <div className="distribution-meta">
                  <span className={`status ${item.badgeClass}`}>{item.label}</span>
                  <span>
                    {item.count} ({item.percentage}%)
                  </span>
                </div>
                <div className="distribution-track">
                  <div
                    className={`distribution-fill ${item.badgeClass}`}
                    style={{ width: `${item.percentage}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
