import { useState } from "react";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  CreditCard,
  GitBranch,
  Layers,
  Package,
  RotateCcw,
  ShieldCheck,
  Users,
} from "lucide-react";

/**
 * Interactive SaaS Hero Visual depicting OrderFlow's live ecosystem:
 * Order Ingestion -> Step Functions Saga -> Atomic Inventory -> Payment Simulation.
 * Blends local 3D artwork (if available, with clean fallback) and crisp SVG telemetry UI.
 */
export function HeroEcosystemVisual() {
  const [heroImgFailed, setHeroImgFailed] = useState(false);

  return (
    <div className="of-hero-visual" aria-label="OrderFlow intelligent order processing ecosystem">
      <div className="of-hero-glow" aria-hidden="true" />

      <div className="of-hero-frame">
        <div className="of-hero-frame-bar">
          <div className="of-hero-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <span className="of-hero-frame-title">OrderFlow · Saga Control Plane</span>
          <span className="of-hero-live-pill">
            <span className="of-pulse-dot" /> Orchestrated
          </span>
        </div>

        <div className="of-hero-frame-body">
          {!heroImgFailed && (
            <div className="of-hero-art-wrap">
              <img
                src="/illustrations/hero-ecosystem.jpg"
                alt="Isometric OrderFlow cloud order processing architecture"
                className="of-hero-art-img"
                onError={() => setHeroImgFailed(true)}
              />
            </div>
          )}

          {/* Crisp Vector Pipeline Layer (always crisp, acts as primary ecosystem graphic on fallback) */}
          <svg
            viewBox="0 0 560 215"
            className="of-hero-svg-pipeline"
            role="img"
            aria-label="Step Functions Saga validation, inventory reservation, payment simulation, and rollback pipeline"
          >
            <defs>
              <linearGradient id="ofPipeOrange" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#F97316" stopOpacity="0.25" />
                <stop offset="50%" stopColor="#F97316" stopOpacity="1" />
                <stop offset="100%" stopColor="#16A34A" stopOpacity="0.85" />
              </linearGradient>
              <pattern id="ofHeroGrid" width="24" height="24" patternUnits="userSpaceOnUse">
                <path
                  d="M 24 0 L 0 0 0 24"
                  fill="none"
                  stroke="#262626"
                  strokeWidth="0.7"
                />
              </pattern>
            </defs>

            <rect width="560" height="215" rx="12" fill="#141414" />
            <rect width="560" height="215" rx="12" fill="url(#ofHeroGrid)" opacity="0.75" />

            {/* Forward Saga Paths */}
            <path
              d="M116 74 H178 M274 74 H336 M432 74 H466"
              stroke="#2E2E2E"
              strokeWidth="2.5"
              strokeLinecap="round"
            />
            <path
              d="M116 74 H466"
              stroke="url(#ofPipeOrange)"
              strokeWidth="2"
              strokeDasharray="6 6"
              className="of-svg-flow-line"
            />

            {/* Compensation Branch */}
            <path
              d="M384 106 V148 C384 156 378 162 370 162 H242 C234 162 228 156 228 148 V112"
              fill="none"
              stroke="#DC2626"
              strokeWidth="1.6"
              strokeDasharray="4 4"
              opacity="0.8"
            />
            <polygon points="228,107 223,116 233,116" fill="#DC2626" opacity="0.85" />

            {/* Step 1: Validate & Create */}
            <g transform="translate(20, 40)">
              <rect width="98" height="68" rx="10" fill="#1C1C1C" stroke="#2E2E2E" />
              <rect x="12" y="12" width="22" height="22" rx="6" fill="#2A180D" stroke="#F97316" strokeWidth="0.8" />
              <path d="M18 23 L22 27 L29 19" stroke="#F97316" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
              <text x="12" y="49" fill="#FFFFFF" fontSize="11" fontWeight="600" fontFamily="Inter, sans-serif">
                Validate
              </text>
              <text x="12" y="61" fill="#A3A3A3" fontSize="9.5" fontFamily="Inter, sans-serif">
                Schema & INR
              </text>
            </g>

            {/* Step 2: Atomic Reserve */}
            <g transform="translate(178, 40)">
              <rect width="98" height="68" rx="10" fill="#1C1C1C" stroke="#F97316" strokeWidth="1.1" />
              <rect x="12" y="12" width="22" height="22" rx="6" fill="#F97316" />
              <rect x="18" y="18" width="10" height="10" rx="2" fill="#FFFFFF" />
              <text x="12" y="49" fill="#FFFFFF" fontSize="11" fontWeight="600" fontFamily="Inter, sans-serif">
                Reserve
              </text>
              <text x="12" y="61" fill="#A3A3A3" fontSize="9.5" fontFamily="Inter, sans-serif">
                Atomic Lock
              </text>
            </g>

            {/* Step 3: Process Payment */}
            <g transform="translate(336, 40)">
              <rect width="98" height="68" rx="10" fill="#1C1C1C" stroke="#2E2E2E" />
              <rect x="12" y="12" width="22" height="22" rx="6" fill="#262626" />
              <rect x="17" y="19" width="12" height="8" rx="1.5" stroke="#F97316" strokeWidth="1.5" fill="none" />
              <text x="12" y="49" fill="#FFFFFF" fontSize="11" fontWeight="600" fontFamily="Inter, sans-serif">
                Payment
              </text>
              <text x="12" y="61" fill="#A3A3A3" fontSize="9.5" fontFamily="Inter, sans-serif">
                Idempotent TXN
              </text>
            </g>

            {/* Step 4: Completed Outcome */}
            <g transform="translate(466, 46)">
              <rect width="74" height="56" rx="10" fill="#0F2617" stroke="#16A34A" strokeWidth="1" />
              <circle cx="37" cy="21" r="8" fill="#16A34A" />
              <path d="M33 21 L36 24 L42 18" stroke="#FFFFFF" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
              <text x="37" y="44" textAnchor="middle" fill="#FFFFFF" fontSize="10" fontWeight="600" fontFamily="Inter, sans-serif">
                Completed
              </text>
            </g>

            {/* Rollback Tag */}
            <g transform="translate(238, 174)">
              <rect width="136" height="26" rx="13" fill="#2A1212" stroke="#DC2626" strokeWidth="0.9" />
              <text x="68" y="17" textAnchor="middle" fill="#FECACA" fontSize="10" fontWeight="600" fontFamily="Inter, sans-serif">
                Compensation Rollback
              </text>
            </g>
          </svg>
        </div>
      </div>

      {/* Subtle Floating SaaS Metric Cards */}
      <div className="of-hero-float of-hero-float-top">
        <div className="of-hero-float-icon">
          <Package size={15} />
        </div>
        <div>
          <strong>Atomic Stock Guard</strong>
          <span>Zero oversell conditional writes</span>
        </div>
      </div>

      <div className="of-hero-float of-hero-float-bottom">
        <div className="of-hero-float-icon success">
          <ShieldCheck size={15} />
        </div>
        <div>
          <strong>Idempotent Safeguard</strong>
          <span>SHA-256 request verification</span>
        </div>
      </div>
    </div>
  );
}

