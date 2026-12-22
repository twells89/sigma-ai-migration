import React from "react";
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, Tooltip, PieChart, Pie } from "recharts";

const salesByRegion = [
  { region: "East", revenue: 1200, deals: 14 },
  { region: "West", revenue: 950, deals: 11 },
  { region: "North", revenue: 700, deals: 8 },
  { region: "South", revenue: 1100, deals: 13 },
];
const monthly = [
  { month: "Jan", revenue: 300 },
  { month: "Feb", revenue: 340 },
  { month: "Mar", revenue: 410 },
];

export default function SalesDashboard() {
  return (
    <div>
      <h1>Sales dashboard</h1>
      <BarChart width={500} height={300} data={salesByRegion}>
        <XAxis dataKey="region" /><YAxis /><Tooltip />
        <Bar dataKey="revenue" />
      </BarChart>
      <LineChart width={500} height={300} data={monthly}>
        <XAxis dataKey="month" /><YAxis /><Tooltip />
        <Line dataKey="revenue" />
      </LineChart>
    </div>
  );
}
