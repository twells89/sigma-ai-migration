import React from "react";
import { RadarChart, Radar, PolarAngleAxis } from "recharts";

// A dataset with nulls and scientific notation
const storeScores = [
  { store: "Harbor", profit: 1.2e6, returns: 310, rating: 4.4 },
  { store: "Lakeside", profit: null, returns: 275, rating: null },
  { store: "Summit", profit: -45000.5, returns: null, rating: 3.9 },
  { store: "Prairie", profit: 880000, returns: 190, rating: 4.1 },
];

// Datasets as an object keyed by name
const salesByRegion = {
  West: [
    { quarter: "Q1", revenue: 171000000 },
    { quarter: "Q2", revenue: 182500000 },
    { quarter: "Q3", revenue: 190200000 },
  ],
  East: [
    { quarter: "Q1", revenue: 112000000 },
    { quarter: "Q2", revenue: 118400000 },
    { quarter: "Q3", revenue: 121300000 },
  ],
};

export default function Nulls() {
  return (
    <RadarChart width={400} height={400} data={storeScores}>
      <PolarAngleAxis dataKey="store" />
      <Radar dataKey="rating" />
    </RadarChart>
  );
}
