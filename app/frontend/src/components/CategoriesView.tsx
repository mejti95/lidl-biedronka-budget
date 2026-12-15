import { useEffect, useState } from 'react';
import { Plus, RefreshCw, Trash2 } from 'lucide-react';
import { api, formatPLN } from '../lib/api';
import type { Category, CategoryRule } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
  onDataChanged: () => void;
}

export function CategoriesView({ refreshKey, onNotify, onDataChanged }: Props) {
  const [categories, setCategories] = useState<Category[]>([]);
  const [rules, setRules] = useState<CategoryRule[]>([]);

  // New category
  const [catName, setCatName] = useState('');
  const [catColor, setCatColor] = useState('#10b981');
  const [catBudget, setCatBudget] = useState('');

  // New rule
  const [pattern, setPattern] = useState('');
  const [ruleCatId, setRuleCatId] = useState('');
  const [priority, setPriority] = useState('85');

  const loadAll = () => {
    api.get<Category[]>('/categories').then((cs) => {
      setCategories(cs);
      if (!ruleCatId && cs.length > 0) setRuleCatId(String(cs[0].id));
    });
    api.get<CategoryRule[]>('/rules').then(setRules);
  };

  useEffect(() => {
    loadAll();
  }, [refreshKey]);

  const handleAddCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!catName.trim()) return;
    await api.post('/categories', {
      name: catName.trim(),
      color: catColor,
      monthly_budget: catBudget ? parseFloat(catBudget) : null,
    });
    setCatName('');
    setCatBudget('');
    onNotify(`Utworzono kategorię "${catName}".`);
    loadAll();
  };

  const handleUpdateBudget = async (cat: Category) => {
    const raw = window.prompt(
      `Miesięczny limit budżetu (PLN) dla "${cat.name}":`,
      cat.monthly_budget != null ? String(cat.monthly_budget) : ''
    );
    if (raw === null) return;
    const val = parseFloat(raw.replace(',', '.'));
    if (Number.isNaN(val)) return;
    await api.patch(`/categories/${cat.id}`, { monthly_budget: val });
    onNotify(`Zaktualizowano limit dla "${cat.name}".`);
    loadAll();
    onDataChanged();
  };

  const handleAddRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pattern.trim() || !ruleCatId) return;
    const res = await api.post<{ recategorized_count: number }>('/rules', {
      pattern: pattern.trim(),
      match_type: 'contains',
      category_id: Number(ruleCatId),
      priority: Number(priority) || 85,
    });
    setPattern('');
    onNotify(`Dodano regułę. Przekategoryzowano ${res.recategorized_count} transakcji.`);
    loadAll();
    onDataChanged();
  };

  const handleRecategorizeAll = async () => {
    const res = await api.post<{ updated: number }>('/rules/recategorize');
    onNotify(`Zaktualizowano kategorię dla ${res.updated} transakcji.`);
    loadAll();
    onDataChanged();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">Kategorie i Reguły Automatyzacji</h1>
          <p className="text-sm text-slate-400">
            Dostosuj miesięczne limity oraz słowa kluczowe automatycznie przypisujące transakcje z wyciągów Pekao
          </p>
        </div>
        <button
          onClick={handleRecategorizeAll}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Przelicz kategorie wszystkich transakcji
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Categories */}
        <div className="space-y-4 lg:col-span-6">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <h2 className="mb-3 text-base font-semibold text-white">Kategorie ({categories.length})</h2>
            <div className="max-h-[480px] divide-y divide-slate-800/70 overflow-y-auto text-xs">
              {categories.map((c) => (
                <div key={c.id} className="flex items-center justify-between py-2.5">
                  <div className="flex items-center gap-2.5">
                    <span className="h-3 w-3 rounded-full" style={{ backgroundColor: c.color }} />
                    <div>
                      <div className="font-medium text-slate-100">
                        {c.name}{' '}
                        {c.is_transfer === 1 && (
                          <span className="ml-1 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                            transfer
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {c.tx_count ?? 0} transakcji · {c.rules_count ?? 0} reguł
                      </div>
                    </div>
                  </div>
                  <button
                    onClick={() => handleUpdateBudget(c)}
                    className="rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1 tabular-nums text-slate-300 hover:border-emerald-500/50 hover:text-emerald-300"
                  >
                    {c.monthly_budget != null ? `Limit: ${formatPLN(c.monthly_budget)}` : 'Ustaw limit'}
                  </button>
                </div>
              ))}
            </div>

            <form onSubmit={handleAddCategory} className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-800 pt-4">
              <input
                type="color"
                value={catColor}
                onChange={(e) => setCatColor(e.target.value)}
                className="h-8 w-8 cursor-pointer rounded border border-slate-700 bg-slate-900"
              />
              <input
                value={catName}
                onChange={(e) => setCatName(e.target.value)}
                placeholder="Nowa kategoria..."
                className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <input
                type="number"
                value={catBudget}
                onChange={(e) => setCatBudget(e.target.value)}
                placeholder="Limit PLN"
                className="w-24 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950"
              >
                <Plus className="h-3.5 w-3.5" /> Dodaj
              </button>
            </form>
          </div>
        </div>

        {/* Rules */}
        <div className="space-y-4 lg:col-span-6">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
            <h2 className="mb-3 text-base font-semibold text-white">Reguły automatyczne ({rules.length})</h2>
            <form onSubmit={handleAddRule} className="mb-4 flex flex-wrap items-center gap-2">
              <input
                value={pattern}
                onChange={(e) => setPattern(e.target.value)}
                placeholder="Tekst w opisie (np. EMPIK, ZABKA)"
                className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
              <select
                value={ruleCatId}
                onChange={(e) => setRuleCatId(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              >
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <input
                type="number"
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
                title="Priorytet (wyższy wygrywa)"
                className="w-16 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950"
              >
                <Plus className="h-3.5 w-3.5" /> Reguła
              </button>
            </form>

            <div className="max-h-[450px] divide-y divide-slate-800/70 overflow-y-auto text-xs">
              {rules.map((r) => (
                <div key={r.id} className="flex items-center justify-between py-2">
                  <div className="flex items-center gap-2">
                    <code className="rounded bg-slate-900 px-2 py-0.5 text-emerald-300">{r.pattern}</code>
                    <span className="text-slate-500">→</span>
                    <span className="inline-flex items-center gap-1.5 text-slate-200">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: r.category_color }}
                      />
                      {r.category_name}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] text-slate-500">P{r.priority}</span>
                    <button
                      onClick={async () => {
                        await api.delete(`/rules/${r.id}`);
                        loadAll();
                      }}
                      className="text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
