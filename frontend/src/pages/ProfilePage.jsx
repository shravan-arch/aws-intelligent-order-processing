import { useEffect, useState } from "react";
import { KeyRound, Save } from "lucide-react";

export default function ProfilePage({ api, user, onUserUpdated }) {
  const [form, setForm] = useState({
    name: user?.name || "",
    email: user?.email || "",
    jobTitle: user?.jobTitle || "",
    company: user?.company || "",
    phone: user?.phone || "",
    authProvider: user?.authProvider || "local",
    userId: user?.userId || "",
  });
  const [saving, setSaving] = useState(false);
  const [profileMsg, setProfileMsg] = useState("");
  const [profileErr, setProfileErr] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [pwSaving, setPwSaving] = useState(false);
  const [pwMsg, setPwMsg] = useState("");
  const [pwErr, setPwErr] = useState("");

  useEffect(() => {
    let cancelled = false;
    api
      .fetchProfile()
      .then((data) => {
        if (!cancelled && data?.profile) {
          setForm({
            name: data.profile.name || "",
            email: data.profile.email || "",
            jobTitle: data.profile.jobTitle || "",
            company: data.profile.company || "",
            phone: data.profile.phone || "",
            authProvider: data.profile.authProvider || "local",
            userId: data.profile.userId || "",
          });
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [api]);

  async function handleSaveProfile(e) {
    e.preventDefault();
    if (saving) return;
    if (!form.name.trim()) {
      setProfileErr("Full name is required.");
      return;
    }
    setSaving(true);
    setProfileErr("");
    setProfileMsg("");
    try {
      const data = await api.updateProfile({
        name: form.name.trim(),
        jobTitle: form.jobTitle.trim(),
        company: form.company.trim(),
        phone: form.phone.trim(),
      });
      setProfileMsg("Profile changes saved.");
      onUserUpdated?.(data.profile);
    } catch (err) {
      setProfileErr(err?.message || "Unable to update profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleChangePassword(e) {
    e.preventDefault();
    if (pwSaving) return;
    if (!currentPassword || newPassword.length < 8) {
      setPwErr("Enter current password and a new password of at least 8 characters.");
      return;
    }
    setPwSaving(true);
    setPwErr("");
    setPwMsg("");
    try {
      await api.updatePassword({ currentPassword, newPassword });
      setPwMsg("Password updated successfully.");
      setCurrentPassword("");
      setNewPassword("");
    } catch (err) {
      setPwErr(err?.message || "Unable to update password.");
    } finally {
      setPwSaving(false);
    }
  }

  const isCognito = form.authProvider === "cognito";

  return (
    <div className="of-grid-2">
      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>My Profile</h2>
            <p className="of-card-subtitle">Manage your personal and organization details.</p>
          </div>
          <span className="of-badge accent">
            {isCognito ? "Amazon Cognito" : "Local Auth"}
          </span>
        </div>

        <form className="of-form-grid" onSubmit={handleSaveProfile} noValidate>
          <div className="of-form-row-2">
            <div className="of-field">
              <label htmlFor="profName">Full Name</label>
              <input
                id="profName"
                className="of-input"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
            </div>
            <div className="of-field">
              <label htmlFor="profEmail">Email (Verified Identity)</label>
              <input id="profEmail" className="of-input" value={form.email} disabled />
            </div>
          </div>

          <div className="of-form-row-2">
            <div className="of-field">
              <label htmlFor="profTitle">Job Title</label>
              <input
                id="profTitle"
                className="of-input"
                value={form.jobTitle}
                onChange={(e) => setForm({ ...form, jobTitle: e.target.value })}
                placeholder="Operations Lead"
              />
            </div>
            <div className="of-field">
              <label htmlFor="profCompany">Company</label>
              <input
                id="profCompany"
                className="of-input"
                value={form.company}
                onChange={(e) => setForm({ ...form, company: e.target.value })}
                placeholder="OrderFlow Logistics"
              />
            </div>
          </div>

          <div className="of-form-row-2">
            <div className="of-field">
              <label htmlFor="profPhone">Phone</label>
              <input
                id="profPhone"
                className="of-input"
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                placeholder="+91 98765 43210"
              />
            </div>
            <div className="of-field">
              <label htmlFor="profUid">Account ID</label>
              <input id="profUid" className="of-input of-mono" value={form.userId} disabled />
            </div>
          </div>

          {profileErr && (
            <div className="of-alert error">
              <span>{profileErr}</span>
            </div>
          )}
          {profileMsg && (
            <div className="of-alert success">
              <span>{profileMsg}</span>
            </div>
          )}

          <button type="submit" className="of-btn-primary" disabled={saving}>
            <Save size={15} /> {saving ? "Saving..." : "Save Profile"}
          </button>
        </form>
      </section>

      <section className="of-card">
        <div className="of-card-header">
          <div>
            <h2>Password & Security</h2>
            <p className="of-card-subtitle">
              {isCognito
                ? "Password management is delegated to your Amazon Cognito User Pool."
                : "Update your local workspace account password."}
            </p>
          </div>
          <KeyRound size={18} style={{ color: "#F97316" }} />
        </div>

        {isCognito ? (
          <div className="of-alert info">
            <span>
              Cognito-authenticated accounts manage passwords and MFA through the Amazon Cognito
              hosted identity flow.
            </span>
          </div>
        ) : (
          <form className="of-form-grid" onSubmit={handleChangePassword} noValidate>
            <div className="of-field">
              <label htmlFor="currPw">Current Password</label>
              <input
                id="currPw"
                type="password"
                className="of-input"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
            </div>
            <div className="of-field">
              <label htmlFor="newPw">New Password (minimum 8 characters)</label>
              <input
                id="newPw"
                type="password"
                className="of-input"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            {pwErr && (
              <div className="of-alert error">
                <span>{pwErr}</span>
              </div>
            )}
            {pwMsg && (
              <div className="of-alert success">
                <span>{pwMsg}</span>
              </div>
            )}
            <button type="submit" className="of-btn-secondary" disabled={pwSaving}>
              {pwSaving ? "Updating..." : "Update Password"}
            </button>
          </form>
        )}
      </section>
    </div>
  );
}
