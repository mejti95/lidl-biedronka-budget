import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CreditCard,
  FileBarChart2,
  FolderSync,
  LayoutDashboard,
  PiggyBank,
  ShoppingBasket,
  Sliders,
  Upload,
  Wallet,
} from 'lucide-react';
import { api } from './lib/api';
import type { ConnectorStatus } from './types';
import { BudgetView } from './components/BudgetView';
import { CategoriesView } from './components/CategoriesView';
import { DashboardView } from './components/DashboardView';
import { ImportView } from './components/ImportView';
import { InvestmentsView } from './components/InvestmentsView';
import { ProductsDashboardView } from './components/ProductsDashboardView';
import { ReceiptsView } from './components/ReceiptsView';
import { ReportsView } from './components/ReportsView';
import { TransactionsView } from './components/TransactionsView';

const NAV_ITEMS = [
  { id: 'dashboard', label: 'Pulpit', icon: LayoutDashboard },
  { id: 'reports', label: 'Raporty miesięczne', icon: FileBarChart2 },
  { id: 'products', label: 'Dashboard Produktów', icon: BarChart3 },
  { id: 'transactions', label: 'Transakcje z karty', icon: CreditCard },
  { id: 'budget', label: 'Budżet i Raty (CSV)', icon: CalendarClock },
  { id: 'receipts', label: 'Lidl & Biedronka', icon: ShoppingBasket },
  { id: 'investments', label: 'Przychody i Inwestycje', icon: PiggyBank },
  { id: 'categories', label: 'Kategorie i Reguły', icon: Sliders },
  { id: 'import', label: 'Import i Wyciągi', icon: Upload },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<string>('dashboard');
  const [refreshKey, setRefreshKey] = useState<number>(0);
  const [toast, setToast] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [connStatus, setConnStatus] = useState<ConnectorStatus | null>(null);

  useEffect(() => {
    const fetchStatus = () => {
      api.get<ConnectorStatus>('/connectors/status').then(setConnStatus).catch(() => {});
    };
    fetchStatus();
    const iv = setInterval(fetchStatus, 60000);
    return () => clearInterval(iv);
  }, [refreshKey]);

  const expiredProviders: string[] = [];
  if (connStatus?.biedronka?.session_expired) expiredProviders.push('Moja Biedronka');
  if (connStatus?.lidl?.session_expired) expiredProviders.push('Lidl Plus');

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 4500);
  };

  const triggerRefresh = () => setRefreshKey((k) => k + 1);

  const quickScan = async () => {
    setScanning(true);
    try {
      const res = await api.post<{ pdfs: unknown[]; csvs: unknown[]; receipts: unknown[] }>(
        '/import/scan-folder'
      );
      notify(
        `Odświeżono folder: ${res.pdfs.length} wyciągów PDF, ${res.csvs.length} CSV, ${res.receipts.length} paragonów.`
      );
      triggerRefresh();
    } finally {
      setScanning(false);
    }
  };

  return (
    <div className="flex min-h-screen bg-[#0b0f17] text-slate-100">
      {/* Sidebar */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col justify-between border-r border-slate-800/90 bg-[#0d131f] p-4 md:flex">
        <div>
          <div className="mb-6 flex items-center gap-2.5 px-2 pt-1">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/20 text-emerald-400">
              <Wallet className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-white">Budżet Domowy</div>
              <div className="text-[11px] text-slate-400">Lokalne finanse · SQLite</div>
            </div>
          </div>

          <nav className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveTab(item.id)}
                  className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                    active
                      ? 'bg-emerald-500/15 text-emerald-300 shadow-inner'
                      : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                  }`}
                >
                  <Icon className={`h-4 w-4 ${active ? 'text-emerald-400' : 'text-slate-500'}`} />
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="space-y-2 border-t border-slate-800 pt-4">
          <button
            onClick={quickScan}
            disabled={scanning}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 disabled:opacity-50"
          >
            <FolderSync className={`h-3.5 w-3.5 ${scanning ? 'animate-spin' : ''}`} />
            {scanning ? 'Skanuję folder...' : 'Skanuj folder budget/'}
          </button>
          <div className="px-2 text-center text-[10px] text-slate-500">
            Dane przechowywane wyłącznie lokalnie
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile Nav */}
        <header className="flex items-center gap-2 overflow-x-auto border-b border-slate-800 bg-[#0d131f] px-3 py-2 md:hidden">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => setActiveTab(item.id)}
              className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium ${
                activeTab === item.id
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'text-slate-400'
              }`}
            >
              {item.label}
            </button>
          ))}
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-5 sm:p-7">
          {expiredProviders.length > 0 && (
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-500/15 px-4 py-3 text-sm text-amber-100">
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400" />
                <div>
                  <strong>Wygasła sesja: {expiredProviders.join(' i ')}</strong>
                  <span className="ml-2 text-xs text-amber-200/90">
                    Automatyczna synchronizacja paragonów wymaga odświeżenia sesji.
                  </span>
                </div>
              </div>
              <button
                onClick={() => setActiveTab('receipts')}
                className="rounded-lg bg-amber-400 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-amber-300"
              >
                Odśwież połączenie →
              </button>
            </div>
          )}
          {activeTab === 'dashboard' && (
            <DashboardView onNavigate={setActiveTab} refreshKey={refreshKey} />
          )}
          {activeTab === 'reports' && (
            <ReportsView refreshKey={refreshKey} onNotify={notify} />
          )}
          {activeTab === 'products' && (
            <ProductsDashboardView refreshKey={refreshKey} />
          )}
          {activeTab === 'transactions' && (
            <TransactionsView refreshKey={refreshKey} onNotify={notify} />
          )}
          {activeTab === 'budget' && (
            <BudgetView refreshKey={refreshKey} onNotify={notify} />
          )}
          {activeTab === 'receipts' && (
            <ReceiptsView
              refreshKey={refreshKey}
              onNotify={notify}
              onDataChanged={triggerRefresh}
            />
          )}
          {activeTab === 'investments' && (
            <InvestmentsView
              refreshKey={refreshKey}
              onNotify={notify}
              onDataChanged={triggerRefresh}
            />
          )}
          {activeTab === 'categories' && (
            <CategoriesView
              refreshKey={refreshKey}
              onNotify={notify}
              onDataChanged={triggerRefresh}
            />
          )}
          {activeTab === 'import' && (
            <ImportView
              refreshKey={refreshKey}
              onNotify={notify}
              onDataChanged={triggerRefresh}
            />
          )}
        </main>
      </div>

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 max-w-md rounded-xl border border-emerald-500/40 bg-[#0f172a] px-4 py-3 text-sm text-emerald-200 shadow-2xl">
          {toast}
        </div>
      )}
    </div>
  );
}
