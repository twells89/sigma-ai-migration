import React, { useState } from "react";
import { BarChart, Bar, XAxis, YAxis } from "recharts";

export default function FilteredBrands() {
  const [region, setRegion] = useState("West");
  const [rows] = useState([
    { region: "West", brand: "Samsung", revenue: 190100000 },
    { region: "West", brand: "Apple", revenue: 98200000 },
    { region: "West", brand: "LG", revenue: 51400000 },
    { region: "East", brand: "Samsung", revenue: 120700000 },
    { region: "East", brand: "Apple", revenue: 64800000 },
    { region: "East", brand: "LG", revenue: 33900000 },
  ]);
  const filtered = rows.filter((r) => r.region === region);
  return (
    <div>
      <select value={region} onChange={(e) => setRegion(e.target.value)}>
        <option>West</option><option>East</option>
      </select>
      <BarChart width={500} height={300} data={filtered}>
        <XAxis dataKey="brand" /><YAxis /><Bar dataKey="revenue" />
      </BarChart>
    </div>
  );
}
