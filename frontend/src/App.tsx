import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { WorkspaceProvider } from './context/WorkspaceContext';
import { Layout } from './components/Layout';

const LandingView = lazy(() => import('./views/LandingView').then((m) => ({ default: m.LandingView })));
const AuthView = lazy(() => import('./views/AuthView').then((m) => ({ default: m.AuthView })));
const IngestionView = lazy(() => import('./views/IngestionView').then((m) => ({ default: m.IngestionView })));
const DashboardView = lazy(() => import('./views/DashboardView').then((m) => ({ default: m.DashboardView })));
const SettingsView = lazy(() => import('./views/SettingsView').then((m) => ({ default: m.SettingsView })));
const WorkspaceHealthView = lazy(() => import('./views/WorkspaceHealthView').then((m) => ({ default: m.WorkspaceHealthView })));
const InsightsView = lazy(() => import('./views/InsightsView').then((m) => ({ default: m.InsightsView })));
const MarketplaceView = lazy(() => import('./views/MarketplaceView').then((m) => ({ default: m.MarketplaceView })));
const IntegrationsView = lazy(() => import('./views/IntegrationsView').then((m) => ({ default: m.IntegrationsView })));
const UserGuide = lazy(() => import('./views/UserGuide').then((m) => ({ default: m.UserGuide })));

const RouteFallback = () => (
  <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center">
    <div className="animate-spin rounded-full h-7 w-7 border-2 border-t-[#059669] border-[#E2E8F0]" />
  </div>
);

const Protected = ({ children }: { children: React.ReactNode }) => {
  const { token, loading } = useAuth();
  if (loading) return <RouteFallback />;
  if (!token) return <Navigate to="/login" replace />;
  return <Layout>{children}</Layout>;
};

const HomeRoute = () => {
  const { token, loading } = useAuth();
  if (loading) return <RouteFallback />;
  if (token) return <Navigate to="/dashboard" replace />;
  return <LandingView />;
};

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <AuthProvider>
        <WorkspaceProvider>
          <Suspense fallback={<RouteFallback />}>
            <Routes>
              {/* Public Routes */}
              <Route path="/" element={<HomeRoute />} />
              <Route path="/login" element={<AuthView initialMode="login" />} />
              <Route path="/register" element={<AuthView initialMode="register" />} />

              {/* Protected Workspace Routes */}
              <Route path="/guide" element={<Protected><UserGuide /></Protected>} />
              <Route path="/academy" element={<Navigate to="/guide" replace />} />
              <Route path="/dashboard" element={<Protected><DashboardView /></Protected>} />
              <Route path="/ingestion" element={<Protected><IngestionView /></Protected>} />
              <Route path="/settings" element={<Protected><SettingsView /></Protected>} />
              <Route path="/health" element={<Protected><WorkspaceHealthView /></Protected>} />
              <Route path="/insights" element={<Protected><InsightsView /></Protected>} />
              <Route path="/marketplace" element={<Protected><MarketplaceView /></Protected>} />
              <Route path="/integrations" element={<Protected><IntegrationsView /></Protected>} />

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </WorkspaceProvider>
      </AuthProvider>
    </BrowserRouter>
  );
};

export default App;
