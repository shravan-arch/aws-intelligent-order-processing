import test from "node:test";
import assert from "node:assert/strict";

import { ApiError, createApiClient } from "../src/services/apiClient.js";
import {
  formatStatusLabel,
  getStatusBadgeClass,
  isOrderTerminal,
  validateOrderDraft,
} from "../src/schemas/orderSchema.js";
import { startOrderPolling } from "../src/utils/orderPoller.js";
import {
  computeDashboardMetrics,
  computeOrderTimeline,
  computeStatusDistribution,
} from "../src/utils/analytics.js";

function mockResponse(status, body, { rawText = null } = {}) {
  const textContent = rawText !== null ? rawText : JSON.stringify(body);
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return textContent;
    },
  };
}

test("API client fails explicitly when VITE_API_BASE_URL is unconfigured (no silent mock fallback)", async () => {
  const client = createApiClient({ baseUrl: "", fetchFn: async () => mockResponse(200, {}) });
  await assert.rejects(
    () => client.fetchProducts(),
    (err) => err instanceof ApiError && err.code === "API_NOT_CONFIGURED"
  );
});

test("API client loads products and rejects malformed catalog payload", async () => {
  const client = createApiClient({
    baseUrl: "http://127.0.0.1:8000/",
    fetchFn: async (url) => {
      assert.equal(url, "http://127.0.0.1:8000/products");
      return mockResponse(200, {
        currency: "INR",
        paymentTransactionLimit: 100000,
        products: [{ productId: "LAPTOP001", name: "Laptop", unitPrice: 65000, availableStock: 10 }],
      });
    },
  });

  const data = await client.fetchProducts();
  assert.equal(data.products.length, 1);
  assert.equal(data.products[0].availableStock, 10);

  const badClient = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async () => mockResponse(200, { currency: "INR" }),
  });
  await assert.rejects(
    () => badClient.fetchProducts(),
    (err) => err instanceof ApiError && err.code === "INVALID_RESPONSE"
  );
});

test("API client handles network errors, malformed JSON, and HTTP failure codes safely", async () => {
  const netClient = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async () => {
      throw new TypeError("Failed to fetch");
    },
  });
  await assert.rejects(
    () => netClient.fetchOrders(),
    (err) => err instanceof ApiError && err.code === "NETWORK_ERROR"
  );

  const badJsonClient = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async () => mockResponse(502, null, { rawText: "<html>Bad Gateway</html>" }),
  });
  await assert.rejects(
    () => badJsonClient.fetchOrders(),
    (err) => err instanceof ApiError && err.code === "INVALID_RESPONSE" && err.status === 502
  );

  const conflictClient = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async () =>
      mockResponse(409, { error: "Order ID already exists with different order details" }),
  });
  await assert.rejects(
    () => conflictClient.createOrder({ orderId: "ORD-1", customerId: "C1", items: [] }),
    (err) => err instanceof ApiError && err.status === 409 && err.code === "CONFLICT"
  );
});

