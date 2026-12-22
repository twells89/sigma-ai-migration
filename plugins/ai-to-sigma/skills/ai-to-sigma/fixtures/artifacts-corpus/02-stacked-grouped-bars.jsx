import React from "react";
import { BarChart, Bar, XAxis, YAxis, Legend, CartesianGrid } from "recharts";

const familyByRegion = [
  { region: "West", audio: 182000000, video: 301000000, mobile: 248000000 },
  { region: "South", audio: 150000000, video: 255000000, mobile: 204000000 },
  { region: "East", audio: 120000000, video: 199000000, mobile: 162000000 },
  { region: "Midwest", audio: 64000000, video: 101000000, mobile: 92000000 },
];

const costVsRevenue = [
  { region: "West", cost: 579000000, revenue: 731000000 },
  { region: "South", cost: 489000000, revenue: 609000000 },
  { region: "East", cost: 381000000, revenue: 481000000 },
  { region: "Midwest", cost: 211000000, revenue: 257000000 },
];

export default function Bars() {
  return (
    <div>
      <BarChart width={600} height={300} data={familyByRegion}>
        <CartesianGrid /><XAxis dataKey="region" /><YAxis /><Legend />
        <Bar dataKey="audio" stackId="a" /><Bar dataKey="video" stackId="a" /><Bar dataKey="mobile" stackId="a" />
      </BarChart>
      <BarChart width={600} height={300} data={costVsRevenue}>
        <XAxis dataKey="region" /><YAxis />
        <Bar dataKey="cost" /><Bar dataKey="revenue" />
      </BarChart>
    </div>
  );
}
