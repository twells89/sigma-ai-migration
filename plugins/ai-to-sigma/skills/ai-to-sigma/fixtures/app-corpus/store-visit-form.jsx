import React, { useState } from "react";

const stores = [
  { storeId: "S-101", storeName: "Harbor Street", region: "East", manager: "Region lead A" },
  { storeId: "S-102", storeName: "Maple Plaza", region: "East", manager: "Region lead A" },
  { storeId: "S-201", storeName: "Lakeside Center", region: "Central", manager: "Region lead B" },
  { storeId: "S-202", storeName: "Union Market", region: "Central", manager: "Region lead B" },
  { storeId: "S-203", storeName: "Pine Ridge", region: "Central", manager: "Region lead B" },
  { storeId: "S-301", storeName: "Desert Gate", region: "West", manager: "Region lead C" },
  { storeId: "S-302", storeName: "Bayview Commons", region: "West", manager: "Region lead C" },
  { storeId: "S-303", storeName: "Redwood Square", region: "West", manager: "Region lead C" },
  { storeId: "S-304", storeName: "Summit Outlet", region: "West", manager: "Region lead C" },
];

const checklistItems = [
  { code: "SHELF", label: "Shelves fully stocked", weight: 3 },
  { code: "SIGN", label: "Promo signage correct", weight: 2 },
  { code: "CLEAN", label: "Aisles clean and clear", weight: 2 },
  { code: "QUEUE", label: "Checkout wait under 5 minutes", weight: 1 },
];

function validate(v) {
  const errors = {};
  if (!v.storeId) errors.storeId = "Pick a store";
  if (!v.visitDate) errors.visitDate = "Visit date is required";
  else if (new Date(v.visitDate) > new Date()) errors.visitDate = "Visit date cannot be in the future";
  if (v.headcount === "" || Number(v.headcount) < 0 || Number(v.headcount) > 200) errors.headcount = "Headcount must be 0 to 200";
  if (v.notes.length > 500) errors.notes = "Notes are limited to 500 characters";
  if (v.score < 1 || v.score > 5) errors.score = "Score must be 1 to 5";
  return errors;
}

export default function StoreVisitForm() {
  const [values, setValues] = useState({ storeId: "", visitDate: "", headcount: "", score: 3, notes: "", checks: {} });
  const [errors, setErrors] = useState({});
  const [submitted, setSubmitted] = useState([]);

  const set = (k, val) => setValues({ ...values, [k]: val });

  const onSubmit = (e) => {
    e.preventDefault();
    const errs = validate(values);
    setErrors(errs);
    if (Object.keys(errs).length === 0) {
      const next = [...submitted, { ...values, id: submitted.length + 1 }];
      setSubmitted(next);
      localStorage.setItem("store-visits", JSON.stringify(next));
      setValues({ storeId: "", visitDate: "", headcount: "", score: 3, notes: "", checks: {} });
    }
  };

  return (
    <form onSubmit={onSubmit}>
      <h2>Store visit</h2>
      <select value={values.storeId} onChange={(e) => set("storeId", e.target.value)}>
        <option value="">Select a store</option>
        {stores.map((s) => <option key={s.storeId} value={s.storeId}>{s.storeName} ({s.region})</option>)}
      </select>
      {errors.storeId && <span className="err">{errors.storeId}</span>}
      <input type="date" value={values.visitDate} onChange={(e) => set("visitDate", e.target.value)} />
      {errors.visitDate && <span className="err">{errors.visitDate}</span>}
      <input type="number" value={values.headcount} onChange={(e) => set("headcount", e.target.value)} placeholder="Staff on shift" />
      {errors.headcount && <span className="err">{errors.headcount}</span>}
      {checklistItems.map((c) => (
        <label key={c.code}>
          <input type="checkbox" checked={!!values.checks[c.code]}
            onChange={(e) => set("checks", { ...values.checks, [c.code]: e.target.checked })} />
          {c.label}
        </label>
      ))}
      <input type="range" min="1" max="5" value={values.score} onChange={(e) => set("score", Number(e.target.value))} />
      <textarea value={values.notes} onChange={(e) => set("notes", e.target.value)} />
      {errors.notes && <span className="err">{errors.notes}</span>}
      <button type="submit">Submit visit</button>
      <p>{submitted.length} visits submitted this session</p>
    </form>
  );
}
