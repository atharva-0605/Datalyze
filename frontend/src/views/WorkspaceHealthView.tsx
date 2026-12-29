import React, { useEffect, useState, useMemo } from 'react';
import axios from 'axios';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  Cell,
} from 'recharts';
import { useWorkspace } from '../context/WorkspaceContext';
import { useDatasets } from '../hooks/useDatasets';
import { Activity, AlertTriangle, CheckCircle, GitCompare, RefreshCw } from 'lucide-react';

type DriftStatus = 'BASELINE' | 'STABLE' | 'WARNING' | 'DRIFTED' | 'INSUFFICIENT_DATA' | 'INCOMPATIBLE';

interface DriftLog {
  id: number;
  upload_id: string;
  column_name: string;
  mean_value: number | null;
  std_dev_value: number | null;
  cardinality: number;
  drift_status: DriftStatus;
  p_value: number | null;
  created_at: string;
}

interface CompareColumnResult {
  column_name: string;
  data_type: string;
  test_used: string | null;
  drift_status: DriftStatus;
  p_value: number | null;
  statistic: number | null;
  tvd?: number | null;
  baseline_mean: number | null;
  current_mean: number | null;
  baseline_std: number | null;
  current_std: number | null;
  baseline_cardinality: number;
  current_cardinality: number;
  note: string | null;
}

interface CompareResult {
  compatible: boolean;
  status: DriftStatus;
  message: string | null;
  baseline: { uuid: string; filename: string; row_count: number; is_cleaned: boolean } | null;
  current: { uuid: string; filename: string; row_count: number; is_cleaned: boolean } | null;
  shared_columns: string[];
  missing_columns: string[];
  added_columns: string[];
  columns: CompareColumnResult[];
}

const formatPValue = (value: number | null | undefined): string => {
  if (value === null || value === undefined || Number.isNaN(value)) return 'N/A';
  if (value < 0.0001) return '< 0.0001';
  return value.toFixed(4);
};

const statusBadgeStyle = (status: DriftStatus): string => {
  switch (status) {
    case 'DRIFTED':
      return 'bg-rose-50 text-rose-700';
    case 'WARNING':
      return 'bg-amber-50 text-amber-700';
    case 'STABLE':
      return 'bg-emerald-50 text-emerald-700';
    case 'BASELINE':
      return 'bg-blue-50 text-blue-700';
    case 'INSUFFICIENT_DATA':
      return 'bg-slate-100 text-slate-600';
    case 'INCOMPATIBLE':
      return 'bg-purple-50 text-purple-700';
    default:
      return 'bg-slate-50 text-slate-500';
  }
};

