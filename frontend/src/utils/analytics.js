import { getProductById } from "../data/catalog.js";
import {
  ACTIVE_ORDER_STATUSES,
  TERMINAL_ORDER_STATUSES,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema.js";

export function filterOrdersByCriteria(
  orders,
  { dateRange = "all", status = "ALL", productId = "ALL", fromDate = "", toDate = "" } = {}
) {
  const list = Array.isArray(orders) ? orders : [];
  const now = Date.now();
  const rangeMs =
    dateRange === "7d"
      ? 7 * 86400000
      : dateRange === "30d"
        ? 30 * 86400000
        : null;

  return list.filter((order) => {
    if (status && status !== "ALL" && order?.status !== status) {
      return false;
    }

    if (productId && productId !== "ALL") {
      const items = Array.isArray(order?.items) ? order.items : [];
      if (!items.some((item) => item?.productId === productId)) {
        return false;
      }
    }

    if (rangeMs !== null) {
      if (!order?.createdAt) return false;
      const ts = Date.parse(order.createdAt);
      if (Number.isNaN(ts) || now - ts > rangeMs) return false;
    }

    if (fromDate) {
      if (!order?.createdAt) return false;
      const day = order.createdAt.slice(0, 10);
      if (day < fromDate) return false;
    }

    if (toDate) {
      if (!order?.createdAt) return false;
      const day = order.createdAt.slice(0, 10);
      if (day > toDate) return false;
    }

    return true;
  });
}

export function computeDashboardMetrics(orders, products = []) {
  const list = Array.isArray(orders) ? orders : [];
  let completedOrders = 0;
  let processingOrders = 0;
  let failedOrders = 0;
  let totalOrderValue = 0;
  let completedOrderValue = 0;
  let paymentRejectedCount = 0;

  for (const order of list) {
    const amount = Number(order?.totalAmount);
    const safeAmount = Number.isFinite(amount) && amount > 0 ? amount : 0;
    totalOrderValue += safeAmount;

    if (order?.status === "COMPLETED") {
      completedOrders += 1;
      completedOrderValue += safeAmount;
    } else if (ACTIVE_ORDER_STATUSES.has(order?.status)) {
      processingOrders += 1;
    } else if (TERMINAL_ORDER_STATUSES.has(order?.status)) {
      failedOrders += 1;
      if (order?.status === "PAYMENT_REJECTED") {
        paymentRejectedCount += 1;
      }
    }
  }

  const paymentAttempted = completedOrders + paymentRejectedCount;
  const paymentSuccessRate =
    paymentAttempted > 0 ? Math.round((completedOrders / paymentAttempted) * 100) : null;

  const averageOrderValue =
    list.length > 0 ? Math.round(totalOrderValue / list.length) : 0;

  const completionRate =
    list.length > 0 ? Math.round((completedOrders / list.length) * 100) : null;

  const productList = Array.isArray(products) ? products : [];
  const lowStockProducts = productList.filter((p) => {
    const stock = Number(p?.availableStock ?? 0);
    const threshold = Number(p?.lowStockThreshold ?? 5);
    return stock <= threshold;
  }).length;

  return {
    totalOrders: list.length,
    completedOrders,
    processingOrders,
    failedOrders,
    totalOrderValue,
    completedOrderValue,
    averageOrderValue,
    completionRate,
    paymentAttempted,
    paymentRejectedCount,
    paymentSuccessRate,
    lowStockProducts,
  };
}

export function computeStatusDistribution(orders) {
  const list = Array.isArray(orders) ? orders : [];
  if (list.length === 0) return [];

  const counts = {};
  for (const order of list) {
    const status = order?.status || "UNKNOWN";
    counts[status] = (counts[status] ?? 0) + 1;
  }

  return Object.entries(counts)
    .map(([status, count]) => ({
      status,
      label: formatStatusLabel(status),
      count,
      percentage: Math.round((count / list.length) * 100),
      badgeClass: getStatusBadgeClass(status),
    }))
    .sort((a, b) => b.count - a.count);
}

export function computeOrderTimeline(orders) {
  const list = Array.isArray(orders) ? orders : [];
  const buckets = new Map();

  for (const order of list) {
    if (!order?.createdAt) continue;
    const date = new Date(order.createdAt);
    if (Number.isNaN(date.getTime())) continue;

    const isoDay = date.toISOString().slice(0, 10);
    const label = date.toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "short",
      timeZone: "UTC",
    });
    const existing = buckets.get(isoDay) ?? {
      isoDay,
      day: label,
      orders: 0,
      revenue: 0,
    };
    existing.orders += 1;
    const amount = Number(order.totalAmount);
    if (Number.isFinite(amount) && amount > 0 && order.status === "COMPLETED") {
      existing.revenue += amount;
    }
    buckets.set(isoDay, existing);
  }

  const series = Array.from(buckets.values()).sort((a, b) =>
    a.isoDay.localeCompare(b.isoDay)
  );

  return {
    series,
    hasDatedOrders: series.length > 0,
  };
}

