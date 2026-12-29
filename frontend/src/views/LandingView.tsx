import React from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BarChart3,
  Bot,
  FileSpreadsheet,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  UploadCloud,
  CheckCircle2,
  ChevronRight,
} from 'lucide-react';
import { Badge, BrandLogo, Button, Card } from '../components/ui';

const CONTAINER = 'max-w-6xl mx-auto px-4 sm:px-6 lg:px-8';

const FEATURES = [
  {
    icon: UploadCloud,
    title: 'Universal Data Ingestion',
    description:
      'Upload CSV, Excel (.xlsx/.xls), and JSON files with encoding detection, delimiter sniffing, multi-sheet selection, and strict validation.',
  },
  {
    icon: ShieldCheck,
    title: 'Intelligent Data Doctor',
    description:
      'Profile missing values, duplicates, mixed types, and outliers with transparent quality scoring and non-destructive cleaning copies.',
  },
  {
    icon: BarChart3,
    title: 'Interactive Analytics',
    description:
      'Compute full-dataset KPIs, grouped aggregations, distributions, correlations, and unified filters with schema-driven chart views.',
  },
  {
    icon: TrendingUp,
    title: 'Machine Learning & Forecasting',
    description:
      'Run chronological time-series forecasting with naive baseline evaluation, reproducible scaled K-Means clustering, and drift monitoring.',
  },
  {
    icon: Bot,
    title: 'AI Conversational Analyst',
    description:
      'Ask natural-language questions grounded strictly in verified backend calculations with explicit metadata, charts, and citations.',
  },
  {
    icon: FileSpreadsheet,
    title: 'Reports & Exports',
    description:
      'Generate PDF/HTML, Excel, and PowerPoint exports, download portable interactive HTML dashboards, and manage your report archive.',
  },
];

const WORKFLOW_STEPS = [
  { step: '01', label: 'Upload', desc: 'Ingest CSV, Excel, or JSON safely' },
  { step: '02', label: 'Clean', desc: 'Profile & heal without losing originals' },
  { step: '03', label: 'Analyze', desc: 'KPIs, correlations, forecasting & drift' },
  { step: '04', label: 'Ask AI', desc: 'Verified natural-language answers' },
  { step: '05', label: 'Export', desc: 'PDF, XLSX, PPTX & offline HTML' },
];

