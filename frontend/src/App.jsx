import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import Sidebar from "./components/Sidebar";
import Topbar from "./components/Topbar";
import BrandLogo from "./components/BrandLogo";
import { SkeletonLines } from "./components/VisualAssets";
import CreateOrderModal from "./components/CreateOrderModal";
import OverviewPage from "./pages/OverviewPage";
import OrdersPage from "./pages/OrdersPage";
import OrderDetailsPage from "./pages/OrderDetailsPage";
import ProductsPage from "./pages/ProductsPage";
import CustomersPage from "./pages/CustomersPage";
import WorkflowMonitorPage from "./pages/WorkflowMonitorPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import NotificationsPage from "./pages/NotificationsPage";
import ActivityLogPage from "./pages/ActivityLogPage";
import ProfilePage from "./pages/ProfilePage";
import SettingsPage from "./pages/SettingsPage";
import LandingPage from "./pages/LandingPage";
import { LoginPage, RegisterPage } from "./pages/AuthPages";
import { formatItemsSummary } from "./data/catalog";
import { isOrderTerminal } from "./schemas/orderSchema";
import { filterOrdersByCriteria } from "./utils/analytics";
import { apiClient } from "./services/apiClient";
import "./App.css";

const TOKEN_STORAGE_KEY = "orderflow_auth_token";

function readStoredToken() {
  try {
    return (
      globalThis.localStorage?.getItem(TOKEN_STORAGE_KEY) ||
      globalThis.sessionStorage?.getItem(TOKEN_STORAGE_KEY) ||
      ""
    );
  } catch {
    return "";
  }
}

function persistToken(token, remember) {
  try {
    globalThis.localStorage?.removeItem(TOKEN_STORAGE_KEY);
    globalThis.sessionStorage?.removeItem(TOKEN_STORAGE_KEY);
    if (!token) return;
    if (remember) {
      globalThis.localStorage?.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      globalThis.sessionStorage?.setItem(TOKEN_STORAGE_KEY, token);
    }
  } catch {
    // Ignore storage quota errors
  }
}

const PAGE_TITLES = [
  ["/", "Overview"],
  ["/orders", "Orders"],
  ["/products", "Products & Inventory"],
  ["/customers", "Customers"],
  ["/workflow", "Workflow Monitor"],
  ["/analytics", "Analytics & Reports"],
  ["/notifications", "Notifications"],
  ["/activity", "Activity Log"],
  ["/settings", "Settings"],
  ["/profile", "My Profile"],
];

function resolvePageTitle(pathname) {
  if (pathname.startsWith("/orders/")) return "Order Details";
  const match = PAGE_TITLES.find(([path]) => path === pathname);
  return match ? match[1] : "Overview";
}

