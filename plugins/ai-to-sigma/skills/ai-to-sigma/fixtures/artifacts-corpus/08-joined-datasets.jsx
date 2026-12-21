import React, { useMemo } from "react";
import { BarChart, Bar, XAxis, YAxis } from "recharts";

const revenueByBrand = [
  { brand: "Samsung", revenue: 468410461.78 },
  { brand: "Apple", revenue: 258512132.31 },
  { brand: "LG", revenue: 140606573.21 },
  { brand: "Sony", revenue: 135612890.72 },
];

const unitsByBrand = [
  { brand: "Samsung", units: 612300 },
  { brand: "Apple", units: 281450 },
  { brand: "LG", units: 262110 },
  { brand: "Sony", units: 190540 },
];

export default function Joined() {
  const joined = useMemo(
    () => revenueByBrand.map((r) => ({ ...r, ...unitsByBrand.find((u) => u.brand === r.brand) })),
    []
  );
  return (
    <BarChart width={600} height={300} data={joined}>
      <XAxis dataKey="brand" /><YAxis />
      <Bar dataKey="revenue" /><Bar dataKey="units" />
    </BarChart>
  );
}
