import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  Shield,
  Users,
  Save,
  Loader2,
  CheckCircle2,
  UserCheck,
  UserPlus,
  Trash2,
  KeyRound,
  Copy,
} from 'lucide-react';

interface Member {
  id: number;
  email: string;
  role: string;
}

interface PendingInvite {
  id: number;
  email: string;
  role: string;
  expires_at: string;
  expired: boolean;
}

export const SettingsView: React.FC = () => {
  const {
    activeWorkspaceId,
    activeWorkspace,
    activeRole,
    canManageWorkspace,
    canDeleteWorkspace,
    refreshWorkspaces,
  } = useWorkspace();

  const [workspaceName, setWorkspaceName] = useState('');
  const [members, setMembers] = useState<Member[]>([]);
  const [pendingInvites, setPendingInvites] = useState<PendingInvite[]>([]);
  const [saving, setSaving] = useState(false);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Invitation creation state
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<'admin' | 'analyst' | 'viewer'>('analyst');
  const [inviting, setInviting] = useState(false);
  const [inviteStatus, setInviteStatus] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [generatedToken, setGeneratedToken] = useState<{ token: string; email: string; expiresAt: string } | null>(null);

  // Invitation acceptance state
  const [acceptToken, setAcceptToken] = useState('');
  const [accepting, setAccepting] = useState(false);
  const [acceptStatus, setAcceptStatus] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  useEffect(() => {
    setWorkspaceName(activeWorkspace?.name || '');
    setGeneratedToken(null);
    setInviteStatus(null);
    setStatusMessage(null);
  }, [activeWorkspace, activeWorkspaceId]);

  const fetchMembersAndInvites = useCallback(async () => {
    if (!activeWorkspaceId) {
      setMembers([]);
      setPendingInvites([]);
      return;
    }
    setLoadingMembers(true);
    try {
      const response = await axios.get<Member[]>(`/api/v1/workspaces/${activeWorkspaceId}/members`);
      setMembers(response.data);
    } catch (error) {
      console.error('Failed to fetch workspace members:', error);
      setMembers([]);
    } finally {
      setLoadingMembers(false);
    }

    if (canManageWorkspace) {
      try {
        const invRes = await axios.get<PendingInvite[]>(`/api/v1/workspaces/${activeWorkspaceId}/invites`);
        setPendingInvites(invRes.data);
      } catch {
        setPendingInvites([]);
      }
    } else {
      setPendingInvites([]);
    }
  }, [activeWorkspaceId, canManageWorkspace]);

  useEffect(() => {
    fetchMembersAndInvites();
  }, [fetchMembersAndInvites]);

  const handleSaveWorkspaceName = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceName.trim() || !activeWorkspaceId) return;
    setSaving(true);
    setStatusMessage(null);
    try {
      await axios.put(`/api/v1/workspaces/${activeWorkspaceId}`, { name: workspaceName.trim() });
      await refreshWorkspaces();
      setStatusMessage({ type: 'success', text: 'Workspace name updated successfully.' });
    } catch (error: any) {
      setStatusMessage({
        type: 'error',
        text: error?.response?.data?.detail || 'Failed to update workspace name.',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleInviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim() || !activeWorkspaceId) return;
    setInviting(true);
    setInviteStatus(null);
    setGeneratedToken(null);
    try {
      const res = await axios.post(`/api/v1/workspaces/${activeWorkspaceId}/invites`, {
        email: inviteEmail.trim().toLowerCase(),
        role: inviteRole,
      });
      setGeneratedToken({
        token: res.data.invite_token,
        email: res.data.email,
        expiresAt: res.data.expires_at,
      });
      setInviteEmail('');
      setInviteStatus({
        type: 'success',
        text: 'One-time invitation link token created. Share it directly with the recipient — invitations are not emailed automatically.',
      });
      await fetchMembersAndInvites();
    } catch (error: any) {
      const detail = error.response?.data?.detail || 'Failed to create invitation.';
      setInviteStatus({ type: 'error', text: detail });
    } finally {
      setInviting(false);
    }
  };

  const handleRevokeInvitation = async (invId: number) => {
    if (!activeWorkspaceId) return;
    try {
      await axios.delete(`/api/v1/workspaces/${activeWorkspaceId}/invites/${invId}`);
      await fetchMembersAndInvites();
    } catch (error: any) {
      alert(error?.response?.data?.detail || 'Failed to revoke invitation.');
    }
  };

  const handleAcceptInvitation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!acceptToken.trim()) return;
    setAccepting(true);
    setAcceptStatus(null);
    try {
      const res = await axios.post('/api/v1/workspaces/invitations/accept', {
        token: acceptToken.trim(),
      });
      setAcceptToken('');
      setAcceptStatus({
        type: 'success',
        text: `Joined "${res.data.workspace_name || `Workspace #${res.data.workspace_id}`}" as ${res.data.role}.`,
      });
      await refreshWorkspaces();
    } catch (error: any) {
      setAcceptStatus({
        type: 'error',
        text: error?.response?.data?.detail || 'Failed to accept invitation token.',
      });
    } finally {
      setAccepting(false);
    }
  };

  const handleRevokeMembership = async (memberId: number) => {
    if (!activeWorkspaceId) return;
    if (!window.confirm("Are you sure you want to revoke this user's membership?")) return;
    try {
      await axios.delete(`/api/v1/workspaces/${activeWorkspaceId}/members/${memberId}`);
      await fetchMembersAndInvites();
    } catch (error: any) {
      alert(error.response?.data?.detail || 'Failed to revoke member membership.');
    }
  };

  const canRemoveMember = (member: Member): boolean => {
    if (!canManageWorkspace) return false;
    if (member.role === 'owner') return false;
    if (activeRole === 'admin' && member.role === 'admin') return false;
    return true;
  };

  return (
    <div className="max-w-4xl mx-auto space-y-8 p-6">
      <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm flex items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-[#0F172A] tracking-tight">
            Workspace Settings
          </h1>
          <p className="text-xs text-[#64748B] mt-1">
            Rename this workspace, review team roles, and invite members with one-time tokens.
          </p>
        </div>
        {activeRole && (
          <span className="px-3 py-1 rounded-full bg-slate-100 border border-slate-200 text-xs font-bold uppercase tracking-wider text-slate-700">
            Role: {activeRole}
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
        <div className="md:col-span-1 space-y-6">
          <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-4">
            <h3 className="text-sm font-bold text-slate-800 flex items-center space-x-2 pb-2 border-b border-slate-100">
              <Shield className="h-4.5 w-4.5 text-brand-teal" />
              <span>Workspace Profile</span>
            </h3>

            <form onSubmit={handleSaveWorkspaceName} className="space-y-4">
              <div className="space-y-2">
                <label className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                  Workspace Name
                </label>
                <input
                  type="text"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  disabled={!canManageWorkspace}
                  className="block w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs font-medium text-slate-800 focus:outline-none focus:border-brand-teal focus:ring-1 focus:ring-brand-teal transition-all disabled:opacity-60"
                  placeholder="Enter workspace name"
                  required
                />
              </div>

              {statusMessage && (
                <div className={`p-3 rounded-lg text-[10px] flex items-start space-x-2 ${
                  statusMessage.type === 'success' ? 'bg-emerald-50 text-emerald-700 border border-emerald-100' : 'bg-rose-50 text-rose-700 border border-rose-100'
                }`}>
                  <CheckCircle2 className="h-4 w-4 mt-0.5 flex-shrink-0" />
                  <span>{statusMessage.text}</span>
                </div>
              )}

              {canManageWorkspace && (
                <button
                  type="submit"
                  disabled={saving || !workspaceName.trim()}
                  className="w-full flex items-center justify-center space-x-1.5 px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-brand-teal/60 text-white font-semibold text-xs rounded-lg shadow-md transition-all cursor-pointer"
                >
                  {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                  <span>Save Workspace Name</span>
                </button>
              )}
            </form>
          </div>

          <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-4">
            <h3 className="text-sm font-bold text-slate-800 flex items-center space-x-2 pb-2 border-b border-slate-100">
              <KeyRound className="h-4.5 w-4.5 text-brand-teal" />
              <span>Accept Invitation</span>
            </h3>
            <form onSubmit={handleAcceptInvitation} className="space-y-3">
              <input
                type="text"
                value={acceptToken}
                onChange={(e) => setAcceptToken(e.target.value)}
                placeholder="Paste one-time invite token"
                className="block w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs font-mono text-slate-800 focus:outline-none focus:border-brand-teal"
                required
              />
              {acceptStatus && (
                <div className={`p-3 rounded-lg text-[10px] ${
                  acceptStatus.type === 'success' ? 'bg-emerald-50 text-emerald-700 border border-emerald-100' : 'bg-rose-50 text-rose-700 border border-rose-100'
                }`}>
                  {acceptStatus.text}
                </div>
              )}
              <button
                type="submit"
                disabled={accepting || !acceptToken.trim()}
                className="w-full flex items-center justify-center space-x-1.5 px-4 py-2 bg-[#059669] hover:bg-[#047857] disabled:bg-slate-300 text-white font-semibold text-xs rounded-lg transition-all cursor-pointer"
              >
                {accepting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                <span>Join Workspace</span>
              </button>
            </form>
          </div>
        </div>

        <div className="md:col-span-2 space-y-6">
          {canManageWorkspace && (
            <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-4">
              <h3 className="text-sm font-bold text-slate-800 flex items-center space-x-2 pb-2 border-b border-slate-100">
                <UserPlus className="h-4.5 w-4.5 text-brand-teal" />
                <span>Create One-Time Invitation</span>
              </h3>

              <form onSubmit={handleInviteMember} className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-end">
                <div className="space-y-2 sm:col-span-1">
                  <label className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                    Recipient Email
                  </label>
                  <input
                    type="email"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    className="block w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs font-medium text-slate-800 focus:outline-none focus:border-brand-teal focus:ring-1 focus:ring-brand-teal transition-all"
                    placeholder="name@company.com"
                    required
                  />
                </div>

                <div className="space-y-2 sm:col-span-1">
                  <label className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                    Workspace Role
                  </label>
                  <select
                    value={inviteRole}
                    onChange={(e) => setInviteRole(e.target.value as 'admin' | 'analyst' | 'viewer')}
                    className="block w-full px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs font-medium text-slate-800 focus:outline-none focus:border-brand-teal focus:ring-1 focus:ring-brand-teal transition-all cursor-pointer"
                  >
                    {canDeleteWorkspace && <option value="admin">Admin</option>}
                    <option value="analyst">Analyst</option>
                    <option value="viewer">Viewer</option>
                  </select>
                </div>

                <div className="sm:col-span-1">
                  <button
                    type="submit"
                    disabled={inviting || !inviteEmail.trim()}
                    className="w-full flex items-center justify-center space-x-1.5 px-4 py-2 bg-brand-teal hover:bg-brand-teal/90 disabled:bg-brand-teal/60 text-white font-semibold text-xs rounded-lg shadow-md transition-all cursor-pointer h-[38px]"
                  >
                    {inviting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UserPlus className="h-3.5 w-3.5" />}
                    <span>Generate Invite</span>
                  </button>
                </div>
              </form>

              {inviteStatus && (
                <div className={`p-3 rounded-lg text-[10px] flex items-start space-x-2 ${
                  inviteStatus.type === 'success' ? 'bg-emerald-50 text-emerald-700 border border-emerald-100' : 'bg-rose-50 text-rose-700 border border-rose-100'
                }`}>
                  <CheckCircle2 className="h-4 w-4 mt-0.5 flex-shrink-0" />
                  <span>{inviteStatus.text}</span>
                </div>
              )}

              {generatedToken && (
                <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg space-y-2 text-[10px]">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-amber-900">
                      One-time token for {generatedToken.email} (expires {new Date(generatedToken.expiresAt).toLocaleString()}):
                    </span>
                    <button
                      type="button"
                      onClick={() => navigator.clipboard?.writeText(generatedToken.token)}
                      className="flex items-center space-x-1 px-2 py-1 bg-white border border-amber-300 rounded text-amber-900 font-bold cursor-pointer"
                    >
                      <Copy className="h-3 w-3" />
                      <span>Copy</span>
                    </button>
                  </div>
                  <code className="block break-all bg-white p-2 rounded border border-amber-200 font-mono text-slate-800">
                    {generatedToken.token}
                  </code>
                </div>
              )}

              {pendingInvites.length > 0 && (
                <div className="pt-3 border-t border-slate-100 space-y-2">
                  <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">Pending Invitations</p>
                  <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg text-xs">
                    {pendingInvites.map((inv) => (
                      <div key={inv.id} className="p-2.5 flex items-center justify-between gap-2">
                        <div>
                          <span className="font-medium text-slate-800">{inv.email}</span>
                          <span className="ml-2 px-1.5 py-0.5 rounded bg-slate-100 text-[10px] capitalize">{inv.role}</span>
                          {inv.expired && <span className="ml-2 text-[10px] text-rose-600 font-bold">Expired</span>}
                        </div>
                        <button
                          type="button"
                          onClick={() => handleRevokeInvitation(inv.id)}
                          className="text-rose-500 hover:text-rose-700 text-[10px] font-bold cursor-pointer"
                        >
                          Revoke
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm space-y-4">
            <h3 className="text-sm font-bold text-slate-800 flex items-center space-x-2 pb-2 border-b border-slate-100">
              <Users className="h-4.5 w-4.5 text-[#059669]" />
              <span>Team Members</span>
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
              <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-2">
                <strong className="text-[#0F172A] block">Owner</strong>
                <span className="text-[#64748B]">Full access &amp; workspace deletion</span>
              </div>
              <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-2">
                <strong className="text-[#0F172A] block">Admin</strong>
                <span className="text-[#64748B]">Manage members &amp; settings</span>
              </div>
              <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-2">
                <strong className="text-[#0F172A] block">Analyst</strong>
                <span className="text-[#64748B]">Upload, analyze &amp; share reports</span>
              </div>
              <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-2">
                <strong className="text-[#0F172A] block">Viewer</strong>
                <span className="text-[#64748B]">Read-only access to workspace</span>
              </div>
            </div>

            {loadingMembers ? (
              <div className="flex flex-col items-center justify-center py-10 space-y-2">
                <Loader2 className="h-6 w-6 text-brand-teal animate-spin" />
                <p className="text-[10px] text-slate-400">Loading authorized users list...</p>
              </div>
            ) : (
              <div className="overflow-x-auto border border-slate-200 rounded-xl">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 text-slate-500 uppercase font-bold border-b border-slate-200">
                    <tr>
                      <th className="p-3">User Email</th>
                      <th className="p-3">Role</th>
                      <th className="p-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-slate-700">
                    {members.map((member) => {
                      const isOwner = member.role === 'owner' || (activeWorkspace?.owner_id != null && member.id === activeWorkspace.owner_id);
                      return (
                        <tr key={member.id} className="hover:bg-slate-50/50 transition-colors">
                          <td className="p-3 font-medium flex items-center space-x-2">
                            {isOwner && (
                              <span className="bg-amber-100 text-amber-800 text-[9px] font-bold px-1.5 py-0.5 rounded uppercase tracking-wider flex items-center space-x-0.5">
                                <UserCheck className="h-2.5 w-2.5" />
                                <span>Owner</span>
                              </span>
                            )}
                            <span>{member.email}</span>
                          </td>
                          <td className="p-3">
                            <span className="bg-slate-100 text-slate-800 text-[10px] font-semibold px-2 py-0.5 rounded capitalize">
                              {member.role}
                            </span>
                          </td>
                          <td className="p-3 text-right">
                            {canRemoveMember(member) && (
                              <button
                                onClick={() => handleRevokeMembership(member.id)}
                                className="text-rose-500 hover:text-rose-700 p-1.5 rounded-lg border border-transparent hover:border-rose-100 hover:bg-rose-50 transition-all cursor-pointer"
                                title="Revoke Membership"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                    {members.length === 0 && (
                      <tr>
                        <td colSpan={3} className="p-6 text-center text-slate-400 text-xs">
                          No team members found for this workspace yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default SettingsView;
