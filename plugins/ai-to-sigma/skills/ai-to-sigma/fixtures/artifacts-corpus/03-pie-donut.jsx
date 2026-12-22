import React from "react";
import { PieChart, Pie, Cell, Tooltip } from "recharts";

const brandShare = [
  { brand: "Samsung", revenue: 468410461.78 },
  { brand: "Apple", revenue: 258512132.31 },
  { brand: "LG", revenue: 140606573.21 },
  { brand: "Sony", revenue: 135612890.72 },
];

const familyShare = [
  { family: "Mobile", orders: 210400 },
  { family: "Video", orders: 198200 },
  { family: "Audio", orders: 109150 },
];

export default function Share() {
  return (
    <div>
      <PieChart width={400} height={300}>
        <Pie data={brandShare} dataKey="revenue" nameKey="brand" outerRadius={110}>
          {brandShare.map((b, i) => <Cell key={i} />)}
        </Pie>
        <Tooltip />
      </PieChart>
      <PieChart width={400} height={300}>
        <Pie data={familyShare} dataKey="orders" nameKey="family" innerRadius={60} outerRadius={110} />
      </PieChart>
    </div>
  );
}
