import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Check, CheckCircle2, Copy, CreditCard, KeyRound, Laptop, RefreshCw, ShoppingBag, Tag, Trash2 } from 'lucide-react';
import {
  activateLicenseKey,
  createStoreOrder,
  getMyKeys,
  getMyOrders,
  getStorePlans,
  previewCoupon,
  removeMyKeyDevice,
} from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';

function formatVnd(n) {
  return `${Number(n || 0).toLocaleString('vi-VN')}đ`;
}

export function LicenseGateScreen({ authState, onLicenseActivated, onContinue, onBackHome }) {
  const [keyCode, setKeyCode] = useState('');
  const [activating, setActivating] = useState(false);
  const [plans, setPlans] = useState([]);
  const [selectedPlanId, setSelectedPlanId] = useState('');
  const [couponCode, setCouponCode] = useState('');
  const [couponPreview, setCouponPreview] = useState(null);
  const [creatingOrder, setCreatingOrder] = useState(false);
  const [activeOrder, setActiveOrder] = useState(null);
  const [myOrders, setMyOrders] = useState([]);
  const [myKeys, setMyKeys] = useState([]);
  const [copiedKeyId, setCopiedKeyId] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const loadStoreData = useCallback(async () => {
    const [pRes, oRes, kRes] = await Promise.all([getStorePlans(), getMyOrders(), getMyKeys()]);
    if (pRes.ok && Array.isArray(pRes.data)) {
      setPlans(pRes.data);
      if (!selectedPlanId && pRes.data.length > 0) setSelectedPlanId(pRes.data[0].id);
    }
    if (oRes.ok && Array.isArray(oRes.data)) setMyOrders(oRes.data);
    if (kRes.ok && Array.isArray(kRes.data)) setMyKeys(kRes.data);
  }, [selectedPlanId]);

  useEffect(() => {
    loadStoreData();
  }, [loadStoreData]);

  async function handleActivate(e, explicitCode = null) {
    if (e) e.preventDefault();
    const code = (explicitCode || keyCode).trim().toUpperCase();
    if (!code) return;
    setError('');
    setNotice('');
    setActivating(true);
    try {
      const res = await activateLicenseKey(code);
      if (!res.ok) {
        setError(res.error || 'Kích hoạt Key thất bại.');
      } else {
        setNotice('Kích hoạt License Key thành công!');
        onLicenseActivated(res.data);
      }
    } finally {
      setActivating(false);
    }
  }

  async function handlePreviewCoupon() {
    if (!selectedPlanId || !couponCode.trim()) return;
    setError('');
    const res = await previewCoupon(selectedPlanId, couponCode.trim());
    if (res.ok) {
      setCouponPreview(res.data);
    } else {
      setError(res.error || 'Không kiểm tra được mã giảm giá.');
    }
  }

  async function handleBuyPlan() {
    if (!selectedPlanId) return;
    setError('');
    setNotice('');
    setCreatingOrder(true);
    try {
      const res = await createStoreOrder({
        plan_id: selectedPlanId,
        coupon_code: couponCode.trim() || null,
        payment_method: 'vietqr',
      });
      if (!res.ok) {
        setError(res.error || 'Tạo đơn hàng thất bại.');
      } else {
        setActiveOrder(res.data);
        setCouponPreview(null);
        if (res.data.status === 'paid' && res.data.license_key_code) {
          setNotice(`Đơn hàng đã hoàn tất! Key của bạn: ${res.data.license_key_code}`);
        } else {
          setNotice(`Đã tạo đơn ${res.data.order_code}. Vui lòng chuyển khoản theo mã QR bên dưới.`);
        }
        loadStoreData();
      }
    } finally {
      setCreatingOrder(false);
    }
  }

  async function handleCopyKey(k) {
    try {
      await navigator.clipboard.writeText(k.key_code);
      setCopiedKeyId(k.id);
      setTimeout(() => setCopiedKeyId((cur) => (cur === k.id ? null : cur)), 1500);
    } catch {
      // ignore clipboard error
    }
  }

  async function handleRemoveDevice(keyId, dev) {
    if (!confirm(`Gỡ thiết bị "${dev.device_name || dev.hwid_hash.slice(0, 10)}" khỏi Key này?`)) return;
    setError('');
    const res = await removeMyKeyDevice(keyId, dev.id);
    if (!res.ok) {
      setError(res.error || 'Không gỡ được thiết bị.');
    } else {
      setNotice('Đã gỡ thiết bị khỏi Key.');
      loadStoreData();
    }
  }

  const license = authState?.license;

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      {!license?.valid && onBackHome && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs">
          <span className="font-medium text-amber-900">
            Bạn cần kích hoạt License Key (hoặc mua gói) trước khi vào cổng đăng ký môn học.
          </span>
          <Button variant="outline" size="sm" onClick={onBackHome}>
            <ArrowLeft className="h-3.5 w-3.5" />
            Quay lại trang chủ
          </Button>
        </div>
      )}

      {license?.valid && onContinue && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm">
          <div className="flex items-center gap-2 font-medium text-emerald-800">
            <CheckCircle2 className="h-5 w-5" />
            <span>
              Key đang hoạt động: <code>{license.key_code}</code>
              {license.expires_at && ` • Hết hạn: ${new Date(license.expires_at).toLocaleString('vi-VN')}`}
            </span>
          </div>
          <Button size="sm" onClick={onContinue}>
            Vào sử dụng Tool
          </Button>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-medium text-red-700">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm font-medium text-emerald-700">
          {notice}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Cột 1: Kích hoạt Key */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <KeyRound className="h-5 w-5 text-primary" />
              Kích hoạt License Key
            </CardTitle>
            <CardDescription>
              Mã máy (HWID): <code className="rounded bg-secondary px-1.5 py-0.5">{authState?.hwid || '...'}</code>
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleActivate} className="flex gap-2">
              <Input
                value={keyCode}
                onChange={(e) => setKeyCode(e.target.value)}
                placeholder="VD: KEY-ABCD-EFGH-JKLM"
                className="font-mono uppercase"
                required
              />
              <Button type="submit" disabled={activating}>
                {activating ? 'Đang kích hoạt...' : 'Kích hoạt'}
              </Button>
            </form>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs font-semibold text-muted-foreground">
                <span>Key của tài khoản ({myKeys.length})</span>
                <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" onClick={loadStoreData}>
                  <RefreshCw className="h-3 w-3" />
                  Làm mới
                </Button>
              </div>
              {myKeys.length === 0 ? (
                <p className="text-xs text-muted-foreground">Tài khoản chưa có Key nào.</p>
              ) : (
                <div className="space-y-2.5">
                  {myKeys.map((k) => {
                    const isCurrent = license?.key_code === k.key_code && license?.valid;
                    const daysLeft = k.expires_at
                      ? Math.max(0, Math.ceil((new Date(k.expires_at).getTime() - Date.now()) / 86400000))
                      : null;
                    return (
                      <div
                        key={k.id}
                        className={`space-y-2 rounded-xl border p-3 text-xs ${
                          isCurrent ? 'border-emerald-300 bg-emerald-50/40' : 'border-border bg-secondary/30'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono text-sm font-bold text-foreground">{k.key_code}</span>
                            <button
                              type="button"
                              onClick={() => handleCopyKey(k)}
                              title="Copy Key"
                              className="rounded p-1 text-muted-foreground hover:bg-secondary hover:text-foreground cursor-pointer"
                            >
                              {copiedKeyId === k.id ? (
                                <Check className="h-3.5 w-3.5 text-emerald-600" />
                              ) : (
                                <Copy className="h-3.5 w-3.5" />
                              )}
                            </button>
                            {isCurrent && <Badge variant="success">Đang dùng</Badge>}
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Badge variant={k.status === 'active' ? 'success' : k.status === 'unused' ? 'info' : 'destructive'}>
                              {k.status}
                            </Badge>
                            {(k.status === 'unused' || k.status === 'active') && !isCurrent && (
                              <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => handleActivate(null, k.key_code)}>
                                Dùng Key này
                              </Button>
                            )}
                          </div>
                        </div>

                        <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
                          <span>Gói: <strong className="text-foreground">{k.plan_name || `${k.duration_days} ngày`}</strong></span>
                          <span>Trường: <strong className="text-foreground">{(k.allowed_schools || []).join(', ').toUpperCase()}</strong></span>
                          <span>Thiết bị: <strong className="text-foreground">{k.devices?.length || 0}/{k.max_devices}</strong></span>
                          {k.expires_at && (
                            <span>
                              Hết hạn: <strong className="text-foreground">{new Date(k.expires_at).toLocaleDateString('vi-VN')}</strong>
                              {daysLeft !== null && ` (còn ${daysLeft} ngày)`}
                            </span>
                          )}
                        </div>

                        {Array.isArray(k.devices) && k.devices.length > 0 && (
                          <div className="space-y-1 border-t border-border/60 pt-2">
                            <div className="text-[11px] font-semibold text-muted-foreground">Thiết bị đã kích hoạt:</div>
                            {k.devices.map((d) => (
                              <div key={d.id} className="flex items-center justify-between gap-2 rounded-md bg-card px-2 py-1 text-[11px]">
                                <div className="flex items-center gap-1.5 truncate">
                                  <Laptop className="h-3 w-3 shrink-0 text-muted-foreground" />
                                  <span className="truncate font-medium text-foreground">{d.device_name || 'Thiết bị'}</span>
                                  <span className="font-mono text-muted-foreground">({d.hwid_hash.slice(0, 8)}...)</span>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => handleRemoveDevice(k.id, d)}
                                  title="Gỡ thiết bị này khỏi Key"
                                  className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-red-600 hover:bg-red-50 cursor-pointer"
                                >
                                  <Trash2 className="h-3 w-3" />
                                  Gỡ
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Cột 2: Mua gói & Áp mã giảm giá */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShoppingBag className="h-5 w-5 text-primary" />
              Mua gói License mới
            </CardTitle>
            <CardDescription>Chọn gói, nhập mã giảm giá (nếu có) và thanh toán qua VietQR</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              {plans.map((p) => {
                const selected = p.id === selectedPlanId;
                return (
                  <div
                    key={p.id}
                    onClick={() => {
                      setSelectedPlanId(p.id);
                      setCouponPreview(null);
                    }}
                    className={`cursor-pointer rounded-xl border p-3 transition-colors ${
                      selected ? 'border-primary bg-blue-50/60' : 'border-border hover:bg-secondary/40'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-foreground">{p.name}</span>
                      <span className="font-bold text-primary">{formatVnd(p.price_vnd)}</span>
                    </div>
                    <div className="mt-1 text-xs text-muted-foreground">
                      {p.duration_days} ngày • {p.max_devices} thiết bị • Trường: {(p.allowed_schools || []).join(', ').toUpperCase()}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="flex gap-2">
              <Input
                value={couponCode}
                onChange={(e) => {
                  setCouponCode(e.target.value);
                  setCouponPreview(null);
                }}
                placeholder="Mã giảm giá (nếu có)"
                className="uppercase"
              />
              <Button type="button" variant="outline" onClick={handlePreviewCoupon}>
                <Tag className="h-4 w-4" />
                Áp mã
              </Button>
            </div>

            {couponPreview && (
              <div
                className={`rounded-lg border px-3 py-2 text-xs ${
                  couponPreview.valid ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-red-200 bg-red-50 text-red-700'
                }`}
              >
                <div>{couponPreview.message}</div>
                {couponPreview.valid && (
                  <div className="mt-1 font-bold">
                    Thanh toán: {formatVnd(couponPreview.final_amount)} (tiết kiệm {formatVnd(couponPreview.discount_amount)})
                  </div>
                )}
              </div>
            )}

            <Button type="button" className="w-full" disabled={!selectedPlanId || creatingOrder} onClick={handleBuyPlan}>
              <CreditCard className="h-4 w-4" />
              {creatingOrder ? 'Đang tạo đơn...' : 'Tạo đơn thanh toán'}
            </Button>

            {activeOrder && activeOrder.status === 'pending' && (
              <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-3 text-center text-xs">
                <div className="font-bold text-foreground">
                  Đơn {activeOrder.order_code} — {formatVnd(activeOrder.final_amount)}
                </div>
                {activeOrder.qr_url && (
                  <img src={activeOrder.qr_url} alt="VietQR" className="mx-auto my-2 h-48 w-48 rounded-lg border bg-white object-contain" />
                )}
                <div className="text-muted-foreground">
                  Nội dung CK: <strong>{activeOrder.order_code}</strong> • Sau khi thanh toán/được duyệt, bấm Làm mới ở cột trái để nhận Key.
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Lịch sử đơn hàng */}
      {myOrders.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Đơn hàng của bạn</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {myOrders.map((o) => (
              <div key={o.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-xs">
                <div>
                  <strong className="font-mono">{o.order_code}</strong> • {o.plan_name} •{' '}
                  <span className="font-semibold text-primary">{formatVnd(o.final_amount)}</span>
                  {o.coupon_code && <span className="text-muted-foreground"> (Mã: {o.coupon_code})</span>}
                </div>
                <div className="flex items-center gap-2">
                  {o.license_key_code && (
                    <code className="rounded bg-emerald-50 px-2 py-0.5 font-bold text-emerald-700">
                      {o.license_key_code}
                    </code>
                  )}
                  <Badge variant={o.status === 'paid' ? 'success' : o.status === 'pending' ? 'warning' : 'secondary'}>
                    {o.status}
                  </Badge>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
