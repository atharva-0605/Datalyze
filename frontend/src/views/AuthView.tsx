import React, { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { ArrowLeft, ArrowRight, Building2, Eye, EyeOff, Lock, Mail } from 'lucide-react';
import { AlertBanner, BrandLogo, Button, Card } from '../components/ui';

interface AuthViewProps {
  initialMode?: 'login' | 'register';
}

export const AuthView: React.FC<AuthViewProps> = ({ initialMode = 'login' }) => {
  const { login, register, error, clearError } = useAuth();
  const navigate = useNavigate();

  const [isLogin, setIsLogin] = useState(initialMode === 'login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [workspaceName, setWorkspaceName] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    setIsLogin(initialMode === 'login');
    setValidationError(null);
    clearError();
  }, [initialMode]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError(null);
    clearError();

    if (!email.trim() || !password) {
      setValidationError('Please enter both your email address and password.');
      return;
    }

    if (password.length < 8) {
      setValidationError('Password must contain at least 8 characters.');
      return;
    }

    setIsSubmitting(true);
    try {
      if (isLogin) {
        await login(email.trim(), password);
        navigate('/dashboard');
      } else {
        await register(email.trim(), password, workspaceName.trim() || undefined);
        navigate('/guide');
      }
    } catch {
      // API errors are managed by AuthContext
    } finally {
      setIsSubmitting(false);
    }
  };

  const switchMode = (loginMode: boolean) => {
    setIsLogin(loginMode);
    setValidationError(null);
    clearError();
    navigate(loginMode ? '/login' : '/register', { replace: true });
  };

  return (
    <div className="min-h-screen animated-mesh-bg flex flex-col">
      <div className="max-w-6xl w-full mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
        <Link to="/" aria-label="Back to Datalyze AI home">
          <BrandLogo />
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#64748B] hover:text-[#0F172A] transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to Home</span>
        </Link>
      </div>

      <div className="flex-1 flex items-center justify-center px-4 py-8">
        <Card className="w-full max-w-md p-6 sm:p-8 space-y-6 shadow-card-hover">
          <div className="text-center space-y-1.5">
            <h1 className="text-2xl font-bold text-[#0F172A] tracking-tight">
              {isLogin ? 'Welcome back' : 'Create your workspace'}
            </h1>
            <p className="text-xs text-[#64748B]">
              {isLogin
                ? 'Sign in to access your isolated analytics workspace.'
                : 'Register an account to automatically provision a private workspace as Owner.'}
            </p>
          </div>

          <div
            className="grid grid-cols-2 p-1 bg-[#F1F5F9] rounded-lg border border-[#E2E8F0]"
            role="tablist"
            aria-label="Authentication mode"
          >
            <button
              type="button"
              role="tab"
              aria-selected={isLogin}
              onClick={() => switchMode(true)}
              className={`py-2 text-xs font-semibold rounded-md transition-all ${
                isLogin
                  ? 'bg-white text-[#059669] shadow-sm'
                  : 'text-[#64748B] hover:text-[#0F172A]'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={!isLogin}
              onClick={() => switchMode(false)}
              className={`py-2 text-xs font-semibold rounded-md transition-all ${
                !isLogin
                  ? 'bg-white text-[#059669] shadow-sm'
                  : 'text-[#64748B] hover:text-[#0F172A]'
              }`}
            >
              Create Account
            </button>
          </div>

          {(validationError || error) && (
            <AlertBanner tone="error" message={validationError || error || ''} />
          )}

          <form className="space-y-4" onSubmit={handleSubmit} noValidate>
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#334155] block" htmlFor="auth-email">
                Email Address
              </label>
              <div className="relative">
                <Mail className="h-4 w-4 text-[#94A3B8] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  id="auth-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                  autoComplete="email"
                  className="w-full pl-9 pr-3 py-2.5 bg-white border border-[#CBD5E1] rounded-lg text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#059669] focus:ring-2 focus:ring-[#059669]/20 transition-all"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#334155] block" htmlFor="auth-password">
                Password
              </label>
              <div className="relative">
                <Lock className="h-4 w-4 text-[#94A3B8] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  id="auth-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                  autoComplete={isLogin ? 'current-password' : 'new-password'}
                  className="w-full pl-9 pr-10 py-2.5 bg-white border border-[#CBD5E1] rounded-lg text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#059669] focus:ring-2 focus:ring-[#059669]/20 transition-all"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[#64748B] hover:text-[#0F172A] rounded"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {!isLogin && (
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#334155] block" htmlFor="auth-workspace">
                  Workspace Name <span className="font-normal text-[#94A3B8]">(optional)</span>
                </label>
                <div className="relative">
                  <Building2 className="h-4 w-4 text-[#94A3B8] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    id="auth-workspace"
                    type="text"
                    value={workspaceName}
                    onChange={(e) => setWorkspaceName(e.target.value)}
                    placeholder="My Analytics Workspace"
                    className="w-full pl-9 pr-3 py-2.5 bg-white border border-[#CBD5E1] rounded-lg text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#059669] focus:ring-2 focus:ring-[#059669]/20 transition-all"
                  />
                </div>
              </div>
            )}

            <Button type="submit" loading={isSubmitting} className="w-full py-2.5">
              <span>{isLogin ? 'Sign In' : 'Create Account'}</span>
              {!isSubmitting && <ArrowRight className="h-4 w-4" />}
            </Button>
          </form>

          <p className="text-center text-xs text-[#64748B] pt-1">
            {isLogin ? "Don't have an account? " : 'Already have an account? '}
            <button
              type="button"
              onClick={() => switchMode(!isLogin)}
              className="font-semibold text-[#059669] hover:text-[#047857] hover:underline"
            >
              {isLogin ? 'Create one' : 'Sign in'}
            </button>
          </p>
        </Card>
      </div>
    </div>
  );
};

export default AuthView;
