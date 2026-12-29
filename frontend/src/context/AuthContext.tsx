import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import axios from 'axios';

export interface User {
  id: number;
  email: string;
  role: string;
  is_active: boolean;
  workspace_id: number | null;
  created_at: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  loading: boolean;
  error: string | null;
  login: (username: string, password: string) => Promise<void>;
  register: (email: string, password: string, workspaceName?: string) => Promise<void>;
  logout: () => void;
  clearError: () => void;
}

const clearUserScopedStorage = () => {
  const keysToRemove: string[] = [];
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i);
    if (!key) continue;
    if (
      key === 'activeWorkspaceId' ||
      key === 'activeWorkspaceDbId' ||
      key === 'selected_dataset_uuid' ||
      key === 'locked_template' ||
      key === 'healed_template_config' ||
      key.startsWith('dashboard_layout_ws_') ||
      key.startsWith('active_layout_name_ws_') ||
      key.startsWith('dataset_template_')
    ) {
      keysToRemove.push(key);
    }
  }
  keysToRemove.forEach((k) => localStorage.removeItem(k));
};

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider = ({ children }: { children: React.ReactNode }) => {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(localStorage.getItem('token'));
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const logout = useCallback(() => {
    delete axios.defaults.headers.common['Authorization'];
    localStorage.removeItem('token');
    clearUserScopedStorage();
    setToken(null);
    setUser(null);
  }, []);

  // Handle expired/invalid tokens globally
  useEffect(() => {
    const interceptorId = axios.interceptors.response.use(
      (response) => response,
      (err) => {
        const status = err?.response?.status;
        const url = String(err?.config?.url || '');
        if (
          status === 401 &&
          !url.includes('/auth/login') &&
          !url.includes('/auth/register')
        ) {
          logout();
        }
        return Promise.reject(err);
      }
    );
    return () => axios.interceptors.response.eject(interceptorId);
  }, [logout]);

  // Sync token value with Axios defaults and localStorage
  useEffect(() => {
    if (token) {
      axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
      localStorage.setItem('token', token);
      fetchUserProfile();
    } else {
      delete axios.defaults.headers.common['Authorization'];
      localStorage.removeItem('token');
      setUser(null);
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const fetchUserProfile = async (retryCount = 0) => {
    setLoading(true);
    try {
      const response = await axios.get<User>('/api/v1/auth/me', { timeout: 8000 });
      setUser(response.data);
      setError(null);
    } catch (err: any) {
      const status = err?.response?.status;
      if (status === 401) {
        logout();
      } else if ((!err?.response || status === 502 || status === 503 || status === 504) && retryCount < 1) {
        // Retry once on transient network/restart error without logging user out
        await new Promise((r) => setTimeout(r, 800));
        return fetchUserProfile(retryCount + 1);
      } else {
        setError(
          err?.response?.data?.detail ||
            'Backend API is temporarily unreachable. Please retry in a moment.',
        );
      }
    } finally {
      setLoading(false);
    }
  };

  const login = async (username: string, password: string) => {
    setLoading(true);
    setError(null);
    try {
      clearUserScopedStorage();
      const params = new URLSearchParams();
      params.append('username', username.trim().toLowerCase());
      params.append('password', password);

      const response = await axios.post<{ access_token: string }>('/api/v1/auth/login', params, {
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
        },
      });

      setToken(response.data.access_token);
    } catch (err: any) {
      const detailMsg = err.response?.data?.detail || 'Login failed. Please verify credentials.';
      setError(detailMsg);
      setLoading(false);
      throw err;
    }
  };

  const register = async (email: string, password: string, workspaceName?: string) => {
    setLoading(true);
    setError(null);
    try {
      clearUserScopedStorage();
      await axios.post('/api/v1/auth/register', {
        email: email.trim().toLowerCase(),
        password,
        workspace_name: workspaceName?.trim() || null,
      });
      await login(email, password);
    } catch (err: any) {
      const detail = err.response?.data?.detail;
      const detailMsg = Array.isArray(detail)
        ? detail.map((d: any) => d?.msg).filter(Boolean).join(' ')
        : detail || 'Registration failed. Try again.';
      setError(detailMsg);
      setLoading(false);
      throw err;
    }
  };

  const clearError = () => setError(null);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        loading,
        error,
        login,
        register,
        logout,
        clearError,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used inside an AuthProvider');
  }
  return context;
};
