import { formatItemsSummary, getProductById } from "../data/catalog.js";

export const TERMINAL_ORDER_STATUSES = new Set([
  "COMPLETED",
  "FAILED",
  "REJECTED",
  "OUT_OF_STOCK",
  "PAYMENT_REJECTED",
]);

export const TERMINAL_WORKFLOW_STATUSES = new Set([
  "SUCCEEDED",
  "FAILED",
  "TIMED_OUT",
  "ABORTED",
]);

export const ACTIVE_ORDER_STATUSES = new Set([
  "PENDING",
  "VALIDATED",
  "PROCESSING",
]);

export const ORDER_FILTER_STATUSES = [
  "PENDING",
  "PROCESSING",
  "COMPLETED",
  "OUT_OF_STOCK",
  "PAYMENT_REJECTED",
  "REJECTED",
  "FAILED",
];

export const STATUS_LABELS = {
  PENDING: "Pending",
  VALIDATED: "Validated",
  PROCESSING: "Processing",
  COMPLETED: "Completed",
  REJECTED: "Rejected",
  OUT_OF_STOCK: "Out of Stock",
  PAYMENT_REJECTED: "Payment Rejected",
  FAILED: "Failed",
};

export function formatStatusLabel(status) {
  return STATUS_LABELS[status] ?? status ?? "Unknown";
}

export function getStatusBadgeClass(status) {
  switch (status) {
    case "COMPLETED":
    case "SUCCEEDED":
      return "completed";
    case "PROCESSING":
    case "VALIDATED":
    case "RUNNING":
      return "processing";
    case "FAILED":
    case "REJECTED":
    case "OUT_OF_STOCK":
    case "PAYMENT_REJECTED":
    case "TIMED_OUT":
    case "ABORTED":
      return "failed";
    default:
      return "pending";
  }
}

export function isOrderTerminal(order) {
  if (!order || typeof order !== "object") return false;
  if (TERMINAL_ORDER_STATUSES.has(order.status)) return true;
  if (TERMINAL_WORKFLOW_STATUSES.has(order.workflowStatus)) return true;
  return false;
}

export function formatOrderDate(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatOrderDateTime(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function validateOrderDraft({ orderId, customerName, customerId, items, products }) {
  if (orderId !== undefined && (typeof orderId !== "string" || !orderId.trim())) {
    return "Order ID must be a non-empty string.";
  }

  if (typeof customerId !== "string" || !customerId.trim()) {
    return "Customer ID is required.";
  }

  if (customerName !== undefined && customerName !== "" && typeof customerName !== "string") {
    return "Customer name must be text.";
  }

  if (!Array.isArray(items) || items.length === 0) {
    return "Order must contain at least one item.";
  }

  const productList = Array.isArray(products) && products.length > 0 ? products : null;
  const productMap = productList
    ? Object.fromEntries(productList.map((p) => [p.productId, p]))
    : null;

  for (let i = 0; i < items.length; i += 1) {
    const item = items[i];
    const sku = typeof item?.productId === "string" ? item.productId.trim() : "";
    const product = productMap ? productMap[sku] : getProductById(sku);
    if (!product) {
      return `Item ${i + 1} must select a valid catalog product.`;
    }
    const qty = Number(item.quantity);
    if (!Number.isInteger(qty) || qty <= 0) {
      return `Item ${i + 1} quantity must be a positive whole number.`;
    }
  }

  return null;
}

export function findStockWarnings({ items, products }) {
  if (!Array.isArray(items) || items.length === 0) return [];
  const productList = Array.isArray(products) && products.length > 0 ? products : null;
  if (!productList) return [];
  const productMap = Object.fromEntries(productList.map((p) => [p.productId, p]));

  const aggregated = {};
  for (const item of items) {
    const sku = typeof item?.productId === "string" ? item.productId.trim() : "";
    const qty = Number(item?.quantity);
    if (!sku || !Number.isInteger(qty) || qty <= 0) continue;
    aggregated[sku] = (aggregated[sku] ?? 0) + qty;
  }

  const warnings = [];
  for (const [sku, requestedQty] of Object.entries(aggregated)) {
    const product = productMap[sku];
    if (
      product &&
      typeof product.availableStock === "number" &&
      requestedQty > product.availableStock
    ) {
      warnings.push(
        `Requested quantity (${requestedQty}) for ${product.name} exceeds displayed stock (${product.availableStock}). Backend workflow will reject with OUT_OF_STOCK unless inventory is replenished.`
      );
    }
  }
  return warnings;
}

export function summarizeOrderItems(items, products) {
  return formatItemsSummary(items, products);
}
