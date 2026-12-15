import { useEffect, useState } from 'react';
import { PiggyBank, Plus, RefreshCw, Trash2, TrendingUp, Wallet } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { api, formatPLN } from '../lib/api';
import type { Income, Investment } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
  onDataChanged: () => void;
}

interface EtfLot {
  id: number;
  purchase_date: string;
  date_label: string;
  portfolio: string;
  ticker: string;
  yahoo_symbol: string;
  currency: string;
  units: number;
  buy_price: number;
  current_price: number;
  fx_rate: number;
  cost_cur: number;
  value_cur: number;
  profit_cur: number;
  profit_pct: number;
  cost_pln: number;
  value_pln: number;
  profit_pln: number;
  notes: string;
}

interface EtfPortfolioAgg {
  portfolio: string;
  tickers: string[];
  lots_count: number;
  units: number;
  avg_buy_price: number;
  currency: string;
  cost_cur: number;
  value_cur: number;
  profit_cur: number;
  profit_pct: number;
  cost_pln: number;
  value_pln: number;
  profit_pln: number;
}

interface EtfData {
  lots: EtfLot[];
  portfolios: EtfPortfolioAgg[];
  quotes: Record<string, { symbol: string; price: number; currency: string; source: string; updated_at: string }>;
  summary: {
    total_units: number;
    total_cost_eur: number;
    total_value_eur: number;
    total_profit_eur: number;
    total_cost_pln: number;
    total_value_pln: number;
    total_profit_pln: number;
    total_profit_pct: number;
    fx_eur_pln: number;
  };
}

const ALLOC_COLORS = ['#10b981', '#38bdf8', '#a855f7', '#f59e0b', '#ec4899', '#14b8a6', '#f43f5e'];

