import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, RefreshCw, Search, SlidersHorizontal, X } from "lucide-react";
import { EmptyStateIllustration } from "../components/VisualAssets";
import { formatOrderDateTime } from "../schemas/orderSchema";

function stockBadgeClass(stockStatus) {
  if (stockStatus === "IN_STOCK") return "completed";
  if (stockStatus === "LOW_STOCK") return "processing";
  return "failed";
}

function stockBadgeLabel(stockStatus) {
  if (stockStatus === "IN_STOCK") return "In Stock";
  if (stockStatus === "LOW_STOCK") return "Low Stock";
  return "Out of Stock";
}

export default function ProductsPage({
  api,
  products,
  loading,
  error,
  onRefresh,
  onProductsChanged,
}) {
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [stockFilter, setStockFilter] = useState("ALL");
  const [sortBy, setSortBy] = useState("name-asc");

  const [selectedProductId, setSelectedProductId] = useState(null);
  const [productDetail, setProductDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");

  const [delta, setDelta] = useState("5");
  const [reason, setReason] = useState("Supplier restock");
  const [adjusting, setAdjusting] = useState(false);
  const [adjustError, setAdjustError] = useState("");
  const [adjustSuccess, setAdjustSuccess] = useState("");

  const categories = useMemo(
    () => Array.from(new Set(products.map((p) => p.category).filter(Boolean))),
    [products]
  );

  const filteredProducts = useMemo(() => {
    const query = search.trim().toLowerCase();
    const list = products.filter((product) => {
      if (categoryFilter !== "ALL" && product.category !== categoryFilter) return false;
      if (stockFilter !== "ALL" && product.stockStatus !== stockFilter) return false;
      if (!query) return true;
      return `${product.productId} ${product.name} ${product.category} ${product.description}`
        .toLowerCase()
        .includes(query);
    });

    const sorted = [...list];
    sorted.sort((a, b) => {
      switch (sortBy) {
        case "price-desc":
          return b.unitPrice - a.unitPrice;
        case "price-asc":
          return a.unitPrice - b.unitPrice;
        case "stock-asc":
          return (a.availableStock ?? 0) - (b.availableStock ?? 0);
        case "stock-desc":
          return (b.availableStock ?? 0) - (a.availableStock ?? 0);
        default:
          return a.name.localeCompare(b.name);
      }
    });
    return sorted;
  }, [categoryFilter, products, search, sortBy, stockFilter]);

  const lowStockList = useMemo(
    () => products.filter((p) => p.stockStatus === "LOW_STOCK" || p.stockStatus === "OUT_OF_STOCK"),
    [products]
  );

  const loadProductDetail = useCallback(
    async (pid) => {
      if (!pid) return;
      setDetailLoading(true);
      setDetailError("");
      try {
        const data = await api.fetchProductDetails(pid);
        setProductDetail(data);
      } catch (err) {
        setDetailError(err?.message || "Failed to load product details.");
      } finally {
        setDetailLoading(false);
      }
    },
    [api]
  );

  useEffect(() => {
    if (!selectedProductId) return undefined;
    let cancelled = false;
    api
      .fetchProductDetails(selectedProductId)
      .then((data) => {
        if (!cancelled) {
          setProductDetail(data);
          setDetailError("");
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setDetailError(err?.message || "Failed to load product details.");
        }
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api, selectedProductId]);

  function openProduct(productId) {
    setSelectedProductId(productId);
    setDetailLoading(true);
    setAdjustError("");
    setAdjustSuccess("");
    setDelta("5");
    setReason("Supplier restock");
  }

  async function handleAdjustStock(e) {
    e.preventDefault();
    if (!selectedProductId || adjusting) return;
    const numericDelta = Number(delta);
    if (!Number.isInteger(numericDelta) || numericDelta === 0) {
      setAdjustError("Adjustment delta must be a non-zero whole number (e.g., 5 or -2).");
      return;
    }
    if (!reason.trim()) {
      setAdjustError("Please provide an adjustment reason.");
      return;
    }

    setAdjusting(true);
    setAdjustError("");
    setAdjustSuccess("");
    try {
      const res = await api.adjustProductStock(selectedProductId, {
        delta: numericDelta,
        reason: reason.trim(),
      });
      setAdjustSuccess(
        `Stock updated to ${res.product.availableStock} units (${numericDelta > 0 ? `+${numericDelta}` : numericDelta}).`
      );
      await loadProductDetail(selectedProductId);
      onProductsChanged?.();
    } catch (err) {
      setAdjustError(err?.message || "Unable to adjust inventory stock.");
    } finally {
      setAdjusting(false);
    }
  }

  return (
    <div className="of-form-grid" style={{ gap: 18 }}>
      {error && (
        <div className="of-alert error">
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={onRefresh}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      {lowStockList.length > 0 && (
        <div className="of-alert warning">
          <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <AlertTriangle size={16} />
            <strong>Low stock notice:</strong>{" "}
            {lowStockList.map((p) => `${p.name} (${p.availableStock})`).join(", ")}
          </span>
        </div>
      )}

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Products & Inventory</h2>
            <p className="of-card-subtitle">
              Manage canonical SKUs, inspect stock movement history, and persist inventory
              adjustments.
            </p>
          </div>
          <button
            type="button"
            className="of-btn-secondary"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? "of-spin" : ""} /> Refresh
          </button>
        </div>

        <div className="of-toolbar">
          <div className="of-search-field">
            <Search size={16} />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search SKU, name, category or description..."
            />
          </div>

          <select
            aria-label="Filter by category"
            className="of-select"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="ALL">All Categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by stock status"
            className="of-select"
            value={stockFilter}
            onChange={(e) => setStockFilter(e.target.value)}
          >
            <option value="ALL">All Stock Statuses</option>
            <option value="IN_STOCK">In Stock</option>
            <option value="LOW_STOCK">Low Stock</option>
            <option value="OUT_OF_STOCK">Out of Stock</option>
          </select>

          <select
            aria-label="Sort products"
            className="of-select"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
          >
            <option value="name-asc">Name (A–Z)</option>
            <option value="price-desc">Price (High–Low)</option>
            <option value="price-asc">Price (Low–High)</option>
            <option value="stock-asc">Stock (Low–High)</option>
            <option value="stock-desc">Stock (High–Low)</option>
          </select>
        </div>

        <div className="of-table-wrap">
          <table className="of-table">
            <thead>
              <tr>
                <th>Product</th>
                <th>SKU</th>
                <th>Category</th>
                <th>Unit Price</th>
                <th>Available</th>
                <th>Reserved</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredProducts.map((product) => (
                <tr
                  key={product.productId}
                  className="clickable"
                  onClick={() => openProduct(product.productId)}
                >
                  <td>
                    <div className="of-product-cell">
                      {product.imageUrl && (
                        <img
                          src={product.imageUrl}
                          alt={product.name}
                          className="of-product-thumb"
                          onError={(e) => {
                            e.currentTarget.style.display = "none";
                          }}
                        />
                      )}
                      <div>
                        <strong>{product.name}</strong>
                        <div className="of-card-subtitle">{product.description}</div>
                      </div>
                    </div>
                  </td>
                  <td className="of-mono">{product.productId}</td>
                  <td>{product.category || "—"}</td>
                  <td>₹{Number(product.unitPrice).toLocaleString("en-IN")}</td>
                  <td>
                    <strong>{product.availableStock}</strong>
                  </td>
                  <td>{product.reservedStock ?? 0}</td>
                  <td>
                    <span className={`of-badge ${stockBadgeClass(product.stockStatus)}`}>
                      {stockBadgeLabel(product.stockStatus)}
                    </span>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="of-btn-secondary"
                      style={{ padding: "6px 10px", fontSize: 12 }}
                      onClick={(e) => {
                        e.stopPropagation();
                        openProduct(product.productId);
                      }}
                    >
                      <SlidersHorizontal size={13} /> Manage
                    </button>
                  </td>
                </tr>
              ))}
              {filteredProducts.length === 0 && (
                <tr>
                  <td colSpan="8" className="of-empty-state">
                    <EmptyStateIllustration variant="inventory" />
                    <strong>
                      {loading ? "Loading catalog..." : "No products match the selected filters."}
                    </strong>
                    <span>Try clearing search keywords or adjusting stock filters.</span>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {selectedProductId && (
        <div className="of-modal-backdrop" onClick={() => setSelectedProductId(null)}>
          <div
            className="of-modal"
            style={{ width: "min(100%, 640px)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="of-modal-header">
              <div>
                <h2>
                  {productDetail?.product?.name || selectedProductId} ·{" "}
                  <span className="of-mono">{selectedProductId}</span>
                </h2>
                <p>
                  {productDetail?.product?.description || "Product details & stock adjustment"}
                </p>
              </div>
              <button
                type="button"
                className="of-icon-btn"
                onClick={() => setSelectedProductId(null)}
                aria-label="Close product details"
              >
                <X size={16} />
              </button>
            </div>

            {detailLoading && !productDetail ? (
              <div className="of-empty-state">Loading product details...</div>
            ) : detailError ? (
              <div className="of-alert error">
                <span>{detailError}</span>
                <button
                  type="button"
                  className="of-btn-ghost"
                  onClick={() => loadProductDetail(selectedProductId)}
                >
                  Retry
                </button>
              </div>
            ) : (
              <div className="of-form-grid">
                <div className="of-kpi-grid-3">
                  <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
                    <span className="of-card-subtitle">Available Stock</span>
                    <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                      {productDetail?.product?.availableStock ?? 0}
                    </div>
                  </div>
                  <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
                    <span className="of-card-subtitle">Reserved in Saga</span>
                    <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                      {productDetail?.product?.reservedStock ?? 0}
                    </div>
                  </div>
                  <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
                    <span className="of-card-subtitle">Unit Price</span>
                    <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                      ₹{Number(productDetail?.product?.unitPrice || 0).toLocaleString("en-IN")}
                    </div>
                  </div>
                </div>

                <form
                  onSubmit={handleAdjustStock}
                  className="of-card"
                  style={{ background: "#FAFAFA", padding: 16 }}
                >
                  <h3 className="of-card-title" style={{ marginBottom: 12 }}>
                    Adjust Inventory Stock
                  </h3>
                  <div className="of-form-row-2">
                    <div className="of-field">
                      <label htmlFor="stockDelta">Quantity delta (+ / -)</label>
                      <input
                        id="stockDelta"
                        type="number"
                        step="1"
                        className="of-input"
                        value={delta}
                        onChange={(e) => {
                          setDelta(e.target.value);
                          setAdjustError("");
                          setAdjustSuccess("");
                        }}
                      />
                    </div>
                    <div className="of-field">
                      <label htmlFor="stockReason">Reason</label>
                      <input
                        id="stockReason"
                        className="of-input"
                        value={reason}
                        onChange={(e) => {
                          setReason(e.target.value);
                          setAdjustError("");
                          setAdjustSuccess("");
                        }}
                        placeholder="e.g., Supplier restock or damaged unit"
                      />
                    </div>
                  </div>
                  {adjustError && (
                    <div className="of-alert error" style={{ marginTop: 10 }}>
                      <span>{adjustError}</span>
                    </div>
                  )}
                  {adjustSuccess && (
                    <div className="of-alert success" style={{ marginTop: 10 }}>
                      <span>{adjustSuccess}</span>
                    </div>
                  )}
                  <button
                    type="submit"
                    className="of-btn-primary"
                    style={{ marginTop: 12 }}
                    disabled={adjusting}
                  >
                    {adjusting ? "Updating Stock..." : "Apply Stock Adjustment"}
                  </button>
                </form>

                <div>
                  <h3 className="of-card-title" style={{ marginBottom: 10 }}>
                    Stock Movement History
                  </h3>
                  {!productDetail?.movements || productDetail.movements.length === 0 ? (
                    <p className="of-card-subtitle">No stock movements recorded yet.</p>
                  ) : (
                    <div className="of-timeline">
                      {productDetail.movements.slice(0, 8).map((mov) => (
                        <div className="of-timeline-item" key={mov.movementId}>
                          <div className="of-timeline-body">
                            <strong>{mov.reason}</strong>
                            <span>
                              {formatOrderDateTime(mov.createdAt)} · {mov.previousStock} →{" "}
                              {mov.newStock} units
                            </span>
                          </div>
                          <span
                            className={`of-badge ${mov.delta > 0 ? "success" : "warning"}`}
                          >
                            {mov.delta > 0 ? `+${mov.delta}` : mov.delta}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