/**
 * Clean product feature mini-illustrations grounded strictly in actual OrderFlow capabilities.
 */
export function FeatureIllustration({ variant }) {
  switch (variant) {
    case "orders":
      return (
        <div className="of-feature-visual" aria-hidden="true">
          <div className="of-fv-row">
            <span className="of-fv-mono">ORD-84219</span>
            <span className="of-badge completed">Completed</span>
          </div>
          <div className="of-fv-row muted">
            <span>2x Keyboard · INR</span>
            <strong>₹7,000</strong>
          </div>
          <div className="of-fv-progress">
            <div className="of-fv-bar" style={{ width: "100%", background: "#16A34A" }} />
          </div>
        </div>
      );
    case "inventory":
      return (
        <div className="of-feature-visual" aria-hidden="true">
          <div className="of-fv-row">
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <Package size={14} color="#F97316" /> Monitor · 4K IPS
            </span>
            <span className="of-badge processing">Low Stock</span>
          </div>
          <div className="of-fv-row muted">
            <span>Available: 3</span>
            <span>Reserved: 2</span>
          </div>
          <div className="of-fv-progress">
            <div className="of-fv-bar" style={{ width: "42%", background: "#D97706" }} />
          </div>
        </div>
      );
    case "workflow":
      return (
        <div className="of-feature-visual" aria-hidden="true">
          <div className="of-fv-steps">
            <span className="done"><CheckCircle2 size={12} /> Validated</span>
            <span className="active"><GitBranch size={12} /> Reserved</span>
            <span><RotateCcw size={12} /> Rollback Ready</span>
          </div>
        </div>
      );
    case "customers":
      return (
        <div className="of-feature-visual" aria-hidden="true">
          <div className="of-fv-row">
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <Users size={14} color="#F97316" /> Acme Enterprise
            </span>
            <strong>14 Orders</strong>
          </div>
          <div className="of-fv-row muted">
            <span>CUST-101 · Isolated Scope</span>
            <strong>₹1,84,000</strong>
          </div>
        </div>
      );
    case "analytics":
      return (
        <div className="of-feature-visual" aria-hidden="true">
          <div className="of-fv-bars">
            <span style={{ height: "38%" }} />
            <span style={{ height: "62%" }} />
            <span style={{ height: "54%" }} />
            <span style={{ height: "86%", background: "#F97316" }} />
            <span style={{ height: "100%", background: "#F97316" }} />
          </div>
          <div className="of-fv-row muted" style={{ marginTop: 6 }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <BarChart3 size={13} color="#F97316" /> Settled INR & CSV
            </span>
            <span>Real Totals</span>
          </div>
        </div>
      );
    default:
      return (
        <div className="of-feature-visual" aria-hidden="true">
          <div className="of-fv-row">
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <Activity size={14} color="#F97316" /> LOW_STOCK · P201
            </span>
            <span className="of-badge warning">Alert</span>
          </div>
          <div className="of-fv-row muted">
            <span>Activity Audit Recorded</span>
            <span>Unread Sync</span>
          </div>
        </div>
      );
  }
}

/**
 * Refined SVG Empty-State Illustration matched strictly to the matte black & orange palette.
 */
export function EmptyStateIllustration({ variant = "orders" }) {
  const iconMap = {
    orders: Package,
    chart: BarChart3,
    inventory: Layers,
    customers: Users,
    workflow: GitBranch,
    payment: CreditCard,
  };
  const IconComp = iconMap[variant] || Package;

  return (
    <div className="of-empty-illustration" aria-hidden="true">
      <svg viewBox="0 0 120 76" className="of-empty-svg">
        <rect x="10" y="10" width="100" height="56" rx="10" fill="#FAFAFA" stroke="#E5E5E5" />
        <path d="M22 46 L42 32 L62 40 L92 22" stroke="#E5E5E5" strokeWidth="2.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="92" cy="22" r="4" fill="#F97316" />
        <rect x="22" y="52" width="44" height="4" rx="2" fill="#E5E5E5" />
      </svg>
      <div className="of-empty-badge-icon">
        <IconComp size={15} />
      </div>
    </div>
  );
}

/**
 * Full Step Functions Saga visual architecture block for the landing page.
 */
export function SagaArchitectureDiagram() {
  const forwardSteps = [
    { num: "01", title: "Order Validation", sub: "Canonical JSON schema & INR catalog pricing" },
    { num: "02", title: "Order Persistence", sub: "SHA-256 request hash + PROCESSING record" },
    { num: "03", title: "Inventory Reservation", sub: "Atomic conditional stock lock per SKU" },
    { num: "04", title: "Payment Processing", sub: "Idempotent payment simulation & TXN ID" },
    { num: "05", title: "Order Completion", sub: "Final COMPLETED state & activity audit" },
  ];

  return (
    <div className="of-saga-diagram" aria-label="Step Functions Saga workflow diagram">
      <div className="of-saga-track">
        {forwardSteps.map((step, index) => (
          <div className="of-saga-node-wrap" key={step.num}>
            <div className={`of-saga-node ${index === 2 ? "highlighted" : ""}`}>
              <div className="of-saga-node-top">
                <span className="of-saga-step-tag">STEP {step.num}</span>
                <span className="of-saga-dot" aria-hidden="true" />
              </div>
              <strong>{step.title}</strong>
              <p>{step.sub}</p>
            </div>
            {index < forwardSteps.length - 1 && (
              <div className="of-saga-connector" aria-hidden="true">
                <span className="of-saga-connector-pulse" />
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="of-saga-compensation-strip">
        <div className="of-saga-comp-badge">
          <RotateCcw size={14} /> Automatic Compensation Path
        </div>
        <span>
          If payment authorization fails or retries exhaust, <strong>ReleaseInventory</strong>{" "}
          compensates reserved stock once and updates the order to{" "}
          <code>PAYMENT_REJECTED</code>.
        </span>
      </div>
    </div>
  );
}

/**
 * Compact 4-stage visual micro-indicator for dashboard workflow execution rows.
 */
export function WorkflowStageIndicator({ status }) {
  const s = String(status || "").toUpperCase();
  const stages = ["Validate", "Reserve", "Payment", "Complete"];

  let activeStates = ["done", "pending", "pending", "pending"];
  if (s === "COMPLETED" || s === "SUCCEEDED") {
    activeStates = ["done", "done", "done", "done"];
  } else if (s === "OUT_OF_STOCK" || s === "REJECTED") {
    activeStates = ["done", "failed", "idle", "idle"];
  } else if (s === "PAYMENT_REJECTED" || s === "FAILED") {
    activeStates = ["done", "rollback", "failed", "idle"];
  } else if (s === "PROCESSING" || s === "PENDING" || s === "RUNNING" || s === "VALIDATED") {
    activeStates = ["done", "done", "running", "pending"];
  }

  return (
    <div className="of-stage-dots" title={stages.join(" → ")}>
      {stages.map((label, idx) => (
        <span
          key={label}
          className={`of-stage-dot ${activeStates[idx]}`}
          title={`${label}: ${activeStates[idx]}`}
        />
      ))}
    </div>
  );
}

/**
 * Auth split-screen dark artwork featuring geometric grids, Step Functions pipeline preview,
 * and OrderFlow platform highlights.
 */
export function AuthShowcaseVisual() {
  return (
    <div className="of-auth-visual-panel">
      <div className="of-auth-visual-grid" aria-hidden="true" />
      <div className="of-auth-visual-glow" aria-hidden="true" />

      <div className="of-auth-visual-inner">
        <div className="of-auth-kicker">
          <span className="of-pulse-dot" /> Intelligent Order Processing Platform
        </div>
        <h2>Reliable order fulfillment backed by Saga orchestration.</h2>
        <p>
          Manage product inventory, atomic stock reservations, simulated INR payment workflows,
          customer ledgers, and operational notifications from one unified workspace.
        </p>

        <div className="of-auth-preview-card">
          <div className="of-auth-preview-head">
            <span>Step Functions Saga Pipeline</span>
            <span className="of-badge completed">Atomic</span>
          </div>
          <div className="of-auth-step-list">
            <div className="of-auth-step">
              <span className="of-auth-step-num">1</span>
              <div>
                <strong>Validate & Price</strong>
                <span>Canonical schema + backend catalog totalAmount</span>
              </div>
            </div>
            <div className="of-auth-step">
              <span className="of-auth-step-num">2</span>
              <div>
                <strong>Reserve & Pay</strong>
                <span>Conditional stock lock + idempotent payment simulation</span>
              </div>
            </div>
            <div className="of-auth-step">
              <span className="of-auth-step-num rollback">3</span>
              <div>
                <strong>Automatic Compensation</strong>
                <span>Releases reserved stock on payment rejection</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * Refined loading skeleton blocks respecting prefers-reduced-motion.
 */
export function SkeletonLines({ rows = 3 }) {
  return (
    <div className="of-skeleton-stack" aria-hidden="true">
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="of-skeleton-line"
          style={{ width: idx === rows - 1 ? "68%" : "100%" }}
        />
      ))}
    </div>
  );
}
