import {
  ACTIVE_ORDER_STATUSES,
  TERMINAL_ORDER_STATUSES,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema.js";

export function computeDashboardMetrics(orders) {
  const list = Array.isArray(orders) ? orders : [];
  let completedOrders = 0;
  let processingOrders = 0;
  let failedOrders = 0;
  let totalOrderValue = 0;
  let completedOrderValue = 0;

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
    }
  }

  return {
    totalOrders: list.length,
    completedOrders,
    processingOrders,
    failedOrders,
    totalOrderValue,
    completedOrderValue,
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
    if (Number.isFinite(amount) && amount > 0) {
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
