import { useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Receipt as ReceiptIcon, Search, Sparkles, X } from 'lucide-react';
import { api, formatMonthPL, formatPLN } from '../lib/api';
import type { Category, Receipt, ReceiptItem, Statement, Transaction } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
}

export function TransactionsView({ refreshKey, onNotify }: Props) {
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [totalSum, setTotalSum] = useState(0);
  const [categories, setCategories] = useState<Category[]>([]);
  const [statements, setStatements] = useState<Statement[]>([]);

  const [month, setMonth] = useState('all');
  const [categoryId, setCategoryId] = useState('');
  const [storeFilter, setStoreFilter] = useState('');
  const [search, setSearch] = useState('');
  const [excludeTransfers, setExcludeTransfers] = useState(false);
  const [section, setSection] = useState('D');
  const [sortBy, setSortBy] = useState<'date_desc' | 'date_asc' | 'amount_asc' | 'amount_desc'>('date_desc');
  const [loading, setLoading] = useState(false);

  // Receipt preview modal
  const [receiptModal, setReceiptModal] = useState<{ receipt: Receipt; items: ReceiptItem[] } | null>(null);

  const loadMeta = () => {
    api.get<Category[]>('/categories').then(setCategories);
    api.get<Statement[]>('/statements').then(setStatements);
  };

  const loadTransactions = () => {
    setLoading(true);
    const qs = new URLSearchParams({
      section,
      exclude_transfers: String(excludeTransfers),
      sort_by: sortBy,
      limit: '500',
    });
    if (month !== 'all') qs.set('month', month);
    if (categoryId) qs.set('category_id', categoryId);
    if (storeFilter) qs.set('store_filter', storeFilter);
    if (search.trim()) qs.set('search', search.trim());

    api
      .get<{ total_count: number; total_sum: number; items: Transaction[] }>(`/transactions?${qs.toString()}`)
      .then((res) => {
        setTransactions(res.items);
        setTotalCount(res.total_count);
        setTotalSum(res.total_sum);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadMeta();
  }, [refreshKey]);

  useEffect(() => {
    const t = setTimeout(loadTransactions, 150);
    return () => clearTimeout(t);
  }, [month, categoryId, storeFilter, search, excludeTransfers, section, sortBy, refreshKey]);

  const toggleSort = (field: 'date' | 'amount') => {
    if (field === 'date') {
      setSortBy((cur) => (cur === 'date_desc' ? 'date_asc' : 'date_desc'));
    } else {
      setSortBy((cur) => (cur === 'amount_asc' ? 'amount_desc' : 'amount_asc'));
    }
  };

  const handleCategoryChange = async (tx: Transaction, newCatId: number, withRule = false) => {
    const pattern = withRule ? tx.merchant_clean.split(' ').slice(0, 2).join(' ') : undefined;
    const res = await api.patch<{ transaction: Transaction; recategorized_count: number }>(
      `/transactions/${tx.id}`,
      { category_id: newCatId, create_rule_pattern: pattern }
    );
    if (withRule) {
      onNotify(`Dodano regułę "${pattern}" i zaktualizowano ${res.recategorized_count} transakcji.`);
      loadTransactions();
    } else {
      setTransactions((prev) =>
        prev.map((item) =>
          item.id === tx.id
            ? {
                ...item,
                category_id: res.transaction.category_id,
                category_name: res.transaction.category_name,
                category_color: res.transaction.category_color,
                category_locked: 1,
              }
            : item
        )
      );
    }
  };

  const openReceipt = async (receiptId: number) => {
    const detail = await api.get<{ receipt: Receipt; items: ReceiptItem[] }>(`/receipts/${receiptId}`);
    setReceiptModal(detail);
  };

  const monthsList = Array.from(
    new Set(
      statements
        .flatMap((s) => [s.period_start?.slice(0, 7), s.period_end?.slice(0, 7)])
        .filter((x): x is string => Boolean(x))
    )
  ).sort().reverse();

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">Transakcje z karty Pekao</h1>
          <p className="text-sm text-slate-400">
            Wyświetlono <strong className="text-slate-200">{totalCount}</strong> transakcji · Suma:{' '}
            <strong className="tabular-nums text-emerald-400">{formatPLN(totalSum)}</strong>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setSection(section === 'D' ? 'C' : 'D')}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-600"
          >
            {section === 'D' ? 'Pokaż spłaty karty (Sekcja C)' : 'Pokaż zakupy (Sekcja D)'}
          </button>
        </div>
      </div>

      {/* Filters bar */}
      <div className="grid gap-3 rounded-xl border border-slate-800 bg-[#111827] p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="relative lg:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Szukaj sklepu, opisu lub notatki..."
            className="w-full rounded-lg border border-slate-700 bg-slate-900 py-2 pl-9 pr-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
          />
        </div>

        <select
          value={month}
          onChange={(e) => setMonth(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
        >
          <option value="all">Wszystkie miesiące</option>
          {monthsList.map((m) => (
            <option key={m} value={m}>
              {formatMonthPL(m)}
            </option>
          ))}
        </select>

        <select
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
        >
          <option value="">Wszystkie kategorie</option>
          {categories.map((c) => (
            <option key={c.id} value={String(c.id)}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          value={storeFilter}
          onChange={(e) => setStoreFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
        >
          <option value="">Wszystkie sklepy</option>
          <option value="grocery_chains">Tylko Lidl & Biedronka</option>
          <option value="lidl">Tylko Lidl</option>
          <option value="biedronka">Tylko Biedronka</option>
        </select>

        <div className="flex flex-wrap items-center justify-between gap-3 sm:col-span-2 lg:col-span-5">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={excludeTransfers}
              onChange={(e) => setExcludeTransfers(e.target.checked)}
              className="h-3.5 w-3.5 rounded accent-emerald-500"
            />
            Ukryj transfery (Revolut / Spłata karty)
          </label>

          <div className="flex items-center gap-2 text-xs text-slate-400">
            <span>Sortuj:</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
            >
              <option value="date_desc">Data: od najnowszych</option>
              <option value="date_asc">Data: od najstarszych</option>
              <option value="amount_asc">Kwota: od najmniejszej</option>
              <option value="amount_desc">Kwota: od największej</option>
            </select>
          </div>
        </div>
      </div>

      {/* Transactions Table */}
      <div className="overflow-hidden rounded-xl border border-slate-800 bg-[#111827]">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900/70 text-xs uppercase text-slate-400">
              <tr>
                <th
                  onClick={() => toggleSort('date')}
                  className="cursor-pointer select-none px-4 py-3 hover:text-emerald-300"
                >
                  <span className="inline-flex items-center gap-1">
                    Data
                    {sortBy === 'date_desc' ? (
                      <ArrowDown className="h-3.5 w-3.5 text-emerald-400" />
                    ) : sortBy === 'date_asc' ? (
                      <ArrowUp className="h-3.5 w-3.5 text-emerald-400" />
                    ) : (
                      <ArrowUpDown className="h-3.5 w-3.5 text-slate-600" />
                    )}
                  </span>
                </th>
                <th className="px-4 py-3">Sklep / Opis</th>
                <th className="px-4 py-3">Kategoria</th>
                <th className="px-4 py-3">Paragon</th>
                <th
                  onClick={() => toggleSort('amount')}
                  className="cursor-pointer select-none px-4 py-3 text-right hover:text-emerald-300"
                >
                  <span className="inline-flex items-center justify-end gap-1">
                    Kwota
                    {sortBy === 'amount_asc' ? (
                      <ArrowUp className="h-3.5 w-3.5 text-emerald-400" />
                    ) : sortBy === 'amount_desc' ? (
                      <ArrowDown className="h-3.5 w-3.5 text-emerald-400" />
                    ) : (
                      <ArrowUpDown className="h-3.5 w-3.5 text-slate-600" />
                    )}
                  </span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {loading && transactions.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-slate-400">
                    Ładowanie transakcji...
                  </td>
                </tr>
              ) : transactions.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-slate-400">
                    Brak transakcji pasujących do filtrów.
                  </td>
                </tr>
              ) : (
                transactions.map((tx) => (
                  <tr key={tx.id} className="hover:bg-slate-800/35">
                    <td className="whitespace-nowrap px-4 py-2.5 font-mono text-xs text-slate-400">
                      {tx.tx_date}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-100">{tx.merchant_clean}</div>
                      <div className="text-xs text-slate-500">
                        {tx.tx_type} · {tx.description}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <span
                          className="h-2.5 w-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: tx.category_color || '#64748b' }}
                        />
                        <select
                          value={tx.category_id ?? ''}
                          onChange={(e) => handleCategoryChange(tx, Number(e.target.value), false)}
                          className="rounded border border-slate-700/80 bg-slate-900 px-2 py-1 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
                        >
                          {categories.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>
                          ))}
                        </select>
                        {tx.category_id && (
                          <button
                            title={`Utwórz regułę dla "${tx.merchant_clean.split(' ').slice(0, 2).join(' ')}"`}
                            onClick={() => handleCategoryChange(tx, tx.category_id!, true)}
                            className="rounded p-1 text-slate-500 hover:bg-slate-800 hover:text-emerald-400"
                          >
                            <Sparkles className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      {tx.receipt_id ? (
                        <button
                          onClick={() => openReceipt(tx.receipt_id!)}
                          className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25"
                        >
                          <ReceiptIcon className="h-3 w-3" />
                          {tx.receipt_items_count ?? 0} poz.
                        </button>
                      ) : /LIDL|BIEDRONKA/i.test(tx.description) ? (
                        <span className="text-xs text-slate-500">Brak e-paragonu</span>
                      ) : (
                        <span className="text-xs text-slate-700">—</span>
                      )}
                    </td>
                    <td
                      className={`whitespace-nowrap px-4 py-2.5 text-right font-semibold tabular-nums ${
                        tx.amount < 0 ? 'text-emerald-400' : 'text-slate-100'
                      }`}
                    >
                      {formatPLN(tx.amount)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Receipt Items Modal */}
      {receiptModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="max-h-[85vh] w-full max-w-xl overflow-hidden rounded-2xl border border-slate-700 bg-[#111827] shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
              <div>
                <h3 className="font-semibold text-white">{receiptModal.receipt.store_name}</h3>
                <p className="text-xs text-slate-400">
                  {receiptModal.receipt.receipt_date} · Suma: {formatPLN(receiptModal.receipt.total_amount)}
                  {receiptModal.receipt.total_discount > 0 && (
                    <span className="ml-2 text-emerald-400">
                      (Rabat: -{formatPLN(receiptModal.receipt.total_discount)})
                    </span>
                  )}
                </p>
              </div>
              <button
                onClick={() => setReceiptModal(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="max-h-[60vh] overflow-y-auto p-5">
              <table className="w-full text-sm">
                <thead className="border-b border-slate-800 text-xs text-slate-400">
                  <tr>
                    <th className="pb-2 text-left">Produkt</th>
                    <th className="pb-2 text-left">Kategoria</th>
                    <th className="pb-2 text-right">Ilość</th>
                    <th className="pb-2 text-right">Kwota</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {receiptModal.items.map((it) => (
                    <tr key={it.id}>
                      <td className="py-2 text-slate-100">
                        <div>{it.name}</div>
                        {it.discount > 0 && (
                          <div className="text-xs text-emerald-400">Rabat: -{formatPLN(it.discount)}</div>
                        )}
                      </td>
                      <td className="py-2 text-xs text-slate-400">{it.product_category}</td>
                      <td className="py-2 text-right font-mono text-xs text-slate-300">
                        {it.quantity} {it.unit} × {formatPLN(it.unit_price)}
                      </td>
                      <td className="py-2 text-right font-medium tabular-nums text-white">
                        {formatPLN(it.total_price)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
