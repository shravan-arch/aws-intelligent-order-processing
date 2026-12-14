import {
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { EmptyStateIllustration } from "./VisualAssets";

export default function OrdersChart({
  data = [],
  dataKey = "orders",
  valueLabel = "Orders",
  emptyTitle = "No timestamped order history available yet.",
  emptySubtitle = "Create an order to populate real-time activity metrics.",
}) {
  if (!Array.isArray(data) || data.length === 0) {
    return (
      <div className="of-chart-empty">
        <EmptyStateIllustration variant="chart" />
        <strong>{emptyTitle}</strong>
        <span>{emptySubtitle}</span>
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
        <defs>
          <linearGradient id="orderFlowOrangeGradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#F97316" stopOpacity={0.28} />
            <stop offset="95%" stopColor="#F97316" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#E5E5E5" strokeDasharray="4 4" vertical={false} />
        <XAxis
          dataKey="day"
          axisLine={false}
          tickLine={false}
          tick={{ fill: "#737373", fontSize: 12 }}
        />
        <YAxis
          allowDecimals={dataKey === "revenue"}
          axisLine={false}
          tickLine={false}
          tick={{ fill: "#737373", fontSize: 12 }}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "#111111",
            borderColor: "#262626",
            borderRadius: "8px",
            color: "#FFFFFF",
            fontSize: "12px",
          }}
          formatter={(value) =>
            dataKey === "revenue"
              ? [`₹${Number(value).toLocaleString("en-IN")}`, valueLabel]
              : [value, valueLabel]
          }
        />
        <Area
          type="monotone"
          dataKey={dataKey}
          stroke="#F97316"
          strokeWidth={2.5}
          fill="url(#orderFlowOrangeGradient)"
          activeDot={{ r: 5, fill: "#F97316", stroke: "#FFFFFF", strokeWidth: 2 }}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
