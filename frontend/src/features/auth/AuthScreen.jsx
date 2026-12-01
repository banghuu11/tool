import { useState } from 'react';
import { ArrowLeft, KeyRound, LogIn, UserPlus } from 'lucide-react';
import { toolLogin, toolRegister } from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

export function AuthScreen({ onAuthenticated, onBackHome }) {
  const [mode, setMode] = useState('login');
  const [identifier, setIdentifier] = useState('');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await toolLogin({ identifier, password })
          : await toolRegister({ email, username, password, full_name: fullName });
      if (!res.ok) {
        setError(res.error || 'Đăng nhập thất bại.');
      } else {
        onAuthenticated(res.data);
      }
    } catch {
      setError('Không kết nối được server cục bộ hoặc Central Backend.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-[75vh] max-w-md items-center justify-center px-4">
      <Card className="w-full shadow-lg">
        <CardHeader className="space-y-1 text-center">
          <div className="mx-auto mb-2 flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
            <KeyRound className="h-6 w-6" />
          </div>
          <CardTitle className="text-xl">Course Auto-Register</CardTitle>
          <CardDescription>
            {mode === 'login'
              ? 'Đăng nhập tài khoản tool (dùng email cá nhân bất kỳ, không cần tài khoản trường)'
              : 'Tạo tài khoản mới bằng email cá nhân bất kỳ để mua gói & kích hoạt Key'}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-2 gap-2">
            <Button
              type="button"
              variant={mode === 'login' ? 'default' : 'outline'}
              onClick={() => {
                setMode('login');
                setError('');
              }}
            >
              <LogIn className="h-4 w-4" />
              Đăng nhập
            </Button>
            <Button
              type="button"
              variant={mode === 'register' ? 'default' : 'outline'}
              onClick={() => {
                setMode('register');
                setError('');
              }}
            >
              <UserPlus className="h-4 w-4" />
              Đăng ký
            </Button>
          </div>

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3">
            {mode === 'login' ? (
              <div className="space-y-1">
                <label className="text-xs font-medium text-muted-foreground">Email hoặc Username</label>
                <Input
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="admin hoặc email@example.com"
                  required
                  autoFocus
                />
              </div>
            ) : (
              <>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-muted-foreground">Email (bất kỳ, không cần email trường)</label>
                  <Input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="tenban@gmail.com"
                    required
                    autoFocus
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-muted-foreground">Tên đăng nhập</label>
                  <Input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="user123"
                    required
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-muted-foreground">Họ và tên</label>
                  <Input
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Nguyễn Văn A"
                  />
                </div>
              </>
            )}

            <div className="space-y-1">
              <label className="text-xs font-medium text-muted-foreground">Mật khẩu</label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                required
              />
            </div>

            <Button type="submit" disabled={loading} className="w-full">
              {loading
                ? 'Đang xử lý...'
                : mode === 'login'
                  ? 'Đăng nhập'
                  : 'Đăng ký tài khoản'}
            </Button>
          </form>

          {onBackHome && (
            <Button type="button" variant="ghost" className="w-full text-xs" onClick={onBackHome}>
              <ArrowLeft className="h-3.5 w-3.5" />
              Quay lại trang chủ
            </Button>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
