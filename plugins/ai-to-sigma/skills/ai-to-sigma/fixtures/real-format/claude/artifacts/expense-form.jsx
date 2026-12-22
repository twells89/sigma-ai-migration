import React, { useState } from "react";

export default function ExpenseForm() {
  const [items, setItems] = useState([]);
  const [amount, setAmount] = useState("");
  const [category, setCategory] = useState("travel");
  const submit = (e) => {
    e.preventDefault();
    if (!amount) return;
    setItems([...items, { amount: Number(amount), category }]);
  };
  return (
    <form onSubmit={submit}>
      <input value={amount} onChange={e => setAmount(e.target.value)} />
      <select value={category} onChange={e => setCategory(e.target.value)}><option>travel</option><option>meals</option></select>
      <button type="submit">Add</button>
      <ul>{items.map((i, n) => <li key={n}>{i.category}: {i.amount}</li>)}</ul>
    </form>
  );
}
