import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  ShoppingCart,
  Workflow,
  ChartNoAxesCombined,
  Settings,
  Package,
} from "lucide-react";

const navigationItems = [
  { name: "Overview", to: "/", icon: LayoutDashboard },
  { name: "Orders", to: "/orders", icon: ShoppingCart },
  { name: "Workflow Monitor", to: "/workflow", icon: Workflow },
  { name: "Analytics", to: "/analytics", icon: ChartNoAxesCombined },
];

export default function Sidebar({ mobileMenuOpen, onNavigate }) {
  return (
    <aside className={`sidebar ${mobileMenuOpen ? "sidebar-open" : ""}`}>
      <div className="brand">
        <div className="brand-logo">
          <Package size={23} />
        </div>
        <div>
          <strong>OrderFlow</strong>
          <span>INTELLIGENT SYSTEM</span>
        </div>
      </div>

      <span className="nav-label">WORKSPACE</span>
      <nav>
        {navigationItems.map(({ name, to, icon: NavIcon }) => (
          <NavLink
            key={name}
            to={to}
            end={to === "/"}
            className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
            onClick={onNavigate}
          >
            <NavIcon size={19} /> {name}
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-bottom">
        <button
          type="button"
          className="nav-item"
          disabled
          title="Settings configuration is planned for a future phase"
        >
          <Settings size={19} /> Settings
        </button>
        <div className="profile">
          <div className="avatar">SA</div>
          <div>
            <strong>Administrator</strong>
            <span>Local integration</span>
          </div>
        </div>
      </div>
    </aside>
  );
}
