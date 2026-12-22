import React from "react";

// KPI tiles only: no chart library at all.
const kpis = [
  { label: "Revenue", value: 2638400000, delta: 0.042 },
  { label: "Profit", value: 515550000, delta: 0.018 },
  { label: "Orders", value: 718000, delta: -0.007 },
  { label: "Avg order value", value: 3674.51, delta: 0.011 },
];

export default function Tiles() {
  return (
    <div className="tiles">
      {kpis.map((k) => (
        <div key={k.label} className="tile">
          <span>{k.label}</span><b>{k.value.toLocaleString()}</b>
        </div>
      ))}
    </div>
  );
}
