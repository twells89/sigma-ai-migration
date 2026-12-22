import React, { useState } from "react";

const weeklyPlan = [
  { week: "2026-W01", department: "Produce", plannedHours: 320, promoEvent: "None", budget: 5200 },
  { week: "2026-W01", department: "Bakery", plannedHours: 210, promoEvent: "None", budget: 3400 },
  { week: "2026-W02", department: "Produce", plannedHours: 340, promoEvent: "Fresh Fruit Week", budget: 5600 },
  { week: "2026-W02", department: "Bakery", plannedHours: 220, promoEvent: "None", budget: 3500 },
  { week: "2026-W03", department: "Produce", plannedHours: 300, promoEvent: "None", budget: 5000 },
  { week: "2026-W03", department: "Bakery", plannedHours: 260, promoEvent: "Bake Sale", budget: 4100 },
  { week: "2026-W04", department: "Produce", plannedHours: 310, promoEvent: "None", budget: 5100 },
  { week: "2026-W04", department: "Bakery", plannedHours: 215, promoEvent: "None", budget: 3450 },
  { week: "2026-W05", department: "Produce", plannedHours: 335, promoEvent: "Salad Days", budget: 5500 },
  { week: "2026-W05", department: "Bakery", plannedHours: 225, promoEvent: "None", budget: 3600 },
];

const hourlyRate = 18.5;

export default function StaffingPlanner() {
  const [rows, setRows] = useState(weeklyPlan);
  const [status, setStatus] = useState("");

  const edit = (i, field, value) =>
    setRows(rows.map((r, j) => (j === i ? { ...r, [field]: field === "promoEvent" ? value : Number(value) } : r)));

  const cost = (r) => r.plannedHours * hourlyRate;
  const overBudget = rows.filter((r) => cost(r) > r.budget);
  const totalHours = rows.reduce((s, r) => s + r.plannedHours, 0);

  const save = async () => {
    setStatus("Saving...");
    const res = await fetch("https://planner.example.invalid/api/save-plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ savedAt: Date.now(), rows }),
    });
    setStatus(res.ok ? "Saved" : "Save failed");
  };

  return (
    <div>
      <h2>Weekly staffing plan</h2>
      <table>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td>{r.week}</td>
              <td>{r.department}</td>
              <td><input type="number" value={r.plannedHours} onChange={(e) => edit(i, "plannedHours", e.target.value)} /></td>
              <td>
                <select value={r.promoEvent} onChange={(e) => edit(i, "promoEvent", e.target.value)}>
                  <option>None</option><option>Fresh Fruit Week</option><option>Bake Sale</option><option>Salad Days</option>
                </select>
              </td>
              <td>{cost(r).toFixed(0)} / {r.budget}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>Total hours {totalHours}. Rows over budget: {overBudget.length}.</p>
      <button onClick={save}>Save plan</button>
      <span>{status}</span>
    </div>
  );
}
