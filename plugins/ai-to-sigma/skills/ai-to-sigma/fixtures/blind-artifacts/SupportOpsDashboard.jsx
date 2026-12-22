import React, { useState, useMemo } from "react";
import {
  ResponsiveContainer, BarChart, Bar, LineChart, Line, XAxis, YAxis,
  CartesianGrid, Tooltip, Cell, LabelList,
} from "recharts";

/* ---------- data (verbatim from the four exports) ---------- */

// month,team,calls,escalated,avg_wait_min,avg_handle_min
const MONTHLY_CSV = `
2024-05,Account Support,8078,358,6.76,8.56
2024-05,Card Services,25054,1129,6.77,8.84
2024-05,Fraud Detection,9460,861,6.74,9.42
2024-06,Account Support,7812,342,6.69,8.49
2024-06,Card Services,24839,1115,6.74,8.77
2024-06,Fraud Detection,9561,829,6.78,9.43
2024-07,Account Support,8111,380,6.77,8.64
2024-07,Card Services,23868,1049,6.8,9.0
2024-07,Fraud Detection,9561,855,6.81,9.76
2024-08,Account Support,8253,381,6.81,8.25
2024-08,Card Services,24814,1065,6.75,8.71
2024-08,Fraud Detection,9699,896,6.78,9.2
2024-09,Account Support,7933,381,6.69,8.46
2024-09,Card Services,24504,1152,6.74,8.77
2024-09,Fraud Detection,9519,889,6.7,9.57
2024-10,Account Support,8010,406,6.74,8.61
2024-10,Card Services,25206,1136,6.75,8.8
2024-10,Fraud Detection,9883,933,6.77,9.61
2024-11,Account Support,7933,367,6.75,8.49
2024-11,Card Services,24493,1061,6.76,8.7
2024-11,Fraud Detection,9603,902,6.79,9.36
2024-12,Account Support,8200,353,6.7,8.53
2024-12,Card Services,24882,1137,6.81,8.82
2024-12,Fraud Detection,9963,897,6.77,9.57
2025-01,Account Support,8083,389,6.85,8.34
2025-01,Card Services,24894,1124,6.74,8.82
2025-01,Fraud Detection,9573,899,6.68,9.52
2025-02,Account Support,7498,359,6.68,8.44
2025-02,Card Services,22264,1020,6.8,8.87
2025-02,Fraud Detection,8779,809,6.69,9.56
2025-03,Account Support,8088,370,6.77,8.69
2025-03,Card Services,25922,1211,6.83,8.77
2025-03,Fraud Detection,9596,900,6.79,9.64
2025-04,Account Support,7153,366,6.82,8.43
2025-04,Card Services,22779,1071,6.81,8.7
2025-04,Fraud Detection,8516,808,6.78,9.54
`;
// hour,calls,avg_wait_min
const HOURLY_CSV = `
0,23579,6.8
1,23565,6.77
2,23481,6.78
3,23629,6.76
4,23679,6.74
5,23666,6.78
6,23741,6.8
7,23286,6.74
8,23868,6.75
9,23671,6.75
10,23500,6.8
11,23716,6.75
12,23822,6.8
13,23395,6.74
14,23659,6.75
15,22550,6.67
16,15601,6.78
17,15528,6.72
18,15528,6.72
19,15604,6.78
20,15615,6.78
21,15490,6.77
22,15514,6.77
23,16697,6.95
`;
// reason,level,escalations
const REASONS_CSV = `
complex issue,critical,678
complex issue,major,2918
complex issue,minor,4441
customer request,critical,1683
customer request,major,6865
customer request,minor,10175
fraud detected,critical,126
fraud detected,major,543
fraud detected,minor,771
`;
// merchant,calls,fraud_flagged
const MERCHANTS_CSV = `
QuickBuy,513,94
The Tidy Nest,364,33
ZenoShop,210,30
Ironclad Repairs,174,28
Glowstone Studio,174,27
Harvest Corner,237,27
Silverline Motors,208,26
Furnishings Clearinghouse,195,25
HomeFront,180,24
SnapCove,186,24
Nova Zone,208,24
MetroAuto,182,24
`;

