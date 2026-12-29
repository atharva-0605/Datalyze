import React, { useState, useEffect } from 'react';
import axios from 'axios';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Compass,
  LayoutDashboard,
  LayoutGrid,
  Link2,
  LogOut,
  Menu,
  Plus,
  Settings,
  Trash2,
  TrendingUp,
  UploadCloud,
  User as UserIcon,
  X,
} from 'lucide-react';
import { AlertBanner, Badge, BrandLogo, Button, Modal } from './ui';

export const Layout = ({ children }: { children: React.ReactNode }) => {
  const { user, logout } = useAuth();
  const {
    activeWorkspaceId,
    activeRole,
    canDeleteWorkspace,
    workspaces,
    setActiveWorkspaceId,
    createWorkspace,
    deleteWorkspace,
  } = useWorkspace();
  const navigate = useNavigate();
  const location = useLocation();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [newWsName, setNewWsName] = useState('');
  const [wsActionError, setWsActionError] = useState<string | null>(null);
  const [wsSubmitting, setWsSubmitting] = useState(false);

  const [health, setHealth] = useState<{
    status: string;
    database: string;
    ai_engine: string;
    ai_detail?: string;
  } | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let active = true;
    const fetchHealth = async () => {
      try {
        const res = await axios.get('/api/v1/health', { timeout: 6000 });
        if (active) {
          setHealth(res.data);
          setHealthError(false);
        }
      } catch (err: any) {
        if (active) {
          setHealth(err?.response?.data || null);
          setHealthError(true);
        }
      }
    };
    fetchHealth();
    const timer = window.setInterval(fetchHealth, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const overallLabel = healthError
    ? health?.status === 'unhealthy'
      ? 'Unhealthy'
      : 'Offline'
    : !health
    ? 'Checking'
    : health.status === 'healthy'
    ? 'Healthy'
    : health.status === 'degraded'
    ? 'Degraded'
    : 'Unhealthy';

  const statusTone: 'emerald' | 'amber' | 'rose' | 'slate' =
    overallLabel === 'Healthy'
      ? 'emerald'
      : overallLabel === 'Degraded'
      ? 'amber'
      : overallLabel === 'Checking'
      ? 'slate'
      : 'rose';

  const navItems = [
    { name: 'User Guide', path: '/guide', icon: Compass },
    { name: 'Dashboard', path: '/dashboard', icon: LayoutDashboard },
    { name: 'Data Upload', path: '/ingestion', icon: UploadCloud },
    { name: 'Drift Monitor', path: '/health', icon: Activity },
    { name: 'Insights & Reports', path: '/insights', icon: TrendingUp },
    { name: 'Templates', path: '/marketplace', icon: LayoutGrid },
    { name: 'Integrations', path: '/integrations', icon: Link2 },
    { name: 'Settings', path: '/settings', icon: Settings },
  ];

  const handleLogout = () => {
    logout();
    navigate('/');
  };

  const handleCreateWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newWsName.trim()) {
      setWsActionError('Please enter a workspace name.');
      return;
    }
    setWsSubmitting(true);
    setWsActionError(null);
    try {
      await createWorkspace(newWsName.trim());
      setNewWsName('');
      setCreateOpen(false);
    } catch (err: any) {
      setWsActionError(err?.response?.data?.detail || 'Failed to create workspace.');
    } finally {
      setWsSubmitting(false);
    }
  };

  const handleDeleteWorkspace = async () => {
    if (activeWorkspaceId === null) return;
    setWsSubmitting(true);
    setWsActionError(null);
    try {
      const updated = await deleteWorkspace(activeWorkspaceId);
      setActiveWorkspaceId(updated.length > 0 ? updated[0].id : null);
      setDeleteOpen(false);
    } catch (err: any) {
      setWsActionError(err?.response?.data?.detail || 'Only workspace owners can delete a workspace.');
    } finally {
      setWsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col md:flex-row">
      {/* Mobile Header */}
      <header className="md:hidden bg-white border-b border-[#E2E8F0] px-4 h-14 flex items-center justify-between sticky top-0 z-30">
        <BrandLogo />
        <button
          type="button"
          onClick={() => setSidebarOpen((v) => !v)}
          aria-label="Toggle navigation menu"
          className="p-2 rounded-lg text-[#475569] hover:bg-slate-100"
        >
          {sidebarOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      {/* Mobile Drawer Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-slate-900/30 z-30 md:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 bg-white border-r border-[#E2E8F0] flex flex-col transition-all duration-200 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        } md:translate-x-0 md:sticky md:top-0 md:h-screen ${
          sidebarCollapsed ? 'md:w-[72px]' : 'w-64'
        }`}
      >
        <div className="h-16 px-4 border-b border-[#E2E8F0] flex items-center justify-between shrink-0">
          <div className={sidebarCollapsed ? 'mx-auto' : ''}>
            <BrandLogo compact={sidebarCollapsed} />
          </div>
          <button
            type="button"
            onClick={() => setSidebarCollapsed((c) => !c)}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="hidden md:flex p-1.5 rounded-lg text-[#64748B] hover:text-[#0F172A] hover:bg-slate-100"
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation menu"
            className="md:hidden p-1.5 rounded-lg text-[#64748B] hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1" aria-label="Main navigation">
          {navItems.map((item) => {
            const isActive = location.pathname === item.path;
            const Icon = item.icon;
            return (
              <button
                key={item.path}
                type="button"
                onClick={() => {
                  navigate(item.path);
                  setSidebarOpen(false);
                }}
                title={sidebarCollapsed ? item.name : undefined}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  sidebarCollapsed ? 'justify-center' : ''
                } ${
                  isActive
                    ? 'bg-[#ECFDF5] text-[#059669] font-semibold'
                    : 'text-[#475569] hover:text-[#0F172A] hover:bg-slate-100'
                }`}
              >
                <Icon
                  className={`h-[18px] w-[18px] shrink-0 ${isActive ? 'text-[#059669]' : 'text-[#94A3B8]'}`}
                  aria-hidden="true"
                />
                {!sidebarCollapsed && <span className="truncate">{item.name}</span>}
              </button>
            );
          })}
        </nav>

        {/* System Status Footer */}
        <div className="p-3 border-t border-[#E2E8F0] space-y-2 shrink-0">
          {!sidebarCollapsed ? (
            <div
              className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg p-3 text-xs space-y-1.5"
              title={health?.ai_detail || ''}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[#64748B] font-medium">System</span>
                <Badge tone={statusTone}>{overallLabel}</Badge>
              </div>
              <div className="flex items-center justify-between text-[11px] text-[#64748B]">
                <span>DB: <strong className="text-[#0F172A] uppercase">{health?.database || (healthError ? 'err' : '...')}</strong></span>
                <span>AI: <strong className="text-[#0F172A] uppercase">{health?.ai_engine || (healthError ? 'off' : '...')}</strong></span>
              </div>
            </div>
          ) : (
            <div
              className="flex justify-center py-1"
              title={`System: ${overallLabel} | DB: ${health?.database || 'unknown'} | AI: ${health?.ai_engine || 'unknown'}`}
            >
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  overallLabel === 'Healthy'
                    ? 'bg-[#059669]'
                    : overallLabel === 'Degraded'
                    ? 'bg-amber-500'
                    : 'bg-rose-500'
                }`}
              />
            </div>
          )}

          {/* Mobile logout */}
          <button
            type="button"
            onClick={handleLogout}
            className="md:hidden w-full flex items-center justify-center gap-2 py-2 px-3 rounded-lg border border-[#E2E8F0] text-xs font-semibold text-[#475569] hover:bg-rose-50 hover:text-rose-700 hover:border-rose-200 transition-colors"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header className="bg-white border-b border-[#E2E8F0] h-16 px-4 sm:px-6 flex items-center justify-between gap-4 sticky top-14 md:top-0 z-20">
          <div className="flex items-center gap-2 min-w-0">
            <label htmlFor="workspace-select" className="hidden sm:inline text-xs font-semibold text-[#64748B]">
              Workspace
            </label>
            <select
              id="workspace-select"
              value={activeWorkspaceId || ''}
              onChange={(e) => setActiveWorkspaceId(e.target.value ? Number(e.target.value) : null)}
              title={workspaces.find((w) => w.id === activeWorkspaceId)?.name || 'Select workspace'}
              className="bg-[#F8FAFC] hover:bg-slate-100 border border-[#E2E8F0] rounded-lg px-3 py-1.5 text-xs sm:text-sm font-semibold text-[#0F172A] max-w-[180px] sm:max-w-[260px] truncate cursor-pointer"
            >
              {workspaces.length === 0 && <option value="">No Workspaces</option>}
              {workspaces.map((w) => (
                <option key={w.id} value={w.id} title={w.name}>
                  {w.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => {
                setWsActionError(null);
                setNewWsName('');
                setCreateOpen(true);
              }}
              aria-label="Create new workspace"
              title="Create new workspace"
              className="p-1.5 rounded-lg bg-[#059669] hover:bg-[#047857] text-white transition-colors shrink-0"
            >
              <Plus className="h-4 w-4" />
            </button>
            {canDeleteWorkspace && (
              <button
                type="button"
                onClick={() => {
                  setWsActionError(null);
                  setDeleteOpen(true);
                }}
                aria-label="Delete active workspace"
                title="Delete active workspace"
                className="p-1.5 rounded-lg border border-[#E2E8F0] text-[#64748B] hover:text-rose-600 hover:border-rose-200 hover:bg-rose-50 transition-colors shrink-0"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-3 shrink-0">
            {activeRole && (
              <Badge tone="emerald" className="hidden sm:inline-flex uppercase">
                {activeRole}
              </Badge>
            )}
            <div className="hidden lg:flex items-center gap-2 text-xs text-[#475569] bg-[#F8FAFC] border border-[#E2E8F0] px-3 py-1.5 rounded-lg">
              <UserIcon className="h-3.5 w-3.5 text-[#059669]" />
              <span className="max-w-[160px] truncate font-medium">{user?.email}</span>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              className="hidden md:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#E2E8F0] text-xs font-semibold text-[#475569] hover:bg-rose-50 hover:text-rose-700 hover:border-rose-200 transition-colors"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>Sign Out</span>
            </button>
          </div>
        </header>

        {/* Page Content */}
        <main className="flex-1 min-w-0">{children}</main>
      </div>

      {/* Create Workspace Modal */}
      <Modal open={createOpen} title="Create Workspace" onClose={() => setCreateOpen(false)}>
        <form onSubmit={handleCreateWorkspace} className="space-y-4">
          {wsActionError && <AlertBanner tone="error" message={wsActionError} />}
          <div className="space-y-1.5">
            <label htmlFor="new-ws-name" className="text-xs font-semibold text-[#334155] block">
              Workspace Name
            </label>
            <input
              id="new-ws-name"
              type="text"
              autoFocus
              value={newWsName}
              onChange={(e) => setNewWsName(e.target.value)}
              placeholder="e.g., Lab Telemetry Analytics"
              className="w-full px-3 py-2 border border-[#CBD5E1] rounded-lg text-sm text-[#0F172A] focus:outline-none focus:border-[#059669] focus:ring-2 focus:ring-[#059669]/20"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" loading={wsSubmitting}>
              Create Workspace
            </Button>
          </div>
        </form>
      </Modal>

      {/* Delete Workspace Confirmation Modal */}
      <Modal open={deleteOpen} title="Delete Workspace" onClose={() => setDeleteOpen(false)}>
        <div className="space-y-4">
          {wsActionError && <AlertBanner tone="error" message={wsActionError} />}
          <p className="text-xs text-[#475569] leading-relaxed">
            This will permanently delete the active workspace and its associated datasets, widgets,
            insights, and reports. This action cannot be undone.
          </p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              size="sm"
              loading={wsSubmitting}
              onClick={handleDeleteWorkspace}
            >
              Delete Workspace
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
