export default function StatCard({ title, value, change, icon: StatIcon }) {
  return (
    <div className="stat-card">
      <div className="stat-top">
        <span>{title}</span>
        <div className="stat-icon">
          <StatIcon size={19} />
        </div>
      </div>
      <strong className="stat-value">{value}</strong>
      <span className="stat-caption">{change}</span>
    </div>
  );
}