const parse = (csv) => csv.trim().split("\n").map((l) => l.split(","));

// April 2025 data stops on the 27th; every other month is complete.
const LAST_DAY = { "2025-04": 27 };
const daysIn = (m) => {
  const [y, mo] = m.split("-").map(Number);
  return LAST_DAY[m] || new Date(y, mo, 0).getDate();
};

const MONTHLY = parse(MONTHLY_CSV).map(([month, team, calls, esc, wait, handle]) => ({
  month, team, calls: +calls, escalated: +esc, wait: +wait, handle: +handle,
}));
const HOURLY = parse(HOURLY_CSV).map(([hour, calls, wait]) => ({ hour: +hour, calls: +calls, wait: +wait }));
const REASONS = parse(REASONS_CSV).map(([reason, level, n]) => ({ reason, level, n: +n }));
const MERCHANTS = parse(MERCHANTS_CSV).map(([merchant, calls, flagged]) => ({
  merchant, calls: +calls, flagged: +flagged, rate: (100 * flagged) / calls,
}));

const MONTHS = [...new Set(MONTHLY.map((r) => r.month))].sort();
const TEAMS = ["Account Support", "Card Services", "Fraud Detection"];
const ALL = "All teams";
const COLOR = {
  "Account Support": "#257de0",
  "Card Services": "#f47230",
  "Fraud Detection": "#00a382",
  [ALL]: "#334155",
};

/* ---------- aggregation: rates and averages are always weighted by calls ---------- */

const sum = (rows, f) => rows.reduce((a, r) => a + f(r), 0);

function summarize(rows) {
  const calls = sum(rows, (r) => r.calls);
  const escalated = sum(rows, (r) => r.escalated);
  const days = sum([...new Set(rows.map((r) => r.month))].map((m) => ({ d: daysIn(m) })), (r) => r.d);
  return {
    calls,
    escalated,
    perDay: calls / days,
    escRate: (100 * escalated) / calls,
    wait: sum(rows, (r) => r.wait * r.calls) / calls,
    handle: sum(rows, (r) => r.handle * r.calls) / calls,
  };
}

const rowsFor = (team) => (team === ALL ? MONTHLY : MONTHLY.filter((r) => r.team === team));

// Compare the first three months with the last three.
function compare(team) {
  const rows = rowsFor(team);
  const first = summarize(rows.filter((r) => MONTHS.slice(0, 3).includes(r.month)));
  const last = summarize(rows.filter((r) => MONTHS.slice(-3).includes(r.month)));
  // Two-proportion z-score: is the escalation-rate change bigger than chance?
  const p = (first.escalated + last.escalated) / (first.calls + last.calls);
  const se = Math.sqrt(p * (1 - p) * (1 / first.calls + 1 / last.calls));
  const z = (last.escalated / last.calls - first.escalated / first.calls) / se;
  return {
    first, last, z,
    volPct: 100 * (last.perDay / first.perDay - 1),
    escPts: last.escRate - first.escRate,
    waitDiff: last.wait - first.wait,
  };
}

/* ---------- formatting ---------- */

const num = (n) => Math.round(n).toLocaleString("en-US");
const pct = (n, d = 1) => `${n.toFixed(d)}%`;
const signed = (n, d = 1) => `${n >= 0 ? "+" : "\u2212"}${Math.abs(n).toFixed(d)}`;
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthLabel = (m) => `${MON[+m.slice(5) - 1]} ${m.slice(2, 4)}`;
const monthTick = (m) => `${monthLabel(m).replace(" ", " \u2019")}${LAST_DAY[m] ? "*" : ""}`;
const hourLabel = (h) => `${String(h).padStart(2, "0")}:00`;

/* ---------- building blocks ---------- */

function Card({ title, subtitle, badge, right, children, className = "" }) {
  return (
    <section className={`min-w-0 rounded-xl border border-slate-200 bg-white p-4 sm:p-5 ${className}`}>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-2">
          {badge && (
            <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">
              {badge}
            </span>
          )}
          {right}
        </div>
      </div>
      {children}
    </section>
  );
}

