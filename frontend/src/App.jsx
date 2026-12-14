
import { useState } from "react";
import {
  LayoutDashboard, ShoppingCart, Workflow, ChartNoAxesCombined,
  Settings, Bell, Search, Plus, ArrowUpRight, ArrowDownRight,
  CheckCircle2, Clock3, XCircle, Package, Menu, Activity
} from "lucide-react";
import {
  ResponsiveContainer, AreaChart, Area, CartesianGrid,
  XAxis, YAxis, Tooltip
} from "recharts";
import "./App.css";

const initialOrders = [
  { id: "ORD-1042", customer: "Rahul Sharma", product: "Laptop", amount: 65000, status: "Completed", date: "14 Dec 2026" },
  { id: "ORD-1041", customer: "Priya Verma", product: "Monitor", amount: 18000, status: "Processing", date: "14 Dec 2026" },
  { id: "ORD-1040", customer: "Amit Patel", product: "Keyboard", amount: 3500, status: "Completed", date: "13 Dec 2026" },
  { id: "ORD-1039", customer: "Neha Singh", product: "Headphones", amount: 4500, status: "Failed", date: "13 Dec 2026" },
  { id: "ORD-1038", customer: "Karan Mehta", product: "Mouse", amount: 1200, status: "Completed", date: "12 Dec 2026" }
];

const chartData = [
  { day: "Mon", orders: 24 },
  { day: "Tue", orders: 38 },
  { day: "Wed", orders: 31 },
  { day: "Thu", orders: 52 },
  { day: "Fri", orders: 43 },
  { day: "Sat", orders: 67 },
  { day: "Sun", orders: 58 }
];

const navigation = [
  { name: "Overview", icon: LayoutDashboard },
  { name: "Orders", icon: ShoppingCart },
  { name: "Workflow Monitor", icon: Workflow },
  { name: "Analytics", icon: ChartNoAxesCombined }
];

