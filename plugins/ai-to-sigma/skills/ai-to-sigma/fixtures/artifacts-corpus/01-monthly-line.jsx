import React from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip } from "recharts";

// Offline placeholder values; see 01-monthly-line.sql
const monthlyRevenue = [
  { month: "2026-01", revenue: 48210000.5, profit: 9650000.25 },
  { month: "2026-02", revenue: 45120000.75, profit: 9010000 },
  { month: "2026-03", revenue: 51980000.1, profit: 10420000.4 },
  { month: "2026-04", revenue: 50340000, profit: 10090000.8 },
  { month: "2026-05", revenue: 53760000.9, profit: 10880000.2 },
  { month: "2026-06", revenue: 55090000.35, profit: 11240000.6 },
];

export default function MonthlyLine() {
  return (
    <LineChart width={640} height={320} data={monthlyRevenue}>
      <XAxis dataKey="month" /><YAxis /><Tooltip />
      <Line type="monotone" dataKey="revenue" stroke="#2a78d6" />
      <Line type="monotone" dataKey="profit" stroke="#9ec5f0" />
    </LineChart>
  );
}
