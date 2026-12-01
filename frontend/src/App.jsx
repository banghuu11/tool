import { useCallback, useEffect, useState } from 'react';
import { KeyRound, LogIn, LogOut, ShieldCheck } from 'lucide-react';
import { getToolAuthStatus, toolLogout } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { AuthScreen } from '@/features/auth/AuthScreen';
import { LicenseGateScreen } from '@/features/billing/LicenseGateScreen';
import { AdminPage } from '@/features/admin/AdminPage';
import { HomePage } from '@/features/home/HomePage';
import { VhuPage } from '@/features/vhu/VhuPage';
import { HuflitPage } from '@/features/huflit/HuflitPage';

function getPageFromHash() {
  const h = window.location.hash.replace(/^#\/?/, '').toLowerCase();
  if (h === 'vhu' || h === 'huflit' || h === 'admin' || h === 'billing' || h === 'login') return h;
  return 'home';
}

export default function App() {
  const [activePage, setActivePage] = useState(getPageFromHash);
  const [soundOn, setSoundOn] = useState(true);
  const [authState, setAuthState] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);

  const refreshAuth = useCallback(async (force = false) => {
    try {
      const res = await getToolAuthStatus(force);
      if (res.ok) setAuthState(res.data);
    } catch {
      setAuthState({ authenticated: false, user: null, license: { valid: false } });
    } finally {
      setAuthLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshAuth();
  }, [refreshAuth]);

  useEffect(() => {
    const onHashChange = () => setActivePage(getPageFromHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  function navigate(page) {
    setActivePage(page);
    window.location.hash = page === 'home' ? '' : `#/${page}`;
  }

  async function handleLogout() {
    await toolLogout();
    setAuthState({ authenticated: false, user: null, license: { valid: false } });
    navigate('home');
  }

  const handleToggleSound = useCallback(() => setSoundOn((v) => !v), []);

  const authenticated = Boolean(authState?.authenticated);
  const user = authState?.user;
  const isAdmin = user?.role === 'admin';
  const hasValidLicense = Boolean(authState?.license?.valid) || isAdmin;

  return (
    <div className="min-h-screen">
      <header className="border-b border-border bg-card/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => navigate('home')}
              className="font-bold text-foreground hover:text-primary cursor-pointer"
            >
              Course Auto-Register
            </button>
            {authenticated ? (
              <>
                <span className="text-muted-foreground">•</span>
                <span className="font-semibold text-foreground">{user?.username}</span>
                <Badge variant={isAdmin ? 'info' : 'secondary'}>{user?.role}</Badge>
                {authState?.license?.valid ? (
                  <Badge variant="success">Key: {authState.license.key_code}</Badge>
                ) : (
                  <Badge variant="warning">Chưa kích hoạt Key</Badge>
                )}
              </>
            ) : (
              <Badge variant="secondary">Chưa đăng nhập</Badge>
            )}
          </div>

          <div className="flex items-center gap-2">
            {authenticated ? (
              <>
                <Button variant="outline" size="sm" className="h-7 text-xs" onClick={() => navigate('billing')}>
                  <KeyRound className="h-3.5 w-3.5" />
                  Key / Mua gói
                </Button>
                {isAdmin && (
                  <Button variant={activePage === 'admin' ? 'default' : 'outline'} size="sm" className="h-7 text-xs" onClick={() => navigate('admin')}>
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Admin
                  </Button>
                )}
                <Button variant="ghost" size="sm" className="h-7 text-xs" onClick={handleLogout}>
                  <LogOut className="h-3.5 w-3.5" />
                  Đăng xuất
                </Button>
              </>
            ) : (
              <Button variant="default" size="sm" className="h-7 text-xs" onClick={() => navigate('login')}>
                <LogIn className="h-3.5 w-3.5" />
                Đăng nhập / Đăng ký
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-5 pb-12">
        {activePage === 'home' ? (
          <div className="mx-auto max-w-5xl py-3">
            <HomePage onSelectSchool={navigate} />
          </div>
        ) : authLoading ? (
          <div className="flex min-h-[60vh] items-center justify-center text-sm text-muted-foreground">
            Đang kiểm tra phiên đăng nhập &amp; License...
          </div>
        ) : !authenticated || activePage === 'login' ? (
          <AuthScreen
            onAuthenticated={(nextState) => {
              setAuthState(nextState);
              if (activePage === 'login') navigate('home');
            }}
            onBackHome={() => navigate('home')}
          />
        ) : activePage === 'admin' && isAdmin ? (
          <AdminPage onBackTool={() => navigate('home')} />
        ) : activePage === 'billing' ? (
          <LicenseGateScreen
            authState={authState}
            onLicenseActivated={(nextState) => setAuthState(nextState)}
            onContinue={hasValidLicense ? () => navigate('home') : null}
            onBackHome={() => navigate('home')}
          />
        ) : activePage === 'vhu' ? (
          <VhuPage
            soundOn={soundOn}
            onToggleSound={handleToggleSound}
            onBackHome={() => navigate('home')}
            hasValidLicense={hasValidLicense}
            licenseKeyCode={authState?.license?.key_code || (isAdmin ? 'ADMIN' : '')}
            onLicenseActivated={(nextState) => setAuthState(nextState)}
            onOpenBilling={() => navigate('billing')}
          />
        ) : (
          <HuflitPage
            soundOn={soundOn}
            onToggleSound={handleToggleSound}
            onBackHome={() => navigate('home')}
            hasValidLicense={hasValidLicense}
            licenseKeyCode={authState?.license?.key_code || (isAdmin ? 'ADMIN' : '')}
            onLicenseActivated={(nextState) => setAuthState(nextState)}
            onOpenBilling={() => navigate('billing')}
          />
        )}
      </main>
    </div>
  );
}
