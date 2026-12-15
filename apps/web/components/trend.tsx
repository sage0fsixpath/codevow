"use client";

import { useState } from "react";
import { label } from "./ui";

// Order chosen so adjacent segments stay distinguishable (validated with the dataviz palette script).
const SERIES = [
  { key: "block", fill: "fill-fail dark:fill-fail-d", swatch: "bg-fail dark:bg-fail-d" },
  { key: "insufficient_evidence", fill: "fill-neutral dark:fill-neutral-d", swatch: "bg-neutral dark:bg-neutral-d" },
  { key: "review_required", fill: "fill-warn dark:fill-warn-d", swatch: "bg-warn dark:bg-warn-d" },
  { key: "safe_under_tested_conditions", fill: "fill-pass dark:fill-pass-d", swatch: "bg-pass dark:bg-pass-d" },
] as const;

type Day = { date: string } & Partial<Record<(typeof SERIES)[number]["key"], number>>;

export function Trend({ days }: { days: Day[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = 160, PAD = 24, GAP = 2;
  const totals = days.map((d) => SERIES.reduce((s, x) => s + (d[x.key] ?? 0), 0));
  const max = Math.max(1, ...totals);
  const bw = Math.min(28, (W - PAD) / Math.max(days.length, 1) - 6);
  const step = (W - PAD) / Math.max(days.length, 1);

  return (
    <figure>
      <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs" aria-label="Legend">
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span aria-hidden className={`inline-block size-2.5 rounded-sm ${s.swatch}`} />{label(s.key)}
          </li>
        ))}
      </ul>
      <div className="relative">
        <svg viewBox={`0 -8 ${W} ${H + 26}`} className="w-full" role="img"
          aria-label={`Test runs per day by release decision, ${days.length} days with runs. Table view below.`}>
          {[0, 0.5, 1].map((t) => (
            <g key={t}>
              <line x1={PAD} x2={W} y1={H - t * H + 0.5} y2={H - t * H + 0.5} className="stroke-line dark:stroke-line-d" strokeWidth={1} />
              <text x={0} y={H - t * H + 4} className="fill-slate font-mono text-[10px] dark:fill-slate-d">{Math.round(t * max)}</text>
            </g>
          ))}
          {days.map((d, i) => {
            let y = H;
            const x = PAD + i * step + (step - bw) / 2;
            return (
              <g key={d.date} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={PAD + i * step} y={0} width={step} height={H + 18} fill="transparent" />
                {SERIES.map((s) => {
                  const v = d[s.key] ?? 0;
                  if (!v) return null;
                  const h = (v / max) * H;
                  y -= h;
                  return <rect key={s.key} x={x} y={y + GAP / 2} width={bw} height={Math.max(h - GAP, 1)} rx={2} className={s.fill} />;
                })}
                {days.length <= 14 || i % Math.ceil(days.length / 10) === 0 ? (
                  <text x={x + bw / 2} y={H + 14} textAnchor="middle" className="fill-slate font-mono text-[10px] dark:fill-slate-d">
                    {d.date.slice(5)}
                  </text>
                ) : null}
              </g>
            );
          })}
        </svg>
        {hover !== null ? (
          <div role="status" className="pointer-events-none absolute top-0 rounded border border-line bg-white px-2 py-1.5 text-xs shadow-sm dark:border-line-d dark:bg-ink-3"
            style={{ left: `${Math.min(80, ((PAD + hover * step) / W) * 100)}%` }}>
            <p className="font-mono">{days[hover].date} · {totals[hover]} runs</p>
            {SERIES.filter((s) => days[hover][s.key]).map((s) => <p key={s.key}>{label(s.key)}: {days[hover][s.key]}</p>)}
          </div>
        ) : null}
      </div>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-slate dark:text-slate-d">Show as table</summary>
        <table className="mt-2 w-full text-left text-xs tabular">
          <thead><tr><th className="py-1">Date</th>{SERIES.map((s) => <th key={s.key}>{label(s.key)}</th>)}</tr></thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.date} className="border-t border-line dark:border-line-d">
                <td className="py-1 font-mono">{d.date}</td>{SERIES.map((s) => <td key={s.key}>{d[s.key] ?? 0}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
