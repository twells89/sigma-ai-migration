import React from "react";
import { ScatterChart, Scatter, XAxis, YAxis, Tooltip } from "recharts";

const brandPoints = [
  { brand: "Samsung", price: 612.4, margin: 0.21 },
  { brand: "Apple", price: 905.1, margin: 0.26 },
  { brand: "LG", price: 540.75, margin: 0.18 },
  { brand: "Sony", price: 702.3, margin: 0.23 },
  { brand: "Percussion", price: 131.9, margin: 0.31 },
];

export default function PriceScatter() {
  return (
    <ScatterChart width={500} height={320}>
      <XAxis type="number" dataKey="price" name="Avg price" />
      <YAxis type="number" dataKey="margin" name="Margin" />
      <Tooltip />
      <Scatter data={brandPoints} fill="#2a78d6" />
    </ScatterChart>
  );
}
