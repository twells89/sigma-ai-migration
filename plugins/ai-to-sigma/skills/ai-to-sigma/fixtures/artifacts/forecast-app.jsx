import React, { useState } from "react";

const accounts = [
  { account: "Acme", owner: "jane.doe@example.com", arr: 120000, forecast: "commit" },
  { account: "Globex", owner: "sam.lee@example.com", arr: 85000, forecast: "best case" },
  { account: "Initech", owner: "pat.kim@example.com", arr: 40000, forecast: "pipeline" },
  { account: "Umbrella", owner: "lee.ray@example.com", arr: 230000, forecast: "commit" },
];

export default function ForecastApp() {
  const [rows, setRows] = useState(accounts);
  const [note, setNote] = useState("");
  const update = (i, value) => setRows(rows.map((r, j) => (j === i ? { ...r, forecast: value } : r)));
  return (
    <form onSubmit={(e) => { e.preventDefault(); localStorage.setItem("forecast", JSON.stringify(rows)); }}>
      <table>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.account}>
              <td>{r.account}</td><td>{r.arr}</td>
              <td>
                <select value={r.forecast} onChange={(e) => update(i, e.target.value)}>
                  <option>commit</option><option>best case</option><option>pipeline</option>
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <textarea value={note} onChange={(e) => setNote(e.target.value)} />
      <button type="submit">Save forecast</button>
    </form>
  );
}
