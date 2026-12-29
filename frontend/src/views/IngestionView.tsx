import React, { useState, useRef, useEffect } from 'react';
import { useDatasets, Dataset, HealResponse } from '../hooks/useDatasets';
import { VisualDiff } from '../components/VisualDiff';
import { SafeMarkdown } from '../components/SafeMarkdown';
import { useNavigate } from 'react-router-dom';
import {
  UploadCloud,
  AlertTriangle,
  RefreshCw,
  Download,
  Loader2,
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  Sparkles,
  ShieldAlert,
} from 'lucide-react';
import { BarChart, Bar, ResponsiveContainer, XAxis, YAxis, Tooltip } from 'recharts';
import axios from 'axios';
import { useWorkspace } from '../context/WorkspaceContext';

interface StructuredAnomaly {
  id: string;
  column: string;
  kind: string;
  count: number;
  percentage: number;
  severity: string;
  message: string;
}

interface AnomalyAccordionRowProps {
  anomaly: StructuredAnomaly;
  datasetUuid: string;
  workspaceId: number | null;
  canAnalyze: boolean;
}

const getFileExtLabel = (filename?: string): string => {
  if (!filename || !filename.includes('.')) return '';
  return `.${filename.split('.').pop()!.toUpperCase()}`;
};

const splitFindingAndHypotheses = (raw: string | null): { verified: string; hypotheses: string | null } => {
  if (!raw) return { verified: '', hypotheses: null };
  const cleaned = raw.trim();
  const marker = cleaned.match(/\n(?=#{1,4}\s*|\*\*)?(?:possible|unconfirmed|ai)\s+(?:causes|hypotheses|explanations)[^\n]*\n?/i);
  if (!marker || marker.index === undefined) {
    return { verified: cleaned, hypotheses: null };
  }
  const verified = cleaned.slice(0, marker.index).trim();
  const hypotheses = cleaned.slice(marker.index + marker[0].length).trim();
  return { verified: verified || cleaned, hypotheses: hypotheses || null };
};

const AnomalyAccordionRow: React.FC<AnomalyAccordionRowProps> = ({ anomaly, datasetUuid, workspaceId, canAnalyze }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [explanation, setExplanation] = useState<string | null>(null);
  const [chartData, setChartData] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [sourceLabel, setSourceLabel] = useState<'ai' | 'deterministic' | null>(null);

  const canInvestigate =
    canAnalyze &&
    anomaly.column !== '__dataset__' &&
    ['missing_values', 'type_mismatch', 'statistical_outliers'].includes(anomaly.kind);

  const handleToggle = async () => {
    const nextState = !isOpen;
    setIsOpen(nextState);
    if (nextState && canInvestigate && !explanation && workspaceId) {
      setLoading(true);
      try {
        const response = await axios.get(`/api/v1/datasets/${datasetUuid}/anomaly-explanations`, {
          params: { column_name: anomaly.column, anomaly_kind: anomaly.kind },
          headers: { 'X-Workspace-ID': String(workspaceId) },
        });
        setExplanation(response.data.explanation_text);
        setChartData(response.data.chart_data || []);
        setSourceLabel(response.data.source === 'ai' ? 'ai' : 'deterministic');
      } catch (err: any) {
        console.error(err);
        setExplanation(err?.response?.data?.detail || 'Failed to load statistical anomaly diagnostics.');
        setSourceLabel('deterministic');
      } finally {
        setLoading(false);
      }
    }
  };

  const { verified, hypotheses } = splitFindingAndHypotheses(explanation);
  const hasMeaningfulChart = chartData.length >= 2;
  const singleCategory = chartData.length === 1 ? chartData[0] : null;

  return (
    <div className="border-b border-slate-200 last:border-0 bg-white">
      <button
        onClick={handleToggle}
        className="w-full flex items-center justify-between p-4 text-left font-medium text-xs text-slate-700 hover:bg-slate-50 transition-colors cursor-pointer"
      >
        <div className="flex items-center space-x-2.5">
          <AlertTriangle className={`h-4 w-4 flex-shrink-0 ${
            anomaly.severity === 'high' ? 'text-rose-500' : anomaly.severity === 'info' ? 'text-sky-500' : 'text-amber-500'
          }`} />
          <span className="font-semibold text-slate-800">{anomaly.message}</span>
          <span className="text-[9px] uppercase font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-500">
            {anomaly.severity}
          </span>
        </div>
        {canInvestigate && (
          <div className="flex items-center space-x-1.5 text-slate-400">
            {isOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </div>
        )}
      </button>

      {isOpen && canInvestigate && (
        <div className="px-4 pb-4 pt-1 bg-slate-50/50 border-t border-slate-100">
          {loading ? (
            <div className="flex items-center space-x-2 py-4 text-xs text-slate-400">
              <Loader2 className="h-4 w-4 animate-spin text-brand-teal" />
              <span>Analyzing actual dataset correlations...</span>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-start pt-2">
              <div className={`${hasMeaningfulChart ? 'md:col-span-2' : 'md:col-span-3'} space-y-3`}>
                <div className="bg-white border border-slate-200 rounded-xl p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center space-x-1.5 text-[10px] font-bold text-[#059669] uppercase tracking-wider">
                      <Sparkles className="h-3.5 w-3.5" />
                      <span>Verified Statistical Findings</span>
                    </div>
                    {sourceLabel && (
                      <span className={`text-[9px] font-bold uppercase px-1.5 py-0.5 rounded ${
                        sourceLabel === 'ai' ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'
                      }`}>
                        {sourceLabel === 'ai' ? 'AI-Assisted' : 'Deterministic'}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2 text-[10px] text-slate-600">
                    <span className="bg-slate-50 border border-slate-200 rounded px-2 py-0.5">
                      Affected Rows: <strong>{anomaly.count.toLocaleString()}</strong> ({anomaly.percentage}%)
                    </span>
                    {singleCategory && (
                      <span className="bg-slate-50 border border-slate-200 rounded px-2 py-0.5">
                        Category{singleCategory.group_by ? ` (${singleCategory.group_by})` : ''}:{' '}
                        <strong>{singleCategory.category}</strong>
                      </span>
                    )}
                  </div>
                  <SafeMarkdown content={verified} className="text-xs" />
                </div>

                {hypotheses && (
                  <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-3.5 space-y-1.5">
                    <span className="text-[10px] font-bold text-amber-800 uppercase tracking-wider block">
                      Unconfirmed Hypotheses (Require Domain Verification)
                    </span>
                    <SafeMarkdown content={hypotheses} className="text-xs" />
                  </div>
                )}
              </div>

              {hasMeaningfulChart && (
                <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm space-y-2 flex flex-col justify-between">
                  <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider block">
                    Breakdown{chartData[0]?.group_by ? ` by ${chartData[0].group_by}` : ''}
                  </span>
                  <div className="h-36 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} margin={{ top: 4, right: 4, bottom: 16, left: -12 }}>
                        <XAxis
                          dataKey="category"
                          tick={{ fontSize: 9, fill: '#64748B' }}
                          interval={0}
                          angle={chartData.length > 3 ? -20 : 0}
                          textAnchor={chartData.length > 3 ? 'end' : 'middle'}
                        />
                        <YAxis tick={{ fontSize: 9, fill: '#64748B' }} allowDecimals={false} />
                        <Tooltip
                          contentStyle={{ fontSize: '11px', background: '#fff', borderRadius: '8px', border: '1px solid #e2e8f0' }}
                          formatter={(value: any, _name: any, item: any) => [
                            `${Number(value).toLocaleString()} rows${item?.payload?.percentage !== undefined ? ` (${item.payload.percentage}%)` : ''}`,
                            'Affected',
                          ]}
                        />
                        <Bar dataKey="count" fill="#0D9488" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

type IngestionMode = 'UPLOADING' | 'DIAGNOSTICS' | 'HEALED';

export const IngestionView: React.FC = () => {
  const navigate = useNavigate();
  const { activeWorkspaceId, canEditData } = useWorkspace();
  const {
    uploadDataset,
    healDataset,
    generateReport,
    uploadProgress,
    downloadHealedDataset,
    downloadDatasetFile,
    loading,
    error,
  } = useDatasets();

  const [mode, setMode] = useState<IngestionMode>('UPLOADING');
  const [dragActive, setDragActive] = useState(false);
  const [uploadedDataset, setUploadedDataset] = useState<Dataset | null>(null);
  const [healedData, setHealedData] = useState<HealResponse | null>(null);
  const [maxUploadMb, setMaxUploadMb] = useState<number>(50);
  const [localError, setLocalError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  // User-selected cleaning options (wired directly to backend; trim defaults false to avoid unintended auto-copy)
  const [dropDuplicates, setDropDuplicates] = useState(false);
  const [fillMissing, setFillMissing] = useState(false);
  const [trimWhitespace, setTrimWhitespace] = useState(false);
  const [numericStrategy, setNumericStrategy] = useState<'median' | 'mean'>('median');

  // Optional multi-sheet Excel selection
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [availableSheets, setAvailableSheets] = useState<string[]>([]);
  const [selectedSheet, setSelectedSheet] = useState<string>('');

  useEffect(() => {
    if (!activeWorkspaceId) return;
    axios.get('/api/v1/datasets/config', { headers: { 'X-Workspace-ID': String(activeWorkspaceId) } })
      .then((res) => {
        if (typeof res.data?.max_upload_size_mb === 'number') {
          setMaxUploadMb(res.data.max_upload_size_mb);
        }
      })
      .catch(() => {});
  }, [activeWorkspaceId]);

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') setDragActive(true);
    else if (e.type === 'dragleave') setDragActive(false);
  };

  const handleDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (!canEditData) return;
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      await inspectAndUploadFile(e.dataTransfer.files[0]);
    }
  };

  const handleFileInput = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!canEditData) return;
    if (e.target.files && e.target.files[0]) {
      await inspectAndUploadFile(e.target.files[0]);
    }
  };

  const inspectAndUploadFile = async (file: File) => {
    setLocalError(null);
    if (file.size === 0) {
      setLocalError('Selected file is empty (0 bytes).');
      return;
    }
    if (file.size > maxUploadMb * 1024 * 1024) {
      setLocalError(`File exceeds the maximum allowed size of ${maxUploadMb} MB.`);
      return;
    }

    const lower = file.name.toLowerCase();
    if (lower.endsWith('.xlsx') || lower.endsWith('.xls')) {
      try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await axios.post('/api/v1/schema/preview-headers', fd, {
          headers: { 'X-Workspace-ID': String(activeWorkspaceId) },
        });
        const sheets: string[] = res.data?.available_sheets || [];
        if (sheets.length > 1) {
          setPendingFile(file);
          setAvailableSheets(sheets);
          setSelectedSheet(sheets[0]);
          return;
        }
      } catch (err: any) {
        setLocalError(err?.response?.data?.detail || 'Unable to inspect Excel workbook sheets.');
        return;
      }
    }

    await executeUpload(file, undefined);
  };

  const executeUpload = async (file: File, sheetName?: string) => {
    setLocalError(null);
    try {
      const dataset = await uploadDataset(
        file,
        dropDuplicates,
        fillMissing,
        undefined,
        undefined,
        undefined,
        trimWhitespace,
        sheetName,
      );
      setPendingFile(null);
      setAvailableSheets([]);
      setSelectedSheet('');
      setUploadedDataset(dataset);
      setMode('DIAGNOSTICS');
    } catch (err: any) {
      setLocalError(err?.response?.data?.detail || err?.message || 'File upload failed.');
    }
  };

  const triggerHeal = async () => {
    if (!uploadedDataset || !canEditData) return;
    setLocalError(null);
    try {
      const result = await healDataset(uploadedDataset.uuid, {
        drop_duplicates: true,
        fill_missing: true,
        trim_whitespace: trimWhitespace,
        coerce_types: true,
        numeric_strategy: numericStrategy,
        categorical_strategy: 'mode',
      });
      setHealedData(result);
      setMode('HEALED');
    } catch (err: any) {
      setLocalError(err?.response?.data?.detail || 'Cleaning failed.');
    }
  };

  const handleProceedToDashboard = () => {
    const targetUuid = healedData ? healedData.dataset_uuid : uploadedDataset?.uuid;
    if (!targetUuid) return;
    navigate(`/dashboard?dataset=${encodeURIComponent(targetUuid)}`);
  };

  const triggerReportDownload = async () => {
    if (!uploadedDataset) return;
    const targetUuid = healedData ? healedData.dataset_uuid : uploadedDataset.uuid;
    try {
      await generateReport(targetUuid, `Datalyze AI - Diagnostics Report (${uploadedDataset.filename})`);
    } catch (err) {
      console.error('Report downloading failed:', err);
    }
  };

  const resetUploader = () => {
    setMode('UPLOADING');
    setUploadedDataset(null);
    setHealedData(null);
    setPendingFile(null);
    setAvailableSheets([]);
    setSelectedSheet('');
    setLocalError(null);
  };

  const getColumnsDiff = () => {
    const diff: Record<string, any> = {};
    if (!uploadedDataset?.health_report) return diff;
    const originalCols = uploadedDataset.health_report.columns;
    const healedCols = healedData?.healed_profile?.columns || {};
    Object.keys(originalCols).forEach((col) => {
      const orig = originalCols[col];
      const healed = healedCols[col];
      diff[col] = {
        originalType: `${orig.inferred_type} (${orig.type})`,
        originalMissing: orig.missing_count,
        originalMismatch: orig.mismatch_count,
        healedType: healed ? `${healed.inferred_type} (${healed.type})` : 'unknown',
        healedMissing: healed ? healed.missing_count : -1,
        healedMismatch: healed ? healed.mismatch_count : -1,
      };
    });
    return diff;
  };

  const scoreBreakdown = uploadedDataset?.health_report?.score_breakdown;
  const anomalies: StructuredAnomaly[] = uploadedDataset?.health_report?.anomalies || [];

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">Data Upload &amp; Cleaning</h1>
          <p className="text-xs text-slate-500 mt-1">
            Upload, profile, and safely clean CSV, Excel (.xlsx/.xls), or JSON datasets of any domain
          </p>
        </div>
        {mode !== 'UPLOADING' && (
          <button
            onClick={resetUploader}
            className="flex items-center space-x-1.5 text-xs text-brand-teal hover:underline font-medium cursor-pointer"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Upload New File</span>
          </button>
        )}
      </div>

      {!canEditData && (
        <div className="bg-amber-50 border border-amber-200 p-4 rounded-xl flex items-center space-x-2 text-xs text-amber-800">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>Viewer role has read-only access. Uploading or cleaning datasets requires Analyst, Admin, or Owner permissions.</span>
        </div>
      )}

      {mode === 'UPLOADING' && canEditData && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-stretch">
            <div className="md:col-span-2 flex">
              <div
                onDragEnter={handleDrag}
                onDragOver={handleDrag}
                onDragLeave={handleDrag}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`bg-white p-12 rounded-2xl border-2 border-dashed text-center cursor-pointer transition-all duration-200 flex-1 flex flex-col justify-center items-center ${
                  dragActive ? 'border-[#059669] bg-[#ECFDF5]/60' : 'border-slate-300 hover:border-[#059669]'
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  onChange={handleFileInput}
                  accept=".csv,.xlsx,.xls,.json"
                  className="hidden"
                />
                <div className="mx-auto h-16 w-16 bg-slate-50 border border-slate-200 rounded-xl flex items-center justify-center mb-4">
                  <UploadCloud className="h-8 w-8 text-brand-teal" />
                </div>
                <h3 className="text-md font-semibold text-slate-800">Drag & drop your file here</h3>
                <p className="text-xs text-slate-400 mt-1.5 max-w-sm mx-auto">
                  Supports CSV, Excel (.xlsx, .xls) and JSON files up to {maxUploadMb} MB. Original files are always preserved.
                </p>
                <button
                  type="button"
                  className="mt-6 px-4 py-2 bg-slate-50 text-xs font-bold text-slate-700 rounded-lg border border-slate-200 hover:bg-slate-100 transition-colors cursor-pointer"
                >
                  Browse Files
                </button>
              </div>
            </div>

            <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-4 flex flex-col justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-800 border-b border-slate-100 pb-2">
                  Cleaning Options
                </h3>
                <div className="space-y-3 mt-4">
                  <label className="flex items-start space-x-3 text-xs text-slate-700 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={dropDuplicates}
                      onChange={(e) => setDropDuplicates(e.target.checked)}
                      className="rounded bg-white border-slate-300 text-brand-teal focus:ring-0 mt-0.5"
                    />
                    <span><strong className="block">Drop Exact Duplicates</strong>Creates a cleaned copy without exact duplicate rows.</span>
                  </label>
                  <label className="flex items-start space-x-3 text-xs text-slate-700 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={fillMissing}
                      onChange={(e) => setFillMissing(e.target.checked)}
                      className="rounded bg-white border-slate-300 text-brand-teal focus:ring-0 mt-0.5"
                    />
                    <span><strong className="block">Impute Missing Values</strong>Uses median/mean for numeric and mode for categorical fields.</span>
                  </label>
                  <label className="flex items-start space-x-3 text-xs text-slate-700 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={trimWhitespace}
                      onChange={(e) => setTrimWhitespace(e.target.checked)}
                      className="rounded bg-white border-slate-300 text-brand-teal focus:ring-0 mt-0.5"
                    />
                    <span><strong className="block">Trim Whitespace</strong>Strips leading/trailing spaces in text cells.</span>
                  </label>
                  <div className="pt-2 space-y-1 text-xs">
                    <label className="font-semibold text-slate-600 block">Numeric Imputation Strategy</label>
                    <select
                      value={numericStrategy}
                      onChange={(e) => setNumericStrategy(e.target.value as 'median' | 'mean')}
                      className="w-full bg-white border border-slate-300 rounded px-2 py-1.5 text-xs"
                    >
                      <option value="median">Median (outlier-resistant)</option>
                      <option value="mean">Mean (average)</option>
                    </select>
                  </div>
                </div>
              </div>
              <div className="bg-slate-50 border border-slate-150 p-3 rounded-lg text-[10px] text-slate-500">
                Statistical outliers and negative numbers are never automatically removed.
              </div>
            </div>
          </div>

          {pendingFile && availableSheets.length > 1 && (
            <div className="bg-white border border-slate-200 p-5 rounded-xl shadow-sm space-y-3">
              <p className="text-xs font-bold text-slate-800">
                Workbook &ldquo;{pendingFile.name}&rdquo; contains {availableSheets.length} sheets. Select the sheet to ingest:
              </p>
              <div className="flex flex-wrap gap-3 items-center">
                <select
                  value={selectedSheet}
                  onChange={(e) => setSelectedSheet(e.target.value)}
                  className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-xs font-semibold"
                >
                  {availableSheets.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
                <button
                  onClick={() => executeUpload(pendingFile, selectedSheet)}
                  disabled={loading}
                  className="px-4 py-2 bg-brand-teal text-white font-bold text-xs rounded-lg cursor-pointer"
                >
                  Ingest Selected Sheet
                </button>
                <button
                  onClick={resetUploader}
                  className="px-3 py-2 bg-slate-100 text-slate-700 font-bold text-xs rounded-lg cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {uploadProgress > 0 && (
            <div className="bg-white p-6 rounded-xl border border-slate-200 space-y-3 shadow-sm">
              <div className="flex justify-between text-xs font-medium">
                <span className="text-slate-500 flex items-center space-x-2">
                  <Loader2 className="h-4 w-4 animate-spin text-brand-teal" />
                  <span>Uploading & profiling dataset...</span>
                </span>
                <span className="text-brand-teal">{uploadProgress}%</span>
              </div>
              <div className="w-full bg-slate-100 rounded-full h-2">
                <div className="bg-brand-teal h-2 rounded-full transition-all duration-300" style={{ width: `${uploadProgress}%` }} />
              </div>
            </div>
          )}

          {(localError || error) && (
            <div className="bg-rose-50 border border-rose-200 rounded-lg p-4 flex items-start space-x-3 text-xs text-rose-700">
              <AlertTriangle className="h-5 w-5 flex-shrink-0" />
              <span>{localError || error}</span>
            </div>
          )}
        </div>
      )}

      {mode === 'DIAGNOSTICS' && uploadedDataset && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-5">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                {uploadedDataset.filename}
                {uploadedDataset.health_report?.ingestion_meta?.selected_sheet
                  ? ` (Sheet: ${uploadedDataset.health_report.ingestion_meta.selected_sheet})`
                  : ''}
              </span>
              <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                (uploadedDataset.health_score ?? 0) >= 80 ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'
              }`}>
                Quality Score: {uploadedDataset.health_score ?? 0}/100
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="bg-slate-50 p-4 rounded-xl text-center">
                <span className="text-[9px] font-bold text-slate-400 uppercase block">Total Rows</span>
                <span className="text-lg font-black text-slate-800">{uploadedDataset.row_count ?? 0}</span>
              </div>
              <div className="bg-slate-50 p-4 rounded-xl text-center">
                <span className="text-[9px] font-bold text-slate-400 uppercase block">Columns</span>
                <span className="text-lg font-black text-slate-800">{uploadedDataset.column_count ?? 0}</span>
              </div>
              <div className="bg-slate-50 p-4 rounded-xl text-center">
                <span className="text-[9px] font-bold text-slate-400 uppercase block">Missing Cells</span>
                <span className="text-lg font-black text-slate-800">
                  {uploadedDataset.health_report?.summary.missing_cells ?? 0} ({uploadedDataset.health_report?.summary.missing_percentage ?? 0}%)
                </span>
              </div>
              <div className="bg-slate-50 p-4 rounded-xl text-center">
                <span className="text-[9px] font-bold text-slate-400 uppercase block">Duplicate Rows</span>
                <span className="text-lg font-black text-slate-800">
                  {uploadedDataset.health_report?.summary.duplicate_rows ?? 0} ({uploadedDataset.health_report?.summary.duplicate_percentage ?? 0}%)
                </span>
              </div>
            </div>

            {scoreBreakdown && (
              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 text-[10px] text-slate-600 space-y-1.5">
                <div className="grid grid-cols-3 gap-3">
                  <div>Completeness (45%): <strong>{scoreBreakdown.completeness_score}</strong></div>
                  <div>Uniqueness (25%): <strong>{scoreBreakdown.uniqueness_score}</strong></div>
                  <div>Consistency (30%): <strong>{scoreBreakdown.consistency_score}</strong></div>
                </div>
                <p className="text-[10px] text-slate-500">
                  Quality score measures missing values, duplicates, and type consistency only. Statistical outliers and negative numbers remain preserved for review.
                </p>
              </div>
            )}

            <div className="space-y-2 pt-2 border-t border-slate-100">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">
                Structured Findings & Anomalies (Click supported rows to inspect correlations)
              </span>
              <div className="border border-slate-200 rounded-xl overflow-hidden bg-slate-50/50">
                {anomalies.length > 0 ? (
                  anomalies.map((anom) => (
                    <AnomalyAccordionRow
                      key={anom.id}
                      anomaly={anom}
                      datasetUuid={uploadedDataset.uuid}
                      workspaceId={activeWorkspaceId}
                      canAnalyze={canEditData}
                    />
                  ))
                ) : (
                  <div className="p-4 text-xs text-slate-500">No anomalies flagged in this dataset.</div>
                )}
              </div>
            </div>

            {localError && (
              <div className="bg-rose-50 border border-rose-200 rounded-lg p-3 text-xs text-rose-700">{localError}</div>
            )}

            <div className="flex flex-wrap gap-3 pt-4 border-t border-slate-100">
              {canEditData && (
                <button
                  onClick={triggerHeal}
                  disabled={loading}
                  className="flex-1 flex items-center justify-center space-x-1.5 px-4 py-2.5 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-brand-teal/60 text-white font-bold text-xs rounded-lg shadow-md transition-colors cursor-pointer"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                  <span>Create Cleaned Copy</span>
                </button>
              )}
              <button
                onClick={() => downloadDatasetFile(uploadedDataset.uuid, uploadedDataset.filename)}
                className="flex items-center space-x-1.5 px-4 py-2.5 bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs rounded-lg border border-slate-200 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download Original{getFileExtLabel(uploadedDataset.filename) ? ` (${getFileExtLabel(uploadedDataset.filename)})` : ''}</span>
              </button>
              <button
                onClick={triggerReportDownload}
                className="flex items-center space-x-1.5 px-4 py-2.5 bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs rounded-lg border border-slate-200 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Health Report</span>
              </button>
              <button
                onClick={handleProceedToDashboard}
                className="flex items-center space-x-1.5 px-4 py-2.5 bg-[#0D9488] hover:bg-[#0F766E] text-white font-bold text-xs rounded-lg cursor-pointer"
              >
                <span>Open in Dashboard</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {mode === 'HEALED' && healedData && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-5">
            <VisualDiff
              originalScore={uploadedDataset?.health_score || 0}
              healedScore={healedData.new_health_score}
              filename={uploadedDataset?.filename || ''}
              healedFilename={healedData.healed_filename}
              rowsBefore={healedData.changes_made.rows_before}
              rowsAfter={healedData.changes_made.rows_after}
              missingBefore={healedData.changes_made.missing_before}
              missingAfter={healedData.changes_made.missing_after}
              duplicatesRemoved={healedData.changes_made.duplicates_removed}
              whitespaceTrimmed={healedData.changes_made.whitespace_trimmed_cells}
              columnsImputed={healedData.changes_made.columns_imputed}
              typesCoerced={healedData.changes_made.types_coerced}
              unresolvedIssues={healedData.changes_made.unresolved_issues}
              columnsDiff={getColumnsDiff()}
            />

            <div className="flex flex-col sm:flex-row gap-3 pt-4 border-t border-slate-100">
              {uploadedDataset && (
                <button
                  onClick={() => downloadDatasetFile(uploadedDataset.uuid, uploadedDataset.filename)}
                  className="flex items-center justify-center space-x-1.5 px-4 py-2.5 bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs rounded-lg border border-slate-200 cursor-pointer"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Download Original{getFileExtLabel(uploadedDataset.filename) ? ` (${getFileExtLabel(uploadedDataset.filename)})` : ''}</span>
                </button>
              )}
              <button
                onClick={() => downloadHealedDataset(healedData.dataset_uuid, healedData.healed_filename)}
                className="flex-1 flex items-center justify-center space-x-1.5 px-4 py-2.5 bg-brand-teal hover:bg-brand-teal/90 text-white font-bold text-xs rounded-lg shadow-md cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download Cleaned{getFileExtLabel(healedData.healed_filename) ? ` (${getFileExtLabel(healedData.healed_filename)})` : ''}</span>
              </button>
              <button
                onClick={triggerReportDownload}
                className="flex items-center justify-center space-x-1.5 px-4 py-2.5 bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs rounded-lg border border-slate-200 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Final Report</span>
              </button>
              <button
                onClick={handleProceedToDashboard}
                className="flex-1 flex items-center justify-center space-x-1.5 px-4 py-2.5 bg-[#0D9488] hover:bg-[#0F766E] text-white font-bold text-xs rounded-lg shadow-md cursor-pointer"
              >
                <span>Proceed to Dashboard</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default IngestionView;
