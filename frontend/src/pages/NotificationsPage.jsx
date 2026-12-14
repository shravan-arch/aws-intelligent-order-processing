import { useCallback, useEffect, useState } from "react";
import { Bell, Check, CheckCheck, RefreshCw } from "lucide-react";
import { formatOrderDateTime } from "../schemas/orderSchema";

export default function NotificationsPage({
  api,
  onUnreadCountChange,
  onSelectOrder,
  onNavigateProducts,
}) {
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.fetchNotifications({ unreadOnly, limit: 50 });
      setNotifications(Array.isArray(data.notifications) ? data.notifications : []);
      const count = typeof data.unreadCount === "number" ? data.unreadCount : 0;
      setUnreadCount(count);
      onUnreadCountChange?.(count);
    } catch (err) {
      setError(err?.message || "Failed to load notifications.");
    } finally {
      setLoading(false);
    }
  }, [api, onUnreadCountChange, unreadOnly]);

  useEffect(() => {
    let cancelled = false;
    api
      .fetchNotifications({ unreadOnly, limit: 50 })
      .then((data) => {
        if (!cancelled) {
          setNotifications(Array.isArray(data.notifications) ? data.notifications : []);
          const count = typeof data.unreadCount === "number" ? data.unreadCount : 0;
          setUnreadCount(count);
          onUnreadCountChange?.(count);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err?.message || "Failed to load notifications.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api, onUnreadCountChange, unreadOnly]);

  async function handleMarkRead(notificationId) {
    setBusyId(notificationId);
    try {
      await api.markNotificationRead(notificationId);
      await loadNotifications();
    } catch (err) {
      setError(err?.message || "Failed to update notification.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleMarkAllRead() {
    setBusyId("ALL");
    try {
      await api.markAllNotificationsRead();
      await loadNotifications();
    } catch (err) {
      setError(err?.message || "Failed to mark notifications read.");
    } finally {
      setBusyId(null);
    }
  }

  function handleNavigateRelated(notif) {
    if (notif.relatedType === "ORDER" && notif.relatedId) {
      onSelectOrder?.(notif.relatedId);
    } else if (notif.relatedType === "PRODUCT") {
      onNavigateProducts?.();
    }
  }

  return (
    <section className="of-card">
      <div className="of-card-header">
        <div>
          <h2>Notifications</h2>
          <p className="of-card-subtitle">
            Real operational alerts generated from orders, payments, inventory, and workflows (
            {unreadCount} unread).
          </p>
        </div>
        <div className="of-header-actions">
          <button
            type="button"
            className={`of-btn-secondary ${unreadOnly ? "active" : ""}`}
            onClick={() => setUnreadOnly((prev) => !prev)}
          >
            {unreadOnly ? "Showing Unread Only" : "Show Unread Only"}
          </button>
          <button
            type="button"
            className="of-btn-secondary"
            onClick={handleMarkAllRead}
            disabled={unreadCount === 0 || busyId === "ALL"}
          >
            <CheckCheck size={14} /> Mark All Read
          </button>
          <button
            type="button"
            className="of-btn-secondary"
            onClick={loadNotifications}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? "of-spin" : ""} /> Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="of-alert error" style={{ marginBottom: 16 }}>
          <span>{error}</span>
          <button type="button" className="of-btn-ghost" onClick={loadNotifications}>
            Retry
          </button>
        </div>
      )}

      {notifications.length === 0 ? (
        <div className="of-empty-state">
          <Bell size={26} style={{ marginBottom: 8, color: "#737373" }} />
          <strong>{loading ? "Loading notifications..." : "No notifications yet"}</strong>
          <span>
            Alerts appear here automatically when orders complete, payments fail, or stock drops
            below threshold.
          </span>
        </div>
      ) : (
        <div className="of-timeline">
          {notifications.map((notif) => (
            <div
              className="of-timeline-item"
              key={notif.notificationId}
              style={{
                background: notif.read ? "transparent" : "#FFF7ED",
                padding: "13px 12px",
                borderRadius: 8,
                marginBottom: 6,
              }}
            >
              <div className="of-timeline-body">
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span
                    className={`of-badge ${
                      notif.severity === "success"
                        ? "completed"
                        : notif.severity === "warning"
                          ? "processing"
                          : notif.severity === "error"
                            ? "failed"
                            : "neutral"
                    }`}
                  >
                    {notif.eventType}
                  </span>
                  <strong>{notif.title}</strong>
                  {!notif.read && <span className="of-badge accent">Unread</span>}
                </div>
                <span style={{ marginTop: 4 }}>{notif.message}</span>
                <span>{formatOrderDateTime(notif.createdAt)}</span>
              </div>
              <div className="of-header-actions">
                {notif.relatedId && (
                  <button
                    type="button"
                    className="of-btn-ghost"
                    onClick={() => handleNavigateRelated(notif)}
                  >
                    View {notif.relatedType === "ORDER" ? notif.relatedId : "Inventory"}
                  </button>
                )}
                {!notif.read && (
                  <button
                    type="button"
                    className="of-btn-secondary"
                    style={{ padding: "5px 10px", fontSize: 12 }}
                    disabled={busyId === notif.notificationId}
                    onClick={() => handleMarkRead(notif.notificationId)}
                  >
                    <Check size={13} /> Mark Read
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
