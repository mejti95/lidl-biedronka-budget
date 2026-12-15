import { useEffect, useState } from 'react';
import {
  BarChart3,
  Calendar,
  Package,
  Search,
  ShoppingBasket,
  Sparkles,
  Tag,
  TrendingUp,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, formatMonthPL, formatPLN } from '../lib/api';

interface Props {
  refreshKey: number;
}

interface ProductsDashboardData {
  year: string;
  month: string;
  store: string;
  available_years: string[];
  kpis: {
    total_spent: number;
    total_discount: number;
    receipts_count: number;
    avg_basket: number;
    matched_count: number;
    lidl_spent: number;
    lidl_count: number;
    lidl_discount: number;
    lidl_avg: number;
    biedronka_spent: number;
    biedronka_count: number;
    biedronka_discount: number;
    biedronka_avg: number;
    items_lines: number;
    unique_products: number;
  };
  monthly_series: Array<{
    month: string;
    lidl: number;
    biedronka: number;
    other: number;
    total: number;
    lidl_count: number;
    biedronka_count: number;
    discount: number;
  }>;
  by_category: Array<{
    category: string;
    total_spent: number;
    total_discount: number;
    items_count: number;
    unique_products: number;
  }>;
  products: Array<{
    normalized_name: string;
    display_name: string;
    product_category: string;
    stores: string;
    buy_count: number;
    total_qty: number;
    unit: string;
    total_spent: number;
    total_discount: number;
    avg_unit_price: number;
    min_unit_price: number;
    max_unit_price: number;
    last_bought: string;
  }>;
  product_detail: {
    normalized_name: string;
    display_name: string;
    purchases_count: number;
    total_spent: number;
    total_discount: number;
    history: Array<{
      date: string;
      ym: string;
      store: string;
      store_name: string;
      name: string;
      quantity: number;
      unit: string;
      unit_price: number;
      total_price: number;
      discount: number;
    }>;
    monthly: Array<{ month: string; spent: number; qty: number; count: number }>;
  } | null;
}

const CAT_COLORS = [
  '#10b981', '#38bdf8', '#f59e0b', '#f97316', '#a855f7',
  '#ec4899', '#14b8a6', '#eab308', '#f43f5e', '#64748b',
];

