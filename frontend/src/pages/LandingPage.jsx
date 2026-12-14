import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Bell,
  CheckCircle2,
  GitBranch,
  Layers,
  Menu,
  Package,
  ShieldCheck,
  ShoppingCart,
  Users,
  X,
} from "lucide-react";
import BrandLogo from "../components/BrandLogo";
import {
  FeatureIllustration,
  HeroEcosystemVisual,
  SagaArchitectureDiagram,
} from "../components/VisualAssets";

const PLATFORM_CAPABILITIES = [
  {
    id: "orders",
    title: "Intelligent Order Management",
    icon: ShoppingCart,
    description:
      "Create validated orders with idempotency protection, track live status transitions, and inspect full order history.",
    bullets: [
      "Order creation & canonical INR pricing",
      "Status monitoring & pagination filters",
      "Detailed line-item & timeline history",
    ],
  },
  {
    id: "inventory",
    title: "Smart Inventory Management",
    icon: Package,
    description:
      "Maintain authoritative SKU catalogs with conditional stock locks, manual adjustments, and threshold alerts.",
    bullets: [
      "Real-time available & reserved stock",
      "Audited stock adjustment movements",
      "Automatic low-stock & depletion alerts",
    ],
  },
  {
    id: "workflow",
    title: "Automated Workflow Processing",
    icon: GitBranch,
    description:
      "Orchestrate multi-step order fulfillment via AWS Step Functions ASL definitions and safe compensation rollback.",
    bullets: [
      "Schema validation & inventory reservation",
      "Idempotent payment simulation processing",
      "One-time stock release on payment failure",
    ],
  },
  {
    id: "customers",
    title: "Customer Management",
    icon: Users,
    description:
      "Organize owner-isolated customer profiles linked directly to order counts, spending summaries, and order logs.",
    bullets: [
      "Create, search & update customer records",
      "Aggregated total orders & INR spend",
      "Complete customer order drill-down",
    ],
  },
  {
    id: "analytics",
    title: "Analytics and Reports",
    icon: BarChart3,
    description:
      "Derive real statistics from persisted orders with revenue charts, product rankings, and instant CSV downloads.",
    bullets: [
      "Settled revenue & completion rate KPIs",
      "Interactive volume & revenue area charts",
      "Filterable one-click CSV report export",
    ],
  },
  {
    id: "monitoring",
    title: "Monitoring and Notifications",
    icon: Bell,
    description:
      "Stay ahead of operational issues with persisted alerts, step-by-step execution inspection, and an audit log.",
    bullets: [
      "Workflow runner & compensation status",
      "Filterable workspace activity log",
      "Unread alerts linked directly to records",
    ],
  },
];

