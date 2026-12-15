import { useEffect, useState } from 'react';
import { Calendar, CheckCircle2, Plus, Scale } from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, formatMonthPL, formatPLN, MONTH_NUMBERS, MONTHS_SHORT } from '../lib/api';
import type { BudgetMatrix, InstallmentSchedule, PlanVsActual } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
}

const GROUP_LABELS: Record<string, string> = {
  fixed: 'Rachunki stałe',
  installment: 'Raty',
  utility: 'Media i paliwo',
  variable: 'Budżet zmienny',
};

export function BudgetView({ refreshKey, onNotify }: Props) {
  const [subtab, setSubtab] = useState<'installments' | 'plan_vs_actual' | 'matrix'>('installments');
  const [installments, setInstallments] = useState<InstallmentSchedule | null>(null);
  const [matrix, setMatrix] = useState<BudgetMatrix | null>(null);
  const [year, setYear] = useState<number>(2026);
  const [pvaMonth, setPvaMonth] = useState<string>('2026-11');
  const [pva, setPva] = useState<PlanVsActual | null>(null);

  // Add/edit budget entry form
  const [newItem, setNewItem] = useState('');
  const [newGroup, setNewGroup] = useState<'fixed' | 'utility' | 'installment' | 'variable'>('fixed');
  const [newMonth, setNewMonth] = useState<number>(12);
  const [newAmount, setNewAmount] = useState('');

  useEffect(() => {
    api.get<InstallmentSchedule>('/budget/installments').then(setInstallments);
  }, [refreshKey]);

  useEffect(() => {
    api.get<BudgetMatrix>(`/budget?year=${year}`).then(setMatrix);
  }, [year, refreshKey]);

  useEffect(() => {
    api.get<PlanVsActual>(`/budget/plan-vs-actual?month=${pvaMonth}`).then(setPva);
  }, [pvaMonth, refreshKey]);

  const handleSaveEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newItem.trim() || !newAmount) return;
    await api.post('/budget/entry', {
      year,
      month: newMonth,
      item_name: newItem.trim(),
      group_type: newGroup,
      amount: parseFloat(newAmount.replace(',', '.')),
    });
    onNotify(`Zapisano pozycję "${newItem}" (${year}-${String(newMonth).padStart(2, '0')}).`);
    setNewItem('');
    setNewAmount('');
    api.get<BudgetMatrix>(`/budget?year=${year}`).then(setMatrix);
    api.get<InstallmentSchedule>('/budget/installments').then(setInstallments);
  };

  const handleCellEdit = async (itemName: string, groupType: string, m: number, currentVal?: number) => {
    const raw = window.prompt(
      `Kwota w PLN dla "${itemName}" (${MONTHS_SHORT[m - 1]} ${year}). Wpisz -1 aby usunąć:`,
      currentVal !== undefined ? String(currentVal) : ''
    );
    if (raw === null) return;
    const val = parseFloat(raw.replace(',', '.'));
    if (Number.isNaN(val)) return;
    await api.post('/budget/entry', {
      year,
      month: m,
      item_name: itemName,
      group_type: groupType,
      amount: val,
    });
    api.get<BudgetMatrix>(`/budget?year=${year}`).then(setMatrix);
    api.get<InstallmentSchedule>('/budget/installments').then(setInstallments);
    onNotify('Zaktualizowano budżet.');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-white">Budżet, Rachunki i Raty</h1>
          <p className="text-sm text-slate-400">
            Dane zaimportowane z <span className="font-mono text-slate-300">Budżet - Wydatki.csv</span> (lata 2024–2028) oraz porównanie z kartą Pekao
          </p>
        </div>

        <div className="flex rounded-xl border border-slate-800 bg-slate-900 p-1 text-sm">
          {[
            { id: 'installments', label: 'Harmonogram Rat', icon: Calendar },
            { id: 'plan_vs_actual', label: 'Plan vs Karta', icon: Scale },
            { id: 'matrix', label: 'Tabela roczna (CSV)', icon: CheckCircle2 },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => setSubtab(t.id as typeof subtab)}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                subtab === t.id
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <t.icon className="h-3.5 w-3.5" />
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* TAB 1: INSTALLMENTS */}
      {subtab === 'installments' && installments && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="text-xs text-slate-400">Raty w bieżącym miesiącu ({installments.ref_month})</div>
              <div className="mt-1.5 text-2xl font-bold tabular-nums text-white">
                {formatPLN(installments.current_month_total)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="text-xs text-slate-400">Pozostało do spłaty (wszystkie raty)</div>
              <div className="mt-1.5 text-2xl font-bold tabular-nums text-amber-400">
                {formatPLN(installments.total_remaining)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="text-xs text-slate-400">Aktywne raty</div>
              <div className="mt-1.5 text-2xl font-bold text-emerald-400">
                {installments.schedules.filter((s) => s.active).length}{' '}
                <span className="text-sm font-normal text-slate-400">
                  / {installments.schedules.length} łącznie
                </span>
              </div>
            </div>
          </div>

          {/* Drop-off curve */}
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <h2 className="mb-1 text-base font-semibold text-white">
              Spadek obciążenia ratami w kolejnych miesiącach
            </h2>
            <p className="mb-4 text-xs text-slate-400">
              Prognoza miesięcznej sumy rat na podstawie kolumn z pliku CSV (aż do 2028 r.)
            </p>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={installments.timeline}>
                  <defs>
                    <linearGradient id="instGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#a855f7" stopOpacity={0.4} />
                      <stop offset="95%" stopColor="#a855f7" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="month"
                    tickFormatter={(v) => formatMonthPL(v, true)}
                    stroke="#94a3b8"
                    fontSize={11}
                  />
                  <YAxis stroke="#94a3b8" fontSize={11} tickFormatter={(v) => `${v} zł`} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: '10px',
                      fontSize: '12px',
                    }}
                    formatter={(v: unknown) => [formatPLN(Number(v)), 'Suma rat']}
                    labelFormatter={(l) => formatMonthPL(String(l))}
                  />
                  <Area
                    type="stepAfter"
                    dataKey="total"
                    stroke="#a855f7"
                    strokeWidth={2}
                    fill="url(#instGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Per-installment cards */}
          <div className="grid gap-4 md:grid-cols-2">
            {installments.schedules.map((sc) => (
              <div
                key={sc.item_name}
                className={`rounded-xl border p-4 ${
                  sc.active
                    ? 'border-slate-800 bg-[#111827]'
                    : 'border-emerald-900/40 bg-emerald-950/15 opacity-80'
                }`}
              >
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-semibold text-white">{sc.item_name}</h3>
                      {!sc.active && (
                        <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                          SPŁACONA
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-xs text-slate-400">
                      {sc.start_month} → {sc.end_month} ({sc.paid_months}/{sc.total_months} rat)
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-sm font-bold tabular-nums text-white">
                      {sc.active ? `${formatPLN(sc.current_month_amount)} / mc` : formatPLN(sc.total_amount)}
                    </div>
                    {sc.remaining_amount > 0 && (
                      <div className="text-xs text-amber-400">
                        Pozostało: {formatPLN(sc.remaining_amount)} ({sc.remaining_months} mc)
                      </div>
                    )}
                  </div>
                </div>
                <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full rounded-full ${sc.active ? 'bg-violet-500' : 'bg-emerald-500'}`}
                    style={{ width: `${sc.progress_pct}%` }}
                  />
                </div>
                <div className="mt-1.5 flex justify-between text-[11px] text-slate-400">
                  <span>Spłacono: {formatPLN(sc.paid_amount)}</span>
                  <span>{sc.progress_pct}%</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 2: PLAN VS ACTUAL */}
      {subtab === 'plan_vs_actual' && pva && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-sm text-slate-400">
              Porównanie planowanych wydatków z CSV / limitów kategorii z realnymi transakcjami na karcie Pekao
            </p>
            <select
              value={pvaMonth}
              onChange={(e) => setPvaMonth(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
            >
              {['2026-12', '2026-11', '2026-10', '2026-09', '2026-08', '2026-07'].map((m) => (
                <option key={m} value={m}>
                  {formatMonthPL(m)}
                </option>
              ))}
            </select>
          </div>

          <div className="grid gap-3">
            {pva.items.map((item) => {
              const over = item.planned > 0 && item.actual > item.planned;
              const pct = item.usage_pct ?? 0;
              return (
                <div key={item.category_id} className="rounded-xl border border-slate-800 bg-[#111827] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="h-3 w-3 rounded-full" style={{ backgroundColor: item.color }} />
                        <span className="font-semibold text-white">{item.category_name}</span>
                        <span className="text-xs text-slate-500">({item.planned_source})</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-4 text-sm tabular-nums">
                      <span className="text-slate-400">
                        Plan: <strong className="text-slate-200">{formatPLN(item.planned)}</strong>
                      </span>
                      <span className="text-slate-400">
                        Karta:{' '}
                        <strong className={over ? 'text-rose-400' : 'text-emerald-400'}>
                          {formatPLN(item.actual)}
                        </strong>
                      </span>
                      {item.planned > 0 && (
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                            over
                              ? 'bg-rose-500/15 text-rose-300'
                              : 'bg-emerald-500/15 text-emerald-300'
                          }`}
                        >
                          {over ? `+${formatPLN(Math.abs(item.diff))} ponad plan` : `${formatPLN(item.diff)} zapasu`}
                        </span>
                      )}
                    </div>
                  </div>
                  {item.planned > 0 && (
                    <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={`h-full rounded-full ${over ? 'bg-rose-500' : 'bg-emerald-500'}`}
                        style={{ width: `${Math.min(100, pct)}%` }}
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* TAB 3: YEAR MATRIX */}
      {subtab === 'matrix' && matrix && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              {matrix.available_years.map((y) => (
                <button
                  key={y}
                  onClick={() => setYear(y)}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                    y === year
                      ? 'bg-emerald-500 text-slate-950'
                      : 'border border-slate-800 bg-slate-900 text-slate-300 hover:bg-slate-800'
                  }`}
                >
                  {y}
                </button>
              ))}
            </div>
            <div className="text-sm text-slate-300">
              Suma roczna ({year}):{' '}
              <strong className="tabular-nums text-emerald-400">{formatPLN(matrix.year_grand_total)}</strong>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#111827]">
            <table className="w-full text-xs">
              <thead className="border-b border-slate-800 bg-slate-900/80 text-slate-400">
                <tr>
                  <th className="sticky left-0 bg-slate-900 px-3 py-2.5 text-left">Pozycja (kliknij kwotę by edytować)</th>
                  <th className="px-2 py-2.5 text-left">Typ</th>
                  {MONTHS_SHORT.map((ms) => (
                    <th key={ms} className="px-2 py-2.5 text-right">
                      {ms}
                    </th>
                  ))}
                  <th className="px-3 py-2.5 text-right text-slate-200">Rok</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {matrix.items.map((row) => (
                  <tr key={row.item_name} className="hover:bg-slate-800/35">
                    <td className="sticky left-0 bg-[#111827] px-3 py-2 font-medium text-slate-100">
                      {row.item_name}
                    </td>
                    <td className="px-2 py-2 text-slate-400">{GROUP_LABELS[row.group_type] ?? row.group_type}</td>
                    {MONTH_NUMBERS.map((m) => {
                      const val = row.months[String(m)];
                      return (
                        <td
                          key={m}
                          onClick={() => handleCellEdit(row.item_name, row.group_type, m, val)}
                          className="cursor-pointer px-2 py-2 text-right tabular-nums text-slate-300 hover:bg-emerald-500/15 hover:text-emerald-300"
                        >
                          {val !== undefined ? val.toFixed(0) : <span className="text-slate-700">·</span>}
                        </td>
                      );
                    })}
                    <td className="px-3 py-2 text-right font-semibold tabular-nums text-white">
                      {formatPLN(row.year_total)}
                    </td>
                  </tr>
                ))}
                <tr className="border-t-2 border-slate-700 bg-slate-900/70 font-semibold text-emerald-300">
                  <td className="sticky left-0 bg-slate-900 px-3 py-2.5">SUMA MIESIĘCZNA</td>
                  <td />
                  {MONTH_NUMBERS.map((m) => (
                    <td key={m} className="px-2 py-2.5 text-right tabular-nums">
                      {(matrix.monthly_totals[String(m)] ?? 0).toFixed(0)}
                    </td>
                  ))}
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatPLN(matrix.year_grand_total)}</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Add new row/entry */}
          <form
            onSubmit={handleSaveEntry}
            className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-[#111827] p-4"
          >
            <div>
              <label className="block text-xs text-slate-400">Nazwa pozycji / rachunku</label>
              <input
                value={newItem}
                onChange={(e) => setNewItem(e.target.value)}
                placeholder="np. Przedszkole, Rata rower..."
                className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400">Grupa</label>
              <select
                value={newGroup}
                onChange={(e) => setNewGroup(e.target.value as typeof newGroup)}
                className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-white"
              >
                <option value="fixed">Rachunki stałe</option>
                <option value="installment">Raty</option>
                <option value="utility">Media / Paliwo</option>
                <option value="variable">Zmienne</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400">Miesiąc ({year})</label>
              <select
                value={newMonth}
                onChange={(e) => setNewMonth(Number(e.target.value))}
                className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-white"
              >
                {MONTH_NUMBERS.map((m) => (
                  <option key={m} value={m}>
                    {MONTHS_SHORT[m - 1]}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400">Kwota (PLN)</label>
              <input
                type="number"
                step="0.01"
                value={newAmount}
                onChange={(e) => setNewAmount(e.target.value)}
                placeholder="0.00"
                className="mt-1 w-28 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-white"
              />
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-1.5 text-sm font-semibold text-slate-950 hover:bg-emerald-400"
            >
              <Plus className="h-4 w-4" /> Dodaj / Zapisz
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
