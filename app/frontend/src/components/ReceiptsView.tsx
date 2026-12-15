import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  ExternalLink,
  Link2,
  RefreshCw,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  TrendingUp,
  Unlink,
  Upload,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, formatPLN } from '../lib/api';
import type { ConnectorStatus, Receipt, ReceiptItem } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
  onDataChanged: () => void;
}

interface UnmatchedVisit {
  id: number;
  tx_date: string;
  description: string;
  merchant_clean: string;
  amount: number;
  store: string;
}

interface ReceiptsAnalytics {
  by_category: Array<{ category: string; total_spent: number; total_discount: number; items_count: number }>;
  top_products: Array<{
    normalized_name: string;
    display_name: string;
    product_category: string;
    buy_count: number;
    total_qty: number;
    total_spent: number;
    avg_unit_price: number;
    min_unit_price: number;
    max_unit_price: number;
  }>;
  store_totals: Array<{ store: string; receipts_count: number; total_amount: number; total_discount: number }>;
  price_history: Array<{
    date: string;
    store: string;
    store_name: string;
    name: string;
    unit_price: number;
    quantity: number;
    unit: string;
    total_price: number;
    discount: number;
  }>;
}

export function ReceiptsView({ refreshKey, onNotify, onDataChanged }: Props) {
  const [subtab, setSubtab] = useState<'connect' | 'list' | 'analytics'>('connect');
  const [status, setStatus] = useState<ConnectorStatus | null>(null);
  const [receipts, setReceipts] = useState<Receipt[]>([]);
  const [unmatched, setUnmatched] = useState<UnmatchedVisit[]>([]);
  const [selectedReceipt, setSelectedReceipt] = useState<{ receipt: Receipt; items: ReceiptItem[] } | null>(null);
  const [analytics, setAnalytics] = useState<ReceiptsAnalytics | null>(null);
  const [selectedProduct, setSelectedProduct] = useState<string>('');
  const [storeFilter, setStoreFilter] = useState<string>('all');

  // Lidl direct PKCE state
  const [lidlAuthUrl, setLidlAuthUrl] = useState<string>('');
  const [lidlCallback, setLidlCallback] = useState<string>('');
  const [lidlManualRefresh, setLidlManualRefresh] = useState<string>('');
  const [lidlBusy, setLidlBusy] = useState(false);

  // Biedronka direct local session & remote autofill state
  const [biedCookie, setBiedCookie] = useState('');
  const [biedBusy, setBiedBusy] = useState(false);
  const [biedLoginUser, setBiedLoginUser] = useState('');
  const [biedLoginPass, setBiedLoginPass] = useState('');
  const [biedRemember, setBiedRemember] = useState(true);
  const [biedQuickText, setBiedQuickText] = useState('');

  // Upload state
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadAll = () => {
    api.get<ConnectorStatus>('/connectors/status').then(setStatus);
    api
      .get<{ receipts: Receipt[]; unmatched_card_visits: UnmatchedVisit[] }>(
        `/receipts?store=${storeFilter}`
      )
      .then((r) => {
        setReceipts(r.receipts);
        setUnmatched(r.unmatched_card_visits);
      });
    const pq = selectedProduct ? `?product_query=${encodeURIComponent(selectedProduct)}` : '';
    api.get<ReceiptsAnalytics>(`/receipts/analytics/summary${pq}`).then(setAnalytics);
  };

  useEffect(() => {
    loadAll();
  }, [refreshKey, storeFilter, selectedProduct]);

  useEffect(() => {
    const onFocus = () => {
      api.get<ConnectorStatus>('/connectors/status').then(setStatus);
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, []);

  // Poll Biedronka browser status while active (and refresh once it completes!)
  useEffect(() => {
    if (!status?.biedronka.browser?.active) return;
    const iv = setInterval(() => {
      api.get<ConnectorStatus>('/connectors/status').then((st) => {
        const wasActive = status.biedronka.browser?.active;
        const nowActive = st.biedronka.browser?.active;
        setStatus(st);
        if (
          (wasActive && !nowActive) ||
          (st.biedronka.browser?.receipts_captured ?? 0) > (status.biedronka.browser?.receipts_captured ?? 0)
        ) {
          if (wasActive && !nowActive && st.biedronka.browser?.message) {
            onNotify(st.biedronka.browser.message);
          }
          loadAll();
          onDataChanged();
        }
      });
    }, 1500);
    return () => clearInterval(iv);
  }, [status?.biedronka.browser?.active, status?.biedronka.browser?.receipts_captured]);

  const startLidlPkce = async () => {
    setErrorMsg(null);
    const res = await api.post<{ auth_url: string }>('/connectors/lidl/pkce/start', { country: 'PL' });
    setLidlAuthUrl(res.auth_url);
    onNotify('Wygenerowano oficjalny link logowania accounts.lidl.com (OAuth2 PKCE).');
  };

  const completeLidlPkce = async () => {
    if (!lidlCallback.trim()) return;
    setErrorMsg(null);
    setLidlBusy(true);
    try {
      await api.post('/connectors/lidl/pkce/complete', { callback_url: lidlCallback });
      setLidlCallback('');
      setLidlAuthUrl('');
      onNotify('Połączono bezpośrednio z Lidl Plus! Możesz teraz pobrać paragony.');
      loadAll();
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setLidlBusy(false);
    }
  };

  const saveLidlManual = async () => {
    if (!lidlManualRefresh.trim()) return;
    setErrorMsg(null);
    await api.post('/connectors/lidl/token', { refresh_token: lidlManualRefresh, country: 'PL' });
    setLidlManualRefresh('');
    onNotify('Zapisano lokalny refresh_token Lidl Plus.');
    loadAll();
  };

  const syncLidl = async () => {
    setErrorMsg(null);
    setLidlBusy(true);
    try {
      const res = await api.post<{
        tickets_seen: number;
        inserted: number;
        matched_to_card: number;
      }>('/connectors/lidl/sync');
      onNotify(
        `Lidl Plus: pobrano ${res.tickets_seen} paragonów (nowych: ${res.inserted}, dopasowano do karty: ${res.matched_to_card}).`
      );
      loadAll();
      onDataChanged();
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setLidlBusy(false);
    }
  };

  const saveBiedronkaSession = async () => {
    setErrorMsg(null);
    await api.post('/connectors/biedronka/session', {
      cookie: biedCookie || undefined,
    });
    setBiedCookie('');
    onNotify('Zapisano lokalne ciasteczko sesji Moja Biedronka.');
    loadAll();
  };

  const startBiedronkaBrowser = async () => {
    setErrorMsg(null);
    setBiedBusy(true);
    try {
      const res = await api.post<{ remote_vnc?: boolean }>('/connectors/biedronka/browser/start');
      onNotify(
        res.remote_vnc
          ? 'Uruchamiam zdalne okno logowania Moja Biedronka na Raspberry Pi...'
          : 'Otwarto okno Chromium na moja.biedronka.pl — zaloguj się!'
      );
      api.get<ConnectorStatus>('/connectors/status').then(setStatus);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBiedBusy(false);
    }
  };

  const fillBiedronkaInWindow = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    await api.post('/connectors/biedronka/browser/fill', {
      username: biedLoginUser,
      password: biedLoginPass,
      remember: biedRemember,
    });
    onNotify(
      biedRemember && biedLoginUser && biedLoginPass
        ? 'Wysłano do okna Biedronki i zapisano lokalnie na Raspberry Pi (kolejnym razem wypełni się samo!).'
        : 'Wysłano login / hasło do formularza Biedronki!'
    );
    api.get<ConnectorStatus>('/connectors/status').then(setStatus);
  };

  const sendQuickTextToWindow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!biedQuickText) return;
    await api.post('/connectors/biedronka/browser/type', { text: biedQuickText });
    setBiedQuickText('');
  };

  const scanBiedronkaBrowser = async () => {
    setErrorMsg(null);
    try {
      await api.post('/connectors/biedronka/browser/scan');
      onNotify('Uruchomiono skanowanie otwartej strony Moja Biedronka...');
      api.get<ConnectorStatus>('/connectors/status').then(setStatus);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const stopBiedronkaBrowser = async () => {
    await api.post('/connectors/biedronka/browser/stop');
    api.get<ConnectorStatus>('/connectors/status').then(setStatus);
    loadAll();
    onDataChanged();
  };

  const checkBiedronkaKeepalive = async () => {
    setErrorMsg(null);
    setBiedBusy(true);
    try {
      const res = await api.post<{ alive?: boolean; session_expired?: boolean; cookie_rotated?: boolean }>(
        '/connectors/biedronka/keepalive'
      );
      if (res.session_expired) {
        onNotify('Sesja Moja Biedronka wygasła — wklej nowe ciasteczko Cookie poniżej.');
      } else if (res.alive) {
        onNotify(
          res.cookie_rotated
            ? 'Sesja Moja Biedronka aktywna (ciasteczko automatycznie odświeżone!).'
            : 'Sesja Moja Biedronka aktywna i zdrowa.'
        );
      }
      loadAll();
      onDataChanged();
    } finally {
      setBiedBusy(false);
    }
  };

  const syncBiedronka = async () => {
    setErrorMsg(null);
    setBiedBusy(true);
    try {
      const res = await api.post<{
        receipts_seen: number;
        inserted: number;
        matched_to_card: number;
      }>('/connectors/biedronka/sync');
      onNotify(
        `Moja Biedronka: pobrano ${res.receipts_seen} e-paragonów (nowych: ${res.inserted}, dopasowano: ${res.matched_to_card}).`
      );
      loadAll();
      onDataChanged();
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBiedBusy(false);
    }
  };

  const handleUploadReceipts = async (files: FileList | null, hint?: string) => {
    if (!files || files.length === 0) return;
    setUploading(true);
    setErrorMsg(null);
    try {
      const url = hint ? `/import/upload?store_hint=${hint}` : '/import/upload';
      const res = await api.upload<{ receipts: unknown[]; errors: string[] }>(url, files);
      if (res.errors.length > 0) {
        setErrorMsg(res.errors.join(' | '));
      }
      onNotify(`Zaimportowano ${res.receipts.length} paragonów i uruchomiono parowanie z kartą.`);
      loadAll();
      onDataChanged();
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
    }
  };

  const openReceiptDetail = async (id: number) => {
    const res = await api.get<{ receipt: Receipt; items: ReceiptItem[] }>(`/receipts/${id}`);
    setSelectedReceipt(res);
  };

  const handleDeleteReceipt = async (id: number) => {
    await api.delete(`/receipts/${id}`);
    if (selectedReceipt?.receipt.id === id) setSelectedReceipt(null);
    loadAll();
    onDataChanged();
  };

  const handleRematch = async () => {
    const res = await api.post<{ newly_matched: number }>('/receipts/rematch');
    onNotify(`Dopasowano dodatkowo ${res.newly_matched} paragonów do transakcji na karcie.`);
    loadAll();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-white">Paragony: Lidl Plus & Moja Biedronka</h1>
          <p className="text-sm text-slate-400">
            Bezpośrednie połączenia lokalne z oficjalnymi serwerami sklepów + import e-paragonów JSON/PDF
          </p>
        </div>

        <div className="flex rounded-xl border border-slate-800 bg-slate-900 p-1">
          {[
            { id: 'connect', label: 'Połączenia i Import', icon: Link2 },
            { id: 'list', label: `Paragony (${receipts.length})`, icon: ShoppingBag },
            { id: 'analytics', label: 'Produkty i Ceny', icon: TrendingUp },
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

      {/* Security & Auto-Sync Banner */}
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-emerald-500/25 bg-emerald-500/10 p-4 text-xs text-emerald-100">
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
          <div>
            <strong className="text-emerald-300">100% lokalnie — zero zewnętrznych pośredników:</strong>{' '}
            Aplikacja rozmawia bezpośrednio z oficjalnymi domenami{' '}
            <code className="text-emerald-200">accounts.lidl.com</code> /{' '}
            <code className="text-emerald-200">tickets.lidlplus.com</code> oraz{' '}
            <code className="text-emerald-200">moja.biedronka.pl</code>. Tokeny i sesje są wyłącznie w Twojej lokalnej bazie SQLite.
            {status?.auto_sync?.enabled && (
              <div className="mt-1 text-[11px] text-emerald-200/90">
                Auto-synchronizacja dzienna: <strong>aktywna</strong> · Następne uruchomienie:{' '}
                <code>{status.auto_sync.next_run || `${String(status.auto_sync.hour).padStart(2, '0')}:15`}</code>
                {status.auto_sync.last_run && ` · Ostatnie: ${status.auto_sync.last_run}`}
              </div>
            )}
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
          {errorMsg}
        </div>
      )}

      {/* SUBTAB 1: CONNECTORS & IMPORT */}
      {subtab === 'connect' && (
        <div className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-2">
            {/* LIDL PLUS DIRECT CONNECTOR */}
            <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-lg font-semibold text-white">Lidl Plus — Bezpośrednie API</h2>
                    <p className="text-xs text-slate-400">
                      Oficjalny przepływ OAuth2 PKCE (<code>accounts.lidl.com</code> → <code>tickets.lidlplus.com</code>)
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                      status?.lidl.connected
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {status?.lidl.connected ? 'Połączono' : 'Niepołączono'}
                  </span>
                </div>

                {status?.lidl.connected ? (
                  <div className="space-y-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4 text-xs text-slate-300">
                    <div>
                      Ostatnia synchronizacja:{' '}
                      <strong className="text-white">{status.lidl.last_sync || 'jeszcze nie uruchomiono'}</strong>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={syncLidl}
                        disabled={lidlBusy}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                      >
                        <RefreshCw className={`h-3.5 w-3.5 ${lidlBusy ? 'animate-spin' : ''}`} />
                        Synchronizuj paragony Lidl
                      </button>
                      <button
                        onClick={async () => {
                          await api.delete('/connectors/lidl');
                          loadAll();
                          onNotify('Rozłączono Lidl Plus i usunięto lokalny token.');
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
                      >
                        <Unlink className="h-3.5 w-3.5" /> Rozłącz
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-3 text-xs text-slate-300">
                    <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                      <div className="font-semibold text-slate-100">Krok 1: Wygeneruj link logowania Lidl</div>
                      <p className="text-slate-400">
                        Logujesz się bezpośrednio na oficjalnej stronie <code>accounts.lidl.com</code> w swojej przeglądarce.
                      </p>
                      <button
                        onClick={startLidlPkce}
                        className="rounded-lg bg-sky-500/20 px-3 py-1.5 font-medium text-sky-300 hover:bg-sky-500/30"
                      >
                        Generuj link OAuth2 (accounts.lidl.com)
                      </button>
                      {lidlAuthUrl && (
                        <div className="pt-2">
                          <a
                            href={lidlAuthUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 font-medium text-emerald-400 underline"
                          >
                            Otwórz oficjalne logowanie Lidl Plus <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                          <p className="mt-1 text-[11px] text-slate-400">
                            Po zalogowaniu system automatycznie przekaże kod z <code>com.lidlplus.app://callback</code> do lokalnej aplikacji (otrzymasz powiadomienie). Jeśli z jakiegoś powodu nie zaskoczy, możesz też wkleić link z DevTools poniżej:
                          </p>
                        </div>
                      )}
                    </div>

                    <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                      <div className="font-semibold text-slate-100">Krok 2: Wklej adres callback z parametrem code=</div>
                      <div className="flex gap-2">
                        <input
                          value={lidlCallback}
                          onChange={(e) => setLidlCallback(e.target.value)}
                          placeholder="com.lidlplus.app://callback?code=..."
                          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                        />
                        <button
                          onClick={completeLidlPkce}
                          disabled={lidlBusy || !lidlCallback.trim()}
                          className="rounded-lg bg-emerald-500 px-3 py-1.5 font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-40"
                        >
                          Połącz
                        </button>
                      </div>
                    </div>

                    <details className="rounded-lg border border-slate-800/70 p-3">
                      <summary className="cursor-pointer font-medium text-slate-400 hover:text-slate-200">
                        Alternatywnie: wklej gotowy refresh_token Lidl Plus
                      </summary>
                      <div className="mt-2 flex gap-2">
                        <input
                          type="password"
                          value={lidlManualRefresh}
                          onChange={(e) => setLidlManualRefresh(e.target.value)}
                          placeholder="Wklej refresh_token..."
                          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                        />
                        <button
                          onClick={saveLidlManual}
                          className="rounded-lg bg-slate-700 px-3 py-1.5 text-xs text-white hover:bg-slate-600"
                        >
                          Zapisz
                        </button>
                      </div>
                    </details>
                  </div>
                )}
              </div>
            </div>

            {/* MOJA BIEDRONKA */}
            <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-[#111827] p-5">
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-lg font-semibold text-white">Moja Biedronka — e-Paragony</h2>
                    <p className="text-xs text-slate-400">
                      Portal <code>moja.biedronka.pl</code> (logowanie chronione przez Cloudflare Turnstile + kod SMS)
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                      status?.biedronka.session_expired
                        ? 'bg-rose-500/20 text-rose-300'
                        : status?.biedronka.connected
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {status?.biedronka.session_expired
                      ? 'Sesja wygasła!'
                      : status?.biedronka.connected
                        ? 'Sesja aktywna'
                        : 'Niepołączono'}
                  </span>
                </div>

                <div className="space-y-3 text-xs text-slate-300">
                  <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                    <div className="font-semibold text-slate-100">Dlaczego nie ma tu pola „login i hasło”?</div>
                    <p className="text-slate-400">
                      Strona logowania Biedronki (<code>konto.biedronka.pl</code>) wymaga weryfikacji{' '}
                      <strong>Cloudflare Turnstile (CAPTCHA)</strong> oraz jednorazowego <strong>kodu SMS</strong>, a portal{' '}
                      <code>moja.biedronka.pl</code> używa sesji przeglądarkowej zamiast otwartego API tokenowego.
                    </p>
                  </div>

                  <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-3 space-y-2.5">
                    <div className="font-semibold text-emerald-300">
                      Zdalne okno logowania Moja Biedronka (bez DevTools!)
                    </div>
                    <p className="text-slate-300">
                      Kliknij poniżej, aby otworzyć przeglądarkę na Raspberry Pi z oficjalną stroną{' '}
                      <code>moja.biedronka.pl</code>. Sam przejdziesz Turnstile i kod SMS, a aplikacja{' '}
                      <strong>automatycznie pobierze świeżą sesję, zsynchronizuje e-paragony i zamknie okno</strong> (zwalniając pamięć RAM).
                    </p>

                    {status?.biedronka.browser?.active ? (
                      <div className="space-y-2 rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-sky-100">
                        <div className="flex items-center justify-between text-xs font-semibold">
                          <span>Status okna: {status.biedronka.browser.state}</span>
                          <span>
                            Przechwycono: {status.biedronka.browser.receipts_captured} (sparowano:{' '}
                            {status.biedronka.browser.matched_to_card})
                          </span>
                        </div>
                        <p className="text-[11px] opacity-90">{status.biedronka.browser.message}</p>
                        <div className="flex flex-wrap gap-2 pt-1">
                          <button
                            onClick={scanBiedronkaBrowser}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                          >
                            <RefreshCw className="h-3.5 w-3.5" /> Skanuj otwartą stronę
                          </button>
                          <button
                            onClick={stopBiedronkaBrowser}
                            className="rounded-lg border border-slate-600 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                          >
                            Zamknij okno Chromium
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-2">
                        <div className="flex flex-wrap gap-2">
                          {status?.biedronka.connected && (
                            <>
                              <button
                                onClick={syncBiedronka}
                                disabled={biedBusy}
                                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                              >
                                <RefreshCw className={`h-3.5 w-3.5 ${biedBusy ? 'animate-spin' : ''}`} />
                                Synchronizuj paragony Biedronka
                              </button>
                              <button
                                onClick={checkBiedronkaKeepalive}
                                disabled={biedBusy}
                                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                              >
                                Sprawdź sesję (keep-alive)
                              </button>
                            </>
                          )}
                          <button
                            onClick={startBiedronkaBrowser}
                            disabled={biedBusy}
                            className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50 ${
                              status?.biedronka.session_expired || !status?.biedronka.connected
                                ? 'bg-amber-400 text-slate-950 hover:bg-amber-300'
                                : 'border border-slate-700 bg-slate-900 text-slate-200 hover:bg-slate-800'
                            }`}
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                            {biedBusy
                              ? 'Uruchamiam...'
                              : status?.biedronka.session_expired
                                ? 'Zaloguj ponownie (zdalne okno)'
                                : status?.biedronka.connected
                                  ? 'Otwórz zdalne okno logowania'
                                  : 'Zaloguj do Moja Biedronka'}
                          </button>
                        </div>
                        {status?.biedronka.session_expired && (
                          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11px] text-rose-200">
                            <strong>Uwaga:</strong> {status.biedronka.keepalive_error || 'Sesja wygasła.'} Rozwiń sekcję „Odśwież sesję zdalnie” poniżej i wklej świeże Cookie z <code>moja.biedronka.pl</code>.
                          </div>
                        )}
                        <div className="space-y-0.5 text-[11px] text-slate-400">
                          {status?.biedronka.last_sync && (
                            <div>
                              Ostatnia synchronizacja:{' '}
                              <strong className="text-slate-200">{status.biedronka.last_sync}</strong>
                            </div>
                          )}
                          <div>
                            Keep-alive (co {status?.auto_sync?.keepalive_minutes ?? 25} min):{' '}
                            <strong className={status?.biedronka.session_expired ? 'text-rose-300' : 'text-emerald-300'}>
                              {status?.biedronka.last_keepalive || 'czeka na pierwszy ping'}
                            </strong>
                          </div>
                        </div>
                        {status?.biedronka.browser?.message && (
                          <p className="text-[11px] text-slate-400">{status.biedronka.browser.message}</p>
                        )}
                      </div>
                    )}
                  </div>

                  <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 space-y-1.5">
                    <div className="font-semibold text-slate-100">Opcja 2: Ręczny import e-paragonów (PDF/JSON)</div>
                    <p className="text-slate-400">
                      Możesz też pobrać e-paragony bezpośrednio z{' '}
                      <a
                        href="https://moja.biedronka.pl"
                        target="_blank"
                        rel="noreferrer"
                        className="text-emerald-400 underline"
                      >
                        moja.biedronka.pl
                      </a>{' '}
                      i przeciągnąć je poniżej lub wrzucić do folderu <code>paragony/</code>.
                    </p>
                  </div>

                  <details className="rounded-lg border border-slate-800/70 p-3">
                    <summary className="cursor-pointer font-medium text-slate-400 hover:text-slate-200">
                      Odśwież sesję zdalnie (np. dla Raspberry Pi bez ekranu)
                    </summary>
                    <div className="mt-2 space-y-2">
                      <p className="text-[11px] text-slate-400">
                        Gdy sesja na Raspberry Pi wygaśnie: zaloguj się na <code>moja.biedronka.pl/panel/paragons</code> na laptopie, w DevTools (F12 → Sieć) skopiuj nagłówek <code>Cookie</code> z zapytania <code>paragons</code> i wklej poniżej:
                      </p>
                      <input
                        type="password"
                        value={biedCookie}
                        onChange={(e) => setBiedCookie(e.target.value)}
                        placeholder="Wklej nagłówek Cookie z moja.biedronka.pl..."
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                      />
                      <div className="flex flex-wrap gap-2 pt-1">
                        <button
                          onClick={saveBiedronkaSession}
                          disabled={!biedCookie.trim()}
                          className="rounded-lg bg-slate-700 px-3 py-1.5 font-medium text-white hover:bg-slate-600 disabled:opacity-40"
                        >
                          Zapisz Cookie sesji
                        </button>
                        {status?.biedronka.connected && (
                          <button
                            onClick={async () => {
                              await api.delete('/connectors/biedronka');
                              loadAll();
                              onNotify('Usunięto lokalną sesję Moja Biedronka.');
                            }}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-slate-300 hover:bg-slate-800"
                          >
                            <Unlink className="h-3.5 w-3.5" /> Wyczyść sesję
                          </button>
                        )}
                      </div>
                    </div>
                  </details>
                </div>
              </div>
            </div>
          </div>

          {/* Remote noVNC Browser Login Modal (runs on Raspberry Pi, embedded right inside the app!) */}
          {status?.biedronka.browser?.active && status.biedronka.browser.remote_vnc && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-3 sm:p-5">
              <div className="flex h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-slate-700 bg-[#0d131f] shadow-2xl">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/90 px-4 py-3">
                  <div>
                    <div className="flex items-center gap-2 text-sm font-semibold text-white">
                      <span>Zdalne okno logowania: Moja Biedronka</span>
                      <span className="rounded-full bg-sky-500/20 px-2 py-0.5 text-[11px] font-medium text-sky-300">
                        {status.biedronka.browser.state}
                      </span>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-300">{status.biedronka.browser.message}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    {status.biedronka.browser.vnc_ready && (
                      <a
                        href={`http://${window.location.hostname}:${status.biedronka.browser.vnc_port || 6080}/vnc.html?autoconnect=true&resize=scale&reconnect=true`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                      >
                        <ExternalLink className="h-3.5 w-3.5" /> Pełna karta
                      </a>
                    )}
                    <button
                      onClick={scanBiedronkaBrowser}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                    >
                      <RefreshCw className="h-3.5 w-3.5" /> Synchronizuj teraz
                    </button>
                    <button
                      onClick={stopBiedronkaBrowser}
                      className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/25"
                    >
                      Zamknij okno
                    </button>
                  </div>
                </div>

                  {/* Autofill-friendly Login & Password Manager Bridge */}
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-[#111827] px-4 py-2.5 text-xs">
                    <form onSubmit={fillBiedronkaInWindow} className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        name="username"
                        autoComplete="username"
                        value={biedLoginUser}
                        onChange={(e) => setBiedLoginUser(e.target.value)}
                        placeholder={status.biedronka.saved_username || 'E-mail / nr tel. Biedronka'}
                        className="w-44 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white placeholder:text-slate-500"
                      />
                      <input
                        type="password"
                        name="password"
                        autoComplete="current-password"
                        value={biedLoginPass}
                        onChange={(e) => setBiedLoginPass(e.target.value)}
                        placeholder={
                          status.biedronka.has_saved_credentials
                            ? '•••••••• (zapisane na Pi)'
                            : 'Hasło (menedżer haseł podpowie)'
                        }
                        className="w-48 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white placeholder:text-slate-500"
                      />
                      <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-slate-300">
                        <input
                          type="checkbox"
                          checked={biedRemember}
                          onChange={(e) => setBiedRemember(e.target.checked)}
                          className="h-3.5 w-3.5 rounded accent-emerald-500"
                        />
                        Zapamiętaj na Pi
                      </label>
                      <button
                        type="submit"
                        className="rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                      >
                        Wypełnij w oknie
                      </button>
                      {status.biedronka.has_saved_credentials && (
                        <button
                          type="button"
                          onClick={async () => {
                            await api.delete('/connectors/biedronka/credentials');
                            onNotify('Usunięto zapisane dane logowania Biedronki z bazy Pi.');
                            api.get<ConnectorStatus>('/connectors/status').then(setStatus);
                          }}
                          className="text-[11px] text-slate-400 underline hover:text-rose-300"
                        >
                          Usuń zapisane
                        </button>
                      )}
                    </form>

                    <form onSubmit={sendQuickTextToWindow} className="flex items-center gap-1.5">
                      <input
                        value={biedQuickText}
                        onChange={(e) => setBiedQuickText(e.target.value)}
                        placeholder="Wklej kod SMS / tekst..."
                        className="w-40 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white placeholder:text-slate-500"
                      />
                      <button
                        type="submit"
                        className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                      >
                        Wpisz
                      </button>
                    </form>
                  </div>

                  <div className="relative flex-1 bg-black">
                  {status.biedronka.browser.vnc_ready ? (
                    <iframe
                      title="Moja Biedronka — zdalne logowanie"
                      src={`http://${window.location.hostname}:${status.biedronka.browser.vnc_port || 6080}/vnc.html?autoconnect=true&resize=scale&reconnect=true&show_dot=true`}
                      className="h-full w-full border-0"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center text-sm text-slate-300">
                      Uruchamiam zdalną przeglądarkę Chromium na Raspberry Pi (ok. 3 sekundy)...
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Drag & drop E-Paragony */}
          <div className="rounded-xl border-2 border-dashed border-slate-700 bg-[#111827]/70 p-6 text-center">
            <Upload className="mx-auto h-8 w-8 text-emerald-400" />
            <h3 className="mt-2 text-base font-semibold text-white">
              Wgraj e-paragony z Lidla lub Biedronki (JSON / PDF)
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              Możesz też wrzucać pliki do katalogu <code>paragony/</code> — aplikacja automatycznie rozpozna sklep, produkty, rabaty i dopasuje paragon do transakcji z karty Pekao!
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-3">
              <label className="cursor-pointer rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400">
                {uploading ? 'Importuję...' : 'Wybierz pliki e-paragonów (.json, .pdf)'}
                <input
                  type="file"
                  multiple
                  accept=".json,.pdf"
                  className="hidden"
                  onChange={(e) => handleUploadReceipts(e.target.files)}
                />
              </label>
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 2: RECEIPTS LIST & UNMATCHED CARD VISITS */}
      {subtab === 'list' && (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <div className="flex items-center justify-between">
              <div className="flex gap-2">
                {['all', 'lidl', 'biedronka'].map((s) => (
                  <button
                    key={s}
                    onClick={() => setStoreFilter(s)}
                    className={`rounded-lg px-3 py-1 text-xs font-medium ${
                      storeFilter === s
                        ? 'bg-emerald-500 text-slate-950'
                        : 'border border-slate-800 bg-slate-900 text-slate-300'
                    }`}
                  >
                    {s === 'all' ? 'Wszystkie' : s === 'lidl' ? 'Lidl' : 'Biedronka'}
                  </button>
                ))}
              </div>
              <button
                onClick={handleRematch}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1 text-xs text-slate-300 hover:bg-slate-800"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Dopasuj do karty
              </button>
            </div>

            {receipts.length === 0 ? (
              <div className="rounded-xl border border-slate-800 bg-[#111827] p-8 text-center text-sm text-slate-400">
                Nie masz jeszcze zaimportowanych e-paragonów. Połącz Lidl Plus / Biedronkę lub wgraj pliki JSON/PDF w zakładce „Połączenia i Import”.
              </div>
            ) : (
              <div className="space-y-2">
                {receipts.map((r) => (
                  <div
                    key={r.id}
                    onClick={() => openReceiptDetail(r.id)}
                    className={`flex cursor-pointer items-center justify-between rounded-xl border p-4 transition ${
                      selectedReceipt?.receipt.id === r.id
                        ? 'border-emerald-500/60 bg-emerald-500/10'
                        : 'border-slate-800 bg-[#111827] hover:border-slate-700'
                    }`}
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-white">{r.store_name || r.store}</span>
                        <span className="font-mono text-xs text-slate-400">{r.receipt_date}</span>
                        {r.matched_transaction_id && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-300">
                            <CheckCircle2 className="h-3 w-3" /> Sparowany z kartą
                          </span>
                        )}
                      </div>
                      <div className="mt-1 text-xs text-slate-400">
                        {r.items_count ?? 0} produktów
                        {r.total_discount > 0 && (
                          <span className="ml-2 text-emerald-400">
                            · Oszczędzono {formatPLN(r.total_discount)}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-semibold tabular-nums text-white">{formatPLN(r.total_amount)}</span>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteReceipt(r.id);
                        }}
                        className="rounded p-1 text-slate-500 hover:bg-slate-800 hover:text-rose-400"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Unmatched card visits from Pekao statements */}
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
              <h3 className="text-sm font-semibold text-white">
                Ostatnie zakupy Lidl & Biedronka na karcie bez podpiętego paragonu ({unmatched.length})
              </h3>
              <p className="mb-3 text-xs text-slate-400">
                Po pobraniu e-paragonów aplikacja automatycznie powiąże je po dacie i kwocie z poniższymi płatnościami:
              </p>
              <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
                {unmatched.slice(0, 25).map((u) => (
                  <div
                    key={u.id}
                    className="flex items-center justify-between rounded-lg bg-slate-900/60 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                          u.store === 'lidl'
                            ? 'bg-sky-500/20 text-sky-300'
                            : 'bg-amber-500/20 text-amber-300'
                        }`}
                      >
                        {u.store}
                      </span>
                      <span className="font-mono text-slate-400">{u.tx_date}</span>
                      <span className="text-slate-200">{u.merchant_clean}</span>
                    </div>
                    <span className="font-semibold tabular-nums text-white">{formatPLN(u.amount)}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Right side: Receipt items detail */}
          <div className="lg:col-span-5">
            <div className="sticky top-6 rounded-xl border border-slate-800 bg-[#111827] p-5">
              {selectedReceipt ? (
                <div>
                  <h3 className="text-base font-semibold text-white">
                    {selectedReceipt.receipt.store_name}
                  </h3>
                  <p className="text-xs text-slate-400">
                    {selectedReceipt.receipt.receipt_date} {selectedReceipt.receipt.receipt_time || ''} · Suma:{' '}
                    <strong className="text-white">{formatPLN(selectedReceipt.receipt.total_amount)}</strong>
                  </p>
                  <div className="mt-4 max-h-[60vh] divide-y divide-slate-800/70 overflow-y-auto text-xs">
                    {selectedReceipt.items.map((it) => (
                      <div key={it.id} className="flex items-center justify-between py-2">
                        <div className="min-w-0 pr-2">
                          <div className="truncate font-medium text-slate-100">{it.name}</div>
                          <div className="text-[11px] text-slate-400">
                            {it.product_category} · {it.quantity} {it.unit} × {formatPLN(it.unit_price)}
                            {it.discount > 0 && (
                              <span className="ml-1.5 text-emerald-400">(-{formatPLN(it.discount)})</span>
                            )}
                          </div>
                        </div>
                        <div className="shrink-0 font-semibold tabular-nums text-white">
                          {formatPLN(it.total_price)}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="py-12 text-center text-sm text-slate-400">
                  Kliknij paragon z listy po lewej, aby zobaczyć szczegółowe pozycje produktów i rabaty.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 3: PRODUCT & PRICE ANALYTICS */}
      {subtab === 'analytics' && analytics && (
        <div className="space-y-6">
          {analytics.by_category.length === 0 ? (
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-10 text-center text-sm text-slate-400">
              Brak danych produktowych. Po zaimportowaniu paragonów z Lidla lub Biedronki zobaczysz tu podział koszyka (Nabiał, Warzywa, Pieczywo, Chemia...) oraz historię cen każdego produktu.
            </div>
          ) : (
            <>
              <div className="grid gap-6 lg:grid-cols-2">
                <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
                  <h2 className="mb-3 text-base font-semibold text-white">Wydatki wg podkategorii spożywczych</h2>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={analytics.by_category} layout="vertical" margin={{ left: 20 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                        <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                        <YAxis dataKey="category" type="category" stroke="#cbd5e1" fontSize={11} width={130} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#0f172a',
                            border: '1px solid #334155',
                            borderRadius: '10px',
                            fontSize: '12px',
                          }}
                          formatter={(v: unknown) => [formatPLN(Number(v)), 'Wydano']}
                        />
                        <Bar dataKey="total_spent" fill="#10b981" radius={[0, 6, 6, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                {/* Price History Chart */}
                <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
                  <div className="mb-3 flex items-center justify-between gap-2">
                    <h2 className="text-base font-semibold text-white">Historia ceny produktu</h2>
                    <input
                      value={selectedProduct}
                      onChange={(e) => setSelectedProduct(e.target.value)}
                      placeholder="Wpisz lub kliknij produkt z tabeli..."
                      className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1 text-xs text-white"
                    />
                  </div>
                  {analytics.price_history.length > 0 ? (
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={analytics.price_history}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                          <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                          <YAxis stroke="#94a3b8" fontSize={11} tickFormatter={(v) => `${v} zł`} />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: '#0f172a',
                              border: '1px solid #334155',
                              borderRadius: '10px',
                              fontSize: '12px',
                            }}
                            formatter={(v: unknown) => [formatPLN(Number(v)), 'Cena jedn.']}
                          />
                          <Line type="monotone" dataKey="unit_price" stroke="#38bdf8" strokeWidth={2} dot={{ r: 4 }} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <div className="flex h-64 items-center justify-center text-xs text-slate-400">
                      Wybierz produkt z poniższej tabeli, aby zobaczyć zmiany jego ceny w czasie.
                    </div>
                  )}
                </div>
              </div>

              {/* Top Products Table */}
              <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#111827]">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 bg-slate-900/70 text-slate-400">
                    <tr>
                      <th className="px-4 py-3">Produkt (kliknij dla wykresu ceny)</th>
                      <th className="px-4 py-3">Kategoria</th>
                      <th className="px-4 py-3 text-right">Zakupy</th>
                      <th className="px-4 py-3 text-right">Śr. cena</th>
                      <th className="px-4 py-3 text-right">Min / Max</th>
                      <th className="px-4 py-3 text-right">Łącznie</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {analytics.top_products.map((p) => (
                      <tr
                        key={p.normalized_name}
                        onClick={() => setSelectedProduct(p.normalized_name)}
                        className="cursor-pointer hover:bg-slate-800/40"
                      >
                        <td className="px-4 py-2.5 font-medium text-slate-100">{p.display_name}</td>
                        <td className="px-4 py-2.5 text-slate-400">{p.product_category}</td>
                        <td className="px-4 py-2.5 text-right tabular-nums text-slate-300">{p.buy_count}x</td>
                        <td className="px-4 py-2.5 text-right tabular-nums text-slate-200">
                          {formatPLN(p.avg_unit_price)}
                        </td>
                        <td className="px-4 py-2.5 text-right tabular-nums text-slate-400">
                          {formatPLN(p.min_unit_price)} – {formatPLN(p.max_unit_price)}
                        </td>
                        <td className="px-4 py-2.5 text-right font-semibold tabular-nums text-emerald-400">
                          {formatPLN(p.total_spent)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
