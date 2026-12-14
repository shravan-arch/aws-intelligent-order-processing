import {
  ShoppingCart,
  CheckCircle2,
  Clock3,
  XCircle,
  ArrowUpRight,
  Activity,
} from "lucide-react";
import StatCard from "../components/StatCard";
import OrdersChart from "../components/OrdersChart";
import OrdersTable from "../components/OrdersTable";
import { workflowOverviewStages } from "../data/mockData";

export default function OverviewPage({ orders, completed, failed, onViewAllOrders }) {
  const processing = orders.filter((o) => o.status === "PROCESSING").length;

  return (
    <>
      <div className="stats-grid">
        <StatCard title="Total Orders" value={orders.length} change="Sample dataset" icon={ShoppingCart} />
        <StatCard title="Completed Orders" value={completed} change="Successful statuses" icon={CheckCircle2} />
        <StatCard title="Processing" value={processing} change="Awaiting processing" icon={Clock3} />
        <StatCard title="Failed Orders" value={failed} change="Requires attention" icon={XCircle} />
      </div>

      <div className="dashboard-grid">
        <section className="content-card chart-card">
          <div className="section-heading">
            <div>
              <h2>Order Activity</h2>
              <p>Weekly order volume · Sample data</p>
            </div>
            <span className="chart-period">Last 7 days</span>
          </div>
          <div className="chart-container">
            <OrdersChart />
          </div>
        </section>

        <section className="content-card workflow-card">
          <div className="section-heading">
            <div>
              <h2>Workflow Status</h2>
              <p>Processing pipeline overview</p>
            </div>
            <Activity size={20} className="muted-icon" />
          </div>
          {workflowOverviewStages.map(([name, description, status]) => (
            <div className="pipeline-row" key={name}>
              <div className="pipeline-icon">
                <CheckCircle2 size={18} />
              </div>
              <div className="pipeline-text">
                <strong>{name}</strong>
                <span>{description}</span>
              </div>
              <span className={`status ${status === "Active" ? "processing" : "pending"}`}>
                {status}
              </span>
            </div>
          ))}
          <p className="demo-note">Illustrative status — not connected to AWS yet.</p>
        </section>
      </div>

      <section className="content-card recent-orders">
        <div className="section-heading">
          <div>
            <h2>Recent Orders</h2>
            <p>Latest customer order activity</p>
          </div>
          <button type="button" className="text-button" onClick={onViewAllOrders}>
            View all <ArrowUpRight size={16} />
          </button>
        </div>
        <OrdersTable orders={orders.slice(0, 5)} />
      </section>
    </>
  );
}
