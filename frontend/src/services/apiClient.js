export class ApiError extends Error {
  constructor(message, { status = 0, code = "API_ERROR", details = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function resolveStatusCodeName(status) {
  if (status === 400) return "VALIDATION_ERROR";
  if (status === 401) return "UNAUTHORIZED";
  if (status === 404) return "NOT_FOUND";
  if (status === 409) return "CONFLICT";
  if (status === 502) return "WORKFLOW_START_FAILED";
  if (status === 503) return "SERVICE_UNAVAILABLE";
  if (status >= 500) return "SERVER_ERROR";
  return "HTTP_ERROR";
}

function getEnvApiBaseUrl() {
  if (typeof import.meta !== "undefined" && import.meta.env) {
    return (import.meta.env.VITE_API_BASE_URL ?? "").trim();
  }
  return "";
}

export function isExplicitMockModeEnabled() {
  if (typeof import.meta !== "undefined" && import.meta.env) {
    return import.meta.env.VITE_USE_MOCK_DATA === "true";
  }
  return false;
}

export function createApiClient({
  baseUrl = getEnvApiBaseUrl(),
  fetchFn = globalThis.fetch,
  getToken = null,
  onUnauthorized = null,
} = {}) {
  const normalizedBaseUrl =
    typeof baseUrl === "string" ? baseUrl.trim().replace(/\/+$/, "") : "";
  let tokenProvider = typeof getToken === "function" ? getToken : null;
  let unauthorizedHandler = typeof onUnauthorized === "function" ? onUnauthorized : null;

  function setAuthHandlers({ getToken: nextGetToken, onUnauthorized: nextOnUnauth } = {}) {
    tokenProvider = typeof nextGetToken === "function" ? nextGetToken : null;
    unauthorizedHandler = typeof nextOnUnauth === "function" ? nextOnUnauth : null;
  }

  async function request(path, { method = "GET", body = undefined, headers = {} } = {}) {
    if (!normalizedBaseUrl) {
      throw new ApiError(
        "API base URL is not configured. Set VITE_API_BASE_URL (e.g. http://127.0.0.1:8000).",
        { status: 0, code: "API_NOT_CONFIGURED" }
      );
    }

    if (typeof fetchFn !== "function") {
      throw new ApiError("Fetch API is unavailable in this environment.", {
        status: 0,
        code: "FETCH_UNAVAILABLE",
      });
    }

    const url = `${normalizedBaseUrl}${path}`;
    const requestHeaders = {
      Accept: "application/json",
      ...headers,
    };

    const token = tokenProvider ? tokenProvider() : null;
    if (typeof token === "string" && token.trim() && !requestHeaders.Authorization) {
      requestHeaders.Authorization = `Bearer ${token.trim()}`;
    }

    const options = { method, headers: requestHeaders };
    if (body !== undefined) {
      requestHeaders["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }

    let response;
    try {
      response = await fetchFn(url, options);
    } catch {
      throw new ApiError(
        "Unable to reach the OrderFlow API server. Check that the backend is running and VITE_API_BASE_URL is reachable.",
        { status: 0, code: "NETWORK_ERROR" }
      );
    }

    let rawText;
    try {
      rawText = await response.text();
    } catch {
      throw new ApiError("Failed to read response body from API server.", {
        status: response.status,
        code: "INVALID_RESPONSE",
      });
    }

    let parsed = null;
    if (rawText) {
      try {
        parsed = JSON.parse(rawText);
      } catch {
        throw new ApiError(
          `Received malformed JSON response from API (HTTP ${response.status}).`,
          { status: response.status, code: "INVALID_RESPONSE" }
        );
      }
    }

    if (!response.ok) {
      if (response.status === 401 && unauthorizedHandler && !path.startsWith("/auth/")) {
        unauthorizedHandler();
      }
      const serverMessage =
        (parsed && typeof parsed.error === "string" && parsed.error) ||
        (parsed && typeof parsed.reason === "string" && parsed.reason) ||
        `Request failed with HTTP ${response.status}.`;
      throw new ApiError(serverMessage, {
        status: response.status,
        code: resolveStatusCodeName(response.status),
        details: parsed,
      });
    }

    if (parsed === null || typeof parsed !== "object") {
      throw new ApiError("Received empty or invalid response object from API.", {
        status: response.status,
        code: "INVALID_RESPONSE",
      });
    }

    return parsed;
  }

  // Products & Inventory
  async function fetchProducts() {
    const data = await request("/products", { method: "GET" });
    if (!Array.isArray(data.products)) {
      throw new ApiError("Invalid /products payload: missing products array.", {
        status: 200,
        code: "INVALID_RESPONSE",
      });
    }
    return data;
  }

  async function fetchProductDetails(productId) {
    return request(`/products/${encodeURIComponent(productId)}`, { method: "GET" });
  }

  async function adjustProductStock(productId, { delta, reason }) {
    return request(`/products/${encodeURIComponent(productId)}/adjust-stock`, {
      method: "POST",
      body: { delta, reason },
    });
  }

  // Orders
  async function createOrder(orderPayload, { idempotencyKey } = {}) {
    const headers = {};
    if (typeof idempotencyKey === "string" && idempotencyKey.trim()) {
      headers["Idempotency-Key"] = idempotencyKey.trim();
    }
    return request("/orders", {
      method: "POST",
      body: orderPayload,
      headers,
    });
  }

  async function fetchOrders({ status, limit, nextToken } = {}) {
    const params = new URLSearchParams();
    if (typeof status === "string" && status.trim() && status.trim() !== "ALL") {
      params.set("status", status.trim());
    }
    if (limit !== undefined && limit !== null) {
      params.set("limit", String(limit));
    }
    if (typeof nextToken === "string" && nextToken.trim()) {
      params.set("nextToken", nextToken.trim());
    }
    const query = params.toString();
    const path = query ? `/orders?${query}` : "/orders";
    const data = await request(path, { method: "GET" });
    if (!Array.isArray(data.orders)) {
      throw new ApiError("Invalid /orders payload: missing orders array.", {
        status: 200,
        code: "INVALID_RESPONSE",
      });
    }
    return {
      orders: data.orders,
      count: typeof data.count === "number" ? data.count : data.orders.length,
      nextToken: data.nextToken ?? null,
    };
  }

  async function fetchOrderById(orderId) {
    if (typeof orderId !== "string" || !orderId.trim()) {
      throw new ApiError("Order ID is required.", {
        status: 400,
        code: "VALIDATION_ERROR",
      });
    }
    const data = await request(`/orders/${encodeURIComponent(orderId.trim())}`, {
      method: "GET",
    });
    if (!data.order || typeof data.order !== "object") {
      throw new ApiError("Invalid /orders/{orderId} payload: missing order object.", {
        status: 200,
        code: "INVALID_RESPONSE",
      });
    }
    return data.order;
  }

  // Customers
  async function fetchCustomers() {
    return request("/customers", { method: "GET" });
  }

  async function fetchCustomerDetails(customerId) {
    return request(`/customers/${encodeURIComponent(customerId)}`, { method: "GET" });
  }

  async function createCustomer(customerPayload) {
    return request("/customers", { method: "POST", body: customerPayload });
  }

  async function updateCustomer(customerId, customerPayload) {
    return request(`/customers/${encodeURIComponent(customerId)}`, {
      method: "PUT",
      body: customerPayload,
    });
  }

  // Notifications & Activity Log
  async function fetchNotifications({ unreadOnly = false, limit = 50 } = {}) {
    const params = new URLSearchParams();
    if (unreadOnly) params.set("unreadOnly", "true");
    if (limit) params.set("limit", String(limit));
    const q = params.toString();
    return request(q ? `/notifications?${q}` : "/notifications", { method: "GET" });
  }

  async function markNotificationRead(notificationId) {
    return request(`/notifications/${encodeURIComponent(notificationId)}/read`, {
      method: "POST",
      body: {},
    });
  }

  async function markAllNotificationsRead() {
    return request("/notifications/read-all", { method: "POST", body: {} });
  }

  async function fetchActivity({ eventType = "", limit = 100 } = {}) {
    const params = new URLSearchParams();
    if (eventType) params.set("eventType", eventType);
    if (limit) params.set("limit", String(limit));
    const q = params.toString();
    return request(q ? `/activity?${q}` : "/activity", { method: "GET" });
  }

  // Auth, Profile & Settings
  async function registerUser({ name, email, password, remember = true }) {
    return request("/auth/register", {
      method: "POST",
      body: { name, email, password, remember },
    });
  }

  async function loginUser({ email, password, remember = true }) {
    return request("/auth/login", {
      method: "POST",
      body: { email, password, remember },
    });
  }

  async function logoutUser() {
    return request("/auth/logout", { method: "POST", body: {} });
  }

  async function fetchCurrentUser() {
    return request("/auth/me", { method: "GET" });
  }

  async function fetchProfile() {
    return request("/profile", { method: "GET" });
  }

  async function updateProfile(profileUpdates) {
    return request("/profile", { method: "PUT", body: profileUpdates });
  }

  async function updatePassword({ currentPassword, newPassword }) {
    return request("/profile/password", {
      method: "POST",
      body: { currentPassword, newPassword },
    });
  }

  async function fetchSettings() {
    return request("/settings", { method: "GET" });
  }

  async function updateSettings(settingsUpdates) {
    return request("/settings", { method: "PUT", body: settingsUpdates });
  }

  return {
    baseUrl: normalizedBaseUrl,
    setAuthHandlers,
    fetchProducts,
    fetchProductDetails,
    adjustProductStock,
    createOrder,
    fetchOrders,
    fetchOrderById,
    fetchCustomers,
    fetchCustomerDetails,
    createCustomer,
    updateCustomer,
    fetchNotifications,
    markNotificationRead,
    markAllNotificationsRead,
    fetchActivity,
    registerUser,
    loginUser,
    logoutUser,
    fetchCurrentUser,
    fetchProfile,
    updateProfile,
    updatePassword,
    fetchSettings,
    updateSettings,
  };
}

export const apiClient = createApiClient();
