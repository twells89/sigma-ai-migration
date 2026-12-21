import React from "react";
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, Tooltip } from "recharts";

const revenueByRegion = [
  { region: "West", revenue: 1240000, orders: 3120 },
  { region: "East", revenue: 980000, orders: 2610 },
  { region: "Central", revenue: 760000, orders: 1980 },
  { region: "South", revenue: 540000, orders: 1440 },
];

const monthly = [
  { month: "2026-07", revenue: 610000 },
  { month: "2026-08", revenue: 655000 },
  { month: "2026-09", revenue: 702000 },
  { month: "2026-10", revenue: 688000 },
  { month: "2026-11", revenue: 731000 },
];

export default function RevenueDashboard() {
  return (
    <div className="grid">
      <h1>Q4 Revenue</h1>
      <BarChart width={500} height={300} data={revenueByRegion}>
        <XAxis dataKey="region" /><YAxis /><Tooltip /><Bar dataKey="revenue" />
      </BarChart>
      <LineChart width={500} height={300} data={monthly}>
        <XAxis dataKey="month" /><YAxis /><Line dataKey="revenue" />
      </LineChart>
    </div>
  );
}
