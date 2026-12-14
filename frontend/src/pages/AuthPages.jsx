import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, X } from "lucide-react";
import BrandLogo from "../components/BrandLogo";
import { AuthShowcaseVisual } from "../components/VisualAssets";

export function LoginPage({ api, onAuthSuccess }) {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showForgot, setShowForgot] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    if (loading) return;
    if (!email.trim() || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (!password) {
      setError("Please enter your password.");
      return;
    }

    setLoading(true);
    setError("");
    try {
      const data = await api.loginUser({
        email: email.trim(),
        password,
        remember,
      });
      onAuthSuccess({ token: data.token, user: data.user, remember });
      navigate("/", { replace: true });
    } catch (err) {
      setError(err?.message || "Sign-in failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="of-auth-split">
      <AuthShowcaseVisual />

      <div className="of-auth-form-pane">
        <div className="of-auth-card of-animate-fade">
          <div className="of-auth-card-top">
            <Link to="/" className="of-auth-back-link">
              <ArrowLeft size={14} /> Home
            </Link>
            <div className="of-auth-mode-switch" role="navigation" aria-label="Authentication mode">
              <span className="of-auth-mode-pill active">Sign In</span>
              <Link to="/register" className="of-auth-mode-pill">
                Register
              </Link>
            </div>
          </div>

          <div className="of-auth-brand">
            <BrandLogo theme="light" size={38} />
          </div>
          <h1 className="of-auth-title">Sign in to OrderFlow</h1>
          <p className="of-auth-subtitle">
            Access order operations, inventory controls, and Saga workflow monitoring.
          </p>

          <form className="of-form-grid" onSubmit={handleSubmit} noValidate>
            <div className="of-field">
              <label htmlFor="loginEmail">Email Address</label>
              <input
                id="loginEmail"
                type="email"
                className="of-input"
                autoComplete="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  setError("");
                }}
                placeholder="operator@company.com"
              />
            </div>

            <div className="of-field">
              <label htmlFor="loginPassword">Password</label>
              <div className="of-password-wrap">
                <input
                  id="loginPassword"
                  type={showPassword ? "text" : "password"}
                  className="of-input"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setError("");
                  }}
                  placeholder="Enter your password"
                />
                <button
                  type="button"
                  className="of-password-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                fontSize: 12.5,
              }}
            >
              <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                />
                Remember session
              </label>
              <button
                type="button"
                className="of-btn-ghost"
                onClick={() => setShowForgot(true)}
              >
                Forgot password?
              </button>
            </div>

            {error && (
              <div className="of-alert error">
                <span>{error}</span>
              </div>
            )}

            <button type="submit" className="of-btn-primary" disabled={loading}>
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <p style={{ marginTop: 18, marginBottom: 0, fontSize: 13, color: "#737373" }}>
            New to OrderFlow?{" "}
            <Link to="/register" style={{ color: "#F97316", fontWeight: 600 }}>
              Create an account
            </Link>
          </p>
        </div>
      </div>

      {showForgot && (
        <div className="of-modal-backdrop" onClick={() => setShowForgot(false)}>
          <div className="of-modal" onClick={(e) => e.stopPropagation()}>
            <div className="of-modal-header">
              <div>
                <h2>Password Recovery</h2>
                <p>Account recovery information</p>
              </div>
              <button
                type="button"
                className="of-icon-btn"
                onClick={() => setShowForgot(false)}
                aria-label="Close"
              >
                <X size={16} />
              </button>
            </div>
            <div className="of-alert info">
              <span>
                In local development mode, passwords are stored using salted PBKDF2 hashes in SQLite.
                If you forget a local password, register a new operator account or update it from My
                Profile while signed in. In production, password resets are handled by Amazon
                Cognito User Pools.
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function RegisterPage({ api, onAuthSuccess }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    if (loading) return;
    if (!name.trim()) {
      setError("Full name is required.");
      return;
    }
    if (!email.trim() || !email.includes("@")) {
      setError("Valid email address is required.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setLoading(true);
    setError("");
    try {
      const data = await api.registerUser({
        name: name.trim(),
        email: email.trim(),
        password,
        remember: true,
      });
      onAuthSuccess({ token: data.token, user: data.user, remember: true });
      navigate("/", { replace: true });
    } catch (err) {
      setError(err?.message || "Registration failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="of-auth-split">
      <AuthShowcaseVisual />

      <div className="of-auth-form-pane">
        <div className="of-auth-card of-animate-fade">
          <div className="of-auth-card-top">
            <Link to="/" className="of-auth-back-link">
              <ArrowLeft size={14} /> Home
            </Link>
            <div className="of-auth-mode-switch" role="navigation" aria-label="Authentication mode">
              <Link to="/login" className="of-auth-mode-pill">
                Sign In
              </Link>
              <span className="of-auth-mode-pill active">Register</span>
            </div>
          </div>

          <div className="of-auth-brand">
            <BrandLogo theme="light" size={38} />
          </div>
          <h1 className="of-auth-title">Create your OrderFlow account</h1>
          <p className="of-auth-subtitle">
            Each account maintains isolated orders, customers, notifications, and audit logs.
          </p>

          <form className="of-form-grid" onSubmit={handleSubmit} noValidate>
            <div className="of-field">
              <label htmlFor="regName">Full Name</label>
              <input
                id="regName"
                className="of-input"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setError("");
                }}
                placeholder="Aarav Nair"
              />
            </div>

            <div className="of-field">
              <label htmlFor="regEmail">Email Address</label>
              <input
                id="regEmail"
                type="email"
                className="of-input"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  setError("");
                }}
                placeholder="aarav@company.com"
              />
            </div>

            <div className="of-field">
              <label htmlFor="regPassword">Password (min 8 characters)</label>
              <div className="of-password-wrap">
                <input
                  id="regPassword"
                  type={showPassword ? "text" : "password"}
                  className="of-input"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setError("");
                  }}
                  placeholder="At least 8 characters"
                />
                <button
                  type="button"
                  className="of-password-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="of-field">
              <label htmlFor="regConfirm">Confirm Password</label>
              <input
                id="regConfirm"
                type={showPassword ? "text" : "password"}
                className="of-input"
                value={confirmPassword}
                onChange={(e) => {
                  setConfirmPassword(e.target.value);
                  setError("");
                }}
                placeholder="Repeat password"
              />
            </div>

            {error && (
              <div className="of-alert error">
                <span>{error}</span>
              </div>
            )}

            <button type="submit" className="of-btn-primary" disabled={loading}>
              {loading ? "Creating account..." : "Create Account"}
            </button>
          </form>

          <p style={{ marginTop: 18, marginBottom: 0, fontSize: 13, color: "#737373" }}>
            Already have an account?{" "}
            <Link to="/login" style={{ color: "#F97316", fontWeight: 600 }}>
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
