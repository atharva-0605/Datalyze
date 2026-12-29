import React, { useEffect, useState, useCallback, useMemo } from 'react';
import axios from 'axios';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  LineChart,
  Line,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { Activity, Filter, Layers, Loader2, TrendingUp, X } from 'lucide-react';

const CHART_COLORS = ['#059669', '#0D9488', '#10B981', '#0F766E', '#34D399', '#64748B', '#D97706', '#E11D48'];
const CLUSTER_COLORS = ['#059669', '#2563EB', '#D97706', '#DC2626', '#7C3AED', '#0891B2', '#BE123C', '#0F766E'];

interface AnalyticsFilter {
  column: string;
  operator: 'eq' | 'range' | 'date_range';
  value?: string;
  min_value?: string;
  max_value?: string;
}

interface Props {
  datasetUuid: string;
  workspaceId: number;
  canEditData: boolean;
  onActiveFilterChange?: (filters: AnalyticsFilter[]) => void;
  onForecastChange?: (result: any | null) => void;
  onClusteringChange?: (result: any | null) => void;
}

const AGG_OPTIONS = [
  { value: 'mean', label: 'Mean' },
  { value: 'sum', label: 'Sum' },
  { value: 'median', label: 'Median' },
  { value: 'count', label: 'Count' },
  { value: 'distinct_count', label: 'Distinct Count' },
  { value: 'min', label: 'Min' },
  { value: 'max', label: 'Max' },
  { value: 'std', label: 'Std Dev' },
];

const fmt = (val: any): string => {
  if (val === null || val === undefined || (typeof val === 'number' && Number.isNaN(val))) return 'N/A';
  if (typeof val === 'number') return val.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return String(val);
};

