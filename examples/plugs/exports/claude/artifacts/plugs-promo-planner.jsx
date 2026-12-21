import React, { useState } from "react";

// Product families with all-time revenue and margin (Plugs data, 2026-12-09)
const families = [
  { family: "Hobbies & Creative Arts", revenue: 731746615.28, margin: 0.1133 },
  { family: "Smart Phones", revenue: 439181007.02, margin: 0.7472 },
  { family: "Audio", revenue: 348893187.76, margin: 0.1158 },
  { family: "TV & Home Theater", revenue: 294473767.99, margin: -0.0651 },
  { family: "Camera Accessories", revenue: 201933997.52, margin: 0.1667 },
  { family: "Computers & Tablets", revenue: 153584219.99, margin: 0.1018 },
];

export default function PromoPlanner() {
  const [discounts, setDiscounts] = useState({});
  const [idea, setIdea] = useState("");
  const setDiscount = (f, v) => setDiscounts({ ...discounts, [f]: Number(v) });
  const projected = (r) => r.margin - (discounts[r.family] || 0) / 100;
  const askForIdea = async () => {
    const reply = await window.claude.complete("Suggest one promo for Plugs given: " + JSON.stringify(discounts));
    setIdea(reply);
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); localStorage.setItem("plugs-promos", JSON.stringify(discounts)); }}>
      <h1>Plugs promo planner</h1>
      <table>
        <thead><tr><th>Family</th><th>Margin</th><th>Discount %</th><th>Projected margin</th></tr></thead>
        <tbody>
          {families.map((r) => (
            <tr key={r.family}>
              <td>{r.family}</td>
              <td>{(r.margin * 100).toFixed(1)}%</td>
              <td><input type="number" min="0" max="50" value={discounts[r.family] || 0}
                         onChange={(e) => setDiscount(r.family, e.target.value)} /></td>
              <td style={{ color: projected(r) < 0 ? "crimson" : "inherit" }}>{(projected(r) * 100).toFixed(1)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" onClick={askForIdea}>Suggest a promo</button>
      <p>{idea}</p>
      <button type="submit">Save plan</button>
    </form>
  );
}
