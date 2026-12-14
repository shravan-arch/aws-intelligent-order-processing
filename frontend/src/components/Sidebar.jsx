import {
  LayoutDashboard,
  ShoppingCart,
  Workflow,
  ChartNoAxesCombined,
  Settings,
  Package,
} from "lucide-react";

const navigationItems = [
  { name: "Overview", icon: LayoutDashboard },
  { name: "Orders", icon: ShoppingCart },
  { name: "Workflow Monitor", icon: Workflow },
  { name: "Analytics", icon: ChartNoAxesCombined },
];

export default function Sidebar({ activePage, onSelectPage, mobileMenuOpen }) {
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
        {navigationItems.map(({ name, icon: NavIcon }) => (
          <button
            key={name}
            type="button"
            className={`nav-item ${activePage === name ? "active" : ""}`}
            onClick={() => onSelectPage(name)}
          >
            <NavIcon size={19} /> {name}
          </button>
        ))}
      </nav>

      <div className="sidebar-bottom">
        <button type="button" className="nav-item" disabled title="Settings coming in a later phase">
          <Settings size={19} /> Settings
        </button>
        <div className="profile">
          <div className="avatar">SA</div>
          <div>
            <strong>Administrator</strong>
            <span>Project workspace</span>
          </div>
        </div>
      </div>
    </aside>
  );
}
