import {
  CURRENCY,
  calculateOrderTotal,
  getProductById,
} from "../data/catalog";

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
  return STATUS_LABELS[status] ?? status;
}

export function getStatusBadgeClass(status) {
  switch (status) {
    case "COMPLETED":
      return "completed";
    case "PROCESSING":
    case "VALIDATED":
      return "processing";
    case "FAILED":
    case "REJECTED":
    case "OUT_OF_STOCK":
    case "PAYMENT_REJECTED":
      return "failed";
    default:
      return "pending";
  }
}

export function validateOrderDraft({ customerName, customerId, items }) {
  if (typeof customerName !== "string" || !customerName.trim()) {
    return "Customer name is required.";
  }

  if (typeof customerId !== "string" || !customerId.trim()) {
    return "Customer ID is required.";
  }

  if (!Array.isArray(items) || items.length === 0) {
    return "Order must contain at least one item.";
  }

  for (let i = 0; i < items.length; i += 1) {
    const item = items[i];
    if (!item || !getProductById(item.productId)) {
      return `Item ${i + 1} must select a valid catalog product.`;
    }
    const qty = Number(item.quantity);
    if (!Number.isInteger(qty) || qty <= 0) {
      return `Item ${i + 1} quantity must be a positive whole number.`;
    }
  }

  return null;
}

export function buildCanonicalOrder({ orderId, customerId, customerName, items }) {
  const normalizedItems = items.map((item) => ({
    productId: item.productId.trim(),
    quantity: Number(item.quantity),
  }));

  return {
    orderId: orderId.trim(),
    customerId: customerId.trim(),
    customerName: customerName.trim(),
    items: normalizedItems,
    totalAmount: calculateOrderTotal(normalizedItems),
    currency: CURRENCY,
    status: "PROCESSING",
    createdAt: new Date().toISOString(),
    date: new Date().toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    }),
  };
}
