import React, { useState } from "react";

export default function Summarizer() {
  const [text, setText] = useState("");
  const [out, setOut] = useState("");
  async function run() {
    const res = await window.claude.complete("Summarize: " + text);
    setOut(res);
  }
  return (<div><textarea value={text} onChange={e => setText(e.target.value)} /><button onClick={run}>Go</button><p>{out}</p></div>);
}
