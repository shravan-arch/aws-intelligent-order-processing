import { Bell, Menu } from "lucide-react";

export default function Topbar({ activePage, onToggleMobileMenu }) {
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
        Workspace <span>/</span> {activePage}
      </div>
      <div className="topbar-right">
        <span className="environment">
          <span></span> Development
        </span>
        <button type="button" className="icon-button" aria-label="Notifications">
          <Bell size={19} />
        </button>
        <div className="top-avatar">SA</div>
      </div>
    </header>
  );
}
