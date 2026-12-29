import React, { useEffect, useState, useMemo } from 'react';
import axios from 'axios';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  TrendingUp,
  ChevronDown,
  ChevronUp,
  RefreshCw,
  Briefcase,
  FileText,
  Download,
  Trash2,
} from 'lucide-react';

interface InsightItem {
  id: number;
  workspace_id: number;
  upload_id: string | null;
  narrative_text: string;
  source_type: string;
  created_at: string;
}

interface ReportItem {
  id: number;
  workspace_id: number;
  dataset_uuid: string | null;
  report_type: string;
  title: string | null;
  status: string;
  file_path: string;
  created_at: string;
}

const getReportFormatLabel = (rep: ReportItem): string => {
  const lower = String(rep.file_path || '').toLowerCase();
  const t = String(rep.report_type || '').toUpperCase();
  const s = String(rep.status || '').toLowerCase();
  if (lower.endsWith('.html') || s === 'completed_html_fallback' || t === 'HTML') return 'HTML Report';
  if (lower.endsWith('.pdf') || t === 'PDF') return 'PDF Report';
  if (lower.endsWith('.pptx') || t === 'PPTX' || t === 'PRESENTATION') return 'Presentation (PPTX)';
  if (lower.endsWith('.xlsx') || t === 'XLSX' || t === 'EXCEL') return 'Excel Workbook (XLSX)';
  return t ? t.replace(/_/g, ' ') : 'Report';
};

const getDownloadLabel = (rep: ReportItem): string => {
  const lower = String(rep.file_path || '').toLowerCase();
  if (lower.endsWith('.pdf')) return 'Download PDF';
  if (lower.endsWith('.html') || rep.status === 'completed_html_fallback') return 'Download HTML';
  if (lower.endsWith('.pptx')) return 'Download PPTX';
  if (lower.endsWith('.xlsx')) return 'Download XLSX';
  return 'Download';
};

const formatInsightSource = (source: string): string => {
  const s = String(source || '').toUpperCase();
  if (s === 'DATASET_SUMMARY') return 'Dataset Summary';
  if (s === 'ANOMALY_EXPLANATION') return 'Anomaly Review';
  return s.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase());
};

