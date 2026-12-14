import { useEffect, useState } from "react";
import { Save } from "lucide-react";

export default function SettingsPage({ api, onSettingsSaved }) {
  const [settings, setSettings] = useState({
    density: "comfortable",
    defaultOrderLimit: 20,
    autoPollWorkflows: true,
    notifyOnOrderCompleted: true,
    notifyOnOrderFailed: true,
    notifyOnLowStock: true,
  });
  const [configInfo, setConfigInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    api
      .fetchSettings()
      .then((data) => {
        if (!cancelled) {
          if (data?.settings) setSettings(data.settings);
          if (data?.configuration) setConfigInfo(data.configuration);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err?.message || "Failed to load settings.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  async function handleSave(e) {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    setMessage("");
    setError("");
    try {
      const data = await api.updateSettings(settings);
      setSettings(data.settings);
      onSettingsSaved?.(data.settings);
      setMessage("Settings persisted to backend.");
    } catch (err) {
      setError(err?.message || "Unable to save settings.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="of-grid-2">
      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Application & Notification Settings</h2>
            <p className="of-card-subtitle">
              Preferences are persisted per account in the backend repository.
            </p>
          </div>
        </div>

        {loading ? (
          <div className="of-empty-state">Loading settings...</div>
        ) : (
          <form className="of-form-grid" onSubmit={handleSave}>
            <div className="of-form-row-2">
              <div className="of-field">
                <label htmlFor="densitySel">Table Density</label>
                <select
                  id="densitySel"
                  className="of-select"
                  value={settings.density}
                  onChange={(e) => setSettings({ ...settings, density: e.target.value })}
                >
                  <option value="comfortable">Comfortable</option>
                  <option value="compact">Compact</option>
                </select>
              </div>
              <div className="of-field">
                <label htmlFor="limitSel">Default Orders Page Size</label>
                <select
                  id="limitSel"
                  className="of-select"
                  value={settings.defaultOrderLimit}
                  onChange={(e) =>
                    setSettings({ ...settings, defaultOrderLimit: Number(e.target.value) })
                  }
                >
                  <option value={10}>10 orders</option>
                  <option value={20}>20 orders</option>
                  <option value={50}>50 orders</option>
                  <option value={100}>100 orders</option>
                </select>
              </div>
            </div>

            <div className="of-card" style={{ background: "#FAFAFA", padding: 14 }}>
              <h3 className="of-card-title" style={{ marginBottom: 10 }}>
                Workflow & Alert Preferences
              </h3>
              <div style={{ display: "grid", gap: 10, fontSize: 13.5 }}>
                <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={settings.autoPollWorkflows}
                    onChange={(e) =>
                      setSettings({ ...settings, autoPollWorkflows: e.target.checked })
                    }
                  />
                  Automatically poll active workflows on Order Details
                </label>
                <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={settings.notifyOnOrderCompleted}
                    onChange={(e) =>
                      setSettings({ ...settings, notifyOnOrderCompleted: e.target.checked })
                    }
                  />
                  Notify on completed orders
                </label>
                <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={settings.notifyOnOrderFailed}
                    onChange={(e) =>
                      setSettings({ ...settings, notifyOnOrderFailed: e.target.checked })
                    }
                  />
                  Notify on payment rejections and workflow failures
                </label>
                <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={settings.notifyOnLowStock}
                    onChange={(e) =>
                      setSettings({ ...settings, notifyOnLowStock: e.target.checked })
                    }
                  />
                  Notify when product stock drops below threshold
                </label>
              </div>
            </div>

            {error && (
              <div className="of-alert error">
                <span>{error}</span>
              </div>
            )}
            {message && (
              <div className="of-alert success">
                <span>{message}</span>
              </div>
            )}

            <button type="submit" className="of-btn-primary" disabled={saving}>
              <Save size={15} /> {saving ? "Saving..." : "Save Preferences"}
            </button>
          </form>
        )}
      </section>

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Environment & Runtime Configuration</h2>
            <p className="of-card-subtitle">Active backend and authentication configuration.</p>
          </div>
        </div>
        <div style={{ display: "grid", gap: 10, fontSize: 13.5 }}>
          <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
            <span className="of-card-subtitle">API Base URL</span>
            <div className="of-mono" style={{ marginTop: 4 }}>
              {api.baseUrl || "Not configured"}
            </div>
          </div>
          <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
            <span className="of-card-subtitle">Persistence Backend</span>
            <div style={{ fontWeight: 600, marginTop: 4 }}>
              {configInfo?.storageBackend || "Unknown"}
            </div>
          </div>
          <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
            <span className="of-card-subtitle">Authentication Provider</span>
            <div style={{ fontWeight: 600, marginTop: 4 }}>
              {configInfo?.authMode === "cognito"
                ? "Amazon Cognito (JWT Authorizer)"
                : "Local Session Auth Adapter (Development)"}
            </div>
          </div>
          <div className="of-card" style={{ padding: 12, background: "#FAFAFA" }}>
            <span className="of-card-subtitle">Billing Currency</span>
            <div style={{ fontWeight: 600, marginTop: 4 }}>
              {configInfo?.currency || "INR"} (Server-Authoritative Pricing)
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
