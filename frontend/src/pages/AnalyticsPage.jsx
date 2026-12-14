import OrdersChart from "../components/OrdersChart";

export default function AnalyticsPage({ totalOrders, completedOrders, failedOrders }) {
  return (
    <section className="content-card">
      <h2>Order Analytics</h2>
      <p className="muted">Sample weekly order volume.</p>
      <div className="large-chart">
        <OrdersChart />
      </div>
      <div className="analytics-summary">
        <div>
          <strong>{totalOrders}</strong>
          <span>Total orders in this local dataset</span>
        </div>
        <div>
          <strong>{completedOrders}</strong>
          <span>Completed orders</span>
        </div>
        <div>
          <strong>{failedOrders}</strong>
          <span>Failed orders</span>
        </div>
      </div>
      <p className="demo-note">Analytics currently use sample and local session data.</p>
    </section>
  );
}
