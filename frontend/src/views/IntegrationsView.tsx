import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  Link2,
  Mail,
  ToggleLeft,
  ToggleRight,
  Send,
  Loader2,
  RefreshCw,
  Play,
  CheckCircle,
  AlertTriangle,
} from 'lucide-react';

interface IntegrationConfig {
  id?: number;
  workspace_id?: number;
  type: string;
  config_json: string;
  is_active: number;
}

interface SmtpStatus {
  enabled?: boolean;
  provider?: string;
  configured: boolean;
  host_configured: boolean;
  port: number;
  auth_configured: boolean;
  sender_configured: boolean;
  recipient_policy?: string;
  allowlist_configured?: boolean;
  allowlist_count?: number;
  note: string;
  quotas?: {
    user_per_day: number;
    workspace_per_day: number;
    global_per_day: number;
  };
  usage?: {
    user_used: number;
    user_limit: number;
    workspace_used: number;
    workspace_limit: number;
    global_used: number;
    global_limit: number;
    exceeded?: string | null;
  };
}

export const IntegrationsView: React.FC = () => {
  const { activeWorkspaceId, canManageWorkspace: canManageMembers } = useWorkspace();
  const [integrations, setIntegrations] = useState<IntegrationConfig[]>([]);
  const [smtpStatus, setSmtpStatus] = useState<SmtpStatus | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [sendingDigest, setSendingDigest] = useState<boolean>(false);
  const [testingSmtp, setTestingSmtp] = useState<boolean>(false);
  const [smtpCheckState, setSmtpCheckState] = useState<'untested' | 'authenticated' | 'auth_failed' | 'disconnected' | 'failed'>('untested');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [emailRecipient, setEmailRecipient] = useState<string>('');
  const [emailFrequency, setEmailFrequency] = useState<string>('Weekly');

  const headers = activeWorkspaceId ? { 'X-Workspace-ID': String(activeWorkspaceId) } : {};

  const fetchAll = async () => {
    if (!activeWorkspaceId) return;
    setLoading(true);
    setError(null);
    try {
      const [intRes, smtpRes] = await Promise.all([
        axios.get<IntegrationConfig[]>('/api/v1/integrations/', { headers }),
        axios.get<SmtpStatus>('/api/v1/integrations/smtp-status', { headers }),
      ]);
      setIntegrations(intRes.data);
      setSmtpStatus(smtpRes.data);

      const email = intRes.data.find((i) => i.type === 'EMAIL');
      if (email) {
        try {
          const conf = JSON.parse(email.config_json);
          setEmailRecipient(conf.recipient_email || '');
          setEmailFrequency(conf.frequency || 'Weekly');
        } catch {}
      } else {
        setEmailRecipient('');
        setEmailFrequency('Weekly');
      }
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to load email settings. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setNotice(null);
    setSmtpCheckState('untested');
    fetchAll();
  }, [activeWorkspaceId]);

  const handleSaveEmail = async () => {
    if (!activeWorkspaceId || !canManageMembers) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    const existing = integrations.find((i) => i.type === 'EMAIL');
    try {
      await axios.post(
        '/api/v1/integrations/',
        {
          type: 'EMAIL',
          config_json: JSON.stringify({ recipient_email: emailRecipient.trim(), frequency: emailFrequency }),
          is_active: existing ? existing.is_active : 1,
        },
        { headers },
      );
      setNotice('Email digest settings saved.');
      await fetchAll();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to save email settings. Check the recipient address and try again.');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (intId: number) => {
    if (!activeWorkspaceId || !canManageMembers) return;
    setError(null);
    setNotice(null);
    try {
      await axios.post(`/api/v1/integrations/${intId}/toggle`, null, { headers });
      await fetchAll();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Unable to update email digest status.');
    }
  };

  const handleTestSmtp = async (intId: number) => {
    if (!activeWorkspaceId || !canManageMembers) return;
    setTestingSmtp(true);
    setError(null);
    setNotice(null);
    try {
      const res = await axios.post(`/api/v1/integrations/${intId}/test`, null, { headers });
      if (res.data?.ok) {
        setSmtpCheckState('authenticated');
        setNotice(res.data.detail);
      } else {
        const nextState = res.data?.state;
        setSmtpCheckState(
          nextState === 'auth_failed' || nextState === 'disconnected' ? nextState : 'failed'
        );
        setError(res.data?.detail || 'Email connection test failed.');
      }
    } catch (err: any) {
      setSmtpCheckState('disconnected');
      setError(err.response?.data?.detail || 'Could not reach the email server. Please try again.');
    } finally {
      setTestingSmtp(false);
    }
  };

  const handleSendDigestNow = async () => {
    if (!activeWorkspaceId || !canManageMembers || sendingDigest) return;
    setSendingDigest(true);
    setError(null);
    setNotice(null);
    try {
      const res = await axios.post(
        '/api/v1/integrations/trigger-digest',
        { frequency: emailFrequency, recipient_email: emailRecipient.trim() || undefined },
        { headers },
      );
      setSmtpCheckState('authenticated');
      setNotice(
        `Email accepted by mail server for ${res.data.recipient_email} ` +
          `(${res.data.datasets_included} dataset(s), ${res.data.insights_included} insight(s)). ` +
          'Note: Mail server acceptance does not guarantee inbox delivery — check spam or junk folders if needed.',
      );
    } catch (err: any) {
      const detail = String(err.response?.data?.detail || 'Unable to send email digest.');
      if (detail.toLowerCase().includes('authentication failed') || detail.includes('535')) {
        setSmtpCheckState('auth_failed');
      } else if (detail.toLowerCase().includes('disconnected') || detail.toLowerCase().includes('timeout')) {
        setSmtpCheckState('disconnected');
      } else if (err.response?.status === 502) {
        setSmtpCheckState('failed');
      }
      setError(detail);
    } finally {
      setSendingDigest(false);
    }
  };

  const emailItem = integrations.find((i) => i.type === 'EMAIL');
  const emailExists = !!emailItem;
  const emailActive = emailItem ? emailItem.is_active === 1 : false;

  const emailDisabledOnHost = smtpStatus?.enabled === false;
  const providerName = smtpStatus?.provider === 'brevo' ? 'Brevo HTTPS' : 'SMTP';
  const statusBadgeLabel = emailDisabledOnHost
    ? 'Email Disabled on Host'
    : !smtpStatus?.configured
    ? `${providerName} Not Configured`
    : smtpCheckState === 'authenticated'
    ? `${providerName} Verified`
    : smtpCheckState === 'auth_failed'
    ? `${providerName} Auth Failed`
    : smtpCheckState === 'disconnected'
    ? `${providerName} Disconnected`
    : smtpCheckState === 'failed'
    ? `${providerName} Error`
    : `${providerName} Configured — Not Tested`;

  return (
    <div className="space-y-6 max-w-2xl mx-auto p-4 md:p-8 font-sans">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-200 pb-5">
        <div className="space-y-1">
          <h2 className="text-xl font-bold text-[#0F172A] tracking-tight flex items-center space-x-2">
            <Link2 className="h-5 w-5 text-[#059669]" />
            <span>Integrations</span>
          </h2>
          <p className="text-xs text-[#64748B]">
            Configure and send manual email summaries of your workspace datasets and insights.
          </p>
        </div>
        <button
          onClick={fetchAll}
          disabled={loading}
          className="flex items-center justify-center space-x-1.5 px-3 py-1.5 border border-[#E2E8F0] bg-white hover:bg-slate-50 text-slate-600 rounded-lg text-xs font-semibold transition-colors cursor-pointer"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Status</span>
        </button>
      </div>

      {!canManageMembers && (
        <div className="bg-amber-50 border border-amber-200 p-3 rounded-xl text-xs text-amber-800">
          Only workspace Owners and Admins can update email settings or send digests.
        </div>
      )}

      {error && (
        <div role="alert" className="bg-rose-50 border border-rose-200 p-4 rounded-xl text-xs text-rose-800 font-medium flex items-start space-x-2">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div role="status" className="bg-[#ECFDF5] border border-[#A7F3D0] p-4 rounded-xl text-xs text-[#065F46] font-medium flex items-start space-x-2">
          <CheckCircle className="h-4 w-4 shrink-0 mt-0.5 text-[#059669]" />
          <span>{notice}</span>
        </div>
      )}

      {loading ? (
        <div className="bg-white border border-[#E2E8F0] p-8 rounded-2xl shadow-sm animate-pulse space-y-4">
          <div className="h-4 bg-slate-200 rounded w-1/3"></div>
          <div className="h-10 bg-slate-100 rounded w-full"></div>
        </div>
      ) : (
        <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-sm p-6 space-y-5">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center space-x-3 min-w-0">
              <div className="p-3 bg-[#ECFDF5] rounded-xl border border-[#A7F3D0] shrink-0">
                <Mail className="h-5 w-5 text-[#059669]" />
              </div>
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-bold text-[#0F172A]">Email Digest</h3>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                      emailDisabledOnHost || !smtpStatus?.configured
                        ? 'bg-amber-50 text-amber-800 border-amber-200'
                        : smtpCheckState === 'authenticated'
                        ? 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]'
                        : smtpCheckState === 'untested'
                        ? 'bg-slate-100 text-slate-700 border-slate-200'
                        : 'bg-rose-50 text-rose-700 border-rose-200'
                    }`}
                  >
                    {statusBadgeLabel}
                  </span>
                </div>
                <p className="text-[11px] text-[#64748B]">
                  {emailDisabledOnHost || !smtpStatus?.configured
                    ? smtpStatus?.note || 'Email digest delivery is not configured on this server.'
                    : smtpStatus?.allowlist_configured === false
                    ? smtpStatus.note
                    : smtpStatus?.provider === 'brevo'
                    ? 'Brevo HTTPS API is configured. Recipients must be explicitly approved in EMAIL_ALLOWED_RECIPIENTS. API acceptance does not guarantee inbox delivery.'
                    : 'Mail server settings are configured. Recipients must be explicitly approved in EMAIL_ALLOWED_RECIPIENTS. Server acceptance does not guarantee inbox delivery.'}
                </p>
                {smtpStatus?.usage && !emailDisabledOnHost && (
                  <p className="text-[11px] text-slate-500">
                    24h quota used: {smtpStatus.usage.user_used}/{smtpStatus.usage.user_limit} user ·{' '}
                    {smtpStatus.usage.workspace_used}/{smtpStatus.usage.workspace_limit} workspace ·{' '}
                    {smtpStatus.usage.global_used}/{smtpStatus.usage.global_limit} global
                  </p>
                )}
              </div>
            </div>
            {emailExists && canManageMembers && (
              <button
                onClick={() => emailItem?.id && handleToggleActive(emailItem.id)}
                className="text-slate-400 hover:text-slate-600 cursor-pointer shrink-0"
                title={emailActive ? 'Disable email digest' : 'Enable email digest'}
                aria-label={emailActive ? 'Disable email digest' : 'Enable email digest'}
              >
                {emailActive ? <ToggleRight className="h-7 w-7 text-[#059669]" /> : <ToggleLeft className="h-7 w-7" />}
              </button>
            )}
          </div>

          <div className="space-y-4 pt-3 border-t border-slate-100 text-xs">
            <label className="block space-y-1">
              <span className="font-semibold text-slate-700">Recipient Email</span>
              <input
                type="email"
                disabled={!canManageMembers}
                placeholder="member@example.com"
                value={emailRecipient}
                onChange={(e) => setEmailRecipient(e.target.value)}
                className="w-full bg-white border border-slate-300 text-[#0F172A] rounded-lg px-3 py-2 focus:outline-none focus:border-[#059669] focus:ring-2 focus:ring-[#059669]/20"
              />
              <span className="text-[11px] text-[#64748B] block pt-0.5">
                For security, digests can only be sent to addresses explicitly approved in server EMAIL_ALLOWED_RECIPIENTS settings (account email ownership is not verified on registration).
              </span>
            </label>
            <label className="block space-y-1">
              <span className="font-semibold text-slate-700">Digest Label (Manual Send Only)</span>
              <select
                disabled={!canManageMembers}
                value={emailFrequency}
                onChange={(e) => setEmailFrequency(e.target.value)}
                className="w-full bg-white border border-slate-300 text-[#0F172A] rounded-lg px-3 py-2 font-medium focus:outline-none focus:border-[#059669] focus:ring-2 focus:ring-[#059669]/20"
              >
                <option value="Daily">Daily Summary</option>
                <option value="Weekly">Weekly Digest</option>
                <option value="Monthly">Monthly Summary</option>
              </select>
              <span className="text-[11px] text-[#64748B] block pt-0.5">
                This label appears in the email subject. Digests are sent manually when you click Send Digest Now (automatic scheduling is not enabled). Duplicate sends to the same recipient are blocked for 10 minutes.
              </span>
            </label>

            <div className="flex flex-wrap justify-between items-center gap-2 pt-3 border-t border-slate-100">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleSendDigestNow}
                  disabled={!canManageMembers || emailDisabledOnHost || !smtpStatus?.configured || smtpStatus?.allowlist_configured === false || !emailRecipient.trim() || sendingDigest}
                  className="flex items-center space-x-1.5 px-3.5 py-2 bg-[#0D9488] hover:bg-[#0F766E] disabled:bg-slate-200 disabled:text-slate-400 text-white rounded-lg text-xs font-semibold cursor-pointer"
                >
                  {sendingDigest ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
                  <span>Send Digest Now</span>
                </button>
                {emailItem?.id && !emailDisabledOnHost && smtpStatus?.configured && (
                  <button
                    type="button"
                    onClick={() => handleTestSmtp(emailItem.id!)}
                    disabled={!canManageMembers || testingSmtp}
                    className="px-3.5 py-2 border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-50 text-slate-700 rounded-lg text-xs font-semibold cursor-pointer"
                  >
                    {testingSmtp ? 'Testing...' : 'Test Email Connection'}
                  </button>
                )}
              </div>

              <button
                type="button"
                onClick={handleSaveEmail}
                disabled={!canManageMembers || saving}
                className="flex items-center space-x-1.5 px-4 py-2 bg-[#059669] hover:bg-[#047857] disabled:bg-slate-200 disabled:text-slate-400 text-white font-semibold rounded-lg text-xs cursor-pointer"
              >
                {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                <span>Save Email Settings</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default IntegrationsView;