function Legend({ items }) {
  return (
    <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
      {items.map(([label, color]) => (
        <span key={label} className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: color }} />
          {label}
        </span>
      ))}
    </div>
  );
}

function Segmented({ options, value, onChange, label }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1">
      {options.map(([v, text]) => (
        <button
          key={v}
          type="button"
          aria-pressed={value === v}
          onClick={() => onChange(v)}
          className={`rounded-md px-3 py-1.5 text-sm font-medium ${
            value === v ? "bg-slate-900 text-white shadow" : "text-slate-600 hover:bg-white"
          }`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function Tip({ active, payload, label, title, format }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-semibold text-slate-900">{title ? title(label, payload) : label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="flex items-center gap-2 text-slate-600">
          <span className="h-2 w-2 rounded-sm" style={{ background: p.color || p.fill }} />
          <span>{p.name}</span>
          <span className="ml-auto pl-3 font-medium text-slate-900">{format(p.value, p)}</span>
        </div>
      ))}
    </div>
  );
}

function Kpi({ label, value, note }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-sm text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-900 sm:text-3xl">{value}</div>
      <div className="mt-1 text-xs text-slate-500 sm:text-sm">{note}</div>
    </div>
  );
}

const axis = { tick: { fontSize: 12, fill: "#64748b" }, tickLine: false, axisLine: { stroke: "#cbd5e1" } };
const grid = <CartesianGrid stroke="#e2e8f0" vertical={false} />;

/* ---------- talking points (numbers computed from the data) ---------- */

function talkingPoints(team) {
  const c = compare(team);
  const year = summarize(rowsFor(team));
  const center = summarize(MONTHLY);
  const monthly = MONTHS.map((m) => summarize(rowsFor(team).filter((r) => r.month === m)));
  const lo = (k) => Math.min(...monthly.map((x) => x[k]));
  const hi = (k) => Math.max(...monthly.map((x) => x[k]));
  const who = team === ALL ? "The center" : team;

  const volume = {
    head: Math.abs(c.volPct) < 3 ? `${who}: demand is essentially flat` : `${who}: demand is ${c.volPct > 0 ? "up" : "down"}`,
    body: `${num(c.first.perDay)} calls a day in May\u2013Jul 2024 vs ${num(c.last.perDay)} in Feb\u2013Apr 2025 (${signed(c.volPct)}%). April looks low only because the data stops on the 27th.`,
  };
  const wait = {
    head: "Waits are neither better nor worse",
    body: `Every month sat between ${lo("wait").toFixed(2)} and ${hi("wait").toFixed(2)} minutes; the 12-month average is ${year.wait.toFixed(2)}.`,
  };
  const clear = Math.abs(c.z) >= 2;
  const esc = {
    head: clear
      ? `Escalations are ${c.escPts > 0 ? "creeping up" : "easing"}, slightly`
      : "Escalations: no clear trend yet",
    body: `${pct(c.first.escRate, 2)} of calls in the first three months, ${pct(c.last.escRate, 2)} in the last three (${signed(c.escPts, 2)} points). ${
      clear
        ? `That is about ${num((Math.abs(c.escPts) / 100) * c.last.calls)} ${c.escPts > 0 ? "extra" : "fewer"} escalations in the latest quarter. Watch it; it is not a spike.`
        : "A change that size is within normal month-to-month noise, so don\u2019t call it a trend."
    }`,
  };

  if (team === ALL) {
    const fraud = summarize(rowsFor("Fraud Detection"));
    const others = summarize(MONTHLY.filter((r) => r.team !== "Fraud Detection"));
    const total = sum(REASONS, (r) => r.n);
    const asked = sum(REASONS.filter((r) => r.reason === "customer request"), (r) => r.n);
    const [top, ...rest] = [...MERCHANTS].sort((a, b) => b.flagged - a.flagged);
    const restRate = (100 * sum(rest, (r) => r.flagged)) / sum(rest, (r) => r.calls);
    return [
      {
        head: "Demand and waits are steady",
        body: `${volume.body.split(" April")[0]} Average wait stayed between ${lo("wait").toFixed(2)} and ${hi("wait").toFixed(2)} minutes every month.`,
      },
      esc,
      {
        head: "Fraud Detection drives an outsized share of escalations",
        body: `${pct((100 * fraud.calls) / center.calls, 0)} of calls but ${pct((100 * fraud.escalated) / center.escalated, 0)} of escalations: ${pct(fraud.escRate)} of its calls escalate vs ${pct(others.escRate)} for the other two teams.`,
      },
      {
        head: "Two in three escalations are because the customer asked",
        body: `${num(asked)} of ${num(total)} (${pct((100 * asked) / total, 0)}). Ask why they ask: the export doesn\u2019t say. That is the biggest lever to investigate.`,
      },
      {
        head: `${top.merchant} is the one merchant to chase`,
        body: `${top.flagged} fraud-flagged calls, ${pct(top.rate)} of its ${top.calls}, vs ${pct(restRate)} across the other ${rest.length} merchants listed.`,
      },
    ];
  }

  const share = {
    head: `${pct((100 * year.escalated) / center.escalated, 0)} of the center\u2019s escalations`,
    body: `From ${pct((100 * year.calls) / center.calls, 0)} of the center\u2019s calls. Escalation rate ${pct(year.escRate)} vs ${pct(center.escRate)} center-wide.`,
  };
  return [volume, wait, esc, share];
}

