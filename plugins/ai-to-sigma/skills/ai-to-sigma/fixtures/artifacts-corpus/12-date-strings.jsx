import React from "react";
import { AreaChart, Area, XAxis, YAxis } from "recharts";

// Three different date shapes in three datasets
const dailyOrders = [
  { day: "2026-03-01", orders: 1840 },
  { day: "2026-03-02", orders: 1722 },
  { day: "2026-03-03", orders: 1905 },
  { day: "2026-03-04", orders: 1688 },
];
const usDates = [
  { date: "03/01/2026", revenue: 6120400.5 },
  { date: "03/02/2026", revenue: 5801250 },
  { date: "03/03/2026", revenue: 6433900.75 },
];
const timestamps = [
  { ts: "2026-03-01T00:00:00Z", revenue: 6120400.5 },
  { ts: "2026-03-02T00:00:00Z", revenue: 5801250 },
  { ts: "2026-03-03T00:00:00Z", revenue: 6433900.75 },
];

export default function Dates() {
  return (
    <AreaChart width={600} height={300} data={dailyOrders}>
      <XAxis dataKey="day" /><YAxis /><Area dataKey="orders" />
    </AreaChart>
  );
}
