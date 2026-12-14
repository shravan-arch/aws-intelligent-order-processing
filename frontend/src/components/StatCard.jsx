export default function StatCard({ title, value, change, icon: StatIcon }) {
  return (
    <div className="of-kpi-card">
      <div className="of-kpi-top">
        <span>{title}</span>
        <div className="of-kpi-icon">
          <StatIcon size={18} strokeWidth={1.75} />
        </div>
      </div>
      <strong className="of-kpi-value">{value}</strong>
      <span className="of-kpi-caption">{change}</span>
    </div>
  );
}
