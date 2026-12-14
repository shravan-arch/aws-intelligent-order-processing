import { NavLink } from "react-router-dom";
import {
  Activity,
  Bell,
  Boxes,
  ChartNoAxesCombined,
  LayoutDashboard,
  Settings,
  ShoppingCart,
  User,
  Users,
  Workflow,
  X,
} from "lucide-react";
import BrandLogo from "./BrandLogo";

const NAV_GROUPS = [
  {
    label: "Operations",
    items: [
      { name: "Overview", to: "/", icon: LayoutDashboard },
      { name: "Orders", to: "/orders", icon: ShoppingCart },
      { name: "Products & Inventory", to: "/products", icon: Boxes },
      { name: "Customers", to: "/customers", icon: Users },
    ],
  },
  {
    label: "Monitoring & Insights",
    items: [
      { name: "Workflow Monitor", to: "/workflow", icon: Workflow },
      { name: "Analytics & Reports", to: "/analytics", icon: ChartNoAxesCombined },
      { name: "Notifications", to: "/notifications", icon: Bell, badgeKey: "unread" },
      { name: "Activity Log", to: "/activity", icon: Activity },
    ],
  },
  {
    label: "Account",
    items: [
      { name: "Settings", to: "/settings", icon: Settings },
      { name: "My Profile", to: "/profile", icon: User },
    ],
  },
];

function getInitials(name, email) {
  const source = (name || email || "OF").trim();
  const parts = source.split(/\s+/);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export default function Sidebar({
  mobileMenuOpen,
  onCloseMobile,
  unreadNotifications = 0,
  user = null,
}) {
  return (
    <>
      <div
        className={`of-sidebar-backdrop ${mobileMenuOpen ? "open" : ""}`}
        onClick={onCloseMobile}
        aria-hidden="true"
      />
      <aside className={`of-sidebar ${mobileMenuOpen ? "open" : ""}`}>
        <div className="of-sidebar-header">
          <BrandLogo theme="dark" size={34} />
          <button
            type="button"
            className="of-sidebar-close"
            onClick={onCloseMobile}
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>

        <div className="of-nav-groups">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <span className="of-nav-group-label">{group.label}</span>
              <nav className="of-nav-list" aria-label={group.label}>
                {group.items.map(({ name, to, icon: NavIcon, badgeKey }) => (
                  <NavLink
                    key={to}
                    to={to}
                    end={to === "/"}
                    className={({ isActive }) => `of-nav-item ${isActive ? "active" : ""}`}
                    onClick={onCloseMobile}
                  >
                    <span className="of-nav-item-main">
                      <NavIcon size={18} strokeWidth={1.75} />
                      <span>{name}</span>
                    </span>
                    {badgeKey === "unread" && unreadNotifications > 0 && (
                      <span className="of-nav-badge">{unreadNotifications}</span>
                    )}
                  </NavLink>
                ))}
              </nav>
            </div>
          ))}
        </div>

        <div className="of-sidebar-footer">
          <div className="of-user-chip">
            <div className="of-avatar">{getInitials(user?.name, user?.email)}</div>
            <div className="of-user-meta">
              <strong>{user?.name || "OrderFlow Operator"}</strong>
              <span>{user?.email || "Local Workspace"}</span>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
}