export const AnalyticsWorkbench: React.FC<Props> = ({
  datasetUuid,
  workspaceId,
  canEditData,
  onActiveFilterChange,
  onForecastChange,
  onClusteringChange,
}) => {
  const [stats, setStats] = useState<any | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsError, setStatsError] = useState<string | null>(null);

  // Unified filters
  const [filters, setFilters] = useState<AnalyticsFilter[]>([]);
  const [draftCol, setDraftCol] = useState('');
  const [draftValue, setDraftValue] = useState('');
  const [draftMin, setDraftMin] = useState('');
  const [draftMax, setDraftMax] = useState('');

  // Grouped aggregation controls
  const [groupBy, setGroupBy] = useState('');
  const [metricCol, setMetricCol] = useState('');
  const [aggregation, setAggregation] = useState('mean');
  const [timeGranularity, setTimeGranularity] = useState('');
  const [groupChartType, setGroupChartType] = useState<'bar' | 'line' | 'area' | 'pie'>('bar');

  // Distribution controls
  const [distCol, setDistCol] = useState('');
  const [distData, setDistData] = useState<any | null>(null);
  const [distError, setDistError] = useState<string | null>(null);

  // Forecasting controls
  const [fcDateCol, setFcDateCol] = useState('');
  const [fcTargetCol, setFcTargetCol] = useState('');
  const [fcHorizon, setFcHorizon] = useState(14);
  const [fcWhatIf, setFcWhatIf] = useState(0);
  const [fcLoading, setFcLoading] = useState(false);
  const [fcError, setFcError] = useState<string | null>(null);
  const [fcResult, setFcResult] = useState<any | null>(null);

  // Clustering controls
  const [clusterFeatures, setClusterFeatures] = useState<string[]>([]);
  const [clusterK, setClusterK] = useState(3);
  const [clusterLoading, setClusterLoading] = useState(false);
  const [clusterError, setClusterError] = useState<string | null>(null);
  const [clusterResult, setClusterResult] = useState<any | null>(null);

  const [activeTab, setActiveTab] = useState<'overview' | 'forecast' | 'cluster' | 'correlations'>('overview');

  // Reset all state cleanly on dataset or workspace change
  useEffect(() => {
    setStats(null);
    setStatsError(null);
    setFilters([]);
    setDraftCol('');
    setDraftValue('');
    setDraftMin('');
    setDraftMax('');
    setGroupBy('');
    setMetricCol('');
    setAggregation('mean');
    setTimeGranularity('');
    setDistCol('');
    setDistData(null);
    setDistError(null);
    setFcDateCol('');
    setFcTargetCol('');
    setFcResult(null);
    setFcError(null);
    setFcWhatIf(0);
    onForecastChange?.(null);
    setClusterFeatures([]);
    setClusterResult(null);
    setClusterError(null);
    onClusteringChange?.(null);
  }, [datasetUuid, workspaceId]);

  const fetchStats = useCallback(
    async (overrideFilters?: AnalyticsFilter[], overrideGroup?: string, overrideMetric?: string, overrideAgg?: string, overrideGran?: string) => {
      if (!datasetUuid || !workspaceId) return;
      setStatsLoading(true);
      setStatsError(null);
      try {
        const useFilters = overrideFilters ?? filters;
        const useGroup = overrideGroup ?? groupBy;
        const useMetric = overrideMetric ?? metricCol;
        const useAgg = overrideAgg ?? aggregation;
        const useGran = overrideGran ?? timeGranularity;
        const body: Record<string, any> = {
          dataset_uuid: datasetUuid,
          aggregation: useAgg,
        };
        if (useFilters.length > 0) body.filters = useFilters;
        if (useGroup) body.group_by = useGroup;
        if (useMetric) body.metric_column = useMetric;
        if (useGran) body.time_granularity = useGran;

        const res = await axios.post('/api/v1/analytics/stats', body, {
          headers: { 'X-Workspace-ID': String(workspaceId) },
        });
        setStats(res.data);

        // Seed default selections strictly from actual schema if unset
        if (!useGroup && res.data.recommended_charts?.length > 0) {
          const rec = res.data.recommended_charts[0];
          setDraftCol((prev) => prev || rec.x_column);
        }
        if (!fcDateCol && res.data.datetime_columns?.length > 0) {
          setFcDateCol(res.data.datetime_columns[0]);
        }
        if (!fcTargetCol && res.data.numeric_columns?.length > 0) {
          setFcTargetCol(res.data.numeric_columns[0]);
        }
        if (clusterFeatures.length === 0 && res.data.numeric_columns?.length > 0) {
          setClusterFeatures(res.data.numeric_columns.slice(0, 2));
        }
      } catch (err: any) {
        setStatsError(err.response?.data?.detail || 'Failed to compute dataset statistics.');
      } finally {
        setStatsLoading(false);
      }
    },
    [datasetUuid, workspaceId, filters, groupBy, metricCol, aggregation, timeGranularity, fcDateCol, fcTargetCol, clusterFeatures.length],
  );

  useEffect(() => {
    fetchStats();
  }, [datasetUuid, workspaceId]);

  const fetchDistribution = async (col: string, currentFilters: AnalyticsFilter[] = filters) => {
    if (!col || !datasetUuid || !workspaceId) return;
    setDistError(null);
    try {
      const res = await axios.post(
        '/api/v1/analytics/distribution',
        { dataset_uuid: datasetUuid, column: col, bins: 12, filters: currentFilters.length > 0 ? currentFilters : undefined },
        { headers: { 'X-Workspace-ID': String(workspaceId) } },
      );
      setDistData(res.data);
    } catch (err: any) {
      setDistError(err.response?.data?.detail || 'Failed to load column distribution.');
    }
  };

  const applyFilter = () => {
    if (!draftCol || !stats?.filter_metadata?.[draftCol]) return;
    const meta = stats.filter_metadata[draftCol];
    let next: AnalyticsFilter | null = null;
    if (meta.type === 'categorical' && draftValue) {
      next = { column: draftCol, operator: 'eq', value: draftValue };
    } else if (meta.type === 'numeric' && (draftMin !== '' || draftMax !== '')) {
      next = { column: draftCol, operator: 'range', min_value: draftMin || undefined, max_value: draftMax || undefined };
    } else if (meta.type === 'datetime' && (draftMin !== '' || draftMax !== '')) {
      next = { column: draftCol, operator: 'date_range', min_value: draftMin || undefined, max_value: draftMax || undefined };
    }
    if (!next) return;
    const updated = [...filters.filter((f) => f.column !== draftCol), next];
    setFilters(updated);
    onActiveFilterChange?.(updated);
    setDraftValue('');
    setDraftMin('');
    setDraftMax('');
    fetchStats(updated);
    if (distCol) fetchDistribution(distCol, updated);
  };

  const removeFilter = (col: string) => {
    const updated = filters.filter((f) => f.column !== col);
    setFilters(updated);
    onActiveFilterChange?.(updated);
    fetchStats(updated);
    if (distCol) fetchDistribution(distCol, updated);
  };

  const runForecast = async () => {
    if (!canEditData || !fcDateCol || !fcTargetCol) return;
    setFcLoading(true);
    setFcError(null);
    setFcResult(null);
    try {
      const res = await axios.post(
        '/api/v1/analytics/forecast',
        {
          dataset_uuid: datasetUuid,
          date_column: fcDateCol,
          target_column: fcTargetCol,
          horizon_days: fcHorizon,
          what_if_growth: 0,
        },
        { headers: { 'X-Workspace-ID': String(workspaceId) } },
      );
      setFcResult(res.data);
      onForecastChange?.(res.data);
    } catch (err: any) {
      setFcError(err.response?.data?.detail || 'Forecasting failed for the selected columns.');
    } finally {
      setFcLoading(false);
    }
  };

  const runClustering = async () => {
    if (!canEditData || clusterFeatures.length === 0) return;
    setClusterLoading(true);
    setClusterError(null);
    setClusterResult(null);
    try {
      const res = await axios.post(
        '/api/v1/analytics/cluster',
        {
          dataset_uuid: datasetUuid,
          feature_columns: clusterFeatures,
          k: clusterK,
        },
        { headers: { 'X-Workspace-ID': String(workspaceId) } },
      );
      setClusterResult(res.data);
      onClusteringChange?.(res.data);
    } catch (err: any) {
      setClusterError(err.response?.data?.detail || 'Clustering failed for the selected features.');
    } finally {
      setClusterLoading(false);
    }
  };

  const combinedForecastChart = useMemo(() => {
    if (!fcResult?.historical || !fcResult?.forecast) return [];
    const multiplier = 1 + fcWhatIf / 100;
    const hist = fcResult.historical.map((p: any) => ({
      date: String(p.date).slice(0, 10),
      actual: typeof p.actual === 'number' ? Number(p.actual.toFixed(2)) : p.actual,
      predicted: null,
      what_if: null,
      lower_95: null,
      upper_95: null,
    }));
    const fut = fcResult.forecast.map((p: any) => {
      const pred = typeof p.predicted === 'number' ? Number(p.predicted.toFixed(2)) : p.predicted;
      const sim = typeof p.predicted === 'number' ? Number((p.predicted * multiplier).toFixed(2)) : p.predicted;
      return {
        date: String(p.date).slice(0, 10),
        actual: null,
        predicted: pred,
        what_if: fcWhatIf !== 0 ? sim : null,
        lower_95: typeof p.lower_95 === 'number' ? Number(p.lower_95.toFixed(2)) : p.lower_95,
        upper_95: typeof p.upper_95 === 'number' ? Number(p.upper_95.toFixed(2)) : p.upper_95,
      };
    });
    return [...hist, ...fut];
  }, [fcResult, fcWhatIf]);

  const scenarioSummary = useMemo(() => {
    if (!fcResult?.forecast?.length) return null;
    const preds: number[] = fcResult.forecast.map((p: any) => Number(p.predicted)).filter((v: number) => !Number.isNaN(v));
    if (preds.length === 0) return null;
    const baselineMean = preds.reduce((a, b) => a + b, 0) / preds.length;
    const baselineFinal = preds[preds.length - 1];
    const multiplier = 1 + fcWhatIf / 100;
    const simulatedMean = baselineMean * multiplier;
    const simulatedFinal = baselineFinal * multiplier;
    return {
      baselineMean,
      simulatedMean,
      meanDiff: simulatedMean - baselineMean,
      baselineFinal,
      simulatedFinal,
      finalDiff: simulatedFinal - baselineFinal,
    };
  }, [fcResult, fcWhatIf]);

  const filterableColumns = stats?.filter_metadata ? Object.keys(stats.filter_metadata) : [];
  const draftMeta = draftCol ? stats?.filter_metadata?.[draftCol] : null;
  const allCols = stats?.column_types ? Object.keys(stats.column_types) : [];
  const numCols: string[] = stats?.numeric_columns || [];
  const dtCols: string[] = stats?.datetime_columns || [];

  return (
    <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-5">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-slate-100 pb-3">
        <div>
          <h3 className="text-xs font-black uppercase tracking-wider text-slate-800 flex items-center space-x-2">
            <Activity className="h-4 w-4 text-brand-teal" />
            <span>Advanced Analytics</span>
          </h3>
          {stats && (
            <p className="text-[11px] text-slate-500 mt-0.5">
              Full-dataset computation (independent of AI):{' '}
              <strong>{stats.filtered_rows.toLocaleString()}</strong> of{' '}
              <strong>{stats.total_rows.toLocaleString()}</strong> rows matched ·{' '}
              {stats.is_cleaned ? 'Cleaned copy' : 'Original dataset'}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(['overview', 'correlations', 'forecast', 'cluster'] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setActiveTab(tab)}
              className={`px-3 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-wider transition-all cursor-pointer ${
                activeTab === tab
                  ? 'bg-brand-teal text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {tab === 'overview' ? 'Stats & Grouping' : tab === 'correlations' ? 'Correlations' : tab === 'forecast' ? 'Forecasting' : 'Clustering'}
            </button>
          ))}
        </div>
      </div>

      {/* Unified Filter Bar */}
      {filterableColumns.length > 0 && (
        <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-2">
          <div className="flex flex-wrap items-end gap-2">
            <div className="flex items-center space-x-1 text-[10px] font-bold text-slate-500 uppercase mr-1 self-center">
              <Filter className="h-3.5 w-3.5 text-brand-teal" />
              <span>Filter:</span>
            </div>
            <select
              value={draftCol}
              onChange={(e) => {
                setDraftCol(e.target.value);
                setDraftValue('');
                setDraftMin('');
                setDraftMax('');
              }}
              className="bg-white border border-slate-300 text-xs rounded-lg px-2.5 py-1.5"
            >
              <option value="">-- Column --</option>
              {filterableColumns.map((c) => (
                <option key={c} value={c}>
                  {c} ({stats.filter_metadata[c].type})
                </option>
              ))}
            </select>
            {draftMeta?.type === 'categorical' && (
              <select
                value={draftValue}
                onChange={(e) => setDraftValue(e.target.value)}
                className="bg-white border border-slate-300 text-xs rounded-lg px-2.5 py-1.5"
              >
                <option value="">-- Value --</option>
                {(draftMeta.values || []).map((v: string) => (
                  <option key={v} value={v}>{v}</option>
                ))}
              </select>
            )}
            {draftMeta?.type === 'numeric' && (
              <>
                <input
                  type="number"
                  placeholder={`Min (${draftMeta.min})`}
                  value={draftMin}
                  onChange={(e) => setDraftMin(e.target.value)}
                  className="w-28 bg-white border border-slate-300 text-xs rounded-lg px-2 py-1.5"
                />
                <input
                  type="number"
                  placeholder={`Max (${draftMeta.max})`}
                  value={draftMax}
                  onChange={(e) => setDraftMax(e.target.value)}
                  className="w-28 bg-white border border-slate-300 text-xs rounded-lg px-2 py-1.5"
                />
              </>
            )}
            {draftMeta?.type === 'datetime' && (
              <>
                <input
                  type="date"
                  value={draftMin}
                  onChange={(e) => setDraftMin(e.target.value)}
                  className="bg-white border border-slate-300 text-xs rounded-lg px-2 py-1.5"
                />
                <input
                  type="date"
                  value={draftMax}
                  onChange={(e) => setDraftMax(e.target.value)}
                  className="bg-white border border-slate-300 text-xs rounded-lg px-2 py-1.5"
                />
              </>
            )}
            <button
              type="button"
              onClick={applyFilter}
              disabled={!draftCol}
              className="px-3 py-1.5 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold text-[10px] rounded-lg cursor-pointer"
            >
              Apply
            </button>
          </div>

          {filters.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {filters.map((f) => (
                <span key={f.column} className="inline-flex items-center space-x-1 bg-white border border-brand-teal/30 text-brand-teal text-[10px] font-bold px-2 py-0.5 rounded-full">
                  <span>
                    {f.column}: {f.operator === 'eq' ? f.value : `${f.min_value ?? '…'} to ${f.max_value ?? '…'}`}
                  </span>
                  <button type="button" onClick={() => removeFilter(f.column)} className="hover:text-rose-600 cursor-pointer">
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {statsError && (
        <div className="bg-rose-50 border border-rose-200 text-rose-700 text-xs p-3 rounded-lg">{statsError}</div>
      )}

      {statsLoading && !stats && (
        <div className="flex items-center justify-center py-8 text-xs text-slate-400 space-x-2">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>Computing full-dataset statistics...</span>
        </div>
      )}

      {/* TAB: OVERVIEW (KPIs + Grouping + Distribution) */}
      {activeTab === 'overview' && stats && (
        <div className="space-y-5">
          {numCols.length > 0 ? (
            <div className="overflow-x-auto border border-slate-200 rounded-xl">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-slate-50 text-slate-500 uppercase text-[9px] font-bold border-b border-slate-200">
                  <tr>
                    <th className="p-2.5">Numeric Column</th>
                    <th className="p-2.5">Count</th>
                    <th className="p-2.5">Distinct</th>
                    <th className="p-2.5">Sum</th>
                    <th className="p-2.5">Mean</th>
                    <th className="p-2.5">Median</th>
                    <th className="p-2.5">Min</th>
                    <th className="p-2.5">Max</th>
                    <th className="p-2.5">Std Dev</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-slate-700">
                  {numCols.map((col) => {
                    const k = stats.kpis[col];
                    return (
                      <tr key={col} className="hover:bg-slate-50">
                        <td className="p-2.5 font-bold text-slate-900">{col}</td>
                        <td className="p-2.5">{fmt(k?.count)}</td>
                        <td className="p-2.5">{fmt(k?.distinct_count)}</td>
                        <td className="p-2.5">{fmt(k?.sum)}</td>
                        <td className="p-2.5">{fmt(k?.mean)}</td>
                        <td className="p-2.5">{fmt(k?.median)}</td>
                        <td className="p-2.5">{fmt(k?.min)}</td>
                        <td className="p-2.5">{fmt(k?.max)}</td>
                        <td className="p-2.5">{fmt(k?.std)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-xl p-4">
              No numeric columns detected in this dataset. Use categorical grouping or distribution counts below.
            </div>
          )}

          {/* Schema-driven recommendations */}
          {stats.recommended_charts?.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-[10px]">
              <span className="font-bold text-slate-400 uppercase">Recommended:</span>
              {stats.recommended_charts.map((r: any, idx: number) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => {
                    setGroupBy(r.x_column);
                    setMetricCol(r.y_column);
                    const nextAgg = r.x_column === r.y_column ? 'count' : 'mean';
                    setAggregation(nextAgg);
                    const nextChart = r.chart_type === 'line' ? 'line' : r.chart_type === 'pie' ? 'pie' : 'bar';
                    setGroupChartType(nextChart);
                    setTimeGranularity(dtCols.includes(r.x_column) ? 'month' : '');
                    fetchStats(filters, r.x_column, r.y_column, nextAgg, dtCols.includes(r.x_column) ? 'month' : '');
                  }}
                  className="px-2.5 py-1 bg-slate-100 hover:bg-brand-teal hover:text-white text-slate-700 font-semibold rounded-full transition-colors cursor-pointer"
                  title={r.reason}
                >
                  {r.chart_type.toUpperCase()}: {r.y_column} by {r.x_column}
                </button>
              ))}
            </div>
          )}

          {/* Grouped Aggregation Builder */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="border border-slate-200 rounded-xl p-4 space-y-3">
              <h4 className="text-[11px] font-bold text-slate-700 uppercase">Grouped Aggregation (Backend)</h4>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-[11px]">
                <select value={groupBy} onChange={(e) => setGroupBy(e.target.value)} className="bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                  <option value="">Group By...</option>
                  {allCols.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
                <select value={metricCol} onChange={(e) => setMetricCol(e.target.value)} className="bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                  <option value="">Metric...</option>
                  {allCols.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
                <select value={aggregation} onChange={(e) => setAggregation(e.target.value)} className="bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                  {AGG_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                {dtCols.includes(groupBy) && (
                  <select value={timeGranularity} onChange={(e) => setTimeGranularity(e.target.value)} className="bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                    <option value="">Raw timestamp</option>
                    <option value="day">By Day</option>
                    <option value="week">By Week</option>
                    <option value="month">By Month</option>
                    <option value="year">By Year</option>
                  </select>
                )}
                <select value={groupChartType} onChange={(e) => setGroupChartType(e.target.value as any)} className="bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                  <option value="bar">Bar</option>
                  <option value="line">Line</option>
                  <option value="area">Area</option>
                  <option value="pie">Pie</option>
                </select>
                <button
                  type="button"
                  disabled={!groupBy || statsLoading}
                  onClick={() => fetchStats()}
                  className="px-3 py-1.5 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold rounded-lg cursor-pointer"
                >
                  Compute
                </button>
              </div>
              {stats.grouped?.series?.length > 0 ? (
                <div className="h-56">
                  {stats.grouped.truncated && (
                    <p className="text-[10px] text-amber-700 mb-1">
                      Showing top {stats.grouped.returned_groups} of {stats.grouped.total_groups} groups.
                    </p>
                  )}
                  <ResponsiveContainer width="100%" height="92%">
                    {groupChartType === 'line' ? (
                      <LineChart data={stats.grouped.series}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="group" fontSize={9} />
                        <YAxis fontSize={9} />
                        <Tooltip />
                        <Line type="monotone" dataKey="value" name={`${stats.grouped.aggregation}(${stats.grouped.metric_column || stats.grouped.group_by})`} stroke="#0f766e" strokeWidth={2} />
                      </LineChart>
                    ) : groupChartType === 'area' ? (
                      <AreaChart data={stats.grouped.series}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="group" fontSize={9} />
                        <YAxis fontSize={9} />
                        <Tooltip />
                        <Area type="monotone" dataKey="value" name={`${stats.grouped.aggregation}(${stats.grouped.metric_column || stats.grouped.group_by})`} stroke="#0f766e" fill="#99f6e4" />
                      </AreaChart>
                    ) : groupChartType === 'pie' ? (
                      <PieChart>
                        <Pie data={stats.grouped.series.slice(0, 12)} dataKey="value" nameKey="group" cx="50%" cy="50%" outerRadius={72}>
                          {stats.grouped.series.slice(0, 12).map((_: any, i: number) => (
                            <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip />
                        <Legend wrapperStyle={{ fontSize: 10 }} />
                      </PieChart>
                    ) : (
                      <BarChart data={stats.grouped.series}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="group" fontSize={9} />
                        <YAxis fontSize={9} />
                        <Tooltip />
                        <Bar dataKey="value" name={`${stats.grouped.aggregation}(${stats.grouped.metric_column || stats.grouped.group_by})`} fill="#0f766e" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    )}
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-44 flex items-center justify-center text-xs text-slate-400 bg-slate-50 rounded-lg">
                  Select a group column and metric, then click Compute.
                </div>
              )}
            </div>

            {/* Distribution Panel */}
            <div className="border border-slate-200 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-[11px] font-bold text-slate-700 uppercase">Column Distribution</h4>
                <select
                  value={distCol}
                  onChange={(e) => {
                    setDistCol(e.target.value);
                    if (e.target.value) fetchDistribution(e.target.value);
                    else setDistData(null);
                  }}
                  className="bg-white border border-slate-300 rounded-lg px-2 py-1 text-[11px]"
                >
                  <option value="">-- Select Column --</option>
                  {allCols.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              {distError && <p className="text-xs text-rose-600">{distError}</p>}
              {distData?.bins?.length > 0 ? (
                <div className="h-56">
                  <p className="text-[10px] text-slate-500 mb-1">
                    {distData.type} · {distData.count} valid · {distData.missing_count} missing
                  </p>
                  <ResponsiveContainer width="100%" height="92%">
                    <BarChart data={distData.bins}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="label" fontSize={8} />
                      <YAxis fontSize={9} />
                      <Tooltip />
                      <Bar dataKey="count" name="Count" fill="#2563eb" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-44 flex items-center justify-center text-xs text-slate-400 bg-slate-50 rounded-lg">
                  Choose any column to inspect its exact full-dataset distribution.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB: CORRELATIONS */}
      {activeTab === 'correlations' && stats && (
        <div className="space-y-3">
          {stats.correlations?.columns?.length >= 2 ? (
            <>
              <p className="text-[11px] text-slate-500 italic">{stats.correlations.note}</p>
              <div className="overflow-x-auto border border-slate-200 rounded-xl">
                <table className="w-full text-center text-[11px]">
                  <thead className="bg-slate-50 text-slate-600 font-bold border-b border-slate-200">
                    <tr>
                      <th className="p-2 text-left">Column</th>
                      {stats.correlations.columns.map((c: string) => (
                        <th key={c} className="p-2">{c}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {stats.correlations.columns.map((rowCol: string, rIdx: number) => (
                      <tr key={rowCol}>
                        <td className="p-2 text-left font-bold text-slate-800 bg-slate-50">{rowCol}</td>
                        {stats.correlations.matrix[rIdx].map((val: number | null, cIdx: number) => {
                          const absV = val === null ? 0 : Math.abs(val);
                          const bg =
                            val === null
                              ? 'bg-slate-50 text-slate-400'
                              : absV >= 0.7
                              ? 'bg-brand-teal/20 font-bold text-slate-900'
                              : absV >= 0.4
                              ? 'bg-brand-teal/10 text-slate-800'
                              : 'bg-white text-slate-600';
                          return (
                            <td key={cIdx} className={`p-2 ${bg}`}>
                              {val === null ? 'N/A' : val.toFixed(3)}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-xl p-4">
              {stats.correlations?.note || 'At least 2 non-constant numeric columns are required to compute correlations.'}
            </div>
          )}
        </div>
      )}

      {/* TAB: TIME-SERIES FORECASTING */}
      {activeTab === 'forecast' && (
        <div className="space-y-4">
          {!canEditData ? (
            <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-xl p-4">
              Viewer role is read-only. Analysts, Admins, or Owners can run time-series forecasting.
            </div>
          ) : dtCols.length === 0 || numCols.length === 0 ? (
            <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-xl p-4">
              Time-series forecasting requires both a datetime column and a numeric target column. Detected: {dtCols.length} datetime, {numCols.length} numeric.
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 md:grid-cols-5 gap-2.5 items-end text-[11px]">
                <label className="space-y-1">
                  <span className="font-bold text-slate-500">Datetime Column</span>
                  <select value={fcDateCol} onChange={(e) => setFcDateCol(e.target.value)} className="w-full bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                    {dtCols.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="font-bold text-slate-500">Target Column</span>
                  <select value={fcTargetCol} onChange={(e) => setFcTargetCol(e.target.value)} className="w-full bg-white border border-slate-300 rounded-lg px-2 py-1.5">
                    {numCols.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="font-bold text-slate-500">Horizon (periods)</span>
                  <input type="number" min={1} max={180} value={fcHorizon} onChange={(e) => setFcHorizon(Number(e.target.value))} className="w-full bg-white border border-slate-300 rounded-lg px-2 py-1.5" />
                </label>
                <label className="space-y-1">
                  <span className="font-bold text-slate-500">What-If ({fcWhatIf}%)</span>
                  <input type="range" min={-50} max={50} value={fcWhatIf} onChange={(e) => setFcWhatIf(Number(e.target.value))} className="w-full accent-brand-teal" />
                </label>
                <button
                  type="button"
                  onClick={runForecast}
                  disabled={fcLoading}
                  className="px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 text-white font-bold rounded-lg flex items-center justify-center space-x-1.5 cursor-pointer"
                >
                  {fcLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <TrendingUp className="h-3.5 w-3.5" />}
                  <span>Run Forecast</span>
                </button>
              </div>

              {fcError && <div className="bg-rose-50 border border-rose-200 text-rose-700 text-xs p-3 rounded-lg">{fcError}</div>}

              {fcResult && (
                <div className="space-y-3">
                  {fcResult.warnings?.length > 0 && (
                    <div className="bg-amber-50 border border-amber-200 text-amber-800 text-[11px] p-3 rounded-lg space-y-1">
                      {fcResult.warnings.map((w: string, i: number) => <p key={i}>• {w}</p>)}
                    </div>
                  )}

                  <div className="h-64 bg-slate-50 border border-slate-200 rounded-xl p-3">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={combinedForecastChart}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="date" fontSize={9} />
                        <YAxis fontSize={9} tickFormatter={(v) => Number(v).toLocaleString(undefined, { maximumFractionDigits: 1 })} />
                        <Tooltip formatter={(value: any, name: any) => [fmt(Number(value)), name]} />
                        <Legend wrapperStyle={{ fontSize: 10 }} />
                        <Line type="monotone" dataKey="actual" name="Historical Actual" stroke="#059669" strokeWidth={2} dot={{ r: 2 }} connectNulls={false} />
                        <Line type="monotone" dataKey="predicted" name="Baseline Forecast" stroke="#2563EB" strokeDasharray="6 3" strokeWidth={2} dot={{ r: 2 }} connectNulls={false} />
                        {fcWhatIf !== 0 && (
                          <Line type="monotone" dataKey="what_if" name={`Hypothetical What-If (${fcWhatIf > 0 ? `+${fcWhatIf}` : fcWhatIf}%)`} stroke="#D97706" strokeDasharray="2 3" strokeWidth={2.5} dot={{ r: 2 }} connectNulls={false} />
                        )}
                        {fcResult.interval_valid && (
                          <>
                            <Line type="monotone" dataKey="upper_95" name="Upper 95% PI" stroke="#93C5FD" strokeDasharray="2 2" dot={false} connectNulls={false} />
                            <Line type="monotone" dataKey="lower_95" name="Lower 95% PI" stroke="#93C5FD" strokeDasharray="2 2" dot={false} connectNulls={false} />
                          </>
                        )}
                      </LineChart>
                    </ResponsiveContainer>
                  </div>

                  {scenarioSummary && (
                    <div className={`border rounded-xl p-3 text-[11px] flex flex-wrap items-center justify-between gap-3 ${
                      fcWhatIf !== 0 ? 'bg-amber-50/70 border-amber-200 text-amber-900' : 'bg-slate-50 border-slate-200 text-slate-700'
                    }`}>
                      <div className="space-y-0.5">
                        <p className="font-bold text-[10px] uppercase tracking-wider">
                          {fcWhatIf !== 0 ? 'Hypothetical Scenario Comparison (Not a Retrained Model)' : 'Baseline Forecast Summary'}
                        </p>
                        <p>
                          Avg Forecast: <strong>{fmt(scenarioSummary.baselineMean)}</strong>
                          {fcWhatIf !== 0 && (
                            <> → <strong>{fmt(scenarioSummary.simulatedMean)}</strong> ({scenarioSummary.meanDiff >= 0 ? '+' : ''}{fmt(scenarioSummary.meanDiff)}, {fcWhatIf > 0 ? `+${fcWhatIf}` : fcWhatIf}%)</>
                          )}
                          {' · '}Final Period: <strong>{fmt(scenarioSummary.baselineFinal)}</strong>
                          {fcWhatIf !== 0 && (
                            <> → <strong>{fmt(scenarioSummary.simulatedFinal)}</strong> ({scenarioSummary.finalDiff >= 0 ? '+' : ''}{fmt(scenarioSummary.finalDiff)})</>
                          )}
                        </p>
                      </div>
                      {fcWhatIf !== 0 && (
                        <button
                          type="button"
                          onClick={() => setFcWhatIf(0)}
                          className="px-2.5 py-1 bg-white border border-amber-300 rounded-lg text-[10px] font-bold text-amber-800 hover:bg-amber-100 cursor-pointer"
                        >
                          Reset to 0%
                        </button>
                      )}
                    </div>
                  )}

                  {fcResult.evaluation && (
                    <div className="border border-slate-200 rounded-xl overflow-x-auto">
                      <table className="w-full text-left text-[11px]">
                        <thead className="bg-slate-50 text-slate-500 uppercase text-[9px] font-bold border-b border-slate-200">
                          <tr>
                            <th className="p-2">Chronological Holdout ({fcResult.evaluation.train_size} train / {fcResult.evaluation.test_size} test)</th>
                            <th className="p-2">MAE</th>
                            <th className="p-2">RMSE</th>
                            <th className="p-2">MAPE (%)</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          <tr>
                            <td className="p-2 font-bold text-slate-800">{fcResult.model_name}</td>
                            <td className="p-2">{fmt(fcResult.evaluation.model_metrics.mae)}</td>
                            <td className="p-2">{fmt(fcResult.evaluation.model_metrics.rmse)}</td>
                            <td className="p-2">{fmt(fcResult.evaluation.model_metrics.mape)}</td>
                          </tr>
                          <tr>
                            <td className="p-2 font-semibold text-slate-600">{fcResult.baseline_name}</td>
                            <td className="p-2">{fmt(fcResult.evaluation.naive_baseline_metrics.mae)}</td>
                            <td className="p-2">{fmt(fcResult.evaluation.naive_baseline_metrics.rmse)}</td>
                            <td className="p-2">{fmt(fcResult.evaluation.naive_baseline_metrics.mape)}</td>
                          </tr>
                        </tbody>
                      </table>
                      {fcResult.evaluation.model_metrics.mape_note && (
                        <p className="text-[10px] text-slate-500 p-2 bg-slate-50 border-t border-slate-100">
                          {fcResult.evaluation.model_metrics.mape_note}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* TAB: MULTIVARIATE CLUSTERING */}
      {activeTab === 'cluster' && (
        <div className="space-y-4">
          {!canEditData ? (
            <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-xl p-4">
              Viewer role is read-only. Analysts, Admins, or Owners can run K-Means clustering.
            </div>
          ) : numCols.length === 0 ? (
            <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-xl p-4">
              Clustering requires at least one numeric feature column.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-2">
                  {numCols.map((col) => {
                    const checked = clusterFeatures.includes(col);
                    return (
                      <label key={col} className="inline-flex items-center space-x-1.5 text-[11px] bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            if (e.target.checked) setClusterFeatures((p) => [...p, col]);
                            else setClusterFeatures((p) => p.filter((x) => x !== col));
                          }}
                          className="accent-brand-teal"
                        />
                        <span>{col}</span>
                      </label>
                    );
                  })}
                </div>
                <div className="flex items-center space-x-2 text-[11px]">
                  <span className="font-bold text-slate-500">Clusters (k):</span>
                  <input type="number" min={2} max={8} value={clusterK} onChange={(e) => setClusterK(Number(e.target.value))} className="w-16 bg-white border border-slate-300 rounded-lg px-2 py-1" />
                  <button
                    type="button"
                    onClick={runClustering}
                    disabled={clusterLoading || clusterFeatures.length === 0}
                    className="px-4 py-1.5 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold rounded-lg flex items-center space-x-1.5 cursor-pointer"
                  >
                    {clusterLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Layers className="h-3.5 w-3.5" />}
                    <span>Run Clustering</span>
                  </button>
                </div>
              </div>

              {clusterError && <div className="bg-rose-50 border border-rose-200 text-rose-700 text-xs p-3 rounded-lg">{clusterError}</div>}

              {clusterResult && (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-4 text-[11px] text-slate-600 bg-slate-50 border border-slate-200 rounded-xl p-3">
                    <span>Algorithm: <strong>{clusterResult.algorithm}</strong></span>
                    <span>Samples: <strong>{clusterResult.samples_used}</strong> ({clusterResult.dropped_missing_rows} dropped missing)</span>
                    <span>Silhouette: <strong>{clusterResult.silhouette_score ?? 'N/A'}</strong></span>
                    <span>Inertia: <strong>{clusterResult.inertia}</strong></span>
                    <span className="italic text-slate-500">{clusterResult.evaluation_note}</span>
                  </div>

                  {clusterResult.pca_used && (
                    <div className="h-60 bg-slate-50 border border-slate-200 rounded-xl p-3">
                      <p className="text-[10px] font-bold text-slate-500 mb-1">
                        PCA 2D Projection (explained variance: {clusterResult.pca_explained_variance_ratio?.map((v: number) => `${(v * 100).toFixed(1)}%`).join(' + ')})
                        {clusterResult.assignments_sampled ? ` · Sampled ${clusterResult.assignments.length} of ${clusterResult.assignments_total_rows} rows` : ''}
                      </p>
                      <ResponsiveContainer width="100%" height="90%">
                        <ScatterChart>
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                          <XAxis type="number" dataKey="pc1" name="PC1" fontSize={9} />
                          <YAxis type="number" dataKey="pc2" name="PC2" fontSize={9} />
                          <Tooltip
                            cursor={{ strokeDasharray: '3 3' }}
                            formatter={(value: any, name: any) => [fmt(Number(value)), name]}
                          />
                          <Legend wrapperStyle={{ fontSize: 10 }} />
                          {clusterResult.cluster_summaries.map((cs: any, idx: number) => (
                            <Scatter
                              key={cs.cluster_id}
                              name={`${cs.label} (n=${cs.size})`}
                              data={clusterResult.assignments.filter((a: any) => a.cluster_id === cs.cluster_id)}
                              fill={CLUSTER_COLORS[idx % CLUSTER_COLORS.length]}
                              fillOpacity={0.85}
                            />
                          ))}
                        </ScatterChart>
                      </ResponsiveContainer>
                    </div>
                  )}

                  {clusterResult.cluster_summaries.some((cs: any) => cs.size === 1 || cs.percentage < 5) && (
                    <div className="bg-amber-50 border border-amber-200 text-amber-800 text-[11px] p-3 rounded-xl">
                      <strong>Small / Singleton Cluster Notice:</strong>{' '}
                      {clusterResult.cluster_summaries
                        .filter((cs: any) => cs.size === 1 || cs.percentage < 5)
                        .map((cs: any) => `${cs.label} (${cs.size} row${cs.size === 1 ? '' : 's'}, ${cs.percentage}%)`)
                        .join(', ')}{' '}
                      isolated a very small subset of records. An isolated cluster often reflects an outlier rather than a broad operational segment.
                    </div>
                  )}

                  <div className="overflow-x-auto border border-slate-200 rounded-xl">
                    <table className="w-full text-left text-[11px]">
                      <thead className="bg-slate-50 text-slate-500 uppercase text-[9px] font-bold border-b border-slate-200">
                        <tr>
                          <th className="p-2">Cluster</th>
                          <th className="p-2">Size</th>
                          <th className="p-2">Share</th>
                          {clusterResult.feature_columns.map((c: string) => (
                            <th key={c} className="p-2">{c} (mean / min–max)</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {clusterResult.cluster_summaries.map((cs: any, idx: number) => {
                          const isTiny = cs.size === 1 || cs.percentage < 5;
                          return (
                            <tr key={cs.cluster_id}>
                              <td className="p-2 font-bold text-slate-800">
                                <span className="inline-flex items-center space-x-2">
                                  <span
                                    className="h-2.5 w-2.5 rounded-full shrink-0"
                                    style={{ backgroundColor: CLUSTER_COLORS[idx % CLUSTER_COLORS.length] }}
                                  />
                                  <span>{cs.label}</span>
                                  {isTiny && (
                                    <span className="text-[9px] uppercase font-bold px-1.5 py-0.5 rounded bg-amber-100 text-amber-800">
                                      {cs.size === 1 ? 'Singleton / Outlier?' : 'Small'}
                                    </span>
                                  )}
                                </span>
                              </td>
                              <td className="p-2">{cs.size}</td>
                              <td className="p-2">{fmt(cs.percentage)}%</td>
                              {clusterResult.feature_columns.map((c: string) => (
                                <td key={c} className="p-2 text-slate-600">
                                  {fmt(cs.features[c]?.mean)} ({fmt(cs.features[c]?.min)} – {fmt(cs.features[c]?.max)})
                                </td>
                              ))}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
};
