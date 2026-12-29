import React, { createContext, useContext, useState, useEffect, useMemo, useCallback } from 'react';
import axios from 'axios';
import { useAuth } from './AuthContext';

export type WorkspaceRole = 'owner' | 'admin' | 'analyst' | 'viewer';

export interface Workspace {
  id: number;
  name: string;
  dbId: number;
  owner_id?: number | null;
  role: WorkspaceRole;
}

interface WorkspaceContextType {
  activeWorkspaceId: number | null;
  activeWorkspace: Workspace | null;
  activeRole: WorkspaceRole | null;
  canManageWorkspace: boolean;
  canDeleteWorkspace: boolean;
  canEditData: boolean;
  workspaces: Workspace[];
  setActiveWorkspaceId: (id: number | null) => void;
  setActiveWorkspace: (id: number | null) => void;
  loading: boolean;
  refreshWorkspaces: () => Promise<Workspace[]>;
  createWorkspace: (name: string) => Promise<void>;
  deleteWorkspace: (id: number) => Promise<Workspace[]>;
}

const WorkspaceContext = createContext<WorkspaceContextType | undefined>(undefined);

// Append the actual database workspace ID to outbound API calls
axios.interceptors.request.use(
  (config) => {
    const activeWorkspaceId = localStorage.getItem('activeWorkspaceId');
    if (activeWorkspaceId && activeWorkspaceId !== 'null') {
      config.headers = config.headers || {};
      config.headers['X-Workspace-ID'] = activeWorkspaceId;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

export const WorkspaceProvider = ({ children }: { children: React.ReactNode }) => {
  const { token, user } = useAuth();
  const [activeWorkspaceId, setActiveWorkspaceState] = useState<number | null>(() => {
    const saved = localStorage.getItem('activeWorkspaceId');
    const parsed = saved && saved !== 'null' ? parseInt(saved, 10) : NaN;
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
  });
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  const activeWorkspace = useMemo(
    () => workspaces.find((w) => w.id === activeWorkspaceId) || null,
    [activeWorkspaceId, workspaces]
  );

  const activeRole = activeWorkspace?.role || null;
  const canManageWorkspace = activeRole === 'owner' || activeRole === 'admin';
  const canDeleteWorkspace = activeRole === 'owner';
  const canEditData = activeRole === 'owner' || activeRole === 'admin' || activeRole === 'analyst';

  const setActiveWorkspaceId = useCallback((id: number | null) => {
    setActiveWorkspaceState(id);
    if (id === null) {
      localStorage.removeItem('activeWorkspaceId');
      localStorage.removeItem('activeWorkspaceDbId');
    } else {
      localStorage.setItem('activeWorkspaceId', String(id));
      localStorage.setItem('activeWorkspaceDbId', String(id));
    }
  }, []);

  const refreshWorkspaces = useCallback(async () => {
    if (!token) {
      setWorkspaces([]);
      setActiveWorkspaceId(null);
      return [];
    }
    setLoading(true);
    try {
      const response = await axios.get<Array<{ id: number; name: string; owner_id?: number | null; role: WorkspaceRole }>>(
        '/api/v1/workspaces/',
        { headers: { Authorization: `Bearer ${token}` } }
      );
      // Preserve actual database workspace IDs (never remap to array index)
      const realWorkspaces: Workspace[] = response.data.map((w) => ({
        id: w.id,
        dbId: w.id,
        name: w.name,
        owner_id: w.owner_id ?? null,
        role: w.role || 'viewer',
      }));
      setWorkspaces(realWorkspaces);

      if (realWorkspaces.length === 0) {
        setActiveWorkspaceId(null);
      } else {
        const saved = localStorage.getItem('activeWorkspaceId');
        const savedId = saved && saved !== 'null' ? parseInt(saved, 10) : NaN;
        const exists = Number.isInteger(savedId) && realWorkspaces.some((w) => w.id === savedId);
        const nextId = exists ? savedId : realWorkspaces[0].id;
        setActiveWorkspaceId(nextId);
      }
      return realWorkspaces;
    } catch (error) {
      console.error('Failed to fetch workspaces:', error);
      setWorkspaces([]);
      setActiveWorkspaceId(null);
      return [];
    } finally {
      setLoading(false);
    }
  }, [token, setActiveWorkspaceId]);

  const createWorkspace = useCallback(async (name: string) => {
    await axios.post('/api/v1/workspaces/', { name });
    await refreshWorkspaces();
  }, [refreshWorkspaces]);

  const deleteWorkspace = useCallback(async (id: number) => {
    await axios.delete(`/api/v1/workspaces/${id}`);
    return await refreshWorkspaces();
  }, [refreshWorkspaces]);

  // Clear stale state and re-fetch whenever auth session or user changes
  useEffect(() => {
    if (!token || !user) {
      setWorkspaces([]);
      setActiveWorkspaceId(null);
    } else {
      refreshWorkspaces();
    }
  }, [token, user?.id, refreshWorkspaces, setActiveWorkspaceId]);

  return (
    <WorkspaceContext.Provider
      value={{
        activeWorkspaceId,
        activeWorkspace,
        activeRole,
        canManageWorkspace,
        canDeleteWorkspace,
        canEditData,
        workspaces,
        setActiveWorkspaceId,
        setActiveWorkspace: setActiveWorkspaceId,
        loading,
        refreshWorkspaces,
        createWorkspace,
        deleteWorkspace,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
};

export const useWorkspace = () => {
  const context = useContext(WorkspaceContext);
  if (context === undefined) {
    throw new Error('useWorkspace must be used within a WorkspaceProvider');
  }
  return context;
};
