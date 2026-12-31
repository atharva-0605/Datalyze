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
  Plus,
  X,
  Loader2,
  CheckCircle2,
  AlertTriangle,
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
  file_size?: number | null;
  created_at: string;
}

interface DatasetOption {
  uuid: string;
  filename: string;
  row_count?: number | null;
  template_key?: string | null;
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

const formatFileSize = (bytes?: number | null): string => {
  if (!bytes || bytes <= 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
};

export const InsightsView: React.FC = () => {
  const { activeWorkspaceId, activeWorkspace, workspaces, canEditData } = useWorkspace();
  const [insights, setInsights] = useState<InsightItem[]>([]);
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [datasets, setDatasets] = useState<DatasetOption[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Direct report generator state
  const [showGenerator, setShowGenerator] = useState<boolean>(false);
  const [selectedDatasetUuid, setSelectedDatasetUuid] = useState<string>('');
  const [reportFormat, setReportFormat] = useState<'report' | 'pptx'>('report');
  const [reportTitle, setReportTitle] = useState<string>('');
  const [customNotes, setCustomNotes] = useState<string>('');
  const [pptxSections, setPptxSections] = useState<Record<string, boolean>>({
    health: true,
    simulation: true,
    segmentation: true,
  });
  const [generating, setGenerating] = useState<boolean>(false);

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
      const [insRes, repRes, dsRes] = await Promise.all([
        axios.get<InsightItem[]>('/api/v1/insights/', { headers }),
        axios.get<ReportItem[]>('/api/v1/reports/', { headers }),
        axios.get<DatasetOption[]>('/api/v1/datasets/', { headers }),
      ]);
      setInsights(insRes.data);
      setReports(repRes.data);
      setDatasets(dsRes.data);
      setSelectedDatasetUuid((prev) =>
        prev && dsRes.data.some((d) => d.uuid === prev) ? prev : (dsRes.data[0]?.uuid || '')
      );
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message || 'Failed to fetch insights and reports.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setInsights([]);
    setReports([]);
    setDatasets([]);
    setSelectedDatasetUuid('');
    setNotice(null);
    fetchInsightsAndReports();
  }, [activeWorkspaceId, activeWorkspace]);

  const toggleInsight = (id: number) => {
    setExpandedInsights((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const getWorkspaceName = (wsId: number) => {
    const ws = workspaces.find((w) => w.dbId === wsId || w.id === wsId);
    return ws ? ws.name : `Workspace #${wsId}`;
  };

  const handleGenerateReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canEditData || !selectedDatasetUuid || generating) return;
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const headers = authHeaders();
      if (reportFormat === 'report') {
        const res = await axios.post(
          '/api/v1/reports/generate',
          {
            dataset_uuid: selectedDatasetUuid,
            title: reportTitle.trim() || undefined,
            custom_notes: customNotes.trim() || undefined,
          },
          { headers, responseType: 'blob' },
        );
        const fmt = String(res.headers['x-report-format'] || '').toUpperCase();
        const label = fmt === 'HTML' ? 'HTML Report (PDF fallback)' : fmt === 'PDF' ? 'PDF Report' : 'Report';
        setNotice(`${label} generated and saved to Archived Reports.`);
      } else {
        const selectedSections: string[] = [];
        if (pptxSections.health) selectedSections.push('Data Health Scorecard');
        if (pptxSections.simulation) selectedSections.push('What-If Simulation Projections');
        if (pptxSections.segmentation) selectedSections.push('Customer Segmentation Badges');
        if (selectedSections.length === 0) {
          setError('Select at least one section for the PowerPoint presentation.');
          setGenerating(false);
          return;
        }
        await axios.post(
          '/api/v1/reports/generate-presentation',
          {
            dataset_uuid: selectedDatasetUuid,
            selected_sections: selectedSections,
          },
          { headers, responseType: 'blob' },
        );
        setNotice('PowerPoint presentation (PPTX) generated and saved to Archived Reports.');
      }

      setReportTitle('');
      setCustomNotes('');
      setShowGenerator(false);
      await fetchInsightsAndReports();
    } catch (err: any) {
      let msg = 'Failed to generate report. Please try again.';
      if (err.response?.data instanceof Blob) {
        try {
          const txt = await err.response.data.text();
          const parsed = JSON.parse(txt);
          if (parsed?.detail) msg = String(parsed.detail);
        } catch {}
      } else if (err.response?.data?.detail) {
        msg = String(err.response.data.detail);
      }
      setError(msg);
    } finally {
      setGenerating(false);
    }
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
    setError(null);
    setNotice(null);
    try {
      await axios.delete(`/api/v1/reports/${repId}`, { headers: authHeaders() });
      setReports((prev) => prev.filter((r) => r.id !== repId));
      setNotice('Archived report deleted.');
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
            Review saved dataset summaries, generate new reports, and download your archived exports.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canEditData && (
            <button
              type="button"
              onClick={() => {
                setError(null);
                setShowGenerator((v) => !v);
              }}
              className="inline-flex items-center space-x-1.5 px-3.5 py-2 bg-[#059669] hover:bg-[#047857] text-white text-xs font-semibold rounded-lg transition-colors cursor-pointer"
            >
              {showGenerator ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
              <span>{showGenerator ? 'Close Builder' : 'Generate Report'}</span>
            </button>
          )}
          <button
            type="button"
            onClick={fetchInsightsAndReports}
            disabled={loading}
            className="p-2 border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 rounded-lg transition-colors cursor-pointer"
            title="Refresh insights and reports"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="bg-rose-50 border border-rose-200 p-4 rounded-xl text-xs text-rose-800 font-medium flex items-start space-x-2">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div role="status" className="bg-[#ECFDF5] border border-[#A7F3D0] p-4 rounded-xl text-xs text-[#065F46] font-medium flex items-start space-x-2">
          <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-[#059669]" />
          <span>{notice}</span>
        </div>
      )}

      {/* Direct Report Generator Panel */}
      {showGenerator && canEditData && (
        <form
          onSubmit={handleGenerateReport}
          className="bg-white border border-[#A7F3D0] rounded-2xl shadow-sm p-5 space-y-4 text-xs"
        >
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div>
              <h3 className="text-sm font-bold text-[#0F172A]">Generate &amp; Save Report</h3>
              <p className="text-[11px] text-[#64748B]">
                Creates a real report from the selected dataset and saves it to your workspace archive.
              </p>
            </div>
          </div>

          {datasets.length === 0 ? (
            <div className="bg-amber-50 border border-amber-200 p-3 rounded-lg text-amber-800">
              No datasets exist in this workspace yet. Upload a dataset or clone a sample template first.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <label className="block space-y-1">
                <span className="font-semibold text-slate-700">Dataset</span>
                <select
                  value={selectedDatasetUuid}
                  onChange={(e) => setSelectedDatasetUuid(e.target.value)}
                  className="w-full bg-white border border-slate-300 text-[#0F172A] rounded-lg px-3 py-2 focus:outline-none focus:border-[#059669]"
                  required
                >
                  {datasets.map((d) => {
                    const isCleaned = d.filename.toLowerCase().startsWith('healed_');
                    const tag = [
                      isCleaned ? 'Cleaned' : 'Original',
                      d.template_key ? 'Sample' : null,
                      typeof d.row_count === 'number' ? `${d.row_count} rows` : null,
                    ].filter(Boolean).join(' · ');
                    return (
                      <option key={d.uuid} value={d.uuid}>
                        {d.filename} ({tag})
                      </option>
                    );
                  })}
                </select>
              </label>

              <label className="block space-y-1">
                <span className="font-semibold text-slate-700">Format</span>
                <select
                  value={reportFormat}
                  onChange={(e) => setReportFormat(e.target.value === 'pptx' ? 'pptx' : 'report')}
                  className="w-full bg-white border border-slate-300 text-[#0F172A] rounded-lg px-3 py-2 focus:outline-none focus:border-[#059669]"
                >
                  <option value="report">Dataset Summary Report (PDF, or HTML fallback)</option>
                  <option value="pptx">Executive Presentation (PowerPoint PPTX)</option>
                </select>
              </label>

              {reportFormat === 'report' ? (
                <>
                  <label className="block space-y-1">
                    <span className="font-semibold text-slate-700">Report Title (optional)</span>
                    <input
                      type="text"
                      value={reportTitle}
                      onChange={(e) => setReportTitle(e.target.value)}
                      placeholder="e.g., Q1 Data Quality & Profiling Report"
                      className="w-full bg-white border border-slate-300 text-[#0F172A] rounded-lg px-3 py-2 focus:outline-none focus:border-[#059669]"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="font-semibold text-slate-700">Notes (optional)</span>
                    <input
                      type="text"
                      value={customNotes}
                      onChange={(e) => setCustomNotes(e.target.value)}
                      placeholder="Brief context included in the report header"
                      className="w-full bg-white border border-slate-300 text-[#0F172A] rounded-lg px-3 py-2 focus:outline-none focus:border-[#059669]"
                    />
                  </label>
                </>
              ) : (
                <div className="md:col-span-2 space-y-2">
                  <span className="font-semibold text-slate-700 block">Presentation Sections</span>
                  <div className="flex flex-wrap gap-4 bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-3">
                    <label className="inline-flex items-center space-x-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={pptxSections.health}
                        onChange={(e) => setPptxSections((p) => ({ ...p, health: e.target.checked }))}
                      />
                      <span>Data Health Scorecard</span>
                    </label>
                    <label className="inline-flex items-center space-x-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={pptxSections.simulation}
                        onChange={(e) => setPptxSections((p) => ({ ...p, simulation: e.target.checked }))}
                      />
                      <span>Trend Projection</span>
                    </label>
                    <label className="inline-flex items-center space-x-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={pptxSections.segmentation}
                        onChange={(e) => setPptxSections((p) => ({ ...p, segmentation: e.target.checked }))}
                      />
                      <span>K-Means Segmentation</span>
                    </label>
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setShowGenerator(false)}
              className="px-3.5 py-2 border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 rounded-lg font-semibold cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={generating || !selectedDatasetUuid || datasets.length === 0}
              className="inline-flex items-center space-x-1.5 px-4 py-2 bg-[#059669] hover:bg-[#047857] disabled:bg-slate-200 disabled:text-slate-400 text-white font-semibold rounded-lg cursor-pointer"
            >
              {generating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5" />}
              <span>{generating ? 'Generating...' : 'Generate & Save Report'}</span>
            </button>
          </div>
        </form>
      )}

      {/* Report Archive */}
      <div className="space-y-3">
        <h3 className="text-xs font-black text-slate-400 uppercase tracking-wider">
          Archived Reports ({reports.length})
        </h3>
        {reports.length === 0 ? (
          <div className="bg-white border border-slate-200 p-6 rounded-xl text-center text-slate-500 text-xs">
            No archived reports yet. Click <strong>Generate Report</strong> above to create and save one from your workspace datasets.
          </div>
        ) : (
          <div className="space-y-2">
            {reports.map((rep) => {
              const sizeStr = formatFileSize(rep.file_size);
              return (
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
                        {sizeStr ? ` · ${sizeStr}` : ''}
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
              );
            })}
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