export const LandingView: React.FC = () => {
  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col overflow-x-clip">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-[#E2E8F0]">
        <div className={`${CONTAINER} h-16 flex items-center justify-between gap-3`}>
          <Link to="/" aria-label="Datalyze AI Home" className="shrink-0">
            <BrandLogo />
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-[#64748B]" aria-label="Primary">
            <a href="#features" className="hover:text-[#0F172A] transition-colors whitespace-nowrap">
              Features
            </a>
            <a href="#how-it-works" className="hover:text-[#0F172A] transition-colors whitespace-nowrap">
              How It Works
            </a>
          </nav>

          <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            <Link
              to="/login"
              className="text-xs sm:text-sm font-semibold text-[#475569] hover:text-[#0F172A] px-2.5 sm:px-3 py-1.5 rounded-lg hover:bg-slate-100 transition-colors whitespace-nowrap"
            >
              Sign In
            </Link>
            <Link to="/register" className="shrink-0">
              <Button size="sm" className="whitespace-nowrap">
                <span>Get Started</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero Section */}
        <section className="relative overflow-hidden border-b border-[#E2E8F0] animated-mesh-bg">
          <div className={`${CONTAINER} py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-10 items-center`}>
            <div className="lg:col-span-6 space-y-4 sm:space-y-5">
              <Badge tone="emerald">
                <Sparkles className="h-3 w-3 mr-1.5 shrink-0" aria-hidden="true" />
                Domain-Independent Analytics Platform
              </Badge>
              <h1 className="text-3xl sm:text-4xl lg:text-[2.75rem] font-extrabold tracking-tight text-[#0F172A] leading-[1.12]">
                Turn Data Into <span className="text-[#059669]">Intelligence.</span>
              </h1>
              <p className="text-sm sm:text-base text-[#64748B] leading-relaxed max-w-lg">
                Transform raw datasets into actionable insights with intelligent analytics, machine
                learning and conversational AI.
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link to="/register">
                  <Button size="lg">
                    <span>Get Started</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </Link>
                <a href="#features">
                  <Button variant="outline" size="lg">
                    Explore Features
                  </Button>
                </a>
              </div>
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-xs text-[#64748B]">
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#059669] shrink-0" aria-hidden="true" />
                  No fabricated metrics
                </span>
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#059669] shrink-0" aria-hidden="true" />
                  Workspace-isolated RBAC
                </span>
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#059669] shrink-0" aria-hidden="true" />
                  Works with arbitrary schemas
                </span>
              </div>
            </div>

            {/* Compact, Clearly Labelled Illustrative Preview */}
            <div className="lg:col-span-6 w-full max-w-xl mx-auto lg:max-w-none">
              <Card className="p-4 sm:p-5 space-y-3.5 shadow-card-hover">
                <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#E2E8F0]">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#10B981] shrink-0" />
                    <span className="text-xs font-semibold text-[#0F172A] truncate">Analytics Workspace</span>
                  </div>
                  <Badge tone="slate" className="shrink-0 whitespace-nowrap">Illustrative Preview</Badge>
                </div>

                {/* Schematic KPI strip — explicitly labelled illustrative, no misleading live claims */}
                <div className="grid grid-cols-3 gap-2 sm:gap-2.5">
                  {[
                    { label: 'Quality', bar: 'w-4/5' },
                    { label: 'Trend Eval', bar: 'w-3/5' },
                    { label: 'Clusters', bar: 'w-2/3' },
                  ].map((item) => (
                    <div key={item.label} className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-2 sm:p-2.5 space-y-1.5 min-w-0">
                      <span className="text-[11px] font-medium text-[#64748B] block truncate">{item.label}</span>
                      <div className="h-1.5 w-full bg-slate-200 rounded-full overflow-hidden">
                        <div className={`h-full ${item.bar} bg-gradient-to-r from-[#059669] to-[#0D9488] rounded-full`} />
                      </div>
                    </div>
                  ))}
                </div>

                {/* Clean schematic bar visual */}
                <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-3 sm:p-3.5">
                  <div className="flex items-end justify-between gap-1.5 sm:gap-2 h-24">
                    {[38, 56, 48, 72, 64, 86, 78, 92].map((pct, i) => (
                      <div
                        key={i}
                        className="flex-1 rounded-t-md"
                        style={{
                          height: `${pct}%`,
                          background: i >= 6 ? '#0D9488' : i % 2 === 0 ? '#059669' : '#34D399',
                        }}
                      />
                    ))}
                  </div>
                  <div className="mt-2.5 pt-2 border-t border-[#E2E8F0] flex items-center justify-between gap-2 text-[11px] text-[#64748B]">
                    <span className="truncate">Actual vs Forecast (schematic)</span>
                    <span className="text-[#059669] font-semibold whitespace-nowrap shrink-0">Not live user data</span>
                  </div>
                </div>

                {/* Schematic AI grounded response card */}
                <div className="bg-[#ECFDF5] border border-[#A7F3D0] rounded-lg p-3 flex items-start gap-2.5">
                  <Bot className="h-4 w-4 text-[#059669] shrink-0 mt-0.5" aria-hidden="true" />
                  <p className="text-xs text-[#065F46] leading-relaxed">
                    Conversational answers execute directly against your uploaded columns and include
                    operation metadata, row counts, and limitations.
                  </p>
                </div>
              </Card>
            </div>
          </div>
        </section>

        {/* Features Section */}
        <section id="features" className="scroll-mt-[65px]">
          <div className={`${CONTAINER} py-6 space-y-5`}>
            <div className="max-w-2xl space-y-1.5">
              <p className="text-xs font-bold uppercase tracking-wider text-[#059669]">Capabilities</p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-[#0F172A]">
                Everything needed from raw file to verified report
              </h2>
              <p className="text-sm text-[#64748B] leading-relaxed">
                Built for honest, reproducible analytics across arbitrary tabular datasets without hardcoded business assumptions.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5 items-stretch">
              {FEATURES.map((f) => {
                const Icon = f.icon;
                return (
                  <Card key={f.title} className="p-5 flex flex-col h-full gap-3 glass-card-hover">
                    <div className="h-10 w-10 rounded-lg bg-[#ECFDF5] text-[#059669] flex items-center justify-center shrink-0">
                      <Icon className="h-5 w-5" aria-hidden="true" />
                    </div>
                    <div className="space-y-1.5 flex-1">
                      <h3 className="text-sm font-bold text-[#0F172A] leading-snug">{f.title}</h3>
                      <p className="text-xs text-[#64748B] leading-relaxed">{f.description}</p>
                    </div>
                  </Card>
                );
              })}
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section id="how-it-works" className="scroll-mt-[65px] bg-white border-y border-[#E2E8F0]">
          <div className={`${CONTAINER} py-6 space-y-5`}>
            <div className="max-w-xl space-y-1.5">
              <p className="text-xs font-bold uppercase tracking-wider text-[#0D9488]">Workflow</p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-[#0F172A]">
                A clear, auditable five-step pipeline
              </h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5 sm:gap-4 items-stretch">
              {WORKFLOW_STEPS.map((item, idx) => (
                <div
                  key={item.step}
                  className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl p-4 sm:p-5 flex flex-col h-full gap-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-[#059669] tabular-nums">{item.step}</span>
                    {idx < WORKFLOW_STEPS.length - 1 && (
                      <ChevronRight className="h-4 w-4 text-slate-300 hidden lg:block shrink-0" aria-hidden="true" />
                    )}
                  </div>
                  <h3 className="text-sm font-bold text-[#0F172A] leading-snug">{item.label}</h3>
                  <p className="text-xs text-[#64748B] leading-relaxed">{item.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Final CTA */}
        <section className={`${CONTAINER} py-6`}>
          <div className="rounded-2xl bg-gradient-to-r from-[#059669] to-[#0D9488] px-6 py-6 sm:px-8 sm:py-7 text-white flex flex-col md:flex-row items-start md:items-center justify-between gap-5 shadow-glow">
            <div className="space-y-1.5 max-w-xl">
              <h2 className="text-xl sm:text-2xl font-bold tracking-tight leading-snug">
                Ready to analyze your real datasets?
              </h2>
              <p className="text-xs sm:text-sm text-emerald-50 leading-relaxed">
                Create an isolated workspace and start uploading CSV, Excel, or JSON datasets in minutes.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2.5 shrink-0">
              <Link to="/register">
                <Button variant="inverted" className="whitespace-nowrap">
                  <span>Create Free Workspace</span>
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center justify-center px-4 py-2 text-sm font-semibold rounded-lg text-white border border-white/40 hover:bg-white/10 transition-colors whitespace-nowrap"
              >
                Sign In
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-[#E2E8F0]">
        <div className={`${CONTAINER} py-4 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-[#64748B]`}>
          <Link to="/" aria-label="Datalyze AI Home" className="shrink-0">
            <BrandLogo />
          </Link>
          <nav className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2" aria-label="Footer">
            <a href="#features" className="hover:text-[#0F172A] transition-colors whitespace-nowrap">Features</a>
            <a href="#how-it-works" className="hover:text-[#0F172A] transition-colors whitespace-nowrap">How It Works</a>
            <Link to="/login" className="hover:text-[#0F172A] transition-colors whitespace-nowrap">Sign In</Link>
            <Link to="/register" className="hover:text-[#0F172A] transition-colors whitespace-nowrap">Register</Link>
          </nav>
          <p className="whitespace-nowrap shrink-0">© {new Date().getFullYear()} Datalyze AI</p>
        </div>
      </footer>
    </div>
  );
};

export default LandingView;