export const InsightsView: React.FC = () => {
  const { activeWorkspaceId, activeWorkspace, workspaces, canEditData } = useWorkspace();
  const [insights, setInsights] = useState<InsightItem[]>([]);
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [expandedInsights, setExpandedInsights] = useState<Record<number, boolean>>({});

  const authHeaders = () => {
    const token = localStorage.getItem('token');
    return {
      Authorization: `Bearer ${token}`,
      'X-Workspace-ID': String(activeWorkspaceId),
    };
  };

  const fetchInsightsAndReports = async () => {
    if (!activeWorkspaceId) return;
    setLoading(true);
    setError(null);
    try {
      const headers = authHeaders();
      const [insRes, repRes] = await Promise.all([
        axios.get<InsightItem[]>('/api/v1/insights/', { headers }),
        axios.get<ReportItem[]>('/api/v1/reports/', { headers }),
      ]);
      setInsights(insRes.data);
      setReports(repRes.data);
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message || 'Failed to fetch insights and reports.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setInsights([]);
    setReports([]);
    fetchInsightsAndReports();
  }, [activeWorkspaceId, activeWorkspace]);

  const toggleInsight = (id: number) => {
    setExpandedInsights((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const getWorkspaceName = (wsId: number) => {
    const ws = workspaces.find((w) => w.dbId === wsId || w.id === wsId);
    return ws ? ws.name : `Workspace #${wsId}`;
  };

  const handleDownloadReport = async (rep: ReportItem) => {
    try {
      const res = await axios.get(`/api/v1/reports/${rep.id}/download`, {
        headers: authHeaders(),
        responseType: 'blob',
      });
      const blob = new Blob([res.data], { type: String(res.headers['content-type'] || 'application/octet-stream') });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = rep.file_path.split('/').pop() || `report_${rep.id}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to download archived report.');
    }
  };

  const handleDeleteReport = async (repId: number) => {
    if (!canEditData) return;
    try {
      await axios.delete(`/api/v1/reports/${repId}`, { headers: authHeaders() });
      setReports((prev) => prev.filter((r) => r.id !== repId));
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to delete report.');
    }
  };

  const filteredInsights = useMemo(() => {
    return insights.filter((ins) => {
      if (startDate && new Date(ins.created_at) < new Date(startDate)) return false;
      if (endDate) {
        const endDay = new Date(endDate);
        endDay.setHours(23, 59, 59, 999);
        if (new Date(ins.created_at) > endDay) return false;
      }
      return true;
    });
  }, [insights, startDate, endDate]);

  return (
    <div className="space-y-6 max-w-5xl mx-auto p-4 md:p-8 font-sans">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-200 pb-5">
        <div className="space-y-1">
          <h2 className="text-xl font-bold text-[#0F172A] tracking-tight flex items-center space-x-2">
            <TrendingUp className="h-5 w-5 text-[#059669]" />
            <span>Insights &amp; Reports</span>
          </h2>
          <p className="text-xs text-[#64748B]">
            Review saved dataset summaries and download your generated reports.
          </p>
        </div>
        <button
          onClick={fetchInsightsAndReports}
          disabled={loading}
          className="p-2 border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 rounded-lg transition-colors cursor-pointer"
          title="Refresh logs"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {error && (
        <div className="bg-rose-50 border border-rose-200 p-4 rounded-xl text-xs text-rose-800 font-medium">
          {error}
        </div>
      )}

      {/* Report Archive */}
      <div className="space-y-3">
        <h3 className="text-xs font-black text-slate-400 uppercase tracking-wider">
          Archived Reports ({reports.length})
        </h3>
        {reports.length === 0 ? (
          <div className="bg-white border border-slate-200 p-6 rounded-xl text-center text-slate-500 text-xs">
            No archived reports yet. Generate PDF/HTML or PowerPoint reports from the Dashboard.
          </div>
        ) : (
          <div className="space-y-2">
            {reports.map((rep) => (
              <div
                key={rep.id}
                className="bg-white border border-slate-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs shadow-sm"
              >
                <div className="flex items-center space-x-3">
                  <FileText className="h-4 w-4 text-brand-teal shrink-0" />
                  <div>
                    <p className="font-bold text-slate-800">{rep.title || `Report #${rep.id}`}</p>
                    <p className="text-[11px] text-[#64748B]">
                      {getReportFormatLabel(rep)}
                      {String(rep.status || '').toLowerCase() === 'failed' ? ' · Failed' : ''}
                      {' · '}
                      {new Date(rep.created_at).toLocaleString()}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleDownloadReport(rep)}
                    className="inline-flex items-center space-x-1 px-2.5 py-1.5 border border-slate-200 hover:bg-slate-50 rounded-lg font-semibold text-slate-700 cursor-pointer"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>{getDownloadLabel(rep)}</span>
                  </button>
                  {canEditData && (
                    <button
                      type="button"
                      onClick={() => handleDeleteReport(rep.id)}
                      className="p-1.5 text-slate-400 hover:text-rose-600 cursor-pointer"
                      title="Delete archived report"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Filter Controls Ribbon */}
      <div className="bg-white border border-slate-200 p-4 rounded-xl shadow-sm grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs font-sans">
        <div className="space-y-1">
          <label className="font-bold text-slate-600 block">From Date</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="w-full bg-white border border-slate-300 text-slate-700 rounded px-2 py-1.5 focus:outline-none focus:border-brand-teal"
          />
        </div>
        <div className="space-y-1">
          <label className="font-bold text-slate-600 block">To Date</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="w-full bg-white border border-slate-300 text-slate-700 rounded px-2 py-1.5 focus:outline-none focus:border-brand-teal"
          />
        </div>
      </div>

      {/* Historical AI Summaries */}
      <div className="space-y-4">
        <h3 className="text-xs font-bold text-[#64748B] uppercase tracking-wider">
          Previous Insights ({filteredInsights.length})
        </h3>
        {loading ? (
          <div className="space-y-4">
            {[1, 2].map((i) => (
              <div key={i} className="bg-white border border-slate-200 p-6 rounded-xl animate-pulse space-y-3">
                <div className="h-4 bg-slate-200 rounded w-1/3"></div>
                <div className="h-3 bg-slate-200 rounded w-full"></div>
              </div>
            ))}
          </div>
        ) : filteredInsights.length === 0 ? (
          <div className="bg-white border border-slate-200 p-8 rounded-xl text-center text-slate-500 text-xs">
            No historical AI insights found matching the filters.
          </div>
        ) : (
          filteredInsights.map((insight) => {
            const isExpanded = !!expandedInsights[insight.id];
            return (
              <div key={insight.id} className="bg-white border border-slate-200 shadow-sm rounded-xl overflow-hidden">
                <div
                  onClick={() => toggleInsight(insight.id)}
                  className="p-5 flex items-center justify-between cursor-pointer hover:bg-slate-50/50 transition-colors"
                >
                  <div className="space-y-1">
                    <div className="flex items-center space-x-2 text-[10px] text-slate-400 font-bold uppercase tracking-wider">
                      <Briefcase className="h-3 w-3" />
                      <span>{getWorkspaceName(insight.workspace_id)}</span>
                      <span>•</span>
                      <span>{formatInsightSource(insight.source_type)}</span>
                    </div>
                    <h4 className="text-xs font-black text-slate-800 leading-snug line-clamp-1">
                      {insight.narrative_text.slice(0, 70)}{insight.narrative_text.length > 70 ? '...' : ''}
                    </h4>
                  </div>
                  <div className="flex items-center space-x-3 text-slate-400">
                    <span className="text-[10px] font-semibold">
                      {new Date(insight.created_at).toLocaleDateString()}
                    </span>
                    {isExpanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </div>
                </div>
                {isExpanded && (
                  <div className="px-5 pb-5 pt-2 border-t border-slate-100 text-xs text-slate-700 leading-relaxed whitespace-pre-wrap">
                    {insight.narrative_text}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

export default InsightsView;
