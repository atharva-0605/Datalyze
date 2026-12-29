import React from 'react';
import { AlertCircle, CheckCircle2, Database, Loader2, X } from 'lucide-react';

export const BrandLogo: React.FC<{ compact?: boolean }> = ({ compact = false }) => (
  <div className="inline-flex items-center space-x-2.5 select-none">
    <span className="h-8 w-8 rounded-lg bg-gradient-to-br from-[#059669] to-[#0D9488] flex items-center justify-center shadow-sm shrink-0">
      <Database className="h-4 w-4 text-white" aria-hidden="true" />
    </span>
    {!compact && (
      <span className="font-bold text-base tracking-tight text-[#0F172A] whitespace-nowrap">
        Datalyze <span className="text-[#059669]">AI</span>
      </span>
    )}
  </div>
);

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'outline' | 'ghost' | 'danger' | 'inverted';
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
}

export const Button: React.FC<ButtonProps> = ({
  variant = 'primary',
  size = 'md',
  loading = false,
  className = '',
  children,
  disabled,
  ...rest
}) => {
  const base =
    'inline-flex items-center justify-center gap-2 font-semibold rounded-lg transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#059669] focus-visible:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed';
  const sizes = {
    sm: 'text-xs px-3 py-1.5',
    md: 'text-sm px-4 py-2',
    lg: 'text-sm px-5 py-2.5',
  };
  const variants = {
    primary: 'bg-[#059669] hover:bg-[#047857] text-white shadow-sm',
    secondary: 'bg-[#0D9488] hover:bg-[#0F766E] text-white shadow-sm',
    outline: 'bg-white hover:bg-slate-50 text-[#0F172A] border border-[#E2E8F0]',
    ghost: 'bg-transparent hover:bg-slate-100 text-[#475569]',
    danger: 'bg-rose-600 hover:bg-rose-700 text-white shadow-sm',
    inverted: 'bg-white hover:bg-emerald-50 text-[#059669] shadow-sm',
  };
  return (
    <button
      disabled={disabled || loading}
      className={`${base} ${sizes[size]} ${variants[variant]} ${className}`}
      {...rest}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
};

export const Card: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => (
  <div className={`bg-white border border-[#E2E8F0] rounded-xl shadow-card ${className}`}>
    {children}
  </div>
);

export const KpiCard: React.FC<{
  label: string;
  value: string;
  hint?: string;
  icon?: React.ReactNode;
}> = ({ label, value, hint, icon }) => (
  <Card className="p-4 flex items-start justify-between gap-3">
    <div className="min-w-0">
      <p className="text-xs font-medium text-[#64748B] truncate">{label}</p>
      <p className="mt-1 text-2xl font-bold text-[#0F172A] tracking-tight tabular-nums">{value}</p>
      {hint && <p className="mt-1 text-xs text-[#64748B]">{hint}</p>}
    </div>
    {icon && (
      <div className="h-9 w-9 rounded-lg bg-[#ECFDF5] text-[#059669] flex items-center justify-center shrink-0">
        {icon}
      </div>
    )}
  </Card>
);

export const Badge: React.FC<{
  children: React.ReactNode;
  tone?: 'emerald' | 'teal' | 'slate' | 'amber' | 'rose';
  className?: string;
}> = ({ children, tone = 'slate', className = '' }) => {
  const tones = {
    emerald: 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]',
    teal: 'bg-teal-50 text-teal-700 border-teal-200',
    slate: 'bg-slate-100 text-slate-700 border-slate-200',
    amber: 'bg-amber-50 text-amber-800 border-amber-200',
    rose: 'bg-rose-50 text-rose-700 border-rose-200',
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-semibold tracking-tight ${tones[tone]} ${className}`}
    >
      {children}
    </span>
  );
};

export const PageHeader: React.FC<{
  title: string;
  description?: string;
  actions?: React.ReactNode;
}> = ({ title, description, actions }) => (
  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-5 border-b border-[#E2E8F0]">
    <div className="space-y-1 min-w-0">
      <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-[#0F172A]">{title}</h1>
      {description && <p className="text-sm text-[#64748B]">{description}</p>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
  </div>
);

export const EmptyState: React.FC<{
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ icon, title, description, action }) => (
  <Card className="p-10 text-center space-y-3">
    {icon && (
      <div className="mx-auto h-11 w-11 rounded-xl bg-[#ECFDF5] text-[#059669] flex items-center justify-center">
        {icon}
      </div>
    )}
    <h3 className="text-sm font-semibold text-[#0F172A]">{title}</h3>
    <p className="text-xs text-[#64748B] max-w-md mx-auto leading-relaxed">{description}</p>
    {action && <div className="pt-2">{action}</div>}
  </Card>
);

export const AlertBanner: React.FC<{
  tone?: 'error' | 'success' | 'warning';
  message: string;
  onDismiss?: () => void;
}> = ({ tone = 'error', message, onDismiss }) => {
  const styles = {
    error: 'bg-rose-50 border-rose-200 text-rose-800',
    success: 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]',
    warning: 'bg-amber-50 border-amber-200 text-amber-900',
  };
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`border rounded-lg px-4 py-3 text-xs font-medium flex items-start gap-2.5 ${styles[tone]}`}
    >
      {tone === 'success' ? (
        <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-[#059669]" />
      ) : (
        <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
      )}
      <span className="flex-1 leading-relaxed">{message}</span>
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss" className="opacity-70 hover:opacity-100">
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
};

export const LoadingSkeleton: React.FC<{ rows?: number }> = ({ rows = 3 }) => (
  <Card className="p-6 space-y-3 animate-pulse">
    {Array.from({ length: rows }).map((_, i) => (
      <div
        key={i}
        className={`h-3.5 bg-slate-200 rounded ${i === 0 ? 'w-1/3' : i === 1 ? 'w-2/3' : 'w-1/2'}`}
      />
    ))}
  </Card>
);

export const Modal: React.FC<{
  open: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}> = ({ open, title, onClose, children }) => {
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 backdrop-blur-[2px] p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="bg-white border border-[#E2E8F0] rounded-xl shadow-xl w-full max-w-md max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between px-5 py-4 border-b border-[#E2E8F0]">
          <h3 className="text-sm font-bold text-[#0F172A]">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="text-[#64748B] hover:text-[#0F172A] p-1 rounded-md hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
};
