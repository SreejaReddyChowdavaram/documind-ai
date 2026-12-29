import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { compactNumber, formatNumber } from "@/lib/utils";

const dayLabel = (day: string) =>
  new Intl.DateTimeFormat("en", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(day));

interface Props {
  /** Says what is plotted, so a single series needs no legend. */
  title: string;
  unit: string;
  data: { day: string; value: number }[];
  color?: string;
}

/** Columns per day, with a tooltip and a table holding the same numbers. */
export function DailyChart({ title, unit, data, color = "var(--flag-sky)" }: Props) {
  const total = data.reduce((sum, point) => sum + point.value, 0);
  return (
    <figure className="min-w-0">
      <figcaption className="flex items-baseline justify-between gap-3">
        <span className="font-semibold">{title}</span>
        <span className="text-sm text-muted">{formatNumber(total)} in total</span>
      </figcaption>
      {total === 0 ? (
        <p className="grid h-52 place-items-center text-muted">Nothing in this period.</p>
      ) : (
        <div className="mt-3 h-52" aria-hidden>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: 0 }} barCategoryGap={2}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis dataKey="day" tickFormatter={dayLabel} tick={{ fill: "var(--muted)", fontSize: 13 }} tickLine={false} axisLine={{ stroke: "var(--line)" }} minTickGap={28} />
              <YAxis allowDecimals={false} width={44} tickFormatter={(v: number) => (v < 10_000 ? formatNumber(v) : compactNumber(v))} tick={{ fill: "var(--muted)", fontSize: 13 }} tickLine={false} axisLine={false} />
              <Tooltip
                cursor={{ fill: "var(--sunken)" }}
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as { day: string; value: number } | undefined;
                  return active && point ? (
                    <div className="rounded-md border bg-paper px-3 py-2 text-sm shadow-lg">
                      <p className="text-muted">{dayLabel(point.day)}</p>
                      <p className="font-semibold">
                        {formatNumber(point.value)} {unit}
                      </p>
                    </div>
                  ) : null;
                }}
              />
              <Bar dataKey="value" fill={color} radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
      {total > 0 && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer rounded text-muted">Show as a table</summary>
          <table className="mt-2 w-full max-w-xs tabular-nums">
            <thead>
              <tr className="border-b text-left">
                <th className="py-1 font-medium">Day</th>
                <th className="py-1 text-right font-medium">{unit}</th>
              </tr>
            </thead>
            <tbody>
              {data.filter((p) => p.value > 0).map((point) => (
                <tr key={point.day} className="border-b">
                  <td className="py-1">{dayLabel(point.day)}</td>
                  <td className="py-1 text-right">{formatNumber(point.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </figure>
  );
}

/** Horizontal bars with the name and value written out, so nothing depends on hovering. */
export function RankedBars({ rows, color = "var(--flag-sky)" }: { rows: { key: string; label: ReactNode; value: number; note?: string; color?: string }[]; color?: string }) {
  const max = Math.max(...rows.map((row) => row.value), 1);
  return (
    <ul className="space-y-3">
      {rows.map((row) => (
        <li key={row.key}>
          <div className="flex items-baseline justify-between gap-4">
            <span className="min-w-0 truncate">{row.label}</span>
            <span className="shrink-0 text-sm text-muted">{row.note ?? formatNumber(row.value)}</span>
          </div>
          <div aria-hidden className="mt-1 h-2.5 rounded-r" style={{ width: `${Math.max((row.value / max) * 100, 1)}%`, background: row.color ?? color }} />
        </li>
      ))}
    </ul>
  );
}

export function Meter({ label, used, limit, format }: { label: string; used: number; limit: number; format: (value: number) => string }) {
  const percent = limit ? Math.min(100, (used / limit) * 100) : 0;
  const color = percent >= 95 ? "var(--bad)" : percent >= 80 ? "var(--warn)" : "var(--brand)";
  return (
    <div>
      <div className="flex justify-between gap-4 text-sm">
        <span>{label}</span>
        <span className="text-muted">
          {format(used)} of {format(limit)}
        </span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuenow={used}
        aria-valuetext={`${format(used)} of ${format(limit)}`}
        className="mt-1.5 h-2 overflow-hidden rounded-full"
        style={{ background: `color-mix(in oklab, ${color} 18%, var(--paper))` }}
      >
        <div className="h-full rounded-full" style={{ width: `${percent}%`, background: color }} />
      </div>
    </div>
  );
}