function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const pageTitle = resolvePageTitle(location.pathname);

  const [authToken, setAuthToken] = useState(() => readStoredToken());
  const [user, setUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(() => Boolean(readStoredToken()));
  const tokenRef = useRef(authToken);

  const [products, setProducts] = useState([]);
  const [productsLoading, setProductsLoading] = useState(false);
  const [productsError, setProductsError] = useState("");

  const [orders, setOrders] = useState([]);
  const [ordersLoading, setOrdersLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [ordersError, setOrdersError] = useState("");
  const [nextToken, setNextToken] = useState(null);

  const [unreadNotifications, setUnreadNotifications] = useState(0);
  const [activityEvents, setActivityEvents] = useState([]);

  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [pageLimit, setPageLimit] = useState(20);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);

  const clearAuthState = useCallback(() => {
    tokenRef.current = "";
    persistToken("", false);
    setAuthToken("");
    setUser(null);
    setOrders([]);
    setProducts([]);
    setActivityEvents([]);
    setUnreadNotifications(0);
  }, []);

  useEffect(() => {
    tokenRef.current = authToken;
    apiClient.setAuthHandlers({
      getToken: () => tokenRef.current,
      onUnauthorized: clearAuthState,
    });
  }, [authToken, clearAuthState]);

  // Restore session on initial mount when a token exists
  useEffect(() => {
    if (!authToken) return undefined;
    let cancelled = false;
    apiClient
      .fetchCurrentUser()
      .then((data) => {
        if (!cancelled) {
          setUser(data.user);
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearAuthState();
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAuthChecking(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [authToken, clearAuthState]);

  const loadProducts = useCallback(async () => {
    if (!tokenRef.current) return;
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
    async ({ status = statusFilter, limit = pageLimit } = {}) => {
      if (!tokenRef.current) return;
      setOrdersLoading(true);
      setOrdersError("");
      try {
        const page = await apiClient.fetchOrders({ status, limit });
        setOrders(page.orders);
        setNextToken(page.nextToken);
      } catch (err) {
        setOrdersError(err?.message || "Failed to load orders.");
      } finally {
        setOrdersLoading(false);
      }
    },
    [pageLimit, statusFilter]
  );

  const loadOperationalFeeds = useCallback(async () => {
    if (!tokenRef.current) return;
    try {
      const [notifData, activityData, settingsData] = await Promise.all([
        apiClient.fetchNotifications({ limit: 20 }),
        apiClient.fetchActivity({ limit: 15 }),
        apiClient.fetchSettings(),
      ]);
      if (typeof notifData?.unreadCount === "number") {
        setUnreadNotifications(notifData.unreadCount);
      }
      if (Array.isArray(activityData?.events)) {
        setActivityEvents(activityData.events);
      }
      if (typeof settingsData?.settings?.defaultOrderLimit === "number") {
        setPageLimit(settingsData.settings.defaultOrderLimit);
      }
    } catch {
      // Non-critical operational badges do not block main view
    }
  }, []);

  // Load workspace data once authenticated
  useEffect(() => {
    if (!user) return undefined;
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
        if (!cancelled) setProductsError(err?.message || "Failed to load product catalog.");
      });

    apiClient
      .fetchNotifications({ limit: 20 })
      .then((data) => {
        if (!cancelled && typeof data?.unreadCount === "number") {
          setUnreadNotifications(data.unreadCount);
        }
      })
      .catch(() => {});

    apiClient
      .fetchActivity({ limit: 15 })
      .then((data) => {
        if (!cancelled && Array.isArray(data?.events)) {
          setActivityEvents(data.events);
        }
      })
      .catch(() => {});

    apiClient
      .fetchSettings()
      .then((data) => {
        if (!cancelled && typeof data?.settings?.defaultOrderLimit === "number") {
          setPageLimit(data.settings.defaultOrderLimit);
        }
      })
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [user]);

  useEffect(() => {
    if (!user) return undefined;
    let cancelled = false;
    apiClient
      .fetchOrders({ status: statusFilter, limit: pageLimit })
      .then((page) => {
        if (!cancelled) {
          setOrders(page.orders);
          setNextToken(page.nextToken);
          setOrdersError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setOrdersError(err?.message || "Failed to load orders.");
      });
    return () => {
      cancelled = true;
    };
  }, [pageLimit, statusFilter, user]);

  const loadMoreOrders = useCallback(async () => {
    if (!nextToken || loadingMore) return;
    setLoadingMore(true);
    setOrdersError("");
    try {
      const page = await apiClient.fetchOrders({
        status: statusFilter,
        limit: pageLimit,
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
  }, [loadingMore, nextToken, pageLimit, statusFilter]);

  const handleAuthSuccess = useCallback(({ token, user: nextUser, remember }) => {
    tokenRef.current = token;
    persistToken(token, remember);
    setAuthToken(token);
    setUser(nextUser);
    setAuthChecking(false);
  }, []);

  const handleLogout = useCallback(async () => {
    try {
      if (tokenRef.current) {
        await apiClient.logoutUser();
      }
    } catch {
      // Clear local session regardless of network outcome
    } finally {
      clearAuthState();
      navigate("/login", { replace: true });
    }
  }, [clearAuthState, navigate]);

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
        loadOperationalFeeds();
      }
    },
    [loadOperationalFeeds, loadProducts]
  );

  const handleSubmitOrder = useCallback(
    async (payload, options) => {
      const result = await apiClient.createOrder(payload, options);
      loadProducts();
      loadOrders({ status: statusFilter, limit: pageLimit });
      loadOperationalFeeds();
      return result;
    },
    [loadOperationalFeeds, loadOrders, loadProducts, pageLimit, statusFilter]
  );

  const filteredOrders = useMemo(() => {
    const dateFiltered = filterOrdersByCriteria(orders, { fromDate, toDate });
    const query = search.trim().toLowerCase();
    if (!query) return dateFiltered;
    return dateFiltered.filter((order) => {
      const searchable = `${order.orderId} ${order.customerId} ${order.customerName || ""} ${formatItemsSummary(order.items, products)} ${order.status}`;
      return searchable.toLowerCase().includes(query);
    });
  }, [fromDate, orders, products, search, toDate]);

  if (authChecking) {
    return (
      <div className="of-auth-shell">
        <div className="of-auth-card" style={{ textAlign: "center" }}>
          <div style={{ display: "inline-block", marginBottom: 14 }}>
            <BrandLogo theme="light" size={38} />
          </div>
          <p className="of-card-subtitle" style={{ marginBottom: 16 }}>
            Verifying session...
          </p>
          <SkeletonLines rows={2} />
        </div>
      </div>
    );
  }

  const isAuthRoute = location.pathname === "/login" || location.pathname === "/register";
  const isWelcomeRoute = location.pathname === "/welcome";

  if (!user && (location.pathname === "/" || isWelcomeRoute)) {
    return <LandingPage isAuthenticated={false} />;
  }

  if (!user && !isAuthRoute) {
    return <Navigate to="/login" replace />;
  }

  if (isWelcomeRoute && user) {
    return <LandingPage isAuthenticated />;
  }

  if (isAuthRoute) {
    if (user) {
      return <Navigate to="/" replace />;
    }
    return (
      <Routes>
        <Route
          path="/login"
          element={<LoginPage api={apiClient} onAuthSuccess={handleAuthSuccess} />}
        />
        <Route
          path="/register"
          element={<RegisterPage api={apiClient} onAuthSuccess={handleAuthSuccess} />}
        />
      </Routes>
    );
  }

  const apiConnected = !ordersError && !productsError && Boolean(apiClient.baseUrl);

  return (
    <div className="of-app-shell">
      <Sidebar
        mobileMenuOpen={mobileMenu}
        onCloseMobile={() => setMobileMenu(false)}
        unreadNotifications={unreadNotifications}
        user={user}
      />

      <main className="of-main-area">
        <Topbar
          pageTitle={pageTitle}
          apiConnected={apiConnected}
          unreadNotifications={unreadNotifications}
          user={user}
          onToggleMobileMenu={() => setMobileMenu((prev) => !prev)}
          onLogout={handleLogout}
        />

        <div className="of-page-content">
          <div className="of-page-header">
            <div>
              <h1>{pageTitle}</h1>
              <p>OrderFlow intelligent order processing, inventory, and Saga operations.</p>
            </div>
            <div className="of-header-actions">
              <button
                type="button"
                className="of-btn-primary"
                onClick={() => {
                  loadProducts();
                  setShowCreateModal(true);
                }}
              >
                <Plus size={16} /> Create Order
              </button>
            </div>
          </div>

          <Routes>
            <Route
              path="/"
              element={
                <OverviewPage
                  orders={orders}
                  products={products}
                  activityEvents={activityEvents}
                  loading={ordersLoading}
                  error={ordersError}
                  hasMore={Boolean(nextToken)}
                  onRefresh={() => {
                    loadOrders({ status: statusFilter, limit: pageLimit });
                    loadProducts();
                    loadOperationalFeeds();
                  }}
                  onViewAllOrders={() => navigate("/orders")}
                  onViewProducts={() => navigate("/products")}
                  onViewWorkflow={() => navigate("/workflow")}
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
                  fromDate={fromDate}
                  toDate={toDate}
                  loading={ordersLoading}
                  loadingMore={loadingMore}
                  error={ordersError}
                  hasMore={Boolean(nextToken)}
                  onSearchChange={setSearch}
                  onStatusFilterChange={setStatusFilter}
                  onFromDateChange={setFromDate}
                  onToDateChange={setToDate}
                  onRefresh={() => loadOrders({ status: statusFilter, limit: pageLimit })}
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
              path="/products"
              element={
                <ProductsPage
                  api={apiClient}
                  products={products}
                  loading={productsLoading}
                  error={productsError}
                  onRefresh={loadProducts}
                  onProductsChanged={() => {
                    loadProducts();
                    loadOperationalFeeds();
                  }}
                />
              }
            />
            <Route
              path="/customers"
              element={
                <CustomersPage
                  api={apiClient}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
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
                  onRefresh={() => loadOrders({ status: statusFilter, limit: pageLimit })}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
                />
              }
            />
            <Route
              path="/analytics"
              element={
                <AnalyticsPage
                  orders={orders}
                  products={products}
                  error={ordersError}
                  hasMore={Boolean(nextToken)}
                  loadingMore={loadingMore}
                  onLoadMore={loadMoreOrders}
                  onRefresh={() => {
                    loadOrders({ status: statusFilter, limit: pageLimit });
                    loadProducts();
                  }}
                />
              }
            />
            <Route
              path="/notifications"
              element={
                <NotificationsPage
                  api={apiClient}
                  onUnreadCountChange={setUnreadNotifications}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
                  onNavigateProducts={() => navigate("/products")}
                />
              }
            />
            <Route
              path="/activity"
              element={
                <ActivityLogPage
                  api={apiClient}
                  onSelectOrder={(id) => navigate(`/orders/${encodeURIComponent(id)}`)}
                  onNavigateProducts={() => navigate("/products")}
                />
              }
            />
            <Route
              path="/settings"
              element={
                <SettingsPage
                  api={apiClient}
                  onSettingsSaved={(updated) => {
                    if (typeof updated?.defaultOrderLimit === "number") {
                      setPageLimit(updated.defaultOrderLimit);
                    }
                  }}
                />
              }
            />
            <Route
              path="/profile"
              element={
                <ProfilePage
                  api={apiClient}
                  user={user}
                  onUserUpdated={(updatedUser) => {
                    if (updatedUser) setUser(updatedUser);
                    loadOperationalFeeds();
                  }}
                />
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>

          <footer className="of-footer">
            <span>OrderFlow — Intelligent Order Processing System</span>
            <span>Local Development Integration</span>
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
