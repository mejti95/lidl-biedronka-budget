import { useEffect, useState } from 'react';
import { PiggyBank, Plus, Trash2, TrendingUp, Wallet } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { api, formatPLN } from '../lib/api';
import type { Income, Investment } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
  onDataChanged: () => void;
}

const ALLOC_COLORS = ['#10b981', '#38bdf8', '#a855f7', '#f59e0b', '#ec4899', '#14b8a6', '#f43f5e'];

export function InvestmentsView({ refreshKey, onNotify, onDataChanged }: Props) {
  const [incomes, setIncomes] = useState<Income[]>([]);
  const [invData, setInvData] = useState<{
    items: Investment[];
    summary: {
      total_invested: number;
      total_value: number;
      total_profit_pln: number;
      total_profit_pct: number;
      allocation: Array<{ asset_type: string; value: number }>;
    };
  } | null>(null);

  // Income form
  const [incDate, setIncDate] = useState(new Date().toISOString().slice(0, 10));
  const [incSource, setIncSource] = useState('');
  const [incAmount, setIncAmount] = useState('');
  const [incCat, setIncCat] = useState('Wynagrodzenie');

  // Investment form
  const [invName, setInvName] = useState('');
  const [invType, setInvType] = useState('ETF');
  const [invTicker, setInvTicker] = useState('');
  const [invInvested, setInvInvested] = useState('');
  const [invValue, setInvValue] = useState('');

  const loadAll = () => {
    api.get<Income[]>('/incomes').then(setIncomes);
    api.get<typeof invData>('/investments').then(setInvData);
  };

  useEffect(() => {
    loadAll();
  }, [refreshKey]);

  const addIncome = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!incSource.trim() || !incAmount) return;
    await api.post('/incomes', {
      date: incDate,
      source_name: incSource.trim(),
      amount: parseFloat(incAmount.replace(',', '.')),
      category: incCat,
    });
    setIncSource('');
    setIncAmount('');
    onNotify('Dodano przychód.');
    loadAll();
    onDataChanged();
  };

  const addInvestment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!invName.trim()) return;
    const invAmt = parseFloat((invInvested || '0').replace(',', '.'));
    const curVal = parseFloat((invValue || invInvested || '0').replace(',', '.'));
    await api.post('/investments', {
      name: invName.trim(),
      asset_type: invType,
      ticker: invTicker.trim(),
      invested_amount: invAmt,
      current_value: curVal,
    });
    setInvName('');
    setInvTicker('');
    setInvInvested('');
    setInvValue('');
    onNotify('Dodano pozycję inwestycyjną.');
    loadAll();
    onDataChanged();
  };

  const handleContribution = async (inv: Investment) => {
    const amtStr = window.prompt(`Kwota wpłaty (+) lub wypłaty (-) w PLN dla "${inv.name}":`, '1000');
    if (!amtStr) return;
    const amt = parseFloat(amtStr.replace(',', '.'));
    if (Number.isNaN(amt)) return;
    const valStr = window.prompt(
      `Aktualna wycena całej pozycji po wpłacie (zostaw puste by dodać ${amt} zł do obecnej):`,
      String(inv.current_value + amt)
    );
    const valueAfter = valStr ? parseFloat(valStr.replace(',', '.')) : undefined;
    await api.post(`/investments/${inv.id}/contributions`, {
      date: new Date().toISOString().slice(0, 10),
      amount: amt,
      value_after: valueAfter,
    });
    onNotify(`Zarejestrowano wpłatę dla "${inv.name}".`);
    loadAll();
    onDataChanged();
  };

  const handleUpdateValue = async (inv: Investment) => {
    const valStr = window.prompt(`Nowa bieżąca wycena (PLN) dla "${inv.name}":`, String(inv.current_value));
    if (!valStr) return;
    const val = parseFloat(valStr.replace(',', '.'));
    if (Number.isNaN(val)) return;
    await api.patch(`/investments/${inv.id}`, { current_value: val });
    onNotify(`Zaktualizowano wycenę "${inv.name}".`);
    loadAll();
    onDataChanged();
  };

  const totalIncomes = incomes.reduce((a, b) => a + b.amount, 0);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-white">Przychody, Oszczędności i Inwestycje</h1>
        <p className="text-sm text-slate-400">
          Rejestr miesięcznych przychodów oraz portfel inwestycji (IKE/IKZE, ETF, obligacje, gotówka)
        </p>
      </div>

      {/* Portfolio KPIs */}
      {invData && (
        <div className="grid gap-4 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Wartość portfela</span>
              <PiggyBank className="h-4 w-4 text-violet-400" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-white">
              {formatPLN(invData.summary.total_value)}
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="text-xs text-slate-400">Łącznie wpłacono</div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-slate-200">
              {formatPLN(invData.summary.total_invested)}
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Wynik (Zysk / Strata)</span>
              <TrendingUp className="h-4 w-4 text-emerald-400" />
            </div>
            <div
              className={`mt-2 text-2xl font-bold tabular-nums ${
                invData.summary.total_profit_pln >= 0 ? 'text-emerald-400' : 'text-rose-400'
              }`}
            >
              {invData.summary.total_profit_pln >= 0 ? '+' : ''}
              {formatPLN(invData.summary.total_profit_pln)} ({invData.summary.total_profit_pct}%)
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Zarejestrowane przychody</span>
              <Wallet className="h-4 w-4 text-sky-400" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-sky-300">{formatPLN(totalIncomes)}</div>
          </div>
        </div>
      )}

      {/* Investments section */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-8">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <h2 className="mb-4 text-base font-semibold text-white">Portfel Inwestycji i Oszczędności</h2>

            {invData && invData.items.length > 0 ? (
              <div className="space-y-3">
                {invData.items.map((inv) => (
                  <div
                    key={inv.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-white">{inv.name}</span>
                        <span className="rounded bg-violet-500/20 px-2 py-0.5 text-[10px] font-medium text-violet-300">
                          {inv.asset_type}
                        </span>
                        {inv.ticker && <span className="font-mono text-xs text-slate-400">{inv.ticker}</span>}
                      </div>
                      <div className="mt-1 text-xs text-slate-400">
                        Wpłacono: {formatPLN(inv.invested_amount)} · Wynik:{' '}
                        <span className={inv.profit_pln >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          {inv.profit_pln >= 0 ? '+' : ''}
                          {formatPLN(inv.profit_pln)} ({inv.profit_pct}%)
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="mr-2 text-base font-bold tabular-nums text-white">
                        {formatPLN(inv.current_value)}
                      </span>
                      <button
                        onClick={() => handleContribution(inv)}
                        className="rounded-lg bg-emerald-500/20 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/30"
                      >
                        + Wpłata
                      </button>
                      <button
                        onClick={() => handleUpdateValue(inv)}
                        className="rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
                      >
                        Wycena
                      </button>
                      <button
                        onClick={async () => {
                          await api.delete(`/investments/${inv.id}`);
                          loadAll();
                          onDataChanged();
                        }}
                        className="rounded p-1 text-slate-500 hover:text-rose-400"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-400">
                Dodaj swoje pierwsze konto oszczędnościowe, IKE/IKZE, ETF lub obligacje poniżej.
              </p>
            )}

            {/* Add investment form */}
            <form onSubmit={addInvestment} className="mt-5 grid gap-3 border-t border-slate-800 pt-4 sm:grid-cols-5">
              <input
                value={invName}
                onChange={(e) => setInvName(e.target.value)}
                placeholder="Nazwa (np. IKE XTB, Obligacje EDO)"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white sm:col-span-2"
              />
              <select
                value={invType}
                onChange={(e) => setInvType(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              >
                {['ETF', 'Obligacje', 'IKE / IKZE', 'Akcje', 'Konto oszczędnościowe', 'Lokata', 'Krypto', 'Gotówka', 'Inne'].map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <input
                type="number"
                step="0.01"
                value={invInvested}
                onChange={(e) => setInvInvested(e.target.value)}
                placeholder="Wpłacono PLN"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <input
                type="number"
                step="0.01"
                value={invValue}
                onChange={(e) => setInvValue(e.target.value)}
                placeholder="Wartość PLN"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 sm:col-span-5 sm:w-fit"
              >
                <Plus className="h-4 w-4" /> Dodaj inwestycję
              </button>
            </form>
          </div>
        </div>

        {/* Allocation Donut */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-4">
          <h2 className="mb-3 text-base font-semibold text-white">Alokacja portfela</h2>
          {invData && invData.summary.allocation.length > 0 ? (
            <>
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={invData.summary.allocation}
                      dataKey="value"
                      nameKey="asset_type"
                      innerRadius={50}
                      outerRadius={80}
                    >
                      {invData.summary.allocation.map((_, i) => (
                        <Cell key={i} fill={ALLOC_COLORS[i % ALLOC_COLORS.length]} stroke="#111827" strokeWidth={2} />
                      ))}
                    </Pie>
                    <Tooltip formatter={(v: unknown) => formatPLN(Number(v))} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-2 space-y-1.5 text-xs">
                {invData.summary.allocation.map((a, i) => (
                  <div key={a.asset_type} className="flex justify-between">
                    <span className="flex items-center gap-2 text-slate-300">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: ALLOC_COLORS[i % ALLOC_COLORS.length] }}
                      />
                      {a.asset_type}
                    </span>
                    <span className="font-semibold tabular-nums text-white">{formatPLN(a.value)}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="flex h-52 items-center justify-center text-xs text-slate-500">
              Brak aktywów w portfelu
            </div>
          )}
        </div>
      </div>

      {/* Incomes Section */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
        <h2 className="mb-4 text-base font-semibold text-white">Przychody miesięczne</h2>
        <form onSubmit={addIncome} className="mb-4 flex flex-wrap items-end gap-3">
          <div>
            <label className="block text-xs text-slate-400">Data</label>
            <input
              type="date"
              value={incDate}
              onChange={(e) => setIncDate(e.target.value)}
              className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400">Źródło</label>
            <input
              value={incSource}
              onChange={(e) => setIncSource(e.target.value)}
              placeholder="np. Wypłata, Premia, Faktura..."
              className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400">Kategoria</label>
            <select
              value={incCat}
              onChange={(e) => setIncCat(e.target.value)}
              className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              {['Wynagrodzenie', 'Premia', 'Działalność', 'Dywidendy / Odsetki', 'Zwrot', 'Inne'].map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400">Kwota (PLN)</label>
            <input
              type="number"
              step="0.01"
              value={incAmount}
              onChange={(e) => setIncAmount(e.target.value)}
              placeholder="0.00"
              className="mt-1 w-32 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
          </div>
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
          >
            <Plus className="h-4 w-4" /> Dodaj przychód
          </button>
        </form>

        {incomes.length > 0 && (
          <div className="divide-y divide-slate-800/70 text-xs">
            {incomes.map((inc) => (
              <div key={inc.id} className="flex items-center justify-between py-2.5">
                <div className="flex items-center gap-3">
                  <span className="font-mono text-slate-400">{inc.date}</span>
                  <span className="font-medium text-white">{inc.source_name}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">
                    {inc.category}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-semibold tabular-nums text-emerald-400">+{formatPLN(inc.amount)}</span>
                  <button
                    onClick={async () => {
                      await api.delete(`/incomes/${inc.id}`);
                      loadAll();
                      onDataChanged();
                    }}
                    className="text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