export const WorkspaceHealthView: React.FC = () => {
  const { activeWorkspace } = useWorkspace();
  const { datasets, fetchDatasets } = useDatasets();
  const [logs, setLogs] = useState<DriftLog[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [baselineUuid, setBaselineUuid] = useState<string>('');
  const [currentUuid, setCurrentUuid] = useState<string>('');
  const [comparing, setComparing] = useState<boolean>(false);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [compareResult, setCompareResult] = useState<CompareResult | null>(null);

  const targetWorkspaceId = activeWorkspace?.dbId || activeWorkspace?.id;

  const fetchDriftHistory = async () => {
    if (!targetWorkspaceId) return;
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get<DriftLog[]>(`/api/v1/workspace/${targetWorkspaceId}/drift-history`, {
        headers: { 'X-Workspace-ID': String(targetWorkspaceId) },
      });
      setLogs(response.data);
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message || 'Failed to load drift monitor logs.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setCompareResult(null);
    setCompareError(null);
    setBaselineUuid('');
    setCurrentUuid('');
    if (targetWorkspaceId) {
      fetchDriftHistory();
      fetchDatasets();
    }
  }, [targetWorkspaceId, fetchDatasets]);

  const runExplicitComparison = async () => {
    if (!targetWorkspaceId || !baselineUuid || !currentUuid) return;
    setComparing(true);
    setCompareError(null);
    setCompareResult(null);
    try {
      const res = await axios.post<CompareResult>(
        '/api/v1/analytics/drift/compare',
        { baseline_dataset_uuid: baselineUuid, current_dataset_uuid: currentUuid },
        { headers: { 'X-Workspace-ID': String(targetWorkspaceId) } },
      );
      setCompareResult(res.data);
    } catch (err: any) {
      setCompareError(err.response?.data?.detail || err.message || 'Drift comparison failed.');
    } finally {
      setComparing(false);
    }
  };

  const chartData = useMemo(() => {
    if (!compareResult?.columns) return [];
    return compareResult.columns
      .filter((c) => c.p_value !== null)
      .map((c) => {
        const raw = Number(c.p_value);
        const clamped = raw < 0.015;
        return {
          column: c.column_name,
          p_value: raw,
          display_p: clamped ? 0.015 : raw,
          clamped,
          status: c.drift_status,
        };
      });
  }, [compareResult]);

  const compareCoverage = useMemo(() => {
    if (!compareResult) return { isPartial: false, incompatibleCount: 0, insufficientCount: 0 };
    const incompatibleCount = compareResult.columns.filter((c) => c.drift_status === 'INCOMPATIBLE').length;
    const insufficientCount = compareResult.columns.filter((c) => c.drift_status === 'INSUFFICIENT_DATA').length;
    const hasSchemaDiff = compareResult.missing_columns.length > 0 || compareResult.added_columns.length > 0;
    const hasComparable = compareResult.columns.some((c) =>
      ['STABLE', 'WARNING', 'DRIFTED'].includes(c.drift_status),
    );
    return {
      isPartial: hasComparable && (incompatibleCount > 0 || insufficientCount > 0 || hasSchemaDiff),
      incompatibleCount,
      insufficientCount,
    };
  }, [compareResult]);

  const isSameDatasetSelected = Boolean(baselineUuid && currentUuid && baselineUuid === currentUuid);

  const hasClampedBars = useMemo(() => chartData.some((d) => d.clamped), [chartData]);

  const datasetLabelByUuid = useMemo(() => {
    const map: Record<string, string> = {};
    datasets.forEach((d) => {
      const tag = d.filename.toLowerCase().startsWith('healed_') ? 'Cleaned' : 'Original';
      map[d.uuid] = `${d.filename} [${tag}]`;
    });
    return map;
  }, [datasets]);

  const groupedRuns = useMemo(() => {
    const runsMap: Record<string, { timestamp: string; items: DriftLog[] }> = {};
    logs.forEach((log) => {
      if (!runsMap[log.upload_id]) {
        runsMap[log.upload_id] = { timestamp: log.created_at, items: [] };
      }
      runsMap[log.upload_id].items.push(log);
    });

    return Object.entries(runsMap)
      .map(([uploadId, val]) => {
        const statuses = new Set(val.items.map((i) => i.drift_status));
        let status: DriftStatus = 'BASELINE';
        if (statuses.has('DRIFTED')) status = 'DRIFTED';
        else if (statuses.has('WARNING')) status = 'WARNING';
        else if (statuses.has('STABLE')) status = 'STABLE';
        else if (statuses.has('INSUFFICIENT_DATA')) status = 'INSUFFICIENT_DATA';
        else if (statuses.has('INCOMPATIBLE')) status = 'INCOMPATIBLE';

        return { uploadId, timestamp: val.timestamp, status, items: val.items };
      })
      .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
  }, [logs]);

  return (
    <div className="space-y-6 max-w-5xl mx-auto p-4 md:p-8 font-sans">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-200 pb-5">
        <div className="space-y-1">
          <h2 className="text-xl font-black text-slate-800 tracking-tight flex items-center space-x-2">
            <Activity className="h-5 w-5 text-brand-teal" />
            <span>Data Drift Monitor</span>
          </h2>
          <p className="text-xs text-slate-500 font-medium">
            Compare numeric distributions (KS test) and categorical distributions (Chi-square / TVD) against a baseline dataset.
          </p>
        </div>
        <button
          onClick={() => {
            fetchDriftHistory();
            fetchDatasets();
          }}
          disabled={loading || !targetWorkspaceId}
          className="flex items-center justify-center space-x-1.5 px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-brand-teal/60 text-white font-bold text-xs rounded-lg shadow-md transition-all cursor-pointer font-sans"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Monitor</span>
        </button>
      </div>

      {/* Explicit Baseline vs Current Comparison */}
      <div className="bg-white border border-slate-200 p-5 rounded-2xl shadow-sm space-y-4">
        <div className="flex items-center space-x-2">
          <GitCompare className="h-4 w-4 text-brand-teal" />
          <h3 className="text-xs font-black uppercase tracking-wider text-slate-800">
            Compare Two Dataset Versions
          </h3>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
          <label className="text-[10px] font-bold text-slate-500 space-y-1 block">
            <span>Baseline Dataset</span>
            <select
              value={baselineUuid}
              onChange={(e) => {
                setBaselineUuid(e.target.value);
                setCompareResult(null);
                setCompareError(null);
              }}
              className="w-full bg-white border border-slate-300 text-xs text-slate-700 font-semibold rounded-lg px-3 py-2"
            >
              <option value="">-- Select Baseline --</option>
              {datasets.map((d) => (
                <option key={d.uuid} value={d.uuid}>
                  {d.filename} [{d.filename.toLowerCase().startsWith('healed_') ? 'Cleaned' : 'Original'}]{d.template_key ? ' · Sample' : ''}
                </option>
              ))}
            </select>
          </label>
          <label className="text-[10px] font-bold text-slate-500 space-y-1 block">
            <span>Current Dataset</span>
            <select
              value={currentUuid}
              onChange={(e) => {
                setCurrentUuid(e.target.value);
                setCompareResult(null);
                setCompareError(null);
              }}
              className="w-full bg-white border border-slate-300 text-xs text-slate-700 font-semibold rounded-lg px-3 py-2"
            >
              <option value="">-- Select Current --</option>
              {datasets.map((d) => (
                <option key={d.uuid} value={d.uuid}>
                  {d.filename} [{d.filename.toLowerCase().startsWith('healed_') ? 'Cleaned' : 'Original'}]{d.template_key ? ' · Sample' : ''}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={!baselineUuid || !currentUuid || baselineUuid === currentUuid || comparing}
            onClick={runExplicitComparison}
            className="px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold text-xs rounded-lg transition-all cursor-pointer"
          >
            {comparing ? 'Comparing...' : 'Run Drift Check'}
          </button>
        </div>

        {isSameDatasetSelected && (
          <div className="bg-amber-50 border border-amber-200 p-3 rounded-lg text-xs text-amber-800">
            Baseline and Current are the same dataset. Choose two different datasets (or an Original and Cleaned version) to check for distribution drift.
          </div>
        )}

        {compareError && (
          <div className="bg-rose-50 border border-rose-200 p-3 rounded-lg text-xs text-rose-700">
            {compareError}
          </div>
        )}

        {compareResult && (
          <div className="space-y-4 border-t border-slate-100 pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="text-slate-600">
                <span className="font-bold text-slate-800">{compareResult.baseline?.filename}</span>
                {' '}({compareResult.baseline?.row_count} rows) →{' '}
                <span className="font-bold text-slate-800">{compareResult.current?.filename}</span>
                {' '}({compareResult.current?.row_count} rows)
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                {compareCoverage.isPartial && (
                  <span className="px-2.5 py-0.5 rounded text-[10px] font-bold uppercase bg-amber-50 text-amber-700 border border-amber-200">
                    Partially Comparable
                  </span>
                )}
                <span className={`px-2.5 py-0.5 rounded text-[10px] font-bold uppercase ${statusBadgeStyle(compareResult.status)}`}>
                  {compareResult.status}
                </span>
              </div>
            </div>

            {compareCoverage.isPartial && (
              <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
                Not every column could be compared:
                {compareCoverage.incompatibleCount > 0 ? ` ${compareCoverage.incompatibleCount} incompatible` : ''}
                {compareCoverage.insufficientCount > 0 ? ` ${compareCoverage.insufficientCount} insufficient-data` : ''}
                {(compareResult.missing_columns.length > 0 || compareResult.added_columns.length > 0) ? ' and schema column differences' : ''}
                . Treat this result as partially comparable rather than fully verified across the entire dataset.
              </p>
            )}

            {compareResult.message && (
              <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
                {compareResult.message}
              </p>
            )}

            {(compareResult.missing_columns.length > 0 || compareResult.added_columns.length > 0) && (
              <div className="text-[11px] text-slate-500 flex flex-wrap gap-4">
                {compareResult.missing_columns.length > 0 && (
                  <span>Removed: <strong>{compareResult.missing_columns.join(', ')}</strong></span>
                )}
                {compareResult.added_columns.length > 0 && (
                  <span>Added: <strong>{compareResult.added_columns.join(', ')}</strong></span>
                )}
              </div>
            )}

            {chartData.length > 0 && (
              <div className="h-56 w-full bg-slate-50 border border-slate-200 rounded-xl p-3 flex flex-col">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <p className="text-[10px] font-bold text-slate-500 uppercase">
                    Statistical Test p-values (below 0.05 = significant drift)
                  </p>
                  {hasClampedBars && (
                    <span className="text-[10px] text-slate-500">
                      Near-zero bars raised slightly for visibility
                    </span>
                  )}
                </div>
                <div className="flex-1 min-h-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="column" fontSize={10} />
                      <YAxis domain={[0, 1]} fontSize={10} />
                      <Tooltip
                        formatter={(_value: any, _name: any, item: any) => [
                          formatPValue(item?.payload?.p_value),
                          'p-value',
                        ]}
                      />
                      <ReferenceLine y={0.05} stroke="#e11d48" strokeDasharray="4 4" label={{ value: 'p=0.05', fontSize: 9, fill: '#e11d48' }} />
                      <Bar dataKey="display_p" name="p-value" radius={[4, 4, 0, 0]}>
                        {chartData.map((entry, idx) => (
                          <Cell
                            key={idx}
                            fill={entry.status === 'DRIFTED' ? '#e11d48' : entry.status === 'WARNING' ? '#f59e0b' : '#10b981'}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {compareResult.columns.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {compareResult.columns.map((c) => (
                  <div key={c.column_name} className="border border-slate-200 rounded-xl p-3.5 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-800">{c.column_name}</span>
                      <span className={`px-2 py-0.5 rounded text-[9px] font-bold uppercase ${statusBadgeStyle(c.drift_status)}`}>
                        {c.drift_status}
                      </span>
                    </div>
                    <div className="text-[10px] text-slate-500 flex flex-wrap gap-x-3 gap-y-0.5">
                      <span>Type: {c.data_type}</span>
                      {c.test_used && <span>Test: {c.test_used}</span>}
                      {c.p_value !== null && <span>p-value: {formatPValue(c.p_value)}</span>}
                      {c.tvd !== undefined && c.tvd !== null && <span>TVD: {c.tvd.toFixed(3)}</span>}
                    </div>
                    {c.baseline_mean !== null && c.current_mean !== null && (
                      <div className="text-[10px] text-slate-600">
                        Mean: {c.baseline_mean.toFixed(2)} → {c.current_mean.toFixed(2)}
                      </div>
                    )}
                    {c.note && <div className="text-[10px] text-slate-400 italic">{c.note}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="bg-rose-50 border border-rose-200 p-4 rounded-xl text-xs text-rose-800 font-medium">
          {error}
        </div>
      )}

      {loading ? (
        <div className="space-y-4">
          {[1, 2].map((i) => (
            <div key={i} className="bg-white border border-slate-200 p-6 rounded-2xl animate-pulse space-y-3">
              <div className="h-4 bg-slate-200 rounded w-1/3"></div>
              <div className="h-3 bg-slate-200 rounded w-2/3"></div>
            </div>
          ))}
        </div>
      ) : groupedRuns.length === 0 ? (
        <div className="bg-white border border-slate-200 p-12 rounded-2xl text-center space-y-4 shadow-sm">
          <div className="mx-auto w-12 h-12 rounded-full bg-slate-50 flex items-center justify-center border border-slate-100">
            <CheckCircle className="h-6 w-6 text-slate-400" />
          </div>
          <div className="space-y-1">
            <h3 className="font-bold text-sm text-slate-700">No baseline drift logs recorded yet</h3>
            <p className="text-xs text-slate-500 max-w-sm mx-auto leading-relaxed">
              Upload datasets in Data Upload. The first dataset establishes a baseline; subsequent compatible uploads are compared against it.
            </p>
          </div>
        </div>
      ) : (
        <div className="relative border-l-2 border-slate-200 ml-4 pl-6 space-y-8">
          {groupedRuns.map((run) => {
            const dotColor =
              run.status === 'DRIFTED'
                ? 'bg-rose-500 border-rose-500'
                : run.status === 'WARNING'
                ? 'bg-amber-500 border-amber-500'
                : run.status === 'BASELINE'
                ? 'bg-blue-500 border-blue-500'
                : run.status === 'STABLE'
                ? 'bg-emerald-500 border-emerald-500'
                : 'bg-slate-400 border-slate-400';

            const runLabel =
              run.status === 'DRIFTED'
                ? 'Significant Drift Detected'
                : run.status === 'WARNING'
                ? 'Minor Distribution Shift'
                : run.status === 'BASELINE'
                ? 'Baseline Snapshot (No Prior Comparison)'
                : run.status === 'STABLE'
                ? 'No Significant Drift Detected'
                : run.status === 'INSUFFICIENT_DATA'
                ? 'Insufficient Observations for Drift Test'
                : 'Incompatible Schema for Drift Test';

            return (
              <div key={run.uploadId} className="relative">
                <div className={`absolute -left-[31px] top-1.5 h-4 w-4 rounded-full border-2 border-white shadow-sm ${dotColor}`}></div>
                <div className="bg-white border border-slate-200 p-5 rounded-2xl shadow-sm space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-slate-100 pb-3">
                    <div className="space-y-0.5">
                      <span className="text-[9px] font-bold text-slate-400 uppercase tracking-wider block">
                        {datasetLabelByUuid[run.uploadId] || `Dataset Run: ${run.uploadId}`}
                      </span>
                      <h4 className="text-xs font-black text-slate-800 leading-tight">{runLabel}</h4>
                    </div>
                    <span className="text-[10px] font-semibold text-slate-500">
                      {new Date(run.timestamp).toLocaleString()}
                    </span>
                  </div>

                  {run.status === 'DRIFTED' && (
                    <div className="bg-rose-50 border border-rose-200 p-3.5 rounded-xl flex items-start space-x-2 text-rose-800 text-xs leading-relaxed">
                      <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600 mt-0.5" />
                      <div>
                        <span className="font-bold">Distribution Shift Detected: </span>
                        Review affected columns and re-run clustering or forecasting against the current dataset version.
                      </div>
                    </div>
                  )}

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {run.items.map((item) => (
                      <div
                        key={item.id}
                        className="border border-slate-200 rounded-xl p-3.5 flex items-center justify-between text-xs"
                      >
                        <div className="space-y-1">
                          <span className="font-bold text-slate-800 block">{item.column_name}</span>
                          <div className="flex flex-wrap items-center gap-x-3 text-[10px] text-slate-500">
                            {item.mean_value !== null && <span>Mean: {item.mean_value.toFixed(2)}</span>}
                            <span>Card: {item.cardinality}</span>
                            {item.p_value !== null && <span>p-value: {formatPValue(item.p_value)}</span>}
                          </div>
                        </div>
                        <span className={`px-2 py-0.5 rounded text-[8px] font-bold uppercase tracking-wider ${statusBadgeStyle(item.drift_status)}`}>
                          {item.drift_status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default WorkspaceHealthView;