function App() {
  const [activePage, setActivePage] = useState("Overview");
  const [orders, setOrders] = useState(initialOrders);
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [form, setForm] = useState({
    customer: "", product: "Laptop", amount: ""
  });

  const completed = orders.filter(o => o.status === "Completed").length;
  const failed = orders.filter(o => o.status === "Failed").length;
  const filteredOrders = orders.filter(o =>
    `${o.id} ${o.customer} ${o.product} ${o.status}`
      .toLowerCase().includes(search.toLowerCase())
  );

  function createOrder(e) {
    e.preventDefault();

    if (!form.customer.trim() || Number(form.amount) <= 0) return;

    const newOrder = {
      id: `ORD-${1043 + orders.length - initialOrders.length}`,
      customer: form.customer,
      product: form.product,
      amount: Number(form.amount),
      status: "Processing",
      date: new Date().toLocaleDateString("en-IN", {
        day: "2-digit", month: "short", year: "numeric"
      })
    };

    setOrders(prev => [newOrder, ...prev]);
    setForm({ customer: "", product: "Laptop", amount: "" });
    setShowForm(false);
    setActivePage("Orders");
  }

  function renderContent() {
    if (activePage === "Orders") {
      return (
        <section className="content-card">
          <div className="section-heading">
            <div>
              <h2>Order Management</h2>
              <p>Monitor and manage incoming customer orders.</p>
            </div>
            <button className="primary-button" onClick={() => setShowForm(true)}>
              <Plus size={17} /> New Order
            </button>
          </div>
          <div className="search-box">
            <Search size={18} />
            <input value={search} onChange={e => setSearch(e.target.value)}
              placeholder="Search orders, customers or products..." />
          </div>
          <OrdersTable orders={filteredOrders} />
        </section>
      );
    }

    if (activePage === "Workflow Monitor") {
      return (
        <section className="content-card">
          <h2>Workflow Monitor</h2>
          <p className="muted">Order processing lifecycle and execution stages.</p>
          <div className="workflow-list">
            {[
              ["Order Validation", "Validate incoming customer details", "Active"],
              ["Inventory Check", "Verify product availability", "Ready"],
              ["Payment Processing", "Authorize the payment", "Ready"],
              ["Order Confirmation", "Complete and confirm the order", "Ready"]
            ].map(([title, description, status], i) => (
              <div className="workflow-step" key={title}>
                <div className="step-number">{i + 1}</div>
                <div className="step-info">
                  <strong>{title}</strong>
                  <span>{description}</span>
                </div>
                <span className={`status ${status === "Active" ? "processing" : "pending"}`}>
                  {status}
                </span>
              </div>
            ))}
          </div>
          <p className="demo-note">
            Workflow stages are currently illustrative. Live AWS execution monitoring will be connected after deployment.
          </p>
        </section>
      );
    }

    if (activePage === "Analytics") {
      return (
        <section className="content-card">
          <h2>Order Analytics</h2>
          <p className="muted">Sample weekly order volume.</p>
          <div className="large-chart">
            <OrdersChart />
          </div>
          <div className="analytics-summary">
            <div><strong>{orders.length}</strong><span>Total orders in this local dataset</span></div>
            <div><strong>{completed}</strong><span>Completed orders</span></div>
            <div><strong>{failed}</strong><span>Failed orders</span></div>
          </div>
          <p className="demo-note">Analytics currently use sample and local session data.</p>
        </section>
      );
    }

    return (
      <>
        <div className="stats-grid">
          <StatCard title="Total Orders" value={orders.length} change="Sample dataset" icon={ShoppingCart} />
          <StatCard title="Completed Orders" value={completed} change="Successful statuses" icon={CheckCircle2} />
          <StatCard title="Processing" value={orders.filter(o => o.status === "Processing").length} change="Awaiting processing" icon={Clock3} />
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
            {[
              ["Validation", "Order data verification", "Active"],
              ["Inventory", "Stock availability", "Ready"],
              ["Payment", "Payment authorization", "Ready"],
              ["Confirmation", "Final order confirmation", "Ready"]
            ].map(([name, description, status]) => (
              <div className="pipeline-row" key={name}>
                <div className="pipeline-icon"><CheckCircle2 size={18} /></div>
                <div className="pipeline-text">
                  <strong>{name}</strong>
                  <span>{description}</span>
                </div>
                <span className={`status ${status === "Active" ? "processing" : "pending"}`}>{status}</span>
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
            <button className="text-button" onClick={() => setActivePage("Orders")}>
              View all <ArrowUpRight size={16} />
            </button>
          </div>
          <OrdersTable orders={orders.slice(0, 5)} />
        </section>
      </>
    );
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileMenu ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-logo"><Package size={23} /></div>
          <div><strong>OrderFlow</strong><span>INTELLIGENT SYSTEM</span></div>
        </div>

        <span className="nav-label">WORKSPACE</span>
        <nav>
          {navigation.map(({ name, icon: Icon }) => (
            <button key={name}
              className={`nav-item ${activePage === name ? "active" : ""}`}
              onClick={() => { setActivePage(name); setMobileMenu(false); }}>
              <Icon size={19} /> {name}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <button className="nav-item">
            <Settings size={19} /> Settings
          </button>
          <div className="profile">
            <div className="avatar">SA</div>
            <div><strong>Administrator</strong><span>Project workspace</span></div>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button className="menu-button" onClick={() => setMobileMenu(!mobileMenu)}>
            <Menu size={22} />
          </button>
          <div className="breadcrumb">Workspace <span>/</span> {activePage}</div>
          <div className="topbar-right">
            <span className="environment"><span></span> Development</span>
            <button className="icon-button" aria-label="Notifications"><Bell size={19} /></button>
            <div className="top-avatar">SA</div>
          </div>
        </header>

        <div className="page-content">
          <div className="page-heading">
            <div>
              <span className="eyebrow">ORDER OPERATIONS PLATFORM</span>
              <h1>{activePage}</h1>
              <p>Monitor, manage and analyze your order processing operations.</p>
            </div>
            <button className="primary-button" onClick={() => setShowForm(true)}>
              <Plus size={17} /> Create Order
            </button>
          </div>
          {renderContent()}
          <footer>OrderFlow · Intelligent Order Processing System <span>Development Preview</span></footer>
        </div>
      </main>

      {showForm && (
        <div className="modal-backdrop" onClick={() => setShowForm(false)}>
          <form className="order-modal" onSubmit={createOrder} onClick={e => e.stopPropagation()}>
            <div className="section-heading">
              <div><h2>Create New Order</h2><p>Enter customer and order details.</p></div>
              <button type="button" className="close-button" onClick={() => setShowForm(false)}>×</button>
            </div>
            <label>Customer name</label>
            <input required value={form.customer}
              onChange={e => setForm({ ...form, customer: e.target.value })}
              placeholder="Enter customer name" />
            <label>Product</label>
            <select value={form.product}
              onChange={e => setForm({ ...form, product: e.target.value })}>
              <option>Laptop</option><option>Monitor</option>
              <option>Keyboard</option><option>Mouse</option><option>Headphones</option>
            </select>
            <label>Order amount (INR)</label>
            <input required type="number" min="1" value={form.amount}
              onChange={e => setForm({ ...form, amount: e.target.value })}
              placeholder="Enter amount" />
            <button className="primary-button submit-button" type="submit">Create Order</button>
            <p className="demo-note">This creates a local demonstration order. It does not invoke AWS or process a real payment.</p>
          </form>
        </div>
      )}
    </div>
  );
}

function StatCard({ title, value, change, icon: Icon }) {
  return (
    <div className="stat-card">
      <div className="stat-top"><span>{title}</span><div className="stat-icon"><Icon size={19} /></div></div>
      <strong className="stat-value">{value}</strong>
      <span className="stat-caption">{change}</span>
    </div>
  );
}

function OrdersChart() {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={chartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
        <defs>
          <linearGradient id="orderGradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#6366f1" stopOpacity={0.25} />
            <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#edf0f5" strokeDasharray="4 4" vertical={false} />
        <XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: "#9299a8", fontSize: 12 }} />
        <YAxis axisLine={false} tickLine={false} tick={{ fill: "#9299a8", fontSize: 12 }} />
        <Tooltip />
        <Area type="monotone" dataKey="orders" stroke="#6366f1"
          strokeWidth={3} fill="url(#orderGradient)" />
      </AreaChart>
    </ResponsiveContainer>
  );
}

function OrdersTable({ orders }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>ORDER ID</th><th>CUSTOMER</th><th>PRODUCT</th><th>AMOUNT</th><th>DATE</th><th>STATUS</th></tr>
        </thead>
        <tbody>
          {orders.map(order => (
            <tr key={order.id}>
              <td className="order-id">{order.id}</td>
              <td>{order.customer}</td>
              <td>{order.product}</td>
              <td>₹{order.amount.toLocaleString("en-IN")}</td>
              <td>{order.date}</td>
              <td><span className={`status ${order.status.toLowerCase()}`}>{order.status}</span></td>
            </tr>
          ))}
          {orders.length === 0 && <tr><td colSpan="6" className="empty-state">No matching orders found.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export default App;
