import React from "react";
import { ComposedChart, Bar, Line, XAxis, YAxis } from "recharts";

const regionMargins = [
  { region: "West", revenue: "$731,529,620.61", margin: "20.8%" },
  { region: "South", revenue: "$609,874,886.44", margin: "19.7%" },
  { region: "Southwest", revenue: "$558,105,321.95", margin: "17.4%" },
  { region: "East", revenue: "$481,799,526.75", margin: "20.9%" },
  { region: "Midwest", revenue: "$257,090,694.23", margin: "17.8%" },
];

export default function Formatted() {
  return (
    <ComposedChart width={640} height={320} data={regionMargins}>
      <XAxis dataKey="region" /><YAxis />
      <Bar dataKey="revenue" /><Line dataKey="margin" />
    </ComposedChart>
  );
}
