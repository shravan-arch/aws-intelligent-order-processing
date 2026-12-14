export default function BrandLogo({
  theme = "dark",
  size = 36,
  showSubtitle = true,
  subtitle = "INTELLIGENT ORDER PLATFORM",
}) {
  const isDark = theme === "dark";
  const wordmarkColor = isDark ? "#FFFFFF" : "#171717";
  const subtitleColor = isDark ? "#A3A3A3" : "#737373";
  const strokeColor = isDark ? "#FFFFFF" : "#171717";

  return (
    <div className="of-brand">
      <div
        className="of-brand-mark"
        style={{ width: size, height: size }}
        aria-hidden="true"
      >
        <svg viewBox="0 0 64 64" fill="none" width={size} height={size}>
          <rect
            width="64"
            height="64"
            rx="14"
            fill={isDark ? "#1E1E1E" : "#111111"}
            stroke={isDark ? "#2E2E2E" : "#111111"}
            strokeWidth="2"
          />
          <path
            d="M18 22L32 14L46 22V38L32 46L18 38V22Z"
            stroke={isDark ? strokeColor : "#FFFFFF"}
            strokeWidth="3.2"
            strokeLinejoin="round"
          />
          <path
            d="M18 22L32 30L46 22"
            stroke={isDark ? strokeColor : "#FFFFFF"}
            strokeWidth="3.2"
            strokeLinejoin="round"
          />
          <path
            d="M32 30V46"
            stroke="#F97316"
            strokeWidth="3.5"
            strokeLinecap="round"
          />
          <circle cx="32" cy="30" r="4.2" fill="#F97316" />
        </svg>
      </div>
      <div className="of-brand-text">
        <strong style={{ color: wordmarkColor }}>OrderFlow</strong>
        {showSubtitle && <span style={{ color: subtitleColor }}>{subtitle}</span>}
      </div>
    </div>
  );
}