test("Order submission sends Idempotency-Key, supports replay, and validates stock client-side", async () => {
  const requests = [];
  const client = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async (url, opts) => {
      requests.push({ url, opts });
      if (requests.length === 1) {
        return mockResponse(202, {
          orderId: "ORD-501",
          executionArn: "local-dev:execution:ORD-501",
          status: "PROCESSING",
          workflowStatus: "RUNNING",
          totalAmount: 65000,
          currency: "INR",
          idempotentReplay: false,
        });
      }
      return mockResponse(200, {
        orderId: "ORD-501",
        executionArn: "local-dev:execution:ORD-501",
        status: "COMPLETED",
        workflowStatus: "SUCCEEDED",
        totalAmount: 65000,
        currency: "INR",
        idempotentReplay: true,
      });
    },
  });

  const payload = {
    orderId: "ORD-501",
    customerId: "CUST-501",
    items: [{ productId: "LAPTOP001", quantity: 1 }],
  };
  const created = await client.createOrder(payload, { idempotencyKey: "key-123" });
  assert.equal(created.status, "PROCESSING");
  assert.equal(requests[0].opts.headers["Idempotency-Key"], "key-123");

  const replayed = await client.createOrder(payload, { idempotencyKey: "key-123" });
  assert.equal(replayed.idempotentReplay, true);
  assert.equal(replayed.status, "COMPLETED");

  // Client-side validation guards stock limits and quantities before submission
  const catalog = [{ productId: "MONITOR001", name: "Monitor", unitPrice: 18000, availableStock: 2 }];
  assert.match(
    validateOrderDraft({
      orderId: "ORD-502",
      customerId: "CUST-1",
      items: [{ productId: "MONITOR001", quantity: 3 }],
      products: catalog,
    }),
    /exceeds available stock/
  );
  assert.equal(
    validateOrderDraft({
      orderId: "ORD-502",
      customerId: "CUST-1",
      items: [{ productId: "MONITOR001", quantity: 2 }],
      products: catalog,
    }),
    null
  );
});

test("Order-list pagination and filtering forward status, limit, and nextToken", async () => {
  const seenUrls = [];
  const client = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async (url) => {
      seenUrls.push(url);
      if (seenUrls.length === 1) {
        return mockResponse(200, {
          orders: [{ orderId: "ORD-2", status: "COMPLETED" }],
          count: 1,
          nextToken: "cursor-page-2",
        });
      }
      return mockResponse(200, {
        orders: [{ orderId: "ORD-1", status: "COMPLETED" }],
        count: 1,
      });
    },
  });

  const page1 = await client.fetchOrders({ status: "COMPLETED", limit: 1 });
  assert.equal(page1.nextToken, "cursor-page-2");
  assert.equal(seenUrls[0], "http://127.0.0.1:8000/orders?status=COMPLETED&limit=1");

  const page2 = await client.fetchOrders({
    status: "COMPLETED",
    limit: 1,
    nextToken: page1.nextToken,
  });
  assert.equal(page2.nextToken, null);
  assert.equal(
    seenUrls[1],
    "http://127.0.0.1:8000/orders?status=COMPLETED&limit=1&nextToken=cursor-page-2"
  );
});

test("Order details fetch handles encoding and 404 errors", async () => {
  const client = createApiClient({
    baseUrl: "http://127.0.0.1:8000",
    fetchFn: async (url) => {
      if (url.endsWith("/ORD-MISSING")) {
        return mockResponse(404, { error: "Order not found" });
      }
      assert.equal(url, "http://127.0.0.1:8000/orders/ORD-100");
      return mockResponse(200, {
        order: { orderId: "ORD-100", status: "COMPLETED", workflowStatus: "SUCCEEDED" },
      });
    },
  });

  const order = await client.fetchOrderById("ORD-100");
  assert.equal(order.status, "COMPLETED");

  await assert.rejects(
    () => client.fetchOrderById("ORD-MISSING"),
    (err) => err instanceof ApiError && err.status === 404 && err.code === "NOT_FOUND"
  );
});

test("Workflow poller tolerates temporary errors, stops at terminal state, and cleans up", async () => {
  let clearedTimer = false;
  let pollCall = 0;
  const updates = [];
  const errors = [];

  const poller = startOrderPolling({
    orderId: "ORD-POLL-1",
    intervalMs: 3500,
    setIntervalFn: () => 42,
    clearIntervalFn: (id) => {
      assert.equal(id, 42);
      clearedTimer = true;
    },
    fetchOrder: async () => {
      pollCall += 1;
      if (pollCall === 1) {
        return { orderId: "ORD-POLL-1", status: "PROCESSING", workflowStatus: "RUNNING" };
      }
      if (pollCall === 2) {
        throw new ApiError("Temporary glitch", { status: 503, code: "SERVICE_UNAVAILABLE" });
      }
      return { orderId: "ORD-POLL-1", status: "COMPLETED", workflowStatus: "SUCCEEDED" };
    },
    onUpdate: (o) => updates.push(o),
    onError: (e) => errors.push(e),
  });

  await poller.pollOnce();
  assert.equal(poller.isStopped(), false);
  assert.equal(updates.length, 1);

  await poller.pollOnce();
  assert.equal(poller.isStopped(), false);
  assert.equal(errors.length, 1);

  await poller.pollOnce();
  assert.equal(poller.isStopped(), true);
  assert.equal(clearedTimer, true);
  assert.equal(updates.length, 2);

  // Subsequent pollOnce after stop is a no-op
  await poller.pollOnce();
  assert.equal(pollCall, 3);
});

