import { useEffect, useState } from 'react';
import { CheckCircle2, FileSpreadsheet, FileText, FolderSync, Upload } from 'lucide-react';
import { api, formatPLN } from '../lib/api';
import type { Statement } from '../types';

interface Props {
  refreshKey: number;
  onNotify: (msg: string) => void;
  onDataChanged: () => void;
}

export function ImportView({ refreshKey, onNotify, onDataChanged }: Props) {
  const [statements, setStatements] = useState<Statement[]>([]);
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState<string | null>(null);

  useEffect(() => {
    api.get<Statement[]>('/statements').then(setStatements);
  }, [refreshKey]);

  const handleScanFolder = async () => {
    setBusy(true);
    try {
      const res = await api.post<{
        pdfs: unknown[];
        csvs: unknown[];
        receipts: unknown[];
        errors: string[];
      }>('/import/scan-folder');
      const msg = `Przeskanowano katalog danych: ${res.pdfs.length} PDF Pekao, ${res.csvs.length} CSV, ${res.receipts.length} paragonów.`;
      setLastResult(res.errors.length ? `${msg} Błędy: ${res.errors.join(', ')}` : msg);
      onNotify(msg);
      onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setBusy(true);
    try {
      const res = await api.upload<{
        pdfs: unknown[];
        csvs: unknown[];
        receipts: unknown[];
        reports_generated?: Array<{ month: string }>;
        errors: string[];
      }>('/import/upload', files);
      const repList = (res.reports_generated || []).map((r) => r.month).join(', ');
      const repNote = repList ? ` · Automatycznie wygenerowano raport za: ${repList}!` : '';
      const msg = `Zaimportowano: ${res.pdfs.length} wyciągów PDF, ${res.csvs.length} plików CSV, ${res.receipts.length} paragonów${repNote}`;
      setLastResult(res.errors.length ? `${msg} Błędy: ${res.errors.join(', ')}` : msg);
      onNotify(msg);
      onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-white">Import plików i Wyciągi Pekao</h1>
          <p className="text-sm text-slate-400">
            Wrzuć nowy miesięczny wyciąg PDF z Banku Pekao, zaktualizowany CSV budżetu lub e-paragony Lidl/Biedronka
          </p>
        </div>

        <button
          onClick={handleScanFolder}
          disabled={busy}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
        >
          <FolderSync className="h-4 w-4" />
          Zeskanuj katalog danych
        </button>
      </div>

      {/* Dropzone */}
      <div className="rounded-2xl border-2 border-dashed border-slate-700 bg-[#111827] p-8 text-center">
        <Upload className="mx-auto h-10 w-10 text-emerald-400" />
        <h2 className="mt-3 text-base font-semibold text-white">
          Przeciągnij i upuść lub wybierz pliki do importu
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          Obsługiwane formaty: <strong>Wyciąg Pekao (.pdf)</strong> · <strong>Budżet (.csv)</strong> ·{' '}
          <strong>E-paragony Lidl & Biedronka (.json, .pdf)</strong>
        </p>
        <div className="mt-4">
          <label className="cursor-pointer rounded-lg bg-slate-800 px-5 py-2.5 text-xs font-semibold text-white hover:bg-slate-700">
            {busy ? 'Przetwarzam...' : 'Wybierz pliki z dysku'}
            <input
              type="file"
              multiple
              accept=".pdf,.csv,.json"
              className="hidden"
              onChange={(e) => handleUpload(e.target.files)}
            />
          </label>
        </div>
        {lastResult && (
          <div className="mx-auto mt-4 max-w-2xl rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
            {lastResult}
          </div>
        )}
      </div>

      {/* Imported Statements */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-5">
        <h2 className="mb-4 flex items-center gap-2 text-base font-semibold text-white">
          <FileText className="h-4 w-4 text-emerald-400" />
          Zaimportowane wyciągi Bank Pekao ({statements.length})
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900/70 text-slate-400">
              <tr>
                <th className="px-4 py-3">Plik</th>
                <th className="px-4 py-3">Okres rozliczeniowy</th>
                <th className="px-4 py-3 text-right">Transakcje</th>
                <th className="px-4 py-3 text-right">Obciążenia</th>
                <th className="px-4 py-3 text-right">Saldo końcowe</th>
                <th className="px-4 py-3 text-right">Suma Sekcji D</th>
                <th className="px-4 py-3 text-center">Weryfikacja</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {statements.map((s) => (
                <tr key={s.id} className="hover:bg-slate-800/30">
                  <td className="px-4 py-3 font-medium text-white">{s.filename}</td>
                  <td className="px-4 py-3 font-mono text-slate-300">
                    {s.period_start} → {s.period_end}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-slate-300">{s.tx_count}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-slate-200">
                    {formatPLN(s.debits_total)}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-slate-200">
                    {formatPLN(s.closing_balance)}
                  </td>
                  <td className="px-4 py-3 text-right font-semibold tabular-nums text-emerald-400">
                    {formatPLN(s.parsed_sum)}
                  </td>
                  <td className="px-4 py-3 text-center">
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                      <CheckCircle2 className="h-3 w-3" /> OK
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="mt-4 flex items-center gap-2 rounded-lg bg-slate-900/60 px-4 py-3 text-xs text-slate-400">
          <FileSpreadsheet className="h-4 w-4 text-cyan-400" />
          <span>
            Obsługiwany katalog danych: pliki wyciągów <code>*.pdf</code>, budżet <code>*.csv</code> oraz podkatalog{' '}
            <code className="text-slate-200">paragony/</code>
          </span>
        </div>
      </div>
    </div>
  );
}
