import { useCallback, useEffect, useMemo, useState } from "react";
import { Edit3, Plus, RefreshCw, Search, X } from "lucide-react";
import {
  formatOrderDateTime,
  formatStatusLabel,
  getStatusBadgeClass,
} from "../schemas/orderSchema";

export default function CustomersPage({ api, onSelectOrder }) {
  const [customers, setCustomers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [spendFilter, setSpendFilter] = useState("ALL");

  const [selectedCustomerId, setSelectedCustomerId] = useState(null);
  const [customerDetail, setCustomerDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [modalMode, setModalMode] = useState(null); // "create" | "edit" | null
  const [form, setForm] = useState({
    customerId: "",
    name: "",
    email: "",
    phone: "",
    company: "",
    notes: "",
  });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");

  const loadCustomers = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.fetchCustomers();
      setCustomers(Array.isArray(data.customers) ? data.customers : []);
    } catch (err) {
      setError(err?.message || "Failed to load customers.");
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    let cancelled = false;
    api
      .fetchCustomers()
      .then((data) => {
        if (!cancelled) {
          setCustomers(Array.isArray(data.customers) ? data.customers : []);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err?.message || "Failed to load customers.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  const openCustomerDetail = useCallback(
    async (customerId) => {
      setSelectedCustomerId(customerId);
      setDetailLoading(true);
      try {
        const data = await api.fetchCustomerDetails(customerId);
        setCustomerDetail(data);
      } catch (err) {
        setError(err?.message || "Failed to load customer details.");
      } finally {
        setDetailLoading(false);
      }
    },
    [api]
  );

  const filteredCustomers = useMemo(() => {
    const query = search.trim().toLowerCase();
    return customers.filter((c) => {
      if (spendFilter === "WITH_ORDERS" && (c.totalOrders || 0) === 0) return false;
      if (spendFilter === "HIGH_VALUE" && (c.totalSpending || 0) < 50000) return false;
      if (!query) return true;
      return `${c.customerId} ${c.name} ${c.email} ${c.company}`
        .toLowerCase()
        .includes(query);
    });
  }, [customers, search, spendFilter]);

  function openCreateModal() {
    setModalMode("create");
    setForm({
      customerId: `CUST-${Math.floor(100 + Math.random() * 900)}`,
      name: "",
      email: "",
      phone: "",
      company: "",
      notes: "",
    });
    setFormError("");
  }

  function openEditModal(customer) {
    setModalMode("edit");
    setForm({
      customerId: customer.customerId,
      name: customer.name || "",
      email: customer.email || "",
      phone: customer.phone || "",
      company: customer.company || "",
      notes: customer.notes || "",
    });
    setFormError("");
  }

  async function handleSaveCustomer(e) {
    e.preventDefault();
    if (saving) return;
    if (!form.customerId.trim() || !form.name.trim()) {
      setFormError("Customer ID and full name are required.");
      return;
    }

    setSaving(true);
    setFormError("");
    try {
      if (modalMode === "create") {
        await api.createCustomer(form);
      } else {
        await api.updateCustomer(form.customerId, form);
      }
      setModalMode(null);
      await loadCustomers();
      if (selectedCustomerId === form.customerId) {
        openCustomerDetail(form.customerId);
      }
    } catch (err) {
      setFormError(err?.message || "Unable to save customer.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="of-form-grid" style={{ gap: 18 }}>
      {error && (
        <div className="of-alert error">
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={loadCustomers}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Customers</h2>
            <p className="of-card-subtitle">
              Persisted customer profiles with live order totals and spending history.
            </p>
          </div>
          <div className="of-header-actions">
            <button
              type="button"
              className="of-btn-secondary"
              onClick={loadCustomers}
              disabled={loading}
            >
              <RefreshCw size={14} className={loading ? "of-spin" : ""} /> Refresh
            </button>
            <button type="button" className="of-btn-primary" onClick={openCreateModal}>
              <Plus size={15} /> Add Customer
            </button>
          </div>
        </div>

        <div className="of-toolbar">
          <div className="of-search-field">
            <Search size={16} />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search customer ID, name, email, or company..."
            />
          </div>
          <select
            aria-label="Filter customers"
            className="of-select"
            value={spendFilter}
            onChange={(e) => setSpendFilter(e.target.value)}
          >
            <option value="ALL">All Customers</option>
            <option value="WITH_ORDERS">With Orders</option>
            <option value="HIGH_VALUE">Spending ≥ ₹50,000</option>
          </select>
        </div>

        <div className="of-table-wrap">
          <table className="of-table">
            <thead>
              <tr>
                <th>Customer ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Company</th>
                <th>Total Orders</th>
                <th>Total Spending</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredCustomers.map((customer) => (
                <tr
                  key={customer.customerId}
                  className="clickable"
                  onClick={() => openCustomerDetail(customer.customerId)}
                >
                  <td className="of-mono">{customer.customerId}</td>
                  <td>
                    <strong>{customer.name}</strong>
                  </td>
                  <td>{customer.email || "—"}</td>
                  <td>{customer.company || "—"}</td>
                  <td>{customer.totalOrders ?? 0}</td>
                  <td>
                    <strong>
                      ₹{Number(customer.totalSpending || 0).toLocaleString("en-IN")}
                    </strong>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="of-btn-secondary"
                      style={{ padding: "5px 10px", fontSize: 12 }}
                      onClick={(e) => {
                        e.stopPropagation();
                        openEditModal(customer);
                      }}
                    >
                      <Edit3 size={13} /> Edit
                    </button>
                  </td>
                </tr>
              ))}
              {filteredCustomers.length === 0 && (
                <tr>
                  <td colSpan="7" className="of-empty-state">
                    {loading
                      ? "Loading customers..."
                      : "No customers found. Create a customer or submit an order."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {selectedCustomerId && (
        <div className="of-modal-backdrop" onClick={() => setSelectedCustomerId(null)}>
          <div
            className="of-modal"
            style={{ width: "min(100%, 640px)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="of-modal-header">
              <div>
                <h2>
                  {customerDetail?.customer?.name || selectedCustomerId} ·{" "}
                  <span className="of-mono">{selectedCustomerId}</span>
                </h2>
                <p>
                  {customerDetail?.customer?.email || "No email"} ·{" "}
                  {customerDetail?.customer?.company || "No company specified"}
                </p>
              </div>
              <button
                type="button"
                className="of-icon-btn"
                onClick={() => setSelectedCustomerId(null)}
                aria-label="Close customer details"
              >
                <X size={16} />
              </button>
            </div>

            {detailLoading && !customerDetail ? (
              <div className="of-empty-state">Loading customer order history...</div>
            ) : (
              <div className="of-form-grid">
                <div className="of-kpi-grid-3">
                  <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
                    <span className="of-card-subtitle">Total Orders</span>
                    <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                      {customerDetail?.customer?.totalOrders ?? 0}
                    </div>
                  </div>
                  <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
                    <span className="of-card-subtitle">Completed Orders</span>
                    <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                      {customerDetail?.customer?.completedOrders ?? 0}
                    </div>
                  </div>
                  <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
                    <span className="of-card-subtitle">Total Spending</span>
                    <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                      ₹{Number(customerDetail?.customer?.totalSpending || 0).toLocaleString("en-IN")}
                    </div>
                  </div>
                </div>

                <h3 className="of-card-title">Customer Order History</h3>
                {!customerDetail?.orders || customerDetail.orders.length === 0 ? (
                  <p className="of-card-subtitle">No orders placed by this customer yet.</p>
                ) : (
                  <div className="of-table-wrap">
                    <table className="of-table">
                      <thead>
                        <tr>
                          <th>Order ID</th>
                          <th>Total</th>
                          <th>Status</th>
                          <th>Created</th>
                        </tr>
                      </thead>
                      <tbody>
                        {customerDetail.orders.map((order) => (
                          <tr
                            key={order.orderId}
                            className="clickable"
                            onClick={() => {
                              setSelectedCustomerId(null);
                              onSelectOrder?.(order.orderId);
                            }}
                          >
                            <td className="of-order-link">{order.orderId}</td>
                            <td>₹{Number(order.totalAmount || 0).toLocaleString("en-IN")}</td>
                            <td>
                              <span className={`of-badge ${getStatusBadgeClass(order.status)}`}>
                                {formatStatusLabel(order.status)}
                              </span>
                            </td>
                            <td>{formatOrderDateTime(order.createdAt)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {modalMode && (
        <div className="of-modal-backdrop" onClick={() => !saving && setModalMode(null)}>
          <form
            className="of-modal"
            onSubmit={handleSaveCustomer}
            onClick={(e) => e.stopPropagation()}
            noValidate
          >
            <div className="of-modal-header">
              <div>
                <h2>{modalMode === "create" ? "Create Customer" : "Edit Customer"}</h2>
                <p>Save customer contact information to the backend repository.</p>
              </div>
              <button
                type="button"
                className="of-icon-btn"
                onClick={() => setModalMode(null)}
                disabled={saving}
                aria-label="Close"
              >
                <X size={16} />
              </button>
            </div>

            <div className="of-form-grid">
              <div className="of-form-row-2">
                <div className="of-field">
                  <label htmlFor="custId">Customer ID</label>
                  <input
                    id="custId"
                    className="of-input"
                    disabled={modalMode === "edit"}
                    value={form.customerId}
                    onChange={(e) => setForm({ ...form, customerId: e.target.value })}
                    placeholder="CUST-101"
                  />
                </div>
                <div className="of-field">
                  <label htmlFor="custName">Full Name</label>
                  <input
                    id="custName"
                    className="of-input"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="Ananya Iyer"
                  />
                </div>
              </div>

              <div className="of-form-row-2">
                <div className="of-field">
                  <label htmlFor="custEmail">Email</label>
                  <input
                    id="custEmail"
                    type="email"
                    className="of-input"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    placeholder="ananya@company.com"
                  />
                </div>
                <div className="of-field">
                  <label htmlFor="custPhone">Phone</label>
                  <input
                    id="custPhone"
                    className="of-input"
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                    placeholder="+91 98765 43210"
                  />
                </div>
              </div>

              <div className="of-field">
                <label htmlFor="custCompany">Company</label>
                <input
                  id="custCompany"
                  className="of-input"
                  value={form.company}
                  onChange={(e) => setForm({ ...form, company: e.target.value })}
                  placeholder="Acme Technologies"
                />
              </div>

              <div className="of-field">
                <label htmlFor="custNotes">Notes</label>
                <textarea
                  id="custNotes"
                  rows={2}
                  className="of-textarea"
                  value={form.notes}
                  onChange={(e) => setForm({ ...form, notes: e.target.value })}
                  placeholder="Account preferences or billing notes"
                />
              </div>

              {formError && (
                <div className="of-alert error">
                  <span>{formError}</span>
                </div>
              )}

              <button type="submit" className="of-btn-primary" disabled={saving}>
                {saving ? "Saving..." : modalMode === "create" ? "Create Customer" : "Save Changes"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
