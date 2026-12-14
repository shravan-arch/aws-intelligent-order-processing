export const CURRENCY = "INR";
export const PAYMENT_TRANSACTION_LIMIT = 100000;

export const PRODUCT_CATALOG = [
  { productId: "LAPTOP001", name: "Laptop", unitPrice: 65000, initialStock: 10 },
  { productId: "MONITOR001", name: "Monitor", unitPrice: 18000, initialStock: 5 },
  { productId: "KEYBOARD001", name: "Keyboard", unitPrice: 3500, initialStock: 15 },
  { productId: "HEADPHONE001", name: "Headphones", unitPrice: 4500, initialStock: 20 },
  { productId: "MOUSE001", name: "Mouse", unitPrice: 1200, initialStock: 25 },
];

const PRODUCT_MAP = Object.fromEntries(
  PRODUCT_CATALOG.map((product) => [product.productId, product])
);

export function getProductById(productId, catalogList = PRODUCT_CATALOG) {
  if (typeof productId !== "string") return null;
  const trimmed = productId.trim();
  if (Array.isArray(catalogList) && catalogList !== PRODUCT_CATALOG) {
    const found = catalogList.find((p) => p.productId === trimmed);
    if (found) return found;
  }
  return PRODUCT_MAP[trimmed] ?? null;
}

export function calculateOrderTotal(items, catalogList = PRODUCT_CATALOG) {
  if (!Array.isArray(items)) return 0;
  return items.reduce((sum, item) => {
    const product = getProductById(item?.productId, catalogList);
    const qty = Number(item?.quantity);
    if (!product || !Number.isInteger(qty) || qty <= 0) return sum;
    return sum + product.unitPrice * qty;
  }, 0);
}

export function formatItemsSummary(items, catalogList = PRODUCT_CATALOG) {
  if (!Array.isArray(items) || items.length === 0) return "—";
  return items
    .map((item) => {
      const product = getProductById(item.productId, catalogList);
      const label = product ? product.name : item.productId;
      return `${label} × ${item.quantity}`;
    })
    .join(", ");
}
