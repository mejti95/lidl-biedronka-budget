import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  CalendarClock,
  CreditCard,
  Info,
  PiggyBank,
  ShoppingBasket,
  TrendingUp,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, formatMonthPL, formatPLN } from '../lib/api';
import type { DashboardData } from '../types';

interface Props {
  onNavigate: (tab: string) => void;
  refreshKey: number;
}

export function DashboardView({ onNavigate, refreshKey }: Props) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [month, setMonth] = useState<string>('latest');
  const [excludeTransfers, setExcludeTransfers] = useState<boolean>(true);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    setLoading(true);
    api
      .get<DashboardData>(`/dashboard?month=${encodeURIComponent(month)}&exclude_transfers=${excludeTransfers}`)
      .then((res) => {
        setData(res);
      })
      .finally(() => setLoading(false));
  }, [month, excludeTransfers, refreshKey]);

  if (loading && !data) {
    return (
      <div className="flex h-64 items-center justify-center text-slate-400">
        Ładowanie podsumowania finansów...
      </div>
    );
  }
  if (!data) return null;

  const { kpis } = data;
  const totalCatSpend = data.categories_breakdown.reduce((acc, c) => acc + c.amount, 0) || 1;

  return (
    <div className="space-y-6">
      {/* Filter Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Pulpit Finansowy</h1>
          <p className="text-sm text-slate-400">
            Wyciągi karty Bank Pekao + plan budżetu i rat z CSV + paragony Lidl & Biedronka
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/80 px-3 py-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={excludeTransfers}
              onChange={(e) => setExcludeTransfers(e.target.checked)}
              className="h-3.5 w-3.5 rounded accent-emerald-500"
            />
            Ukryj transfery (Revolut / spłaty)
          </label>

          <select
            value={month === 'latest' ? data.selected_month : month}
            onChange={(e) => setMonth(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm font-medium text-slate-100 focus:border-emerald-500 focus:outline-none"
          >
            <option value="all">Cały okres (wszystkie wyciągi)</option>
            {[...data.available_months].reverse().map((m) => (
              <option key={m} value={m}>
                {formatMonthPL(m)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Smart Alerts */}
      {data.alerts.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {data.alerts.map((al, i) => (
            <div
              key={i}
              className={`flex items-start gap-3 rounded-xl border p-4 ${
                al.type === 'warning'
                  ? 'border-amber-500/30 bg-amber-500/10 text-amber-100'
                  : 'border-sky-500/30 bg-sky-500/10 text-sky-100'
              }`}
            >
              {al.type === 'warning' ? (
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
              ) : (
                <Info className="mt-0.5 h-5 w-5 shrink-0 text-sky-400" />
              )}
              <div className="text-sm">
                <div className="font-semibold">{al.title}</div>
                <div className="mt-0.5 text-xs opacity-85">{al.detail}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Wydatki z karty</span>
            <CreditCard className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {formatPLN(kpis.card_spending)}
          </div>
          <div className="mt-1.5 flex items-center justify-between text-xs text-slate-400">
            <span>Zwroty / premie: -{formatPLN(kpis.cashback_and_refunds)}</span>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Lidl & Biedronka</span>
            <ShoppingBasket className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {formatPLN(kpis.lidl_total + kpis.biedronka_total)}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-slate-400">
            <span>
              Lidl: <strong className="text-slate-200">{formatPLN(kpis.lidl_total)}</strong> ({kpis.lidl_count}x)
            </span>
            <span>
              Biedronka: <strong className="text-slate-200">{formatPLN(kpis.biedronka_total)}</strong> ({kpis.biedronka_count}x)
            </span>
          </div>
        </div>

        <div
          onClick={() => onNavigate('budget')}
          className="cursor-pointer rounded-xl border border-slate-800 bg-[#111827] p-5 transition hover:border-slate-700"
        >
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Raty i Rachunki (CSV)</span>
            <CalendarClock className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {data.selected_month === 'all' ? 'Wybierz miesiąc' : formatPLN(kpis.planned_csv_total)}
          </div>
          <div className="mt-1.5 text-xs text-slate-400">
            {data.selected_month === 'all' ? (
              <span className="inline-flex items-center gap-1 text-cyan-400">
                Przejdź do harmonogramu rat <ArrowUpRight className="h-3 w-3" />
              </span>
            ) : (
              <span>
                Raty: <strong className="text-slate-200">{formatPLN(kpis.installments_month)}</strong> · Stałe:{' '}
                <strong className="text-slate-200">{formatPLN(kpis.fixed_bills_month)}</strong>
              </span>
            )}
          </div>
        </div>

        <div
          onClick={() => onNavigate('investments')}
          className="cursor-pointer rounded-xl border border-slate-800 bg-[#111827] p-5 transition hover:border-slate-700"
        >
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span>Portfel Inwestycji</span>
            <PiggyBank className="h-4 w-4 text-violet-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {formatPLN(kpis.investments_value)}
          </div>
          <div className="mt-1.5 text-xs text-slate-400">
            {kpis.investments_invested > 0 ? (
              <span>
                Wpłacono: {formatPLN(kpis.investments_invested)} (
                <span
                  className={
                    kpis.investments_value >= kpis.investments_invested
                      ? 'text-emerald-400'
                      : 'text-rose-400'
                  }
                >
                  {kpis.investments_value >= kpis.investments_invested ? '+' : ''}
                  {formatPLN(kpis.investments_value - kpis.investments_invested)}
                </span>
                )
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-violet-400">
                Dodaj przychody i inwestycje <ArrowUpRight className="h-3 w-3" />
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Monthly Trend */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-white">Trend miesięczny</h2>
              <p className="text-xs text-slate-400">Wydatki z karty vs planowane rachunki i raty (CSV)</p>
            </div>
            <TrendingUp className="h-4 w-4 text-slate-400" />
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.monthly_trend} barGap={6}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="month"
                  tickFormatter={(v) => formatMonthPL(v, true)}
                  stroke="#94a3b8"
                  fontSize={12}
                  tickLine={false}
                />
                <YAxis
                  stroke="#94a3b8"
                  fontSize={12}
                  tickLine={false}
                  tickFormatter={(v) => `${(v / 1000).toFixed(0)}k`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    border: '1px solid #334155',
                    borderRadius: '10px',
                    fontSize: '12px',
                  }}
                  formatter={(value: unknown, name: unknown) => [
                    formatPLN(Number(value)),
                    name === 'card_spending'
                      ? 'Wydatki z karty'
                      : name === 'planned_budget'
                        ? 'Budżet / Rachunki CSV'
                        : name === 'installments'
                          ? 'W tym raty'
                          : 'Przychody',
                  ]}
                  labelFormatter={(l) => formatMonthPL(String(l))}
                />
                <Bar dataKey="card_spending" fill="#10b981" radius={[6, 6, 0, 0]} maxBarSize={36} />
                <Bar dataKey="planned_budget" fill="#38bdf8" radius={[6, 6, 0, 0]} maxBarSize={36} />
                <Bar dataKey="installments" fill="#a855f7" radius={[6, 6, 0, 0]} maxBarSize={24} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Category Breakdown */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-white">Struktura wydatków</h2>
              <p className="text-xs text-slate-400">Podział wg kategorii w wybranym okresie</p>
            </div>
            <button
              onClick={() => onNavigate('categories')}
              className="text-xs font-medium text-emerald-400 hover:underline"
            >
              Reguły i limity →
            </button>
          </div>
          <div className="grid items-center gap-4 sm:grid-cols-2">
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={data.categories_breakdown.slice(0, 8)}
                    dataKey="amount"
                    nameKey="name"
                    innerRadius={52}
                    outerRadius={82}
                    paddingAngle={2}
                  >
                    {data.categories_breakdown.slice(0, 8).map((entry, idx) => (
                      <Cell key={idx} fill={entry.color} stroke="#111827" strokeWidth={2} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: '10px',
                      fontSize: '12px',
                    }}
                    formatter={(v: unknown) => formatPLN(Number(v))}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>

            <div className="max-h-56 space-y-2.5 overflow-y-auto pr-1">
              {data.categories_breakdown.map((cat) => {
                const pct = ((cat.amount / totalCatSpend) * 100).toFixed(1);
                return (
                  <div key={cat.name} className="text-xs">
                    <div className="flex items-center justify-between">
                      <span className="flex items-center gap-2 truncate text-slate-200">
                        <span
                          className="h-2.5 w-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: cat.color }}
                        />
                        <span className="truncate">{cat.name}</span>
                      </span>
                      <span className="ml-2 shrink-0 font-medium tabular-nums text-white">
                        {formatPLN(cat.amount)}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${Math.min(100, Number(pct))}%`,
                          backgroundColor: cat.color,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Top Merchants */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-white">Największe sklepy i odbiorcy</h2>
            <p className="text-xs text-slate-400">Top 10 miejsc wg łącznej kwoty transakcji</p>
          </div>
          <button
            onClick={() => onNavigate('transactions')}
            className="text-xs font-medium text-emerald-400 hover:underline"
          >
            Zobacz wszystkie transakcje →
          </button>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          {data.top_merchants.map((m, idx) => (
            <div
              key={m.merchant}
              className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-slate-900/50 px-4 py-2.5"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono text-slate-500">#{idx + 1}</span>
                  <span className="truncate text-sm font-medium text-slate-100">{m.merchant}</span>
                </div>
                <div className="mt-0.5 text-xs text-slate-400">
                  {m.category} · {m.count} transakcji
                </div>
              </div>
              <div className="ml-3 shrink-0 text-sm font-semibold tabular-nums text-white">
                {formatPLN(m.amount)}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
