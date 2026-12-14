import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Search } from "lucide-react";
import { formatOrderDateTime } from "../schemas/orderSchema";

const EVENT_TYPES = [
  "ALL",
  "ORDER_CREATED",
  "ORDER_COMPLETED",
  "ORDER_FAILED",
  "PAYMENT_AUTHORIZED",
  "PAYMENT_REJECTED",
  "INVENTORY_RELEASED",
  "INVENTORY_ADJUSTED",
  "CUSTOMER_CREATED",
  "CUSTOMER_UPDATED",
  "PROFILE_UPDATED",
  "SETTINGS_UPDATED",
  "USER_REGISTERED",
  "USER_LOGIN",
];

export default function ActivityLogPage({ api, onSelectOrder, onNavigateProducts }) {
  const [events, setEvents] = useState([]);
  const [eventType, setEventType] = useState("ALL");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadActivity = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.fetchActivity({
        eventType: eventType === "ALL" ? "" : eventType,
        limit: 100,
      });
      setEvents(Array.isArray(data.events) ? data.events : []);
    } catch (err) {
      setError(err?.message || "Failed to load activity log.");
    } finally {
      setLoading(false);
    }
  }, [api, eventType]);

  useEffect(() => {
    let cancelled = false;
    api
      .fetchActivity({ eventType: eventType === "ALL" ? "" : eventType, limit: 100 })
      .then((data) => {
        if (!cancelled) {
          setEvents(Array.isArray(data.events) ? data.events : []);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err?.message || "Failed to load activity log.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api, eventType]);

  const filteredEvents = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return events;
    return events.filter((evt) =>
      `${evt.eventType} ${evt.summary} ${evt.actorLabel} ${evt.relatedId || ""}`
        .toLowerCase()
        .includes(query)
    );
  }, [events, search]);

  return (
    <section className="of-card">
      <div className="of-card-header">
        <div>
          <h2>Activity Log</h2>
          <p className="of-card-subtitle">
            Owner-scoped audit trail of order, payment, inventory, customer, and account events.
          </p>
        </div>
        <button
          type="button"
          className="of-btn-secondary"
          onClick={loadActivity}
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
            placeholder="Search summary, actor, or record ID..."
          />
        </div>
        <select
          aria-label="Filter by event type"
          className="of-select"
          value={eventType}
          onChange={(e) => setEventType(e.target.value)}
        >
          {EVENT_TYPES.map((type) => (
            <option key={type} value={type}>
              {type === "ALL" ? "All Event Types" : type}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="of-alert error" style={{ marginBottom: 16 }}>
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={loadActivity}>
            Retry
          </button>
        </div>
      )}

      <div className="of-table-wrap">
        <table className="of-table">
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>Event Type</th>
              <th>Actor</th>
              <th>Summary</th>
              <th>Record</th>
            </tr>
          </thead>
          <tbody>
            {filteredEvents.map((evt) => (
              <tr key={evt.eventId}>
                <td>{formatOrderDateTime(evt.createdAt)}</td>
                <td>
                  <span className="of-badge neutral">{evt.eventType}</span>
                </td>
                <td>{evt.actorLabel || evt.actorId || "System"}</td>
                <td>{evt.summary}</td>
                <td>
                  {evt.relatedType === "ORDER" && evt.relatedId ? (
                    <button
                      type="button"
                      className="of-order-link"
                      onClick={() => onSelectOrder?.(evt.relatedId)}
                    >
                      {evt.relatedId}
                    </button>
                  ) : evt.relatedType === "PRODUCT" && evt.relatedId ? (
                    <button
                      type="button"
                      className="of-order-link"
                      onClick={() => onNavigateProducts?.()}
                    >
                      {evt.relatedId}
                    </button>
                  ) : (
                    evt.relatedId || "—"
                  )}
                </td>
              </tr>
            ))}
            {filteredEvents.length === 0 && (
              <tr>
                <td colSpan="5" className="of-empty-state">
                  {loading ? "Loading activity log..." : "No activity events found."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
