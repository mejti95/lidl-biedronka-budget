import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Download,
  FileText,
  KeyRound,
  Printer,
  RefreshCw,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, formatMonthPL, formatPLN } from '../lib/api';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
}

interface ReportListItem {
  month: string;
  month_label: string;
  card_spent: number;
  card_diff_pct: number | null;
  groceries_spent: number;
  groceries_discount: number;
  has_ai_summary: boolean;
  ai_source: string;
  updated_at: string;
}

interface ReportMetrics {
  month: string;
  month_label: string;
  prev_month: string;
  prev_month_label: string;
  card: {
    spent: number;
    prev_spent: number;
    spent_diff_pln: number;
    spent_diff_pct: number | null;
    cashback: number;
    net_spent: number;
    tx_count: number;
    revolut: number;
    dt_fees: number;
    top_transactions: Array<{ date: string; merchant: string; category: string; amount: number }>;
  };
  categories_mom: Array<{
    name: string;
    color: string;
    current: number;
    previous: number;
    diff_pln: number;
    diff_pct: number | null;
    count: number;
    budget: number | null;
    over_budget: boolean;
  }>;
  budget: {
    csv_total: number;
    fixed: number;
    installments: number;
    utilities: number;
    variable: number;
    active_installments: Array<{ name: string; amount: number }>;
  };
  income_total: number;
  groceries: {
    total_spent: number;
    prev_total_spent: number;
    diff_pct: number | null;
    total_discount: number;
    receipts_count: number;
    avg_basket: number;
    lidl_spent: number;
    lidl_count: number;
    lidl_discount: number;
    biedronka_spent: number;
    biedronka_count: number;
    biedronka_discount: number;
    by_category: Array<{ category: string; spent: number; discount: number; items_count: number }>;
    top_products: Array<{ display_name: string; product_category: string; buy_count: number; spent: number; avg_price: number }>;
    price_movers: Array<{ display_name: string; earlier_avg: number; month_avg: number; change_pct: number }>;
  };
  etf_month: {
    units_bought: number;
    cost_eur: number;
    lots: Array<{ portfolio: string; ticker: string; units: number; buy_price: number }>;
  };
  highlights: Array<{ level: 'warning' | 'good'; title: string; detail: string }>;
}

interface ReportDetail {
  month: string;
  saved: boolean;
  metrics: ReportMetrics;
  ai_summary: string;
  ai_source: string;
  updated_at: string | null;
}

function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, idx) =>
    p.startsWith('**') && p.endsWith('**') ? (
      <strong key={idx} className="font-semibold text-white">
        {p.slice(2, -2)}
      </strong>
    ) : (
      <span key={idx}>{p}</span>
    )
  );
}