test("Dashboard and analytics helpers compute real totals and handle empty state", () => {
  const emptyMetrics = computeDashboardMetrics([]);
  assert.equal(emptyMetrics.totalOrders, 0);
  assert.equal(emptyMetrics.totalOrderValue, 0);
  assert.equal(computeOrderTimeline([]).hasDatedOrders, false);
  assert.deepEqual(computeStatusDistribution([]), []);

  const orders = [
    { orderId: "1", status: "COMPLETED", totalAmount: 65000, createdAt: "2026-12-12T10:00:00Z" },
    { orderId: "2", status: "PROCESSING", totalAmount: 18000, createdAt: "2026-12-13T10:00:00Z" },
    {
      orderId: "3",
      status: "PAYMENT_REJECTED",
      totalAmount: 130000,
      createdAt: "2026-12-13T12:00:00Z",
    },
  ];
  const metrics = computeDashboardMetrics(orders);
  assert.equal(metrics.totalOrders, 3);
  assert.equal(metrics.completedOrders, 1);
  assert.equal(metrics.processingOrders, 1);
  assert.equal(metrics.failedOrders, 1);
  assert.equal(metrics.totalOrderValue, 213000);
  assert.equal(metrics.completedOrderValue, 65000);

  const timeline = computeOrderTimeline(orders);
  assert.equal(timeline.hasDatedOrders, true);
  assert.equal(timeline.series.length, 2);
  assert.equal(timeline.series[0].orders, 1);
  assert.equal(timeline.series[1].orders, 2);
});

test("UI status badges, terminal states, and updated inventory checks reflect backend outcomes", () => {
  // COMPLETED, PROCESSING, PAYMENT_REJECTED, OUT_OF_STOCK, FAILED presentation
  assert.equal(formatStatusLabel("COMPLETED"), "Completed");
  assert.equal(getStatusBadgeClass("COMPLETED"), "completed");
  assert.equal(isOrderTerminal({ status: "COMPLETED", workflowStatus: "SUCCEEDED" }), true);

  assert.equal(formatStatusLabel("PROCESSING"), "Processing");
  assert.equal(getStatusBadgeClass("PROCESSING"), "processing");
  assert.equal(isOrderTerminal({ status: "PROCESSING", workflowStatus: "RUNNING" }), false);

  for (const failStatus of ["FAILED", "PAYMENT_REJECTED", "OUT_OF_STOCK", "REJECTED"]) {
    assert.equal(getStatusBadgeClass(failStatus), "failed");
    assert.equal(isOrderTerminal({ status: failStatus, workflowStatus: "FAILED" }), true);
  }
  assert.equal(formatStatusLabel("PAYMENT_REJECTED"), "Payment Rejected");
  assert.equal(formatStatusLabel("OUT_OF_STOCK"), "Out of Stock");

  // Updated inventory after stock depletion blocks overselling in UI validation
  const depletedCatalog = [
    { productId: "MONITOR001", name: "Monitor", unitPrice: 18000, availableStock: 0 },
  ];
  assert.match(
    validateOrderDraft({
      orderId: "ORD-OOS-UI",
      customerId: "CUST-1",
      items: [{ productId: "MONITOR001", quantity: 1 }],
      products: depletedCatalog,
    }),
    /exceeds available stock \(0\)/
  );
});
