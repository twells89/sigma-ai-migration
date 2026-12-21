import React from "react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";

// Pulled from the Plugs hands-on-lab data on 2026-12-09 (all-time totals)
const regionSales = [
  { region: "West", revenue: 731529620.61, profit: 152118670.55, orders: 180505 },
  { region: "South", revenue: 609874886.44, profit: 120023255.43, orders: 150525 },
  { region: "Southwest", revenue: 558105321.95, profit: 96908200.44, orders: 101468 },
  { region: "East", revenue: 481799526.75, profit: 100755819.91, orders: 127787 },
  { region: "Midwest", revenue: 257090694.23, profit: 45742178.56, orders: 157462 },
];

const topBrands = [
  { brand: "Samsung", revenue: 468410461.78 },
  { brand: "Apple", revenue: 258512132.31 },
  { brand: "Percussion", revenue: 140700199.48 },
  { brand: "LG", revenue: 140606573.21 },
  { brand: "Sony", revenue: 135612890.72 },
];

const fmt = (v) => "$" + (v / 1e6).toFixed(1) + "M";

export default function PlugsRegionDashboard() {
  return (
    <div style={{ fontFamily: "system-ui", padding: 24 }}>
      <h1>Plugs Electronics — Sales by Region</h1>
      <h2>Revenue and profit by region</h2>
      <BarChart width={640} height={320} data={regionSales}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="region" />
        <YAxis tickFormatter={fmt} />
        <Tooltip formatter={fmt} />
        <Bar dataKey="revenue" fill="#2a78d6" />
        <Bar dataKey="profit" fill="#9ec5f0" />
      </BarChart>
      <h2>Top 5 brands by revenue</h2>
      <BarChart width={640} height={280} data={topBrands} layout="vertical">
        <XAxis type="number" tickFormatter={fmt} />
        <YAxis type="category" dataKey="brand" />
        <Bar dataKey="revenue" fill="#2a78d6" />
      </BarChart>
    </div>
  );
}
