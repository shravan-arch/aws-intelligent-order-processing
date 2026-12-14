import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, ChevronDown, LogOut, Menu, Settings, User } from "lucide-react";

function getInitials(name, email) {
  const source = (name || email || "OF").trim();
  const parts = source.split(/\s+/);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export default function Topbar({
  pageTitle,
  apiConnected,
  unreadNotifications = 0,
  user = null,
  onToggleMobileMenu,
  onLogout,
}) {
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    function handleOutsideClick(e) {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  return (
    <header className="of-topbar">
      <div className="of-topbar-left">
        <button
          type="button"
          className="of-menu-button"
          onClick={onToggleMobileMenu}
          aria-label="Toggle navigation menu"
        >
          <Menu size={20} strokeWidth={1.75} />
        </button>
        <div className="of-breadcrumb">
          <span>OrderFlow</span>
          <span>/</span>
          <strong>{pageTitle}</strong>
        </div>
      </div>

      <div className="of-topbar-right">
        <span className={`of-env-pill ${apiConnected ? "" : "offline"}`}>
          <span className="of-env-dot" />
          {apiConnected ? "API Connected" : "API Offline"}
        </span>

        <button
          type="button"
          className="of-icon-btn"
          aria-label="Notifications"
          onClick={() => navigate("/notifications")}
          title="View notifications"
        >
          <Bell size={18} strokeWidth={1.75} />
          {unreadNotifications > 0 && (
            <span className="of-icon-badge">
              {unreadNotifications > 99 ? "99+" : unreadNotifications}
            </span>
          )}
        </button>

        <div className="of-profile-menu-wrap" ref={menuRef}>
          <button
            type="button"
            className="of-profile-trigger"
            onClick={() => setMenuOpen((prev) => !prev)}
            aria-expanded={menuOpen}
            aria-label="Account menu"
          >
            <span className="of-avatar">{getInitials(user?.name, user?.email)}</span>
            <span>{user?.name?.split(" ")[0] || "Account"}</span>
            <ChevronDown size={14} strokeWidth={1.75} />
          </button>

          {menuOpen && (
            <div className="of-dropdown-menu" role="menu">
              <div className="of-dropdown-header">
                <strong>{user?.name || "Operator"}</strong>
                <span>{user?.email || "Local session"}</span>
              </div>
              <button
                type="button"
                className="of-dropdown-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  navigate("/profile");
                }}
              >
                <User size={15} strokeWidth={1.75} /> My Profile
              </button>
              <button
                type="button"
                className="of-dropdown-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  navigate("/settings");
                }}
              >
                <Settings size={15} strokeWidth={1.75} /> Settings
              </button>
              {onLogout && (
                <button
                  type="button"
                  className="of-dropdown-item danger"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onLogout();
                  }}
                >
                  <LogOut size={15} strokeWidth={1.75} /> Sign Out
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
