import { useState } from "react";
import { Plus } from "lucide-react";
import Sidebar from "./components/Sidebar";
import Topbar from "./components/Topbar";
import CreateOrderModal from "./components/CreateOrderModal";
import OverviewPage from "./pages/OverviewPage";
import OrdersPage from "./pages/OrdersPage";
import WorkflowMonitorPage from "./pages/WorkflowMonitorPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import { initialOrders } from "./data/mockData";
import { formatItemsSummary } from "./data/catalog";
import { buildCanonicalOrder } from "./schemas/orderSchema";
import "./App.css";

const FAILED_STATUSES = new Set(["FAILED", "REJECTED", "OUT_OF_STOCK", "PAYMENT_REJECTED"]);

function App() {
  const [activePage, setActivePage] = useState("Overview");
  const [orders, setOrders] = useState(initialOrders);
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);

  const completed = orders.filter((o) => o.status === "COMPLETED").length;
  const failed = orders.filter((o) => FAILED_STATUSES.has(o.status)).length;
  const filteredOrders = orders.filter((o) => {
    const searchable = `${o.orderId} ${o.customerId} ${o.customerName} ${formatItemsSummary(o.items)} ${o.status}`;
    return searchable.toLowerCase().includes(search.toLowerCase());
  });

  const nextOrderNumber = 1043 + orders.length - initialOrders.length;

  function handleSelectPage(pageName) {
    setActivePage(pageName);
    setMobileMenu(false);
  }

  function handleCreateOrder(draft) {
    const newOrder = buildCanonicalOrder(draft);
    setOrders((prev) => [newOrder, ...prev]);
    setShowForm(false);
    setActivePage("Orders");
  }

  function renderContent() {
    if (activePage === "Orders") {
      return (
        <OrdersPage
          orders={filteredOrders}
          search={search}
          onSearchChange={setSearch}
          onOpenCreateOrder={() => setShowForm(true)}
        />
      );
    }

    if (activePage === "Workflow Monitor") {
      return <WorkflowMonitorPage />;
    }

    if (activePage === "Analytics") {
      return (
        <AnalyticsPage
          totalOrders={orders.length}
          completedOrders={completed}
          failedOrders={failed}
        />
      );
    }

    return (
      <OverviewPage
        orders={orders}
        completed={completed}
        failed={failed}
        onViewAllOrders={() => setActivePage("Orders")}
      />
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        onSelectPage={handleSelectPage}
        mobileMenuOpen={mobileMenu}
      />

      <main className="main-area">
        <Topbar
          activePage={activePage}
          onToggleMobileMenu={() => setMobileMenu((prev) => !prev)}
        />

        <div className="page-content">
          <div className="page-heading">
            <div>
              <span className="eyebrow">ORDER OPERATIONS PLATFORM</span>
              <h1>{activePage}</h1>
              <p>Monitor, manage and analyze your order processing operations.</p>
            </div>
            <button type="button" className="primary-button" onClick={() => setShowForm(true)}>
              <Plus size={17} /> Create Order
            </button>
          </div>
          {renderContent()}
          <footer>
            OrderFlow · Intelligent Order Processing System <span>Development Preview</span>
          </footer>
        </div>
      </main>

      {showForm && (
        <CreateOrderModal
          nextOrderNumber={nextOrderNumber}
          onClose={() => setShowForm(false)}
          onCreateOrder={handleCreateOrder}
        />
      )}
    </div>
  );
}

export default App;
