import {
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";

export default function OrdersChart({ data = [] }) {
  if (!Array.isArray(data) || data.length === 0) {
    return (
      <div className="chart-empty-state">
        <p>No timestamped order history available yet.</p>
        <span>Create an order to populate real-time activity metrics.</span>
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
        <defs>
          <linearGradient id="orderGradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#6366f1" stopOpacity={0.25} />
            <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#edf0f5" strokeDasharray="4 4" vertical={false} />
        <XAxis
          dataKey="day"
          axisLine={false}
          tickLine={false}
          tick={{ fill: "#9299a8", fontSize: 12 }}
        />
        <YAxis
          allowDecimals={false}
          axisLine={false}
          tickLine={false}
          tick={{ fill: "#9299a8", fontSize: 12 }}
        />
        <Tooltip />
        <Area
          type="monotone"
          dataKey="orders"
          stroke="#6366f1"
          strokeWidth={3}
          fill="url(#orderGradient)"
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