export function ProductsDashboardView({ refreshKey }: Props) {
  const [year, setYear] = useState<string>('2026');
  const [month, setMonth] = useState<string>('all');
  const [store, setStore] = useState<string>('all');
  const [category, setCategory] = useState<string>('all');
  const [search, setSearch] = useState<string>('');
  const [sortBy, setSortBy] = useState<string>('total_spent');
  const [selectedProduct, setSelectedProduct] = useState<string>('');
  const [data, setData] = useState<ProductsDashboardData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    const t = setTimeout(() => {
      setLoading(true);
      const qs = new URLSearchParams({
        year,
        month,
        store,
        sort_by: sortBy,
      });
      if (category !== 'all') qs.set('category', category);
      if (search.trim()) qs.set('search', search.trim());
      if (selectedProduct) qs.set('product', selectedProduct);

      api
        .get<ProductsDashboardData>(`/receipts/dashboard?${qs.toString()}`)
        .then(setData)
        .finally(() => setLoading(false));
    }, 120);
    return () => clearTimeout(t);
  }, [year, month, store, category, search, sortBy, selectedProduct, refreshKey]);

  const handleBarClick = (entry: { month?: string }) => {
    if (!entry?.month) return;
    setMonth((cur) => (cur === entry.month ? 'all' : entry.month!));
  };

  if (loading && !data) {
    return (
      <div className="flex h-64 items-center justify-center text-slate-400">
        Ładowanie dashboardu produktów i paragonów...
      </div>
    );
  }
  if (!data) return null;

  const { kpis } = data;
  const periodLabel = month === 'all' ? `Cały rok ${year}` : formatMonthPL(month);
  const monthsOfYear = Array.from({ length: 12 }, (_, i) => `${year}-${String(i + 1).padStart(2, '0')}`);

  return (
    <div className="space-y-6">
      {/* Header & Global Filters */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">
            Dashboard Zakupów i Produktów
          </h1>
          <p className="text-sm text-slate-400">
            Analiza paragonów Lidl Plus i Moja Biedronka · Okres:{' '}
            <strong className="text-emerald-400">{periodLabel}</strong>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Store filter */}
          <div className="flex rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs">
            {[
              { id: 'all', label: 'Wszystkie' },
              { id: 'lidl', label: 'Lidl' },
              { id: 'biedronka', label: 'Biedronka' },
            ].map((s) => (
              <button
                key={s.id}
                onClick={() => setStore(s.id)}
                className={`rounded-lg px-3 py-1.5 font-medium transition ${
                  store === s.id
                    ? s.id === 'lidl'
                      ? 'bg-sky-500/25 text-sky-300'
                      : s.id === 'biedronka'
                        ? 'bg-amber-500/25 text-amber-300'
                        : 'bg-emerald-500/20 text-emerald-300'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          {/* Year selector */}
          <select
            value={year}
            onChange={(e) => {
              setYear(e.target.value);
              setMonth('all');
            }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-100"
          >
            {(data.available_years.length ? data.available_years : ['2026']).map((y) => (
              <option key={y} value={y}>
                Rok {y}
              </option>
            ))}
            <option value="all">Wszystkie lata</option>
          </select>

          {/* Month selector */}
          <select
            value={month}
            onChange={(e) => setMonth(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-100"
          >
            <option value="all">Cały rok ({year})</option>
            {monthsOfYear.map((m) => (
              <option key={m} value={m}>
                {formatMonthPL(m)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Suma paragonów ({periodLabel})</span>
            <ShoppingBasket className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {formatPLN(kpis.total_spent)}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-slate-400">
            <span className="text-sky-300">Lidl: {formatPLN(kpis.lidl_spent)}</span>
            <span className="text-amber-300">Biedronka: {formatPLN(kpis.biedronka_spent)}</span>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Wizyty i średni koszyk</span>
            <Calendar className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {kpis.receipts_count}{' '}
            <span className="text-sm font-normal text-slate-400">
              paragonów · śr. {formatPLN(kpis.avg_basket)}
            </span>
          </div>
          <div className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-slate-400">
            <span>Lidl: {kpis.lidl_count}x (śr. {formatPLN(kpis.lidl_avg)})</span>
            <span>Biedr.: {kpis.biedronka_count}x (śr. {formatPLN(kpis.biedronka_avg)})</span>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Zaoszczędzone rabaty</span>
            <Sparkles className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-emerald-400">
            {formatPLN(kpis.total_discount)}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-slate-400">
            <span>Lidl Plus: {formatPLN(kpis.lidl_discount)}</span>
            <span>Moja Biedronka: {formatPLN(kpis.biedronka_discount)}</span>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Produkty na paragonach</span>
            <Package className="h-4 w-4 text-violet-400" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums text-white">
            {kpis.unique_products}{' '}
            <span className="text-sm font-normal text-slate-400">unikalnych</span>
          </div>
          <div className="mt-1.5 text-xs text-slate-400">
            Łącznie <strong className="text-slate-200">{kpis.items_lines}</strong> zeskanowanych pozycji
          </div>
        </div>
      </div>

      {/* Monthly Chart + Category Breakdown */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Monthly Bar Chart (Interactive click to filter by month) */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-7">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <BarChart3 className="h-4 w-4 text-emerald-400" />
                Wydatki miesięczne: Lidl vs Biedronka ({year})
              </h2>
              <p className="text-xs text-slate-400">
                Kliknij dowolny miesiąc na wykresie, aby odfiltrować listę produktów (kliknij ponownie, aby wrócić do całego roku)
              </p>
            </div>
            {month !== 'all' && (
              <button
                onClick={() => setMonth('all')}
                className="rounded-lg bg-slate-800 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-slate-700"
              >
                Pokaż cały rok ×
              </button>
            )}
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data.monthly_series}
                onClick={(state) => {
                  const lbl = state?.activeLabel;
                  if (lbl) handleBarClick({ month: String(lbl) });
                }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="month"
                  tickFormatter={(v) => formatMonthPL(v, true).split(' ')[0]}
                  stroke="#94a3b8"
                  fontSize={12}
                  tickLine={false}
                />
                <YAxis stroke="#94a3b8" fontSize={11} tickLine={false} tickFormatter={(v) => `${v} zł`} />
                <Tooltip
                  cursor={{ fill: 'rgba(148,163,184,0.08)' }}
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    border: '1px solid #334155',
                    borderRadius: '10px',
                    fontSize: '12px',
                  }}
                  formatter={(v: unknown, name: unknown) => [
                    formatPLN(Number(v)),
                    name === 'lidl' ? 'Lidl' : name === 'biedronka' ? 'Biedronka' : 'Inne',
                  ]}
                  labelFormatter={(l) => formatMonthPL(String(l))}
                />
                <Legend
                  formatter={(val) => (val === 'lidl' ? 'Lidl' : 'Biedronka')}
                  wrapperStyle={{ fontSize: '12px' }}
                />
                {(store === 'all' || store === 'lidl') && (
                  <Bar dataKey="lidl" stackId="a" fill="#38bdf8" radius={[0, 0, 0, 0]} className="cursor-pointer">
                    {data.monthly_series.map((entry) => (
                      <Cell
                        key={entry.month}
                        fill="#38bdf8"
                        fillOpacity={month === 'all' || month === entry.month ? 1 : 0.3}
                      />
                    ))}
                  </Bar>
                )}
                {(store === 'all' || store === 'biedronka') && (
                  <Bar dataKey="biedronka" stackId="a" fill="#f59e0b" radius={[5, 5, 0, 0]} className="cursor-pointer">
                    {data.monthly_series.map((entry) => (
                      <Cell
                        key={entry.month}
                        fill="#f59e0b"
                        fillOpacity={month === 'all' || month === entry.month ? 1 : 0.3}
                      />
                    ))}
                  </Bar>
                )}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Food Sub-Categories (Interactive filter) */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-5 lg:col-span-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Tag className="h-4 w-4 text-emerald-400" />
                Kategorie produktów
              </h2>
              <p className="text-xs text-slate-400">Kliknij kategorię, aby przefiltrować produkty poniżej</p>
            </div>
            {category !== 'all' && (
              <button
                onClick={() => setCategory('all')}
                className="rounded-lg bg-slate-800 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-slate-700"
              >
                Wszystkie ×
              </button>
            )}
          </div>

          <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
            {(() => {
              const catSum = data.by_category.reduce((a, b) => a + Math.max(0, b.total_spent), 0) || 1;
              return data.by_category.map((c, idx) => {
                const active = category === c.category;
                const pct = Math.max(0, (c.total_spent / catSum) * 100);
                const col = CAT_COLORS[idx % CAT_COLORS.length];
                return (
                  <div
                    key={c.category}
                    onClick={() => setCategory(active ? 'all' : c.category)}
                    className={`cursor-pointer rounded-lg border p-2.5 transition ${
                      active
                        ? 'border-emerald-500/60 bg-emerald-500/10'
                        : 'border-slate-800/80 bg-slate-900/40 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-2 font-medium text-slate-100">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: col }} />
                        {c.category}
                        <span className="text-[11px] text-slate-500">({c.unique_products} prod.)</span>
                      </span>
                      <span className="font-semibold tabular-nums text-white">
                        {formatPLN(c.total_spent)}
                      </span>
                    </div>
                    <div className="mt-1.5 flex items-center gap-2">
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                        <div className="h-full rounded-full" style={{ width: `${Math.min(100, pct)}%`, backgroundColor: col }} />
                      </div>
                      <span className="w-10 text-right font-mono text-[10px] text-slate-400">
                        {pct.toFixed(1)}%
                      </span>
                    </div>
                  </div>
                );
              });
            })()}
          </div>
        </div>
      </div>

      {/* Products Table + Product Drill-down */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Products list */}
        <div className="space-y-3 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-[#111827] p-3">
            <div className="relative min-w-[200px] flex-1">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Szukaj konkretnego produktu (np. serek, mleko, awokado, kawa)..."
                className="w-full rounded-lg border border-slate-700 bg-slate-900 py-1.5 pl-8 pr-3 text-xs text-white placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="total_spent">Sortuj: Największy wydatek</option>
              <option value="buy_count">Sortuj: Najczęściej kupowane</option>
              <option value="total_discount">Sortuj: Największe rabaty</option>
              <option value="avg_unit_price">Sortuj: Średnia cena</option>
            </select>
          </div>

          <div className="overflow-hidden rounded-xl border border-slate-800 bg-[#111827]">
            <div className="max-h-[600px] overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-slate-400">
                  <tr>
                    <th className="px-3.5 py-2.5">Produkt ({data.products.length})</th>
                    <th className="px-2 py-2.5">Sklep</th>
                    <th className="px-2 py-2.5 text-right">Ilość</th>
                    <th className="px-2 py-2.5 text-right">Śr. cena</th>
                    <th className="px-3.5 py-2.5 text-right">Wydano</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {data.products.map((p) => {
                    const active = data.product_detail?.normalized_name === p.normalized_name;
                    const stores = (p.stores || '').split(',').filter(Boolean);
                    return (
                      <tr
                        key={p.normalized_name}
                        onClick={() => setSelectedProduct(p.normalized_name)}
                        className={`cursor-pointer transition ${
                          active ? 'bg-emerald-500/15' : 'hover:bg-slate-800/40'
                        }`}
                      >
                        <td className="px-3.5 py-2.5">
                          <div className="font-medium text-slate-100">{p.display_name}</div>
                          <div className="text-[11px] text-slate-500">
                            {p.product_category} · {p.buy_count}x
                            {p.total_discount > 0 && (
                              <span className="ml-1.5 text-emerald-400">
                                (rabat -{formatPLN(p.total_discount)})
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-2 py-2.5">
                          <div className="flex gap-1">
                            {stores.map((s) => (
                              <span
                                key={s}
                                className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                                  s === 'lidl'
                                    ? 'bg-sky-500/20 text-sky-300'
                                    : 'bg-amber-500/20 text-amber-300'
                                }`}
                              >
                                {s === 'lidl' ? 'Lidl' : 'Biedr'}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-2 py-2.5 text-right tabular-nums text-slate-300">
                          {p.total_qty} {p.unit}
                        </td>
                        <td className="whitespace-nowrap px-2 py-2.5 text-right tabular-nums text-slate-300">
                          {formatPLN(p.avg_unit_price)}
                        </td>
                        <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-semibold tabular-nums text-white">
                          {formatPLN(p.total_spent)}
                        </td>
                      </tr>
                    );
                  })}
                  {data.products.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-4 py-10 text-center text-slate-400">
                        Brak produktów dla wybranych filtrów.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* Right sticky product drill-down */}
        <div className="lg:col-span-5">
          {data.product_detail ? (
            <div className="sticky top-6 space-y-4 rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-[11px] uppercase tracking-wider text-emerald-400">
                      Szczegóły produktu ({year})
                    </div>
                    <h3 className="mt-0.5 text-lg font-semibold text-white">
                      {data.product_detail.display_name}
                    </h3>
                  </div>
                  <TrendingUp className="h-5 w-5 text-sky-400" />
                </div>
                <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-300">
                  <span>
                    Zakupy: <strong className="text-white">{data.product_detail.purchases_count}x</strong>
                  </span>
                  <span>
                    Łącznie:{' '}
                    <strong className="tabular-nums text-emerald-400">
                      {formatPLN(data.product_detail.total_spent)}
                    </strong>
                  </span>
                  {data.product_detail.total_discount > 0 && (
                    <span className="text-emerald-300">
                      Rabaty: -{formatPLN(data.product_detail.total_discount)}
                    </span>
                  )}
                </div>
              </div>

              {/* Monthly spend on this product */}
              <div>
                <div className="mb-1.5 text-xs font-medium text-slate-400">
                  Wydatki miesięczne na ten produkt ({year})
                </div>
                <div className="h-36">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.product_detail.monthly}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                      <XAxis
                        dataKey="month"
                        tickFormatter={(v) => formatMonthPL(v, true).split(' ')[0]}
                        stroke="#94a3b8"
                        fontSize={10}
                      />
                      <YAxis stroke="#94a3b8" fontSize={10} width={40} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '8px',
                          fontSize: '11px',
                        }}
                        formatter={(v: unknown) => [formatPLN(Number(v)), 'Wydano']}
                        labelFormatter={(l) => formatMonthPL(String(l))}
                      />
                      <Bar dataKey="spent" fill="#10b981" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Unit price history */}
              <div>
                <div className="mb-1.5 text-xs font-medium text-slate-400">
                  Historia ceny jednostkowej (PLN)
                </div>
                <div className="h-36">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={data.product_detail.history}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} tickFormatter={(d) => String(d).slice(5)} />
                      <YAxis stroke="#94a3b8" fontSize={10} width={40} domain={['auto', 'auto']} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '8px',
                          fontSize: '11px',
                        }}
                        formatter={(v: unknown) => [formatPLN(Number(v)), 'Cena jedn.']}
                      />
                      <Line type="monotone" dataKey="unit_price" stroke="#38bdf8" strokeWidth={2} dot={{ r: 3 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Purchase log */}
              <div>
                <div className="mb-1.5 text-xs font-medium text-slate-400">
                  Historia zakupów ({data.product_detail.history.length})
                </div>
                <div className="max-h-52 divide-y divide-slate-800/70 overflow-y-auto text-xs">
                  {[...data.product_detail.history].reverse().map((h, i) => (
                    <div key={i} className="flex items-center justify-between py-1.5">
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                            h.store === 'lidl'
                              ? 'bg-sky-500/20 text-sky-300'
                              : 'bg-amber-500/20 text-amber-300'
                          }`}
                        >
                          {h.store === 'lidl' ? 'Lidl' : 'Biedr'}
                        </span>
                        <span className="font-mono text-slate-400">{h.date}</span>
                        <span className="text-slate-300">
                          {h.quantity} {h.unit} × {formatPLN(h.unit_price)}
                        </span>
                      </div>
                      <span className="font-semibold tabular-nums text-white">{formatPLN(h.total_price)}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-10 text-center text-sm text-slate-400">
              Kliknij dowolny produkt z tabeli po lewej, aby zobaczyć wykres miesięcznych wydatków i historię ceny.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
