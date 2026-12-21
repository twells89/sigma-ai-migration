import React from "react";
import { BarChart, Bar, XAxis, YAxis, Tooltip } from "recharts";

const brandEconomics = [
  { brand: "Samsung", revenue: 468410461.78, cost: 371200000 },
  { brand: "Apple", revenue: 258512132.31, cost: 190300000 },
  { brand: "Percussion", revenue: 140700199.48, cost: 98100000 },
  { brand: "LG", revenue: 140606573.21, cost: 113900000 },
  { brand: "Sony", revenue: 135612890.72, cost: 104800000 },
  { brand: "Bose", revenue: 61240000.5, cost: 40100000 },
  { brand: "JBL", revenue: 44300500.25, cost: 30200000 },
];

const withMargin = brandEconomics.map((b) => ({ ...b, margin: (b.revenue - b.cost) / b.revenue }));
const topFive = withMargin.slice().sort((a, b) => b.revenue - a.revenue).slice(0, 5);

export default function TopN() {
  return (
    <div>
      <h2>Top 5 brands by revenue</h2>
      <BarChart width={600} height={300} data={topFive} layout="vertical">
        <XAxis type="number" /><YAxis type="category" dataKey="brand" />
        <Bar dataKey="revenue" /><Tooltip />
      </BarChart>
    </div>
  );
}
