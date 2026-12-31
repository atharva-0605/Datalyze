import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { useNavigate } from 'react-router-dom';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  LayoutGrid,
  CheckCircle2,
  Play,
  RefreshCw,
  Loader2,
  Clock,
  Truck,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';

interface TemplateItem {
  id: number;
  name: string;
  description: string;
  sample_csv_path: string;
  default_config_json: string;
}

interface MappedTemplate extends TemplateItem {
  stringId: string;
  displayName: string;
  summary: string;
  highlights: string[];
  icon: React.ReactNode;
}

export const MarketplaceView: React.FC = () => {
  const navigate = useNavigate();
  const { activeWorkspaceId, canEditData } = useWorkspace();
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [cloningId, setCloningId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fetchTemplates = async () => {
    setLoading(true);
    setError(null);
    try {
      const token = localStorage.getItem('token');
      const response = await axios.get<TemplateItem[]>('/api/v1/templates/', {
        headers: {
          Authorization: `Bearer ${token}`,
          'X-Workspace-ID': String(activeWorkspaceId),
        },
      });
      setTemplates(response.data);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to load sample templates. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTemplates();
  }, [activeWorkspaceId]);

  const handleUseTemplate = async (template: TemplateItem) => {
    if (!activeWorkspaceId || !canEditData) return;
    setCloningId(template.id);
    setError(null);
    try {
      const token = localStorage.getItem('token');
      const res = await axios.post<{ status: string; dataset_uuid: string; dataset_name: string }>(
        `/api/v1/templates/${template.id}/clone`,
        null,
        {
          headers: {
            Authorization: `Bearer ${token}`,
            'X-Workspace-ID': String(activeWorkspaceId),
          },
        },
      );
      navigate(`/dashboard?dataset=${encodeURIComponent(res.data.dataset_uuid)}`);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to clone sample dataset into this workspace.');
    } finally {
      setCloningId(null);
    }
  };

  const mappedTemplates: MappedTemplate[] = templates
    .map((t): MappedTemplate | null => {
      const lower = t.name.toLowerCase();
      const csvFile = (t.sample_csv_path || '').replace(/\\/g, '/').split('/').pop()?.toLowerCase() || '';

      if (csvFile === 'student_productivity.csv' || lower.includes('student') || lower.includes('productivity')) {
        return {
          ...t,
          stringId: 'productivity_time',
          displayName: 'Productivity & Time Tracking',
          summary: 'Sample dataset (36 sessions) covering study hours, focus scores, completed tasks, velocity, and subjects.',
          highlights: ['6 charts: area, line, bars, donut & scatter', 'Study hours, focus & velocity trends', 'Subject, mode & priority cross-filtering'],
          icon: <Clock className="h-7 w-7 text-[#0D9488]" />,
        };
      }
      if (csvFile === 'food_delivery.csv' || lower.includes('delivery') || lower.includes('operations')) {
        return {
          ...t,
          stringId: 'operations_logistics',
          displayName: 'Operations & Logistics',
          summary: 'Sample dataset (36 orders) covering transit time, order values, dispatch fees, ratings, regions, and statuses.',
          highlights: ['6 charts: line, area, bars, donut & scatter', 'Regional order value & transit comparisons', 'Delivery status share & rating correlation'],
          icon: <Truck className="h-7 w-7 text-amber-600" />,
        };
      }
      if (csvFile === 'security_auditor.csv' || lower.includes('security') || lower.includes('compliance')) {
        return {
          ...t,
          stringId: 'compliance_audit',
          displayName: 'Compliance & Governance',
          summary: 'Sample dataset (36 audits) covering pass rates, confidence scores, flagged incidents, zones, and response times.',
          highlights: ['6 charts: line, area, bars, donut & scatter', 'Incidents by zone & response time checks', 'Compliance status share & confidence scatter'],
          icon: <ShieldCheck className="h-7 w-7 text-cyan-700" />,
        };
      }
      if (csvFile === 'retail_sales_demo.csv' || lower.includes('retail') || lower.includes('commercial')) {
        return {
          ...t,
          stringId: 'commercial_revenue',
          displayName: 'Commercial Sales & Performance',
          summary: 'Sample dataset (36 invoices) covering revenue, gross income, quantities, ratings, cities, and product lines.',
          highlights: ['6 charts: area, line, bars, donut & scatter', 'Revenue by product line & city income', 'Customer mix donut & unit price scatter'],
          icon: <TrendingUp className="h-7 w-7 text-[#059669]" />,
        };
      }
      return null;
    })
    .filter((t): t is MappedTemplate => t !== null);

  return (
    <div className="space-y-6 max-w-5xl mx-auto p-4 md:p-8 font-sans">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-[#E2E8F0] pb-5">
        <div className="space-y-1">
          <h2 className="text-xl font-bold text-[#0F172A] tracking-tight flex items-center space-x-2">
            <LayoutGrid className="h-5 w-5 text-[#059669]" />
            <span>Analytics Templates</span>
          </h2>
          <p className="text-xs text-[#64748B]">
            Explore Datalyze AI using clearly labelled sample datasets. Cloning adds a real copy to your active workspace.
          </p>
        </div>
        <button
          onClick={fetchTemplates}
          disabled={loading}
          className="flex items-center justify-center space-x-1.5 px-3 py-1.5 border border-[#E2E8F0] bg-white hover:bg-slate-50 text-slate-600 rounded-lg text-xs font-semibold transition-colors cursor-pointer"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Reload Templates</span>
        </button>
      </div>

      {error && (
        <div role="alert" className="bg-rose-50 border border-rose-200 p-4 rounded-xl text-xs text-rose-800 font-medium">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="bg-white border border-[#E2E8F0] p-6 rounded-2xl animate-pulse space-y-3">
              <div className="h-10 w-10 bg-slate-100 rounded-xl"></div>
              <div className="h-4 bg-slate-200 rounded w-1/2"></div>
              <div className="h-3 bg-slate-100 rounded w-full"></div>
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 items-stretch">
          {mappedTemplates.map((template) => (
            <div
              key={template.id}
              className="bg-white border border-[#E2E8F0] hover:border-[#A7F3D0] rounded-2xl shadow-sm transition-all flex flex-col h-full justify-between p-6 gap-4"
            >
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="h-12 w-12 rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] flex items-center justify-center shrink-0">
                    {template.icon}
                  </div>
                  <span className="text-[10px] bg-amber-50 text-amber-800 border border-amber-200 px-2.5 py-0.5 rounded-full font-semibold shrink-0">
                    Sample / Demo
                  </span>
                </div>

                <div className="space-y-1.5">
                  <h3 className="text-sm font-bold text-[#0F172A]">{template.displayName}</h3>
                  <p className="text-xs text-[#64748B] leading-relaxed">{template.summary}</p>
                </div>

                <ul className="space-y-1.5 text-xs text-slate-600 bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl p-3.5">
                  {template.highlights.map((h) => (
                    <li key={h} className="flex items-center space-x-2">
                      <CheckCircle2 className="h-3.5 w-3.5 text-[#059669] shrink-0" />
                      <span>{h}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="flex items-center justify-between gap-2 pt-3 border-t border-slate-100">
                <span className="text-[11px] text-[#64748B]">Dataset-driven charts</span>
                <button
                  onClick={() => handleUseTemplate(template)}
                  disabled={!activeWorkspaceId || !canEditData || cloningId !== null}
                  className="flex items-center justify-center space-x-1.5 px-4 py-2 bg-[#059669] hover:bg-[#047857] disabled:bg-slate-200 disabled:text-slate-400 text-white font-semibold text-xs rounded-lg transition-colors cursor-pointer"
                >
                  {cloningId === template.id ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5 fill-current" />
                  )}
                  <span>{cloningId === template.id ? 'Cloning...' : 'Clone Sample Dataset'}</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default MarketplaceView;