export default function LandingPage({ isAuthenticated = false }) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <div className="of-landing-root">
      {/* Subtle Background Pattern */}
      <div className="of-landing-bg-grid" aria-hidden="true" />

      {/* Public Navigation Bar */}
      <header className="of-landing-nav-wrap">
        <nav className="of-landing-nav" aria-label="Primary landing navigation">
          <Link to="/" className="of-landing-brand-link" aria-label="OrderFlow Home">
            <BrandLogo theme="light" size={34} />
          </Link>

          <div className="of-landing-links">
            <a href="#features">Capabilities</a>
            <a href="#workflow">Saga Workflow</a>
            <a href="#preview">Workspace Preview</a>
          </div>

          <div className="of-landing-nav-actions">
            {isAuthenticated ? (
              <Link to="/" className="of-btn-primary">
                Open Workspace <ArrowRight size={15} />
              </Link>
            ) : (
              <>
                <Link to="/login" className="of-btn-secondary">
                  Login
                </Link>
                <Link to="/register" className="of-btn-primary">
                  Get Started <ArrowRight size={15} />
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            className="of-landing-menu-btn"
            aria-label={mobileNavOpen ? "Close menu" : "Open menu"}
            onClick={() => setMobileNavOpen((prev) => !prev)}
          >
            {mobileNavOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </nav>

        {mobileNavOpen && (
          <div className="of-landing-mobile-drawer">
            <a href="#features" onClick={() => setMobileNavOpen(false)}>
              Capabilities
            </a>
            <a href="#workflow" onClick={() => setMobileNavOpen(false)}>
              Saga Workflow
            </a>
            <a href="#preview" onClick={() => setMobileNavOpen(false)}>
              Workspace Preview
            </a>
            <div className="of-landing-mobile-ctas">
              {isAuthenticated ? (
                <Link
                  to="/"
                  className="of-btn-primary"
                  onClick={() => setMobileNavOpen(false)}
                >
                  Open Workspace <ArrowRight size={15} />
                </Link>
              ) : (
                <>
                  <Link
                    to="/login"
                    className="of-btn-secondary"
                    onClick={() => setMobileNavOpen(false)}
                  >
                    Login
                  </Link>
                  <Link
                    to="/register"
                    className="of-btn-primary"
                    onClick={() => setMobileNavOpen(false)}
                  >
                    Get Started <ArrowRight size={15} />
                  </Link>
                </>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="of-landing-main">
        {/* Hero Section */}
        <section className="of-hero-section">
          <div className="of-hero-content of-animate-up">
            <div className="of-hero-eyebrow">
              <span className="of-pulse-dot" /> AWS Step Functions · Intelligent Order Operations
            </div>
            <h1 className="of-hero-title">
              Intelligent order processing built for <span>atomic reliability.</span>
            </h1>
            <p className="of-hero-subtitle">
              OrderFlow unifies canonical order validation, conditional inventory reservation,
              idempotent payment simulation, automated Saga compensation, customer records, and
              real-time analytics in one disciplined operations platform.
            </p>

            <div className="of-hero-cta-row">
              <Link
                to={isAuthenticated ? "/" : "/register"}
                className="of-btn-primary of-btn-lg"
              >
                {isAuthenticated ? "Go to Dashboard" : "Get Started"} <ArrowRight size={16} />
              </Link>
              {!isAuthenticated && (
                <Link to="/login" className="of-btn-secondary of-btn-lg">
                  Login
                </Link>
              )}
            </div>

            <div className="of-hero-trust-strip">
              <span>
                <CheckCircle2 size={15} color="#16A34A" /> Canonical INR Catalog Pricing
              </span>
              <span>
                <ShieldCheck size={15} color="#F97316" /> Idempotent Order Safeguards
              </span>
              <span>
                <Layers size={15} color="#171717" /> Local SQLite & AWS SAM Ready
              </span>
            </div>
          </div>

          <div className="of-hero-visual-col of-animate-up-delay">
            <HeroEcosystemVisual />
          </div>
        </section>

        {/* Platform Capabilities Showcase */}
        <section id="features" className="of-landing-section">
          <div className="of-section-heading">
            <span className="of-section-kicker">Platform Capabilities</span>
            <h2>Everything required to orchestrate reliable fulfillment</h2>
            <p>
              Six tightly integrated operational modules powered directly by OrderFlow&apos;s
              repository abstraction and backend Lambda handlers.
            </p>
          </div>

          <div className="of-feature-grid">
            {PLATFORM_CAPABILITIES.map((feature, idx) => {
              const Icon = feature.icon;
              return (
                <article
                  key={feature.id}
                  className="of-feature-card"
                  style={{ animationDelay: `${idx * 60}ms` }}
                >
                  <div className="of-feature-card-head">
                    <div className="of-kpi-icon">
                      <Icon size={18} strokeWidth={1.8} />
                    </div>
                    <h3>{feature.title}</h3>
                  </div>
                  <p className="of-feature-desc">{feature.description}</p>
                  <FeatureIllustration variant={feature.id} />
                  <ul className="of-feature-bullets">
                    {feature.bullets.map((bullet) => (
                      <li key={bullet}>
                        <CheckCircle2 size={14} />
                        <span>{bullet}</span>
                      </li>
                    ))}
                  </ul>
                </article>
              );
            })}
          </div>
        </section>

        {/* Step Functions Saga Architecture Section */}
        <section id="workflow" className="of-landing-section of-landing-band">
          <div className="of-section-heading">
            <span className="of-section-kicker">Saga Orchestration</span>
            <h2>Deterministic forward flow with automatic compensation</h2>
            <p>
              Every order executes through explicit state transitions — reserving inventory safely
              before simulated payment and rolling back stock once if payment fails.
            </p>
          </div>

          <SagaArchitectureDiagram />
        </section>

        {/* SaaS Product Preview Section */}
        <section id="preview" className="of-landing-section">
          <div className="of-preview-panel">
            <div className="of-preview-copy">
              <span className="of-section-kicker">Operator Workspace</span>
              <h2>Clear telemetry without fabricated numbers</h2>
              <p>
                Track persisted orders, revenue settled in INR, active Saga processing states, low
                stock alerts, and customer history inside an uncluttered matte-black and white
                interface.
              </p>
              <div className="of-preview-points">
                <div>
                  <strong>Live Workflow Polling</strong>
                  <span>Monitors non-terminal orders until completion or rollback</span>
                </div>
                <div>
                  <strong>Single-Click CSV Reporting</strong>
                  <span>Exports filtered order ledgers directly from persisted records</span>
                </div>
              </div>
              <div style={{ marginTop: 22 }}>
                <Link to={isAuthenticated ? "/" : "/register"} className="of-btn-primary">
                  {isAuthenticated ? "Launch Dashboard" : "Create Operator Account"}{" "}
                  <ArrowRight size={15} />
                </Link>
              </div>
            </div>

            <div className="of-preview-mock" aria-label="OrderFlow application interface preview">
              <div className="of-preview-mock-sidebar">
                <div className="of-preview-mock-logo">
                  <span className="of-preview-orange-sq" />
                  <span className="of-preview-line short light" />
                </div>
                <div className="of-preview-nav-item active" />
                <div className="of-preview-nav-item" />
                <div className="of-preview-nav-item" />
                <div className="of-preview-nav-item" />
                <div className="of-preview-nav-item" />
              </div>
              <div className="of-preview-mock-main">
                <div className="of-preview-mock-top">
                  <strong>Overview · Operations</strong>
                  <span className="of-badge completed">API Ready</span>
                </div>
                <div className="of-preview-kpis">
                  <div>
                    <span>Completed Orders</span>
                    <strong>Persisted</strong>
                  </div>
                  <div>
                    <span>Payment Guard</span>
                    <strong>Idempotent</strong>
                  </div>
                  <div>
                    <span>Stock Locks</span>
                    <strong>Atomic</strong>
                  </div>
                </div>
                <div className="of-preview-chart-card">
                  <div className="of-preview-chart-head">
                    <span>Fulfillment & Compensation Telemetry</span>
                    <Activity size={14} color="#F97316" />
                  </div>
                  <div className="of-preview-bars">
                    <span style={{ height: "44%" }} />
                    <span style={{ height: "68%" }} />
                    <span style={{ height: "52%" }} />
                    <span style={{ height: "80%" }} />
                    <span style={{ height: "94%", background: "#F97316" }} />
                    <span style={{ height: "72%" }} />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Bottom CTA */}
        <section className="of-landing-section">
          <div className="of-cta-banner">
            <div className="of-cta-glow" aria-hidden="true" />
            <div>
              <h2>Ready to operate OrderFlow locally?</h2>
              <p>
                Register an operator workspace to manage orders, inventory, customers, and Saga
                workflows backed by persistent storage.
              </p>
            </div>
            <div className="of-cta-banner-actions">
              <Link to={isAuthenticated ? "/" : "/register"} className="of-btn-primary of-btn-lg">
                Get Started <ArrowRight size={16} />
              </Link>
              {!isAuthenticated && (
                <Link to="/login" className="of-btn-dark-outline of-btn-lg">
                  Sign In
                </Link>
              )}
            </div>
          </div>
        </section>
      </main>

      <footer className="of-landing-footer">
        <div className="of-landing-footer-inner">
          <BrandLogo theme="light" size={28} />
          <span>OrderFlow — Intelligent Order Processing & Saga Orchestration Platform</span>
        </div>
      </footer>
    </div>
  );
}
