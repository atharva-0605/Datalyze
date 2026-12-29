import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  UserPlus,
  UploadCloud,
  CheckCircle2,
  Sparkles,
  LayoutDashboard,
  BarChart3,
  MessageSquare,
  Activity,
  FileText,
  LayoutGrid,
  Mail,
  Settings,
  Compass,
  ArrowRight,
} from 'lucide-react';

interface GuideStep {
  num: string;
  title: string;
  icon: React.ReactNode;
  desc: string;
}

export const UserGuide: React.FC = () => {
  const navigate = useNavigate();

  const steps: GuideStep[] = [
    {
      num: '01',
      title: 'Create an Account & Open a Workspace',
      icon: <UserPlus className="h-5 w-5 text-[#059669]" />,
      desc: 'Click Get Started on the home page to register or Sign In if you already have an account. A personal workspace is created automatically for you. Switch between workspaces or create a new one from the top header dropdown.',
    },
    {
      num: '02',
      title: 'Upload a CSV, XLSX, XLS, or JSON Dataset',
      icon: <UploadCloud className="h-5 w-5 text-[#059669]" />,
      desc: 'Go to Data Upload in the sidebar and drop or choose a .csv, .xlsx, .xls, or .json file. For multi-sheet Excel files, select the sheet you want to import. Datalyze detects your columns automatically without forcing a fixed template.',
    },
    {
      num: '03',
      title: 'Review Data Quality Scores & Issues',
      icon: <CheckCircle2 className="h-5 w-5 text-[#059669]" />,
      desc: 'Inspect row and column counts, detected types, missing values, duplicate rows, and the Data Quality Score (45% completeness, 25% uniqueness, and 30% type consistency). Unusual outliers are flagged for review rather than deleted, and a score of 100 means no missing cells, duplicates, or type mismatches.',
    },
    {
      num: '04',
      title: 'Select Cleaning Options & Create a Cleaned Copy',
      icon: <Sparkles className="h-5 w-5 text-[#059669]" />,
      desc: 'Choose your preferred cleaning rules (such as removing duplicates or filling missing values) and click Create Cleaned Copy. Your original file is never overwritten. Compare before-and-after results, then use Download Original or Download Cleaned in the matching file format.',
    },
    {
      num: '05',
      title: 'Explore Dashboard KPIs, Charts & Filters',
      icon: <LayoutDashboard className="h-5 w-5 text-[#059669]" />,
      desc: 'Open Dashboard and select your dataset version (Original or Cleaned) from the Workspace Dataset dropdown. Review dynamic KPI cards, click chart segments to cross-filter, add custom charts if your role allows editing, or click Download Interactive Dashboard for an offline HTML copy.',
    },
    {
      num: '06',
      title: 'Run Statistical Analysis, Forecasting & Clustering',
      icon: <BarChart3 className="h-5 w-5 text-[#059669]" />,
      desc: 'Use Advanced Analytics on the Dashboard for grouped statistics, correlations (note: correlation does not imply causation), and filters. Forecasting evaluates time-series trends and hypothetical what-if scenarios. K-Means Clustering groups rows using selected numeric features and reports a silhouette score (−1 to +1; higher means clearer separation, exploratory only).',
    },
    {
      num: '07',
      title: 'Ask Questions With the AI Analyst',
      icon: <MessageSquare className="h-5 w-5 text-[#059669]" />,
      desc: 'Open the AI Analyst panel on the Dashboard to ask plain-English questions about totals, averages, comparisons, filters, or trends. All numbers are calculated by the backend from your dataset—ambiguous questions prompt for clarification rather than guessing. The AI Analyst does not edit dashboard layouts or create slide decks.',
    },
    {
      num: '08',
      title: 'Compare Datasets With the Data Drift Monitor',
      icon: <Activity className="h-5 w-5 text-[#059669]" />,
      desc: 'Go to Drift Monitor, pick a Baseline Dataset and a different Current Dataset, then click Run Drift Check. Numeric columns use the KS test and categorical columns use Chi-square / TVD. A p-value below 0.05 flags DRIFTED and 0.05–0.20 shows WARNING; STABLE means no significant drift was found, not that datasets are identical. Partially comparable schemas are clearly labelled.',
    },
    {
      num: '09',
      title: 'Generate & Download Reports',
      icon: <FileText className="h-5 w-5 text-[#059669]" />,
      desc: 'Generate Health PDF/HTML or PowerPoint reports from the Dashboard, then visit Insights & Reports to review saved dataset summaries and download archived reports (PDF, HTML, PPTX, or XLSX) or remove outdated files.',
    },
    {
      num: '10',
      title: 'Explore Clearly Labelled Sample Templates',
      icon: <LayoutGrid className="h-5 w-5 text-[#059669]" />,
      desc: 'Visit Templates to browse ready-made Sample / Demo datasets. Click Clone Sample Dataset to copy one into your active workspace for exploration or testing—sample datasets are always marked separately from your own uploaded files.',
    },
    {
      num: '11',
      title: 'Configure & Send Email Digests',
      icon: <Mail className="h-5 w-5 text-[#059669]" />,
      desc: 'Owners and Admins can open Integrations, enter a recipient email and digest label, and click Save Email Settings. Use Test SMTP Login to verify mail-server connectivity, then click Send Digest Now to send a workspace summary manually (automatic scheduling is not enabled; duplicate sends are blocked for 10 minutes, and success means the mail server accepted the message).',
    },
    {
      num: '12',
      title: 'Manage Workspace Settings, Invitations & Team Access',
      icon: <Settings className="h-5 w-5 text-[#059669]" />,
      desc: 'Open Settings to rename your workspace, review Team Members, and invite colleagues with Generate Invite. Share the one-time invite token with the recipient so they can accept inside their own account. Roles: Owner (full control), Admin (manage members and resources), Analyst (upload, clean, analyze, and create reports), and Viewer (read-only).',
    },
  ];

  return (
    <div className="space-y-8 max-w-4xl mx-auto p-4 md:p-8 font-sans">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-6">
        <div className="space-y-1">
          <h2 className="text-xl font-black text-slate-900 tracking-tight flex items-center space-x-2.5">
            <Compass className="h-5.5 w-5.5 text-[#059669]" />
            <span>User Guide</span>
          </h2>
          <p className="text-xs text-slate-500 font-medium">
            A practical 12-step walkthrough to upload data, analyze trends, ask questions, and download reports in Datalyze AI.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate('/ingestion')}
          className="inline-flex items-center justify-center space-x-2 px-5 py-2.5 bg-[#059669] hover:bg-[#047857] text-white font-bold text-xs rounded-lg shadow-sm transition-colors cursor-pointer shrink-0"
        >
          <span>Get Started</span>
          <ArrowRight className="h-4 w-4" />
        </button>
      </div>

      <div className="relative border-l-2 border-slate-200 ml-4 pl-8 space-y-5">
        {steps.map((step) => (
          <div key={step.num} className="relative group">
            <div className="absolute -left-[45px] top-0 h-8 w-8 rounded-full border border-slate-200 bg-white shadow-sm flex items-center justify-center transition-colors group-hover:border-[#059669] group-hover:bg-[#ECFDF5]">
              <span className="text-[10px] font-black text-slate-600 group-hover:text-[#059669] font-mono">
                {step.num}
              </span>
            </div>

            <div className="bg-white border border-slate-200 hover:border-slate-300 p-5 rounded-2xl shadow-sm transition-all duration-150 flex items-start gap-4">
              <div className="p-2.5 bg-[#ECFDF5] border border-[#A7F3D0]/50 rounded-xl mt-0.5 shrink-0">
                {step.icon}
              </div>
              <div className="space-y-1.5 flex-1 min-w-0">
                <div className="flex items-center space-x-2">
                  <h4 className="text-sm font-bold text-slate-900 tracking-tight">
                    {step.title}
                  </h4>
                  <ArrowRight className="h-3.5 w-3.5 text-slate-300 opacity-0 group-hover:opacity-100 group-hover:translate-x-1 transition-all shrink-0" />
                </div>
                <p className="text-xs text-slate-600 leading-relaxed">
                  {step.desc}
                </p>
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="flex justify-end pt-2">
        <button
          type="button"
          onClick={() => navigate('/ingestion')}
          className="inline-flex items-center justify-center space-x-2 px-5 py-2.5 bg-[#059669] hover:bg-[#047857] text-white font-bold text-xs rounded-lg shadow-sm transition-colors cursor-pointer"
        >
          <span>Get Started With Data Upload</span>
          <ArrowRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
};

export default UserGuide;
