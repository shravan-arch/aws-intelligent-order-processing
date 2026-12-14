import { useCallback, useEffect, useMemo, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import Sidebar from "./components/Sidebar";
import Topbar from "./components/Topbar";
import CreateOrderModal from "./components/CreateOrderModal";
import OverviewPage from "./pages/OverviewPage";
import OrdersPage from "./pages/OrdersPage";
import OrderDetailsPage from "./pages/OrderDetailsPage";
import WorkflowMonitorPage from "./pages/WorkflowMonitorPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import { formatItemsSummary } from "./data/catalog";
import { isOrderTerminal } from "./schemas/orderSchema";
import { apiClient } from "./services/apiClient";
import "./App.css";

function resolvePageTitle(pathname) {
  if (pathname === "/orders") return "Orders";
  if (pathname.startsWith("/orders/")) return "Order Details";
  if (pathname === "/workflow") return "Workflow Monitor";
  if (pathname === "/analytics") return "Analytics";
  return "Overview";
}

function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const pageTitle = resolvePageTitle(location.pathname);

  const [products, setProducts] = useState([]);
  const [productsLoading, setProductsLoading] = useState(true);
  const [productsError, setProductsError] = useState("");

  const [orders, setOrders] = useState([]);
  const [ordersLoading, setOrdersLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [ordersError, setOrdersError] = useState("");
  const [nextToken, setNextToken] = useState(null);

  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);

  const loadProducts = useCallback(async () => {
    setProductsLoading(true);
    setProductsError("");
    try {
      const data = await apiClient.fetchProducts();
      setProducts(data.products);
    } catch (err) {
      setProductsError(err?.message || "Failed to load product catalog.");
    } finally {
      setProductsLoading(false);
    }
  }, []);

  const loadOrders = useCallback(
    async ({ status = statusFilter } = {}) => {
      setOrdersLoading(true);
      setOrdersError("");
      try {
        const page = await apiClient.fetchOrders({ status, limit: 20 });
        setOrders(page.orders);
        setNextToken(page.nextToken);
      } catch (err) {
        setOrdersError(err?.message || "Failed to load orders.");
      } finally {
        setOrdersLoading(false);
      }
    },
    [statusFilter]
  );

  const loadMoreOrders = useCallback(async () => {
    if (!nextToken || loadingMore) return;
    setLoadingMore(true);
    setOrdersError("");
    try {
      const page = await apiClient.fetchOrders({
        status: statusFilter,
        limit: 20,
        nextToken,
      });
      setOrders((prev) => {
        const seen = new Set(prev.map((o) => o.orderId));
        const uniqueNew = page.orders.filter((o) => !seen.has(o.orderId));
        return [...prev, ...uniqueNew];
      });
      setNextToken(page.nextToken);
    } catch (err) {
      setOrdersError(err?.message || "Failed to load additional orders.");
    } finally {
      setLoadingMore(false);
    }
  }, [loadingMore, nextToken, statusFilter]);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .fetchProducts()
      .then((data) => {
        if (!cancelled) {
          setProducts(data.products);
          setProductsError("");
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setProductsError(err?.message || "Failed to load product catalog.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setProductsLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .fetchOrders({ status: statusFilter, limit: 20 })
      .then((page) => {
        if (!cancelled) {
          setOrders(page.orders);
          setNextToken(page.nextToken);
          setOrdersError("");
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setOrdersError(err?.message || "Failed to load orders.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setOrdersLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [statusFilter]);

  const handleOrderUpdated = useCallback(
    (updatedOrder) => {
      if (!updatedOrder?.orderId) return;
      setOrders((prev) => {
        const exists = prev.some((o) => o.orderId === updatedOrder.orderId);
        if (!exists) return [updatedOrder, ...prev];
        return prev.map((o) => (o.orderId === updatedOrder.orderId ? updatedOrder : o));
      });
      if (isOrderTerminal(updatedOrder)) {
        loadProducts();
      }
    },
    [loadProducts]
  );

  const handleSubmitOrder = useCallback(
    async (payload, options) => {
      const result = await apiClient.createOrder(payload, options);
      // Refresh catalog stock & orders list in background
      loadProducts();
      loadOrders({ status: statusFilter });
      return result;
    },
    [loadOrders, loadProducts, statusFilter]
  );

  const filteredOrders = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return orders;
    return orders.filter((order) => {
      const searchable = `${order.orderId} ${order.customerId} ${order.customerName || ""} ${formatItemsSummary(order.items, products)} ${order.status}`;
      return searchable.toLowerCase().includes(query);
    });
  }, [orders, products, search]);

  const apiConnected = !ordersError && !productsError && Boolean(apiClient.baseUrl);

  return (
    <div className="app-shell">
      <Sidebar mobileMenuOpen={mobileMenu} onNavigate={() => setMobileMenu(false)} />

      <main className="main-area">
        <Topbar
          pageTitle={pageTitle}
          apiConnected={apiConnected}
          onToggleMobileMenu={() => setMobileMenu((prev) => !prev)}
        />

        <div className="page-content">
          <div className="page-heading">
            <div>
              <span className="eyebrow">ORDER OPERATIONS PLATFORM</span>
              <h1>{pageTitle}</h1>
              <p>Monitor, manage and analyze your order processing operations.</p>
            </div>
            <button
              type="button"
              className="primary-button"
              onClick={() => {
                loadProducts();
                setShowCreateModal(true);
              }}
            >
              <Plus size={17} /> Create Order
            </button>
          </div>

          <Routes>
            <Route
              path="/"
              element={
                <OverviewPage
                  orders={orders}
                  products={products}
                  loading={ordersLoading}
                  error={ordersError}
                  hasMore={Boolean(nextToken)}
                  onRefresh={() => loadOrders({ status: statusFilter })}
                  onViewAllOrders={() => navigate("/orders")}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
                />
              }
            />
            <Route
              path="/orders"
              element={
                <OrdersPage
                  orders={filteredOrders}
                  products={products}
                  search={search}
                  statusFilter={statusFilter}
                  loading={ordersLoading}
                  loadingMore={loadingMore}
                  error={ordersError}
                  hasMore={Boolean(nextToken)}
                  onSearchChange={setSearch}
                  onStatusFilterChange={setStatusFilter}
                  onRefresh={() => loadOrders({ status: statusFilter })}
                  onLoadMore={loadMoreOrders}
                  onOpenCreateOrder={() => {
                    loadProducts();
                    setShowCreateModal(true);
                  }}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
                />
              }
            />
            <Route
              path="/orders/:orderId"
              element={
                <OrderDetailsPage
                  api={apiClient}
                  products={products}
                  onOrderUpdated={handleOrderUpdated}
                />
              }
            />
            <Route
              path="/workflow"
              element={
                <WorkflowMonitorPage
                  orders={orders}
                  loading={ordersLoading}
                  error={ordersError}
                  onRefresh={() => loadOrders({ status: statusFilter })}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
                />
              }
            />
            <Route
              path="/analytics"
              element={
                <AnalyticsPage
                  orders={orders}
                  error={ordersError}
                  hasMore={Boolean(nextToken)}
                  loadingMore={loadingMore}
                  onLoadMore={loadMoreOrders}
                  onRefresh={() => loadOrders({ status: statusFilter })}
                />
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>

          <footer>
            OrderFlow · Intelligent Order Processing System <span>Local API Integration</span>
          </footer>
        </div>
      </main>

      {showCreateModal && (
        <CreateOrderModal
          products={products}
          productsLoading={productsLoading}
          productsError={productsError}
          onRetryProducts={loadProducts}
          onClose={() => setShowCreateModal(false)}
          onSubmitOrder={handleSubmitOrder}
          onViewOrder={(id) => {
            setShowCreateModal(false);
            navigate(`/orders/${encodeURIComponent(id)}`);
          }}
        />
      )}
    </div>
  );
}

export default App;
