import { useState } from 'react';
import { CheckCircle2, KeyRound, ShoppingBag } from 'lucide-react';
import { activateLicenseKey } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

export function LicenseKeyField({
  hasValidLicense,
  licenseKeyCode,
  value,
  onChange,
  onActivated,
  onOpenBilling,
}) {
  const [activating, setActivating] = useState(false);
  const [err, setErr] = useState('');
  const [okMsg, setOkMsg] = useState('');

  if (hasValidLicense) {
    return (
      <div className="mb-3 flex items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
        <div className="flex items-center gap-1.5 font-medium">
          <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          <span>
            License Key đang hoạt động: <code className="font-bold">{licenseKeyCode || 'ACTIVE'}</code>
          </span>
        </div>
      </div>
    );
  }

  async function handleActivateClick() {
    const clean = (value || '').trim().toUpperCase();
    if (!clean) {
      setErr('Vui lòng nhập mã License Key.');
      return;
    }
    setErr('');
    setOkMsg('');
    setActivating(true);
    try {
      const res = await activateLicenseKey(clean);
      if (!res.ok) {
        setErr(res.error || 'Kích hoạt Key thất bại.');
      } else {
        setOkMsg('Kích hoạt Key thành công!');
        onActivated?.(res.data);
      }
    } catch {
      setErr('Không kết nối được server cục bộ.');
    } finally {
      setActivating(false);
    }
  }

  return (
    <div className="mb-4 space-y-2 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 font-bold text-amber-900">
          <KeyRound className="h-3.5 w-3.5" />
          Nhập License Key (chưa kích hoạt)
        </span>
        {onOpenBilling && (
          <button
            type="button"
            onClick={onOpenBilling}
            className="inline-flex items-center gap-1 font-semibold text-primary hover:underline cursor-pointer"
          >
            <ShoppingBag className="h-3 w-3" />
            Mua gói
          </button>
        )}
      </div>

      <div className="flex gap-2">
        <Input
          type="text"
          value={value}
          onChange={(e) => {
            onChange(e.target.value);
            setErr('');
          }}
          placeholder="KEY-XXXX-XXXX-XXXX"
          className="h-8 bg-white font-mono uppercase"
        />
        <Button
          type="button"
          size="sm"
          className="h-8 shrink-0"
          disabled={activating}
          onClick={handleActivateClick}
        >
          {activating ? 'Đang kích hoạt...' : 'Kích hoạt'}
        </Button>
      </div>

      {err && <div className="font-medium text-red-700">{err}</div>}
      {okMsg && <div className="font-medium text-emerald-700">{okMsg}</div>}
    </div>
  );
}