/* ---------- dashboard ---------- */

export default function SupportOpsDashboard() {
  const [team, setTeam] = useState(ALL);
  const [volMode, setVolMode] = useState("perDay");
  const [merchSort, setMerchSort] = useState("flagged");

  const shown = team === ALL ? TEAMS : [team];
  const year = useMemo(() => summarize(rowsFor(team)), [team]);
  const change = useMemo(() => compare(team), [team]);
  const points = useMemo(() => talkingPoints(team), [team]);

  const trend = useMemo(
    () =>
      MONTHS.map((m) => {
        const row = { month: m, days: daysIn(m) };
        shown.forEach((t) => {
          const s = summarize(MONTHLY.filter((r) => r.month === m && r.team === t));
          row[t] = volMode === "perDay" ? s.perDay : s.calls;
          row[`esc:${t}`] = s.escRate;
          row[`wait:${t}`] = s.wait;
        });
        const all = summarize(MONTHLY.filter((r) => r.month === m));
        row[`esc:${ALL}`] = all.escRate;
        row[`wait:${ALL}`] = all.wait;
        return row;
      }),
    [team, volMode]
  );

  const lineKeys = team === ALL ? [...TEAMS, ALL] : [team, ALL];
  const lineName = (k) => (k === ALL ? "Center average" : k);

  const reasonData = useMemo(
    () =>
      ["customer request", "complex issue", "fraud detected"].map((reason) => {
        const row = { reason: reason[0].toUpperCase() + reason.slice(1) };
        REASONS.filter((r) => r.reason === reason).forEach((r) => (row[r.level] = r.n));
        row.total = row.minor + row.major + row.critical;
        return row;
      }),
    []
  );
  const reasonTotal = sum(reasonData, (r) => r.total);
  const critical = sum(reasonData, (r) => r.critical);

  const merchants = [...MERCHANTS].sort((a, b) => b[merchSort] - a[merchSort]);
  const hourTotal = sum(HOURLY, (r) => r.calls);
  const dayBlock = HOURLY.filter((r) => r.hour < 16);
  const eveBlock = HOURLY.filter((r) => r.hour >= 16);
  const dayAvg = sum(dayBlock, (r) => r.calls) / dayBlock.length;
  const eveAvg = sum(eveBlock, (r) => r.calls) / eveBlock.length;
  const notSplit = team === ALL ? null : "All teams \u00b7 not split by team";

  return (
    <div className="min-h-screen bg-slate-50 font-sans text-slate-800">
      <header className="top-0 z-10 border-b sm:sticky border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <h1 className="text-xl font-bold text-slate-900">Support ops review</h1>
            <p className="text-sm text-slate-500">Phone support, 1 May 2024 to 27 April 2025</p>
          </div>
          <Segmented
            label="Filter by team"
            value={team}
            onChange={setTeam}
            options={[[ALL, ALL], ...TEAMS.map((t) => [t, t])]}
          />
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-4 px-4 py-4">
        <section className="rounded-xl bg-slate-900 p-4 text-white sm:p-5">
          <h2 className="text-base font-semibold">
            What to say in the meeting{team !== ALL && `: ${team}`}
          </h2>
          <ol className="mt-3 grid gap-3 md:grid-cols-2 lg:grid-cols-6">
            {points.map((p, i) => (
              <li
                key={p.head}
                className={`rounded-lg bg-slate-800 p-3 ${
                  points.length === 5 ? (i < 3 ? "lg:col-span-2" : "lg:col-span-3") : "lg:col-span-3"
                }`}
              >
                <div className="flex gap-2 font-semibold leading-snug">
                  <span className="text-slate-400">{i + 1}</span>
                  <span>{p.head}</span>
                </div>
                <p className="mt-1 text-sm leading-relaxed text-slate-300">{p.body}</p>
              </li>
            ))}
          </ol>
        </section>

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Calls, 12 months" value={num(year.calls)}
            note={`${num(year.perDay)} a day; ${signed(change.volPct)}% (last 3 mo vs first 3)`} />
          <Kpi label="Average wait" value={`${year.wait.toFixed(2)} min`}
            note={`${signed(change.waitDiff, 2)} min, last 3 mo vs first 3`} />
          <Kpi label="Escalation rate" value={pct(year.escRate)}
            note={`${signed(change.escPts, 2)} pts, last 3 mo vs first 3`} />
          <Kpi label="Average handle time" value={`${year.handle.toFixed(2)} min`}
            note={`${signed(change.last.handle - change.first.handle, 2)} min, last 3 mo vs first 3`} />
        </div>

        <Card
          title={volMode === "perDay" ? "Call volume by team, average per day" : "Call volume by team, monthly total"}
          subtitle={
            volMode === "perDay"
              ? "Per-day rate makes short months comparable. *April 2025 covers 1\u201327 only."
              : "*April 2025 covers 1\u201327 only, so its faded bar is not comparable with full months."
          }
          right={<Segmented label="Volume measure" value={volMode} onChange={setVolMode}
            options={[["perDay", "Per day"], ["total", "Total"]]} />}
        >
          <Legend items={shown.map((t) => [t, COLOR[t]])} />
          <div className="h-64 sm:h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={trend} margin={{ top: 18, right: 4, left: -8, bottom: 0 }}>
                {grid}
                <XAxis dataKey="month" tickFormatter={monthTick} minTickGap={4} {...axis} />
                <YAxis tickFormatter={num} width={56} {...axis} axisLine={false} />
                <Tooltip cursor={{ fill: "#f1f5f9" }} content={
                  <Tip format={(v) => num(v)} title={(m, p) =>
                    `${monthLabel(m)}${LAST_DAY[m] ? " (27 days)" : ""} \u00b7 total ${num(sum(p, (x) => x.value))}`} />
                } />
                {shown.map((t, i) => (
                  <Bar key={t} dataKey={t} name={t} stackId="v" fill={COLOR[t]} stroke="#fff" strokeWidth={1}
                    maxBarSize={48} isAnimationActive={false}>
                    {trend.map((r) => (
                      <Cell key={r.month} fillOpacity={volMode === "total" && LAST_DAY[r.month] ? 0.4 : 1} />
                    ))}
                    {i === shown.length - 1 && (
                      <LabelList
                        content={({ x, y, width, index }) =>
                          width > 30 ? (
                            <text x={x + width / 2} y={y - 5} textAnchor="middle" fontSize={11} fill="#475569">
                              {num(sum(shown, (s) => trend[index][s]))}
                            </text>
                          ) : null
                        }
                      />
                    )}
                  </Bar>
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <div className="grid gap-4 lg:grid-cols-2">
          {[
            { key: "esc", title: "Escalation rate by month", sub: "Escalated calls as a share of all calls. Lower is better.",
              domain: [0, 11], ticks: [0, 2, 4, 6, 8, 10], fmt: (v) => pct(v, 2), tick: (v) => `${v}%`, keys: lineKeys },
            { key: "wait", title: "Average wait by month", sub: "Minutes, weighted by calls. Axis starts at zero: the line really is flat.",
              domain: [0, 8], ticks: [0, 2, 4, 6, 8], fmt: (v) => `${v.toFixed(2)} min`, tick: (v) => `${v}m`,
              keys: team === ALL ? [ALL] : lineKeys },
          ].map((c) => (
            <Card key={c.key} title={c.title} subtitle={c.sub}>
              <Legend items={c.keys.map((k) => [lineName(k), COLOR[k]])} />
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trend} margin={{ top: 6, right: 12, left: -16, bottom: 0 }}>
                    {grid}
                    <XAxis dataKey="month" tickFormatter={monthTick} minTickGap={6} {...axis} />
                    <YAxis domain={c.domain} ticks={c.ticks} tickFormatter={c.tick} {...axis} axisLine={false} />
                    <Tooltip content={<Tip format={c.fmt} title={monthLabel} />} />
                    {c.keys.map((k) => (
                      <Line key={k} dataKey={`${c.key}:${k}`} name={lineName(k)} stroke={COLOR[k]}
                        strokeWidth={2} strokeDasharray={k === ALL && c.keys.length > 1 ? "5 4" : undefined}
                        dot={false} activeDot={{ r: 5 }} isAnimationActive={false} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          ))}
        </div>

        <Card title="Team scorecard, 12 months" subtitle="Click a team to filter the dashboard. Changes compare Feb–Apr 2025 with May–Jul 2024.">
          <div className="overflow-x-auto">
            <table className="w-full text-right text-sm tabular-nums">
              <thead className="text-xs text-slate-500">
                <tr className="border-b border-slate-200">
                  <th className="py-2 pr-2 text-left font-medium">Team</th>
                  <th className="hidden px-2 py-2 font-medium sm:table-cell">Calls</th>
                  <th className="px-2 py-2 font-medium">Volume change</th>
                  <th className="px-2 py-2 font-medium">Wait (min)</th>
                  <th className="px-2 py-2 font-medium">Escalation rate</th>
                  <th className="hidden px-2 py-2 font-medium sm:table-cell">Escalation change</th>
                  <th className="hidden px-2 py-2 font-medium md:table-cell">Handle (min)</th>
                </tr>
              </thead>
              <tbody>
                {[...TEAMS, ALL].map((t) => {
                  const s = summarize(rowsFor(t));
                  const c = compare(t);
                  return (
                    <tr key={t} className={`border-b border-slate-100 ${team === t ? "bg-slate-100 font-semibold" : ""}`}>
                      <td className="py-2 pr-2 text-left">
                        <button type="button" onClick={() => setTeam(t)} className="flex items-center gap-2 text-left hover:underline">
                          <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: COLOR[t] }} />
                          {t}
                        </button>
                      </td>
                      <td className="hidden px-2 sm:table-cell">{num(s.calls)}</td>
                      <td className="px-2">{signed(c.volPct)}%</td>
                      <td className="px-2">{s.wait.toFixed(2)}</td>
                      <td className="px-2">{pct(s.escRate)}</td>
                      <td className="hidden px-2 sm:table-cell">
                        {signed(c.escPts, 2)} pts
                        {Math.abs(c.z) < 2 && <span className="ml-1 text-xs font-normal text-slate-400">(noise)</span>}
                      </td>
                      <td className="hidden px-2 md:table-cell">{s.handle.toFixed(2)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>

        <Card title="When the calls come in" badge={notSplit}
          subtitle={`12-month calls by hour of day. No spike: a flat block from 00:00 to 15:59 (about ${num(dayAvg)} per hour slot), then about ${pct(100 * (1 - eveAvg / dayAvg), 0)} lower from 16:00.`}>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={HOURLY} margin={{ top: 6, right: 4, left: -12, bottom: 0 }}>
                {grid}
                <XAxis dataKey="hour" tickFormatter={(h) => String(h).padStart(2, "0")} minTickGap={4} {...axis} />
                <YAxis tickFormatter={(v) => `${v / 1000}k`} {...axis} axisLine={false} />
                <Tooltip cursor={{ fill: "#f1f5f9" }} content={
                  <Tip title={(h) => `${hourLabel(h)}\u2013${String(h).padStart(2, "0")}:59`}
                    format={(v, p) => `${num(v)} (${pct((100 * v) / hourTotal)}) \u00b7 wait ${p.payload.wait.toFixed(2)} min`} />
                } />
                <Bar dataKey="calls" name="Calls" fill="#475569" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-2 text-sm text-slate-500">
            Wait is {Math.min(...HOURLY.map((r) => r.wait)).toFixed(2)}&ndash;{Math.max(...HOURLY.map((r) => r.wait)).toFixed(2)} min
            in every hour, busy or quiet. Check the export&rsquo;s time zone and how wait is recorded before drawing staffing conclusions.
          </p>
        </Card>

        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Why calls escalate" badge={notSplit}
            subtitle={`${num(reasonTotal)} escalations by reason and severity. ${pct((100 * critical) / reasonTotal)} are critical.`}>
            <Legend items={[["Minor", "#86b6ef"], ["Major", "#2a78d6"], ["Critical", "#104281"]]} />
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={reasonData} layout="vertical" margin={{ top: 0, right: 40, left: 0, bottom: 0 }}>
                  <XAxis type="number" hide />
                  <YAxis type="category" dataKey="reason" width={118} {...axis} />
                  <Tooltip cursor={{ fill: "#f1f5f9" }} content={<Tip format={(v) => num(v)} />} />
                  {[["minor", "Minor", "#86b6ef"], ["major", "Major", "#2a78d6"], ["critical", "Critical", "#104281"]].map(([k, n, fill]) => (
                    <Bar key={k} dataKey={k} name={n} stackId="r" fill={fill} stroke="#fff" strokeWidth={1} barSize={30} isAnimationActive={false}>
                      {k === "critical" && (
                        <LabelList
                          content={({ x, y, width, height, index }) => (
                            <text x={x + width + 6} y={y + height / 2 + 4} fontSize={12} fill="#334155">
                              {pct((100 * reasonData[index].total) / reasonTotal, 0)}
                            </text>
                          )}
                        />
                      )}
                    </Bar>
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card title="Merchants in fraud calls"
            badge={team === ALL ? null : "Not split by team"}
            subtitle={merchSort === "flagged" ? "Fraud-flagged calls, 12-month total." : "Share of each merchant\u2019s calls flagged as fraud."}
            right={<Segmented label="Sort merchants" value={merchSort} onChange={setMerchSort}
              options={[["flagged", "Count"], ["rate", "Rate"]]} />}>
            <div style={{ height: merchants.length * 26 + 10 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={merchants} layout="vertical" margin={{ top: 0, right: 44, left: 0, bottom: 0 }}>
                  <XAxis type="number" hide />
                  <YAxis type="category" dataKey="merchant" width={150} interval={0} {...axis} />
                  <Tooltip cursor={{ fill: "#f1f5f9" }} content={
                    <Tip format={(v, p) => `${p.payload.flagged} of ${p.payload.calls} calls (${pct(p.payload.rate)})`} />
                  } />
                  <Bar dataKey={merchSort} name="Flagged" barSize={16} radius={[0, 4, 4, 0]} isAnimationActive={false}>
                    {merchants.map((m) => (
                      <Cell key={m.merchant} fill={m.merchant === "QuickBuy" ? "#c2410c" : "#94a3b8"} />
                    ))}
                    <LabelList dataKey={merchSort} position="right" fontSize={12} fill="#334155"
                      formatter={(v) => (merchSort === "rate" ? pct(v) : v)} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="mt-2 text-sm text-slate-500">
              The export has no dates, so it shows which merchants total the most, not whether they recur month to month.
            </p>
          </Card>
        </div>

        <footer className="pb-4 text-xs leading-relaxed text-slate-500">
          Wait, handle time and escalation rate are weighted by calls. &ldquo;(noise)&rdquo; marks an escalation-rate change too small to
          tell apart from chance (two-proportion test, |z| &lt; 2). Hour, escalation-reason and merchant exports have no team or month
          columns, so the team filter cannot apply to them.
        </footer>
      </main>
    </div>
  );
}