function formatEUR(value: number | null | undefined): string {
  const v = value ?? 0;
  return new Intl.NumberFormat('pl-PL', {
    style: 'currency',
    currency: 'EUR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(v);
}

export function InvestmentsView({ refreshKey, onNotify, onDataChanged }: Props) {
  const [incomes, setIncomes] = useState<Income[]>([]);
  const [invData, setInvData] = useState<{
    items: Investment[];
    etf: EtfData;
    summary: {
      total_invested: number;
      total_value: number;
      total_profit_pln: number;
      total_profit_pct: number;
      allocation: Array<{ asset_type: string; value: number }>;
    };
  } | null>(null);

  const [etfFilter, setEtfFilter] = useState<string>('ALL');
  const [refreshingQuotes, setRefreshingQuotes] = useState(false);

  // Add ETF lot form
  const [lotDate, setLotDate] = useState(new Date().toISOString().slice(0, 10));
  const [lotPortfolio, setLotPortfolio] = useState('IKE');
  const [lotTicker, setLotTicker] = useState('WEBN');
  const [lotUnits, setLotUnits] = useState('');
  const [lotPrice, setLotPrice] = useState('');

  // Income form
  const [incDate, setIncDate] = useState(new Date().toISOString().slice(0, 10));
  const [incSource, setIncSource] = useState('');
  const [incAmount, setIncAmount] = useState('');
  const [incCat, setIncCat] = useState('Wynagrodzenie');

  // Other Investment form
  const [invName, setInvName] = useState('');
  const [invType, setInvType] = useState('Obligacje');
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

  const handleRefreshQuotes = async () => {
    setRefreshingQuotes(true);
    try {
      const res = await api.post<{ refresh: { updated: Record<string, { price: number }> } }>(
        '/investments/etf/refresh-quotes'
      );
      const count = Object.keys(res.refresh.updated || {}).length;
      onNotify(`Zaktualizowano ${count} kursów na żywo (Yahoo Finance + NBP).`);
      loadAll();
      onDataChanged();
    } finally {
      setRefreshingQuotes(false);
    }
  };

  const handleAddEtfLot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!lotUnits || !lotPrice || !lotTicker.trim()) return;
    await api.post('/investments/etf/lots', {
      purchase_date: lotDate,
      date_label: lotDate.split('-').reverse().join('.'),
      portfolio: lotPortfolio,
      ticker: lotTicker.trim().toUpperCase(),
      currency: 'EUR',
      units: parseFloat(lotUnits.replace(',', '.')),
      buy_price: parseFloat(lotPrice.replace(',', '.')),
    });
    setLotUnits('');
    setLotPrice('');
    onNotify(`Dodano zakup ${lotUnits} szt. ${lotTicker.toUpperCase()} (${lotPortfolio}).`);
    loadAll();
    onDataChanged();
  };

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
  const etf = invData?.etf;
  const visibleLots = (etf?.lots || []).filter((l) => etfFilter === 'ALL' || l.portfolio === etfFilter);
  const webnQuote = etf?.quotes?.['WEBN.DE'];
  const eurQuote = etf?.quotes?.['EURPLN'];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">Przychody, Oszczędności i Inwestycje</h1>
          <p className="text-sm text-slate-400">
            Portfel ETF (IKE / IKZE) z kursami na żywo (Yahoo Finance + NBP) oraz pozostałe aktywa i przychody
          </p>
        </div>

        <button
          onClick={handleRefreshQuotes}
          disabled={refreshingQuotes}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshingQuotes ? 'animate-spin' : ''}`} />
          Odśwież kursy ETF i EUR/PLN
        </button>
      </div>

      {/* Portfolio KPIs */}
      {invData && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Wartość całego portfela</span>
              <PiggyBank className="h-4 w-4 text-violet-400" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-white">
              {formatPLN(invData.summary.total_value)}
            </div>
            {etf && etf.summary.total_value_eur > 0 && (
              <div className="mt-1 text-xs text-slate-400">
                W tym ETF: {formatEUR(etf.summary.total_value_eur)} ({etf.summary.total_units} szt.)
              </div>
            )}
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="text-xs text-slate-400">Łącznie wpłacono (koszt zakupu)</div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-slate-200">
              {formatPLN(invData.summary.total_invested)}
            </div>
            {etf && etf.summary.total_cost_eur > 0 && (
              <div className="mt-1 text-xs text-slate-400">
                Koszt ETF: {formatEUR(etf.summary.total_cost_eur)}
              </div>
            )}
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
              {formatPLN(invData.summary.total_profit_pln)}{' '}
              <span className="text-base">({invData.summary.total_profit_pct}%)</span>
            </div>
            {etf && etf.summary.total_units > 0 && (
              <div className="mt-1 text-xs text-slate-400">
                ETF w EUR:{' '}
                <span className={etf.summary.total_profit_eur >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                  {etf.summary.total_profit_eur >= 0 ? '+' : ''}
                  {formatEUR(etf.summary.total_profit_eur)}
                </span>
              </div>
            )}
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Kursy rynkowe (na żywo)</span>
              <Wallet className="h-4 w-4 text-sky-400" />
            </div>
            <div className="mt-2 space-y-1 text-sm tabular-nums text-white">
              {webnQuote && (
                <div className="flex justify-between">
                  <span className="text-slate-400">WEBN.DE:</span>
                  <strong>{webnQuote.price.toFixed(3)} €</strong>
                </div>
              )}
              <div className="flex justify-between">
                <span className="text-slate-400">EUR / PLN (NBP):</span>
                <strong>{(eurQuote?.price ?? etf?.summary.fx_eur_pln ?? 0).toFixed(4)} zł</strong>
              </div>
              {webnQuote?.updated_at && (
                <div className="text-[10px] text-slate-500">Aktualizacja: {webnQuote.updated_at}</div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* IKE & IKZE ETF SECTION */}
      {etf && (
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-white">Portfel ETF — IKE & IKZE</h2>
              <p className="text-xs text-slate-400">
                Zaimportowane z <code>Budżet - ETF.csv</code> · wycena automatycznie przeliczana po bieżącym kursie rynkowym i kursie NBP
              </p>
            </div>
            <div className="flex rounded-lg border border-slate-800 bg-slate-900 p-1 text-xs">
              {['ALL', 'IKE', 'IKZE'].map((f) => (
                <button
                  key={f}
                  onClick={() => setEtfFilter(f)}
                  className={`rounded-md px-3 py-1 font-medium ${
                    etfFilter === f
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {f === 'ALL' ? 'Wszystkie' : f}
                </button>
              ))}
            </div>
          </div>

          {/* Per-portfolio cards (IKE / IKZE) */}
          {etf.portfolios.length > 0 && (
            <div className="grid gap-4 md:grid-cols-2">
              {etf.portfolios.map((pf) => (
                <div
                  key={pf.portfolio}
                  className="rounded-xl border border-slate-800 bg-slate-900/60 p-4"
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded-md px-2 py-0.5 text-xs font-bold ${
                            pf.portfolio === 'IKE'
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : 'bg-sky-500/20 text-sky-300'
                          }`}
                        >
                          {pf.portfolio}
                        </span>
                        <span className="font-semibold text-white">{pf.tickers.join(', ')}</span>
                        <span className="text-xs text-slate-400">({pf.lots_count} zakupów)</span>
                      </div>
                      <div className="mt-1.5 text-xs text-slate-400">
                        Posiadane jednostki: <strong className="text-slate-100">{pf.units} szt.</strong> · Śr. cena zakupu:{' '}
                        <strong className="tabular-nums text-slate-100">{pf.avg_buy_price.toFixed(3)} €</strong>
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-lg font-bold tabular-nums text-white">
                        {formatPLN(pf.value_pln)}
                      </div>
                      <div className="text-xs tabular-nums text-slate-400">{formatEUR(pf.value_cur)}</div>
                    </div>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-2.5 text-xs">
                    <span className="text-slate-400">
                      Koszt: <strong className="tabular-nums text-slate-200">{formatPLN(pf.cost_pln)}</strong> (
                      {formatEUR(pf.cost_cur)})
                    </span>
                    <span
                      className={`font-semibold tabular-nums ${
                        pf.profit_pln >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {pf.profit_pln >= 0 ? '+' : ''}
                      {formatPLN(pf.profit_pln)} ({pf.profit_cur >= 0 ? '+' : ''}
                      {formatEUR(pf.profit_cur)} · {pf.profit_pct >= 0 ? '+' : ''}
                      {pf.profit_pct}%)
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Lot-by-lot purchase table */}
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-900/80 text-slate-400">
                <tr>
                  <th className="px-3 py-2.5">Data</th>
                  <th className="px-3 py-2.5">Portfel</th>
                  <th className="px-3 py-2.5">Ticker</th>
                  <th className="px-3 py-2.5 text-right">Ilość</th>
                  <th className="px-3 py-2.5 text-right">Cena zakupu</th>
                  <th className="px-3 py-2.5 text-right">Kurs bieżący</th>
                  <th className="px-3 py-2.5 text-right">Wartość PLN</th>
                  <th className="px-3 py-2.5 text-right">Zysk EUR</th>
                  <th className="px-3 py-2.5 text-right">Zysk %</th>
                  <th className="px-3 py-2.5 text-right">Zysk PLN</th>
                  <th className="px-2 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {visibleLots.map((lot) => (
                  <tr key={lot.id} className="hover:bg-slate-800/35">
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-slate-300">{lot.date_label}</td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                          lot.portfolio === 'IKE'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : 'bg-sky-500/20 text-sky-300'
                        }`}
                      >
                        {lot.portfolio}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-semibold text-white">{lot.ticker}</td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-200">{lot.units}</td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-300">
                      {lot.buy_price.toFixed(3)} €
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-300">
                      {lot.current_price.toFixed(3)} €
                    </td>
                    <td className="px-3 py-2 text-right font-medium tabular-nums text-white">
                      {formatPLN(lot.value_pln)}
                    </td>
                    <td
                      className={`px-3 py-2 text-right tabular-nums ${
                        lot.profit_cur >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {lot.profit_cur >= 0 ? '+' : ''}
                      {formatEUR(lot.profit_cur)}
                    </td>
                    <td
                      className={`px-3 py-2 text-right tabular-nums ${
                        lot.profit_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {lot.profit_pct >= 0 ? '+' : ''}
                      {lot.profit_pct}%
                    </td>
                    <td
                      className={`px-3 py-2 text-right font-semibold tabular-nums ${
                        lot.profit_pln >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {lot.profit_pln >= 0 ? '+' : ''}
                      {formatPLN(lot.profit_pln)}
                    </td>
                    <td className="px-2 py-2 text-right">
                      <button
                        onClick={async () => {
                          await api.delete(`/investments/etf/lots/${lot.id}`);
                          loadAll();
                          onDataChanged();
                        }}
                        className="text-slate-500 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
                {visibleLots.length === 0 && (
                  <tr>
                    <td colSpan={11} className="px-4 py-6 text-center text-slate-400">
                      Brak zakupów ETF w tym filtrze. Dodaj nowy zakup poniżej lub wgraj plik <code>Budżet - ETF.csv</code>.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {/* Add new ETF purchase lot */}
          <form onSubmit={handleAddEtfLot} className="flex flex-wrap items-end gap-2.5 border-t border-slate-800 pt-4">
            <div>
              <label className="block text-[11px] text-slate-400">Data zakupu</label>
              <input
                type="date"
                value={lotDate}
                onChange={(e) => setLotDate(e.target.value)}
                className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">Portfel</label>
              <select
                value={lotPortfolio}
                onChange={(e) => setLotPortfolio(e.target.value)}
                className="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              >
                <option value="IKE">IKE</option>
                <option value="IKZE">IKZE</option>
                <option value="Zwykłe">Zwykłe</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">Ticker</label>
              <input
                value={lotTicker}
                onChange={(e) => setLotTicker(e.target.value)}
                placeholder="WEBN"
                className="mt-1 w-24 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs uppercase text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">Ilość (szt.)</label>
              <input
                type="number"
                step="0.0001"
                value={lotUnits}
                onChange={(e) => setLotUnits(e.target.value)}
                placeholder="50"
                className="mt-1 w-24 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">Cena zakupu (EUR)</label>
              <input
                type="number"
                step="0.001"
                value={lotPrice}
                onChange={(e) => setLotPrice(e.target.value)}
                placeholder="12.60"
                className="mt-1 w-28 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              />
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
            >
              <Plus className="h-3.5 w-3.5" /> Dodaj zakup ETF
            </button>
          </form>
        </div>
      )}

      {/* Other Investments + Allocation Donut */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-8">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <h2 className="mb-4 text-base font-semibold text-white">Pozostałe Inwestycje i Oszczędności</h2>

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
              <p className="text-xs text-slate-400">
                Możesz tu dopisać obligacje skarbowe (EDO/COI), konta oszczędnościowe, lokaty, krypto lub poduszkę gotówkową.
              </p>
            )}

            <form onSubmit={addInvestment} className="mt-5 grid gap-3 border-t border-slate-800 pt-4 sm:grid-cols-5">
              <input
                value={invName}
                onChange={(e) => setInvName(e.target.value)}
                placeholder="Nazwa (np. Obligacje EDO, Poduszka)"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white sm:col-span-2"
              />
              <select
                value={invType}
                onChange={(e) => setInvType(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              >
                {['Obligacje', 'Konto oszczędnościowe', 'Lokata', 'Akcje', 'ETF', 'Krypto', 'Gotówka', 'Inne'].map((t) => (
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
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-700 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-600 sm:col-span-5 sm:w-fit"
              >
                <Plus className="h-4 w-4" /> Dodaj pozycję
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
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">Przychody miesięczne</h2>
          <span className="text-xs text-slate-400">
            Łącznie: <strong className="tabular-nums text-sky-300">{formatPLN(totalIncomes)}</strong>
          </span>
        </div>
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