export function computeTopProducts(orders, products = []) {
  const list = Array.isArray(orders) ? orders : [];
  const totals = new Map();

  for (const order of list) {
    if (!Array.isArray(order?.items)) continue;
    for (const item of order.items) {
      const sku = item?.productId;
      const qty = Number(item?.quantity || 0);
      if (!sku || qty <= 0) continue;
      const catalogProduct = getProductById(sku, products);
      const unitPrice = Number(catalogProduct?.unitPrice || 0);
      const existing = totals.get(sku) ?? {
        productId: sku,
        name: catalogProduct?.name || sku,
        unitsOrdered: 0,
        revenue: 0,
        orderCount: 0,
      };
      existing.unitsOrdered += qty;
      existing.orderCount += 1;
      if (order.status === "COMPLETED") {
        existing.revenue += unitPrice * qty;
      }
      totals.set(sku, existing);
    }
  }

  return Array.from(totals.values()).sort((a, b) => b.unitsOrdered - a.unitsOrdered);
}

export function computeInventoryOverview(products = []) {
  const list = Array.isArray(products) ? products : [];
  let inStock = 0;
  let lowStock = 0;
  let outOfStock = 0;
  let totalUnits = 0;
  let inventoryValue = 0;

  for (const product of list) {
    const stock = Number(product?.availableStock ?? 0);
    const threshold = Number(product?.lowStockThreshold ?? 5);
    const price = Number(product?.unitPrice ?? 0);
    totalUnits += stock;
    inventoryValue += stock * price;

    if (stock <= 0) {
      outOfStock += 1;
    } else if (stock <= threshold) {
      lowStock += 1;
    } else {
      inStock += 1;
    }
  }

  return {
    totalSkus: list.length,
    inStock,
    lowStock,
    outOfStock,
    totalUnits,
    inventoryValue,
  };
}

function escapeCsvCell(value) {
  const str = String(value ?? "");
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function exportOrdersToCsv(orders, products = []) {
  const headers = [
    "Order ID",
    "Customer ID",
    "Customer Name",
    "Items",
    "Total Amount (INR)",
    "Currency",
    "Order Status",
    "Workflow Status",
    "Created At",
    "Updated At",
  ];
  const rows = (Array.isArray(orders) ? orders : []).map((order) => {
    const itemsText = (Array.isArray(order.items) ? order.items : [])
      .map((item) => {
        const p = getProductById(item.productId, products);
        return `${p?.name || item.productId} x${item.quantity}`;
      })
      .join("; ");
    return [
      order.orderId,
      order.customerId,
      order.customerName || "",
      itemsText,
      order.totalAmount ?? "",
      order.currency || "INR",
      order.status,
      order.workflowStatus || "",
      order.createdAt || "",
      order.updatedAt || "",
    ]
      .map(escapeCsvCell)
      .join(",");
  });
  return [headers.map(escapeCsvCell).join(","), ...rows].join("\n");
}
