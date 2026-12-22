import React from "react";
import { Line } from "react-chartjs-2";
import { Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement } from "chart.js";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement);

const usage = [
  { week: "W1", active: 120 },
  { week: "W2", active: 135 },
  { week: "W3", active: 150 },
];

export default function Usage() {
  const data = { labels: usage.map(u => u.week), datasets: [{ label: "Active", data: usage.map(u => u.active) }] };
  return <Line data={data} />;
}
