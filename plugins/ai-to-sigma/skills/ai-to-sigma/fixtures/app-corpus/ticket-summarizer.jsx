import React, { useState } from "react";

const tickets = [
  { ticketId: 1001, product: "Router X", priority: "high", subject: "Drops connection nightly", opened: "2026-01-04" },
  { ticketId: 1002, product: "Router X", priority: "low", subject: "Wrong color LED", opened: "2026-01-05" },
  { ticketId: 1003, product: "Mesh Pod", priority: "medium", subject: "Pairing fails on setup", opened: "2026-01-06" },
  { ticketId: 1004, product: "Mesh Pod", priority: "high", subject: "Overheats under load", opened: "2026-01-07" },
  { ticketId: 1005, product: "Cam Lite", priority: "medium", subject: "Night mode too dark", opened: "2026-01-08" },
  { ticketId: 1006, product: "Cam Lite", priority: "low", subject: "App crashes on rotate", opened: "2026-01-09" },
  { ticketId: 1007, product: "Router X", priority: "medium", subject: "Slow admin page", opened: "2026-01-10" },
  { ticketId: 1008, product: "Hub Mini", priority: "high", subject: "Lost all device pairings", opened: "2026-01-11" },
];

const LLM_ENDPOINT = "https://llm.example.invalid/v1/messages";

export default function TicketSummarizer() {
  const [product, setProduct] = useState("Router X");
  const [question, setQuestion] = useState("What are the top themes?");
  const [answer, setAnswer] = useState("");
  const [loading, setLoading] = useState(false);

  const shown = tickets.filter((t) => t.product === product);

  async function ask() {
    setLoading(true);
    const prompt = "Summarize these support tickets. " + question + "\n" + shown.map((t) => t.subject).join("\n");
    const res = await fetch(LLM_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "placeholder-model", max_tokens: 400, messages: [{ role: "user", content: prompt }] }),
    });
    const data = await res.json();
    setAnswer(data.content ? data.content[0].text : "No answer");
    setLoading(false);
  }

  return (
    <div>
      <select value={product} onChange={(e) => setProduct(e.target.value)}>
        <option>Router X</option><option>Mesh Pod</option><option>Cam Lite</option><option>Hub Mini</option>
      </select>
      <input value={question} onChange={(e) => setQuestion(e.target.value)} />
      <button onClick={ask} disabled={loading}>Summarize</button>
      <ul>{shown.map((t) => <li key={t.ticketId}>{t.subject} ({t.priority})</li>)}</ul>
      <div>{answer}</div>
    </div>
  );
}
