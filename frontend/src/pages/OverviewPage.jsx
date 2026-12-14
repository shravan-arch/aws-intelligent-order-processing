import { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  CreditCard,
  IndianRupee,
  RefreshCw,
  ShoppingCart,
  XCircle,
} from "lucide-react";
import StatCard from "../components/StatCard";
import OrdersChart from "../components/OrdersChart";
import OrdersTable from "../components/OrdersTable";
import {
  EmptyStateIllustration,
  WorkflowStageIndicator,
} from "../components/VisualAssets";
import { getProductById } from "../data/catalog";
import {
  ORDER_FILTER_STATUSES,
  formatOrderDateTime,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema";
import {
  computeDashboardMetrics,
  computeInventoryOverview,
  computeOrderTimeline,
  computeStatusDistribution,
  computeTopProducts,
  filterOrdersByCriteria,
} from "../utils/analytics";

export default function OverviewPage({
  orders,
  products,
  activityEvents = [],
  loading,
  error,
  hasMore,
  onRefresh,
  onViewAllOrders,
  onViewProducts,
  onViewWorkflow,
  onSelectOrder,
}) {
  const [dateRange, setDateRange] = useState("all");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [productFilter, setProductFilter] = useState("ALL");

  const filteredOrders = useMemo(
    () =>
      filterOrdersByCriteria(orders, {
        dateRange,
        status: statusFilter,
        productId: productFilter,
      }),
    [dateRange, orders, productFilter, statusFilter]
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
    () => computeTopProducts(filteredOrders, products).slice(0, 5),
    [filteredOrders, products]
  );
  const inventoryOverview = useMemo(() => computeInventoryOverview(products), [products]);

  const activeExecutions = useMemo(
    () =>
      filteredOrders.filter(
        (o) => o.status === "PROCESSING" || o.status === "PENDING" || o.workflowStatus === "RUNNING"
      ),
    [filteredOrders]
  );
  const failedExecutions = useMemo(
    () =>
      filteredOrders.filter(
        (o) =>
          o.status === "FAILED" ||
          o.status === "PAYMENT_REJECTED" ||
          o.status === "OUT_OF_STOCK" ||
          o.status === "REJECTED"
      ),
    [filteredOrders]
  );

  return (
    <>
      {error && (
        <div className="of-alert error">
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={onRefresh}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      {/* Operational Filters */}
      <section className="of-card" style={{ padding: "14px 18px" }}>
        <div className="of-toolbar" style={{ marginBottom: 0 }}>
          <select
            aria-label="Filter by date range"
            className="of-select"
            value={dateRange}
            onChange={(e) => setDateRange(e.target.value)}
          >
            <option value="all">All Loaded Dates</option>
            <option value="7d">Last 7 Days</option>
            <option value="30d">Last 30 Days</option>
          </select>

          <select
            aria-label="Filter by order status"
            className="of-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="ALL">All Statuses</option>
            {ORDER_FILTER_STATUSES.map((status) => (
              <option key={status} value={status}>
                {formatStatusLabel(status)}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by product"
            className="of-select"
            value={productFilter}
            onChange={(e) => setProductFilter(e.target.value)}
          >
            <option value="ALL">All Products</option>
            {products.map((product) => (
              <option key={product.productId} value={product.productId}>
                {product.name} ({product.productId})
              </option>
            ))}
          </select>

          {(dateRange !== "all" || statusFilter !== "ALL" || productFilter !== "ALL") && (
            <button
              type="button"
              className="of-btn-secondary"
              onClick={() => {
                setDateRange("all");
                setStatusFilter("ALL");
                setProductFilter("ALL");
              }}
            >
              Reset Filters
            </button>
          )}

          <button
            type="button"
            className="of-btn-secondary"
            style={{ marginLeft: "auto" }}
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? "of-spin" : ""} /> Refresh
          </button>
        </div>
      </section>

      {/* Primary KPIs */}
      <div className="of-kpi-grid">
        <StatCard
          title="Total Orders"
          value={metrics.totalOrders}
          change={hasMore ? "Loaded page subset" : "Persisted orders"}
          icon={ShoppingCart}
        />
        <StatCard
          title="Pending / Processing"
          value={metrics.processingOrders}
          change="Active Saga workflows"
          icon={Clock3}
        />
        <StatCard
          title="Completed Orders"
          value={metrics.completedOrders}
          change={
            metrics.completionRate !== null
              ? `${metrics.completionRate}% completion rate`
              : "No orders yet"
          }
          icon={CheckCircle2}
        />
        <StatCard
          title="Failed Orders"
          value={metrics.failedOrders}
          change="Rejected or compensated"
          icon={XCircle}
        />
      </div>

      {/* Financial & Inventory KPIs */}
      <div className="of-kpi-grid-3">
        <StatCard
          title="Settled Revenue"
          value={`₹${metrics.completedOrderValue.toLocaleString("en-IN")}`}
          change={`Total order value ₹${metrics.totalOrderValue.toLocaleString("en-IN")}`}
          icon={IndianRupee}
        />
        <StatCard
          title="Payment Success Rate"
          value={metrics.paymentSuccessRate !== null ? `${metrics.paymentSuccessRate}%` : "—"}
          change={
            metrics.paymentAttempted > 0
              ? `${metrics.completedOrders} authorized / ${metrics.paymentRejectedCount} rejected`
              : "No payment attempts yet"
          }
          icon={CreditCard}
        />
        <StatCard
          title="Low Stock Products"
          value={metrics.lowStockProducts}
          change={`${inventoryOverview.totalUnits} total units across ${inventoryOverview.totalSkus} SKUs`}
          icon={AlertTriangle}
        />
      </div>

      {/* Charts */}
      <div className="of-grid-2">
        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Orders Over Time</h2>
              <p className="of-card-subtitle">
                {timeline.hasDatedOrders
                  ? "Order volume grouped by creation date"
                  : "Awaiting persisted order data"}
              </p>
            </div>
            <span className="of-badge neutral">{filteredOrders.length} orders</span>
          </div>
          <div className="of-chart-box">
            <OrdersChart
              data={timeline.series}
              dataKey="orders"
              valueLabel="Orders"
              emptyTitle="No timestamped order activity yet."
              emptySubtitle="Create an order to populate order volume trends."
            />
          </div>
        </section>

        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Revenue Over Time</h2>
              <p className="of-card-subtitle">Settled INR revenue from completed orders</p>
            </div>
            <span className="of-badge accent">
              ₹{metrics.completedOrderValue.toLocaleString("en-IN")}
            </span>
          </div>
          <div className="of-chart-box">
            <OrdersChart
              data={timeline.series}
              dataKey="revenue"
              valueLabel="Revenue"
              emptyTitle="No completed order revenue yet."
              emptySubtitle="Completed orders will appear in this revenue timeline."
            />
          </div>
        </section>
      </div>

      {/* Distribution, Top Products & Inventory Summary */}
      <div className="of-grid-main">
        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Top-Selling Products</h2>
              <p className="of-card-subtitle">Ranked by units ordered across filtered orders</p>
            </div>
            {onViewProducts && (
              <button type="button" className="of-btn-ghost" onClick={onViewProducts}>
                Inventory <ArrowUpRight size={15} />
              </button>
            )}
          </div>
          {topProducts.length === 0 ? (
            <div className="of-empty-state">
              <EmptyStateIllustration variant="inventory" />
              <strong>No product sales data yet</strong>
              <span>Submit orders to view SKU demand and settled revenue.</span>
            </div>
          ) : (
            <div className="of-table-wrap">
              <table className="of-table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>SKU</th>
                    <th>Units Ordered</th>
                    <th>Settled Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {topProducts.map((item) => {
                    const catalogProduct = getProductById(item.productId, products);
                    return (
                      <tr key={item.productId}>
                        <td>
                          <div className="of-product-cell">
                            {catalogProduct?.imageUrl && (
                              <img
                                src={catalogProduct.imageUrl}
                                alt={item.name}
                                className="of-product-thumb"
                                onError={(e) => {
                                  e.currentTarget.style.display = "none";
                                }}
                              />
                            )}
                            <strong>{item.name}</strong>
                          </div>
                        </td>
                        <td className="of-mono">{item.productId}</td>
                        <td>{item.unitsOrdered}</td>
                        <td>₹{item.revenue.toLocaleString("en-IN")}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Order Status & Payment Health</h2>
              <p className="of-card-subtitle">Live distribution from persisted orders</p>
            </div>
            <Activity size={18} style={{ color: "#F97316" }} />
          </div>
          {distribution.length === 0 ? (
            <div className="of-empty-state">
              <strong>No orders in selection</strong>
              <span>Adjust filters or create a new order.</span>
            </div>
          ) : (
            <div className="of-bar-list">
              {distribution.map((row) => (
                <div key={row.status}>
                  <div className="of-bar-meta">
                    <span className={`of-badge ${row.badgeClass}`}>{row.label}</span>
                    <span>
                      {row.count} ({row.percentage}%)
                    </span>
                  </div>
                  <div className="of-bar-track">
                    <div
                      className={`of-bar-fill ${row.badgeClass}`}
                      style={{ width: `${row.percentage}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Operational Monitoring: Recent Orders, Executions & Activity */}
      <div className="of-grid-2">
        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Workflow Executions Watch</h2>
              <p className="of-card-subtitle">
                {activeExecutions.length} active · {failedExecutions.length} failed
              </p>
            </div>
            {onViewWorkflow && (
              <button type="button" className="of-btn-ghost" onClick={onViewWorkflow}>
                Monitor <ArrowUpRight size={15} />
              </button>
            )}
          </div>
          {filteredOrders.length === 0 ? (
            <div className="of-empty-state">
              <EmptyStateIllustration variant="workflow" />
              <strong>No workflow executions yet</strong>
              <span>Workflow executions appear here when orders are submitted.</span>
            </div>
          ) : (
            <div className="of-timeline">
              {filteredOrders.slice(0, 5).map((order, idx) => (
                <div className="of-timeline-item" key={order.orderId}>
                  <div className="of-timeline-step">{idx + 1}</div>
                  <div className="of-timeline-body">
                    <button
                      type="button"
                      className="of-order-link"
                      onClick={() => onSelectOrder(order.orderId)}
                    >
                      {order.orderId}
                    </button>
                    <span>
                      {order.workflowStatus || "UNKNOWN"} ·{" "}
                      {formatOrderDateTime(order.updatedAt || order.createdAt)}
                    </span>
                    <div style={{ marginTop: 6 }}>
                      <WorkflowStageIndicator status={order.status} />
                    </div>
                  </div>
                  <span className={`of-badge ${getStatusBadgeClass(order.status)}`}>
                    {formatStatusLabel(order.status)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="of-card">
          <div className="of-card-header">
            <div>
              <h2>Recent Operational Activity</h2>
              <p className="of-card-subtitle">Latest backend events and state transitions</p>
            </div>
          </div>
          {activityEvents.length === 0 ? (
            <div className="of-empty-state">
              <strong>No activity events recorded yet</strong>
              <span>Order, payment, and inventory actions will appear here.</span>
            </div>
          ) : (
            <div className="of-timeline">
              {activityEvents.slice(0, 5).map((evt, idx) => (
                <div className="of-timeline-item" key={evt.eventId || idx}>
                  <div className="of-timeline-step">{idx + 1}</div>
                  <div className="of-timeline-body">
                    <strong>{evt.summary || evt.eventType}</strong>
                    <span>
                      {evt.actorLabel || evt.actorId || "System"} ·{" "}
                      {formatOrderDateTime(evt.createdAt)}
                    </span>
                  </div>
                  <span className="of-badge neutral">{evt.eventType}</span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Recent Orders</h2>
            <p className="of-card-subtitle">Latest persisted customer orders</p>
          </div>
          <button type="button" className="of-btn-ghost" onClick={onViewAllOrders}>
            View all <ArrowUpRight size={15} />
          </button>
        </div>
        <OrdersTable
          orders={filteredOrders.slice(0, 5)}
          products={products}
          onSelectOrder={onSelectOrder}
          emptyMessage={loading ? "Loading recent orders..." : "No persisted orders yet."}
        />
      </section>
    </>
  );
}
