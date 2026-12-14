import { Bell, Menu } from "lucide-react";

export default function Topbar({ pageTitle, apiConnected, onToggleMobileMenu }) {
  return (
    <header className="topbar">
      <button
        type="button"
        className="menu-button"
        onClick={onToggleMobileMenu}
        aria-label="Toggle navigation menu"
      >
        <Menu size={22} />
      </button>
      <div className="breadcrumb">
        Workspace <span>/</span> {pageTitle}
      </div>
      <div className="topbar-right">
        <span className={`environment ${apiConnected ? "" : "environment-offline"}`}>
          <span></span> {apiConnected ? "Local API Connected" : "API Offline / Unconfigured"}
        </span>
        <button
          type="button"
          className="icon-button"
          aria-label="Notifications"
          disabled
          title="Notifications feed is planned for a future phase"
        >
          <Bell size={19} />
        </button>
        <div className="top-avatar">SA</div>
      </div>
    </header>
  );
}
