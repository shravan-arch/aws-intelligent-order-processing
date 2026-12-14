import { useMemo, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import OrdersChart from "../components/OrdersChart";
import {
  computeDashboardMetrics,
  computeInventoryOverview,
  computeOrderTimeline,
  computeStatusDistribution,
  computeTopProducts,
  exportOrdersToCsv,
  filterOrdersByCriteria,
} from "../utils/analytics";

export default function AnalyticsPage({
  orders,
  products = [],
  error,
  hasMore,
  loadingMore,
  onLoadMore,
  onRefresh,
}) {
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  const filteredOrders = useMemo(
    () => filterOrdersByCriteria(orders, { fromDate, toDate }),
    [fromDate, orders, toDate]
  );

  const metrics = useMemo(
    () => computeDashboardMetrics(filteredOrders, products),
    [filteredOrders, products]
  );
  const timeline = useMemo(() => computeOrderTimeline(filteredOrders), [filteredOrders]);
  const distribution = useMemo(
    () => computeStatusDistribution(filteredOrders),
    [filteredOrders]
  );
  const topProducts = useMemo(
    () => computeTopProducts(filteredOrders, products),
    [filteredOrders, products]
  );
  const inventoryOverview = useMemo(() => computeInventoryOverview(products), [products]);

  function handleExportCsv() {
    const csvContent = exportOrdersToCsv(filteredOrders, products);
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute(
      "download",
      `orderflow-report-${new Date().toISOString().slice(0, 10)}.csv`
    );
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  return (
    <div className="of-form-grid" style={{ gap: 18 }}>
      {error && (
        <div className="of-alert error">
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={onRefresh}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Analytics & Reports</h2>
            <p className="of-card-subtitle">
              Real revenue, order volume, payment performance, and inventory metrics
              {hasMore ? " (currently loaded pages)" : ""}.
            </p>
          </div>
          <div className="of-header-actions">
            <input
              type="date"
              aria-label="Analytics from date"
              className="of-input"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
            />
            <input
              type="date"
              aria-label="Analytics to date"
              className="of-input"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
            />
            {(fromDate || toDate) && (
              <button
                type="button"
                className="of-btn-secondary"
                onClick={() => {
                  setFromDate("");
                  setToDate("");
                }}
              >
                Clear
              </button>
            )}
            {hasMore && (
              <button
                type="button"
                className="of-btn-secondary"
                onClick={onLoadMore}
                disabled={loadingMore}
              >
                {loadingMore ? "Loading..." : "Load more"}
              </button>
            )}
            <button type="button" className="of-btn-secondary" onClick={onRefresh}>
              <RefreshCw size={14} /> Refresh
            </button>
            <button
              type="button"
              className="of-btn-primary"
              onClick={handleExportCsv}
              disabled={filteredOrders.length === 0}
            >
              <Download size={14} /> Export CSV
            </button>
          </div>
        </div>

        <div className="of-kpi-grid-3" style={{ marginBottom: 18 }}>
          <div className="of-card" style={{ background: "#FAFAFA", padding: 16 }}>
            <span className="of-card-subtitle">Settled Revenue (INR)</span>
            <strong className="of-kpi-value" style={{ fontSize: 22 }}>
              ₹{metrics.completedOrderValue.toLocaleString("en-IN")}
            </strong>
            <span className="of-kpi-caption">
              Average order value ₹{metrics.averageOrderValue.toLocaleString("en-IN")}
            </span>
          </div>
          <div className="of-card" style={{ background: "#FAFAFA", padding: 16 }}>
            <span className="of-card-subtitle">Order Completion Rate</span>
            <strong className="of-kpi-value" style={{ fontSize: 22 }}>
              {metrics.completionRate !== null ? `${metrics.completionRate}%` : "—"}
            </strong>
            <span className="of-kpi-caption">
              {metrics.completedOrders} completed · {metrics.failedOrders} failed
            </span>
          </div>
          <div className="of-card" style={{ background: "#FAFAFA", padding: 16 }}>
            <span className="of-card-subtitle">Payment Authorization Rate</span>
            <strong className="of-kpi-value" style={{ fontSize: 22 }}>
              {metrics.paymentSuccessRate !== null ? `${metrics.paymentSuccessRate}%` : "—"}
            </strong>
            <span className="of-kpi-caption">
              {metrics.completedOrders} succeeded · {metrics.paymentRejectedCount} rejected
            </span>
          </div>
        </div>

        <div className="of-grid-2">
          <div>
            <h3 className="of-card-title" style={{ marginBottom: 8 }}>
              Order Volume Trend
            </h3>
            <div className="of-chart-box">
              <OrdersChart
                data={timeline.series}
                dataKey="orders"
                valueLabel="Orders"
                emptyTitle="No orders in selected date range."
                emptySubtitle="Adjust filters or create orders to populate this chart."
              />
            </div>
          </div>
          <div>
            <h3 className="of-card-title" style={{ marginBottom: 8 }}>
              Revenue Trend (INR)
            </h3>
            <div className="of-chart-box">
              <OrdersChart
                data={timeline.series}
                dataKey="revenue"
                valueLabel="Revenue"
                emptyTitle="No settled revenue in selected date range."
                emptySubtitle="Completed orders appear in this revenue chart."
              />
            </div>
          </div>
        </div>
      </section>

      <div className="of-grid-2">
        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Product Performance</h2>
              <p className="of-card-subtitle">Units ordered and revenue by SKU</p>
            </div>
          </div>
          {topProducts.length === 0 ? (
            <div className="of-empty-state">No product activity in selection.</div>
          ) : (
            <div className="of-table-wrap">
              <table className="of-table">
                <thead>
                  <tr>
                    <th>SKU</th>
                    <th>Product</th>
                    <th>Orders</th>
                    <th>Units</th>
                    <th>Settled Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {topProducts.map((row) => (
                    <tr key={row.productId}>
                      <td className="of-mono">{row.productId}</td>
                      <td>
                        <strong>{row.name}</strong>
                      </td>
                      <td>{row.orderCount}</td>
                      <td>{row.unitsOrdered}</td>
                      <td>₹{row.revenue.toLocaleString("en-IN")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Status Distribution & Inventory Valuation</h2>
              <p className="of-card-subtitle">
                {inventoryOverview.totalUnits} units in stock worth ₹
                {inventoryOverview.inventoryValue.toLocaleString("en-IN")}
              </p>
            </div>
          </div>
          {distribution.length === 0 ? (
            <div className="of-empty-state">No orders available for distribution analysis.</div>
          ) : (
            <div className="of-bar-list">
              {distribution.map((item) => (
                <div key={item.status}>
                  <div className="of-bar-meta">
                    <span className={`of-badge ${item.badgeClass}`}>{item.label}</span>
                    <span>
                      {item.count} ({item.percentage}%)
                    </span>
                  </div>
                  <div className="of-bar-track">
                    <div
                      className={`of-bar-fill ${item.badgeClass}`}
                      style={{ width: `${item.percentage}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