function SimpleMarkdown({ content }: { content: string }) {
  const lines = content.split('\n');
  return (
    <div className="space-y-2 text-sm leading-relaxed text-slate-200">
      {lines.map((line, idx) => {
        const t = line.trim();
        if (!t) return <div key={idx} className="h-1" />;
        if (t.startsWith('### ') || t.startsWith('## ')) {
          return (
            <h3 key={idx} className="pt-2 text-sm font-bold text-emerald-300">
              {renderInlineBold(t.replace(/^#{2,3}\s+/, ''))}
            </h3>
          );
        }
        if (t.startsWith('- ') || t.startsWith('* ')) {
          return (
            <div key={idx} className="flex items-start gap-2 pl-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
              <span>{renderInlineBold(t.slice(2))}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineBold(t)}</p>;
      })}
    </div>
  );
}

export function ReportsView({ refreshKey, onNotify }: Props) {
  const [reportsList, setReportsList] = useState<ReportListItem[]>([]);
  const [availableMonths, setAvailableMonths] = useState<string[]>([]);
  const [selectedMonth, setSelectedMonth] = useState<string>('');
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [geminiCfg, setGeminiCfg] = useState<{ configured: boolean; source: string; model: string }>({
    configured: false,
    source: 'none',
    model: 'gemini-2.5-flash',
  });

  const [busy, setBusy] = useState(false);
  const [showGeminiConfig, setShowGeminiConfig] = useState(false);
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [modelInput, setModelInput] = useState('gemini-2.5-flash');

  const loadList = () => {
    api
      .get<{
        reports: ReportListItem[];
        available_months: string[];
        gemini: { configured: boolean; source: string; model: string };
      }>('/reports')
      .then((res) => {
        setReportsList(res.reports);
        setAvailableMonths(res.available_months);
        setGeminiCfg(res.gemini);
        setModelInput(res.gemini.model || 'gemini-2.5-flash');
        if (!selectedMonth) {
          // Prefer latest saved report, otherwise latest completed month (e.g. 2026-11)
          const nowYm = new Date().toISOString().slice(0, 7);
          const completed = res.available_months.filter((m) => m < nowYm);
          const pick = res.reports[0]?.month || completed[0] || res.available_months[0] || '2026-11';
          setSelectedMonth(pick);
        }
      });
  };

  useEffect(() => {
    loadList();
  }, [refreshKey]);

  useEffect(() => {
    if (!selectedMonth) return;
    api.get<ReportDetail>(`/reports/${selectedMonth}`).then(setDetail);
  }, [selectedMonth, refreshKey]);

  const handleGenerate = async () => {
    if (!selectedMonth) return;
    setBusy(true);
    try {
      const res = await api.post<{ ai_source: string; ai_error?: string | null }>(
        `/reports/${selectedMonth}/generate?use_ai=true`
      );
      if (res.ai_error) {
        onNotify(`Wygenerowano dane raportu, ale Gemini API zwróciło błąd: ${res.ai_error}`);
      } else {
        onNotify(
          res.ai_source === 'gemini'
            ? `Wygenerowano raport za ${formatMonthPL(selectedMonth)} z komentarzem Gemini AI!`
            : `Zapisano zaktualizowany raport za ${formatMonthPL(selectedMonth)}.`
        );
      }
      loadList();
      api.get<ReportDetail>(`/reports/${selectedMonth}`).then(setDetail);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveGemini = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.post('/reports/gemini-config', {
      api_key: apiKeyInput.trim() || undefined,
      model: modelInput,
    });
    setApiKeyInput('');
    setShowGeminiConfig(false);
    onNotify('Zapisano konfigurację Gemini API lokalnie na Raspberry Pi.');
    loadList();
  };

  const savedSet = new Set(reportsList.map((r) => r.month));
  const m = detail?.metrics;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-white">Raporty Miesięczne</h1>
          <p className="text-sm text-slate-400">
            Automatyczne podsumowania zakończonych miesięcy (2. dnia każdego miesiąca) · porównanie m/m, anomalie, inflacja cen i komentarz AI
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedMonth}
            onChange={(e) => setSelectedMonth(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-100"
          >
            {availableMonths.map((ym) => (
              <option key={ym} value={ym}>
                {formatMonthPL(ym)} {savedSet.has(ym) ? '✓' : '(podgląd)'}
              </option>
            ))}
          </select>

          <button
            onClick={handleGenerate}
            disabled={busy || !selectedMonth}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
            {busy ? 'Generuję...' : 'Generuj / Odśwież'}
          </button>

          {selectedMonth && (
            <>
              <a
                href={`/api/reports/${selectedMonth}/markdown`}
                download={`raport-${selectedMonth}.md`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
              >
                <Download className="h-3.5 w-3.5" /> .md
              </a>
              <button
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
              >
                <Printer className="h-3.5 w-3.5" /> Drukuj / PDF
              </button>
            </>
          )}

          <button
            onClick={() => setShowGeminiConfig((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium ${
              geminiCfg.configured
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                : 'border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800'
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            {geminiCfg.configured ? `Gemini AI (${geminiCfg.model})` : 'Podłącz Gemini API'}
          </button>
        </div>
      </div>

      {/* Optional Gemini API Settings Panel */}
      {showGeminiConfig && (
        <form
          onSubmit={handleSaveGemini}
          className="rounded-xl border border-slate-700 bg-[#111827] p-4 space-y-3 text-xs"
        >
          <div className="flex items-center justify-between">
            <div className="font-semibold text-white">
              Automatyczny komentarz AI na Raspberry Pi (opcjonalny klucz Gemini API)
            </div>
            {geminiCfg.configured && (
              <button
                type="button"
                onClick={async () => {
                  await api.delete('/reports/gemini-config');
                  onNotify('Usunięto klucz Gemini API z bazy.');
                  loadList();
                }}
                className="text-rose-400 underline"
              >
                Usuń klucz
              </button>
            )}
          </div>
          <p className="text-slate-400">
            Darmowy klucz możesz wygenerować w Google AI Studio (<code>aistudio.google.com/apikey</code>). Do modelu wysyłane są{' '}
            <strong>wyłącznie zagregowane liczby</strong> (kategorie, sumy, zmiany cen) — nigdy adresy, nazwiska ani numery kont.
          </p>
          <div className="flex flex-wrap gap-2">
            <input
              type="password"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder={geminiCfg.configured ? '•••••••• (klucz zapisany — wpisz aby zmienić)' : 'Wklej GEMINI_API_KEY (AIza...)'}
              className="min-w-[260px] flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <select
              value={modelInput}
              onChange={(e) => setModelInput(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            >
              <option value="gemini-2.5-flash">gemini-2.5-flash (szybki, darmowy tier)</option>
              <option value="gemini-2.5-pro">gemini-2.5-pro (głębsza analiza)</option>
            </select>
            <button
              type="submit"
              className="rounded-lg bg-emerald-500 px-4 py-1.5 font-semibold text-slate-950 hover:bg-emerald-400"
            >
              Zapisz
            </button>
          </div>
        </form>
      )}

      {/* Saved Reports Quick Switcher */}
      {reportsList.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {reportsList.map((r) => (
            <button
              key={r.month}
              onClick={() => setSelectedMonth(r.month)}
              className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs transition ${
                selectedMonth === r.month
                  ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-200'
                  : 'border-slate-800 bg-[#111827] text-slate-300 hover:border-slate-700'
              }`}
            >
              <FileText className="h-3.5 w-3.5 text-emerald-400" />
              <span className="font-medium">{r.month_label}</span>
              <span className="tabular-nums text-slate-400">{formatPLN(r.card_spent)}</span>
              {r.has_ai_summary && (
                <Sparkles className="h-3 w-3 text-violet-400" />
              )}
            </button>
          ))}
        </div>
      )}

      {m && (
        <div className="space-y-6">
          {/* Executive KPI Strip */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Wydatki z karty ({m.month_label})</span>
                {m.card.spent_diff_pct !== null && (
                  <span
                    className={`inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                      m.card.spent_diff_pct > 0
                        ? 'bg-rose-500/15 text-rose-300'
                        : 'bg-emerald-500/15 text-emerald-300'
                    }`}
                  >
                    {m.card.spent_diff_pct > 0 ? (
                      <TrendingUp className="h-3 w-3" />
                    ) : (
                      <TrendingDown className="h-3 w-3" />
                    )}
                    {m.card.spent_diff_pct > 0 ? '+' : ''}
                    {m.card.spent_diff_pct}%
                  </span>
                )}
              </div>
              <div className="mt-2 text-2xl font-bold tabular-nums text-white">
                {formatPLN(m.card.spent)}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                Poprzednio ({m.prev_month_label}): {formatPLN(m.card.prev_spent)} · {m.card.tx_count} trans.
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Lidl & Biedronka (paragony)</span>
                {m.groceries.diff_pct !== null && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                      m.groceries.diff_pct > 0
                        ? 'bg-amber-500/15 text-amber-300'
                        : 'bg-emerald-500/15 text-emerald-300'
                    }`}
                  >
                    {m.groceries.diff_pct > 0 ? '+' : ''}
                    {m.groceries.diff_pct}%
                  </span>
                )}
              </div>
              <div className="mt-2 text-2xl font-bold tabular-nums text-white">
                {formatPLN(m.groceries.total_spent)}
              </div>
              <div className="mt-1 text-xs text-emerald-400">
                Rabaty: -{formatPLN(m.groceries.total_discount)} ({m.groceries.receipts_count} wizyt)
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="text-xs text-slate-400">Rachunki stałe i Raty (CSV)</div>
              <div className="mt-2 text-2xl font-bold tabular-nums text-white">
                {formatPLN(m.budget.csv_total)}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                Raty: <strong className="text-slate-200">{formatPLN(m.budget.installments)}</strong> · Stałe:{' '}
                <strong className="text-slate-200">{formatPLN(m.budget.fixed)}</strong>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="text-xs text-slate-400">Zakupy ETF & Prowizje</div>
              <div className="mt-2 text-2xl font-bold tabular-nums text-emerald-400">
                {m.etf_month.units_bought > 0 ? `${m.etf_month.units_bought} szt. ETF` : '0 szt. ETF'}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                {m.etf_month.cost_eur > 0
                  ? `Zainwestowano: ${m.etf_month.cost_eur.toFixed(2)} €`
                  : 'Brak zakupów ETF w tym miesiącu'}
                {m.card.dt_fees > 0 && (
                  <span className="ml-2 text-rose-400">· Prowizje DT: {formatPLN(m.card.dt_fees)}</span>
                )}
              </div>
            </div>
          </div>

          {/* AI / Agent Narrative Summary */}
          <div className="rounded-xl border border-violet-500/30 bg-gradient-to-br from-violet-950/30 via-[#111827] to-[#111827] p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Bot className="h-5 w-5 text-violet-400" />
                <h2 className="text-base font-semibold text-white">Komentarz i rekomendacje AI</h2>
                {detail?.ai_source && detail.ai_source !== 'none' && (
                  <span className="rounded-full bg-violet-500/20 px-2.5 py-0.5 text-[11px] font-medium text-violet-300">
                    {detail.ai_source === 'gemini' ? 'Gemini AI (auto)' : 'Analiza Agenta'}
                  </span>
                )}
              </div>
              {detail?.updated_at && (
                <span className="text-[11px] text-slate-500">Zaktualizowano: {detail.updated_at}</span>
              )}
            </div>

            {detail?.ai_summary ? (
              <SimpleMarkdown content={detail.ai_summary} />
            ) : (
              <div className="text-xs text-slate-400">
                Brak wygenerowanego komentarza AI dla tego miesiąca. Podłącz bezpłatny klucz{' '}
                <strong>Gemini API</strong> przyciskiem powyżej i kliknij <strong>Generuj / Odśwież</strong>, albo poproś mnie w czacie o wygenerowanie analizy za {m.month_label}!
              </div>
            )}
          </div>

          {/* Deterministic Highlights */}
          {m.highlights.length > 0 && (
            <div className="grid gap-3 md:grid-cols-2">
              {m.highlights.map((h, i) => (
                <div
                  key={i}
                  className={`flex items-start gap-3 rounded-xl border p-4 text-xs ${
                    h.level === 'warning'
                      ? 'border-amber-500/30 bg-amber-500/10 text-amber-100'
                      : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-100'
                  }`}
                >
                  {h.level === 'warning' ? (
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                  ) : (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  )}
                  <div>
                    <div className="font-semibold">{h.title}</div>
                    <div className="mt-0.5 opacity-85">{h.detail}</div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Category MoM Chart + Table */}
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-6">
              <h2 className="mb-3 text-base font-semibold text-white">
                Kategorie: {m.month_label} vs {m.prev_month_label}
              </h2>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={m.categories_mom.slice(0, 8)} layout="vertical" margin={{ left: 10 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                    <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                    <YAxis dataKey="name" type="category" stroke="#cbd5e1" fontSize={11} width={130} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                      formatter={(v: unknown, n: unknown) => [
                        formatPLN(Number(v)),
                        n === 'current' ? m.month_label : m.prev_month_label,
                      ]}
                    />
                    <Legend
                      formatter={(v) => (v === 'current' ? m.month_label : m.prev_month_label)}
                      wrapperStyle={{ fontSize: '11px' }}
                    />
                    <Bar dataKey="previous" fill="#475569" radius={[0, 4, 4, 0]} />
                    <Bar dataKey="current" fill="#10b981" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-6">
              <h2 className="mb-3 text-base font-semibold text-white">Zmiany m/m w kategoriach</h2>
              <div className="max-h-72 overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 border-b border-slate-800 bg-[#111827] text-slate-400">
                    <tr>
                      <th className="py-2">Kategoria</th>
                      <th className="py-2 text-right">Ten mc</th>
                      <th className="py-2 text-right">Poprz.</th>
                      <th className="py-2 text-right">Zmiana</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {m.categories_mom.map((c) => (
                      <tr key={c.name}>
                        <td className="py-2 font-medium text-slate-100">
                          <span
                            className="mr-2 inline-block h-2 w-2 rounded-full"
                            style={{ backgroundColor: c.color }}
                          />
                          {c.name}
                          {c.over_budget && (
                            <span className="ml-1.5 rounded bg-rose-500/20 px-1 py-0.5 text-[9px] text-rose-300">
                              LIMIT
                            </span>
                          )}
                        </td>
                        <td className="py-2 text-right font-semibold tabular-nums text-white">
                          {formatPLN(c.current)}
                        </td>
                        <td className="py-2 text-right tabular-nums text-slate-400">
                          {formatPLN(c.previous)}
                        </td>
                        <td
                          className={`py-2 text-right tabular-nums ${
                            c.diff_pln > 0 ? 'text-rose-400' : 'text-emerald-400'
                          }`}
                        >
                          {c.diff_pct !== null ? `${c.diff_pct > 0 ? '+' : ''}${c.diff_pct}%` : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Top Transactions + Price Movers */}
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-6">
              <h2 className="mb-3 text-base font-semibold text-white">Największe wydatki miesiąca</h2>
              <div className="divide-y divide-slate-800/70 text-xs">
                {m.card.top_transactions.map((t, i) => (
                  <div key={i} className="flex items-center justify-between py-2">
                    <div>
                      <span className="mr-2 font-mono text-slate-500">{t.date}</span>
                      <span className="font-medium text-slate-100">{t.merchant}</span>
                      <span className="ml-2 text-[11px] text-slate-400">({t.category})</span>
                    </div>
                    <span className="font-semibold tabular-nums text-white">{formatPLN(t.amount)}</span>
                  </div>
                ))}
                {m.card.top_transactions.length === 0 && (
                  <div className="py-6 text-center text-slate-500">Brak transakcji kartowych w tym miesiącu.</div>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-6">
              <h2 className="mb-1 text-base font-semibold text-white">Inflacja koszyka — skoki cen produktów</h2>
              <p className="mb-3 text-xs text-slate-400">
                Produkty z Twoich paragonów Lidl & Biedronka, których cena jednostkowa zmieniła się o ≥8% vs wcześniejsze miesiące roku
              </p>
              <div className="divide-y divide-slate-800/70 text-xs">
                {m.groceries.price_movers.map((pm, i) => (
                  <div key={i} className="flex items-center justify-between py-2">
                    <span className="font-medium text-slate-100">{pm.display_name}</span>
                    <div className="flex items-center gap-3 tabular-nums">
                      <span className="text-slate-400">
                        {formatPLN(pm.earlier_avg)} → <strong className="text-white">{formatPLN(pm.month_avg)}</strong>
                      </span>
                      <span
                        className={`w-14 text-right font-semibold ${
                          pm.change_pct > 0 ? 'text-rose-400' : 'text-emerald-400'
                        }`}
                      >
                        {pm.change_pct > 0 ? '+' : ''}
                        {pm.change_pct}%
                      </span>
                    </div>
                  </div>
                ))}
                {m.groceries.price_movers.length === 0 && (
                  <div className="py-6 text-center text-slate-500">
                    Brak wyraźnych zmian cen (lub brak historii z wcześniejszych miesięcy).
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
