import { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeft,
  Check,
  CreditCard,
  History,
  KeyRound,
  LayoutDashboard,
  Package,
  Plus,
  RefreshCw,
  RotateCcw,
  Tag,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import {
  adminApproveOrder,
  adminBatchCreateKeys,
  adminCancelOrder,
  adminCreateCoupon,
  adminCreateKey,
  adminCreateOrder,
  adminCreatePlan,
  adminCreateUser,
  adminDeleteCoupon,
  adminDeleteKey,
  adminDeleteOrder,
  adminDeletePlan,
  adminDeleteUser,
  adminExtendKey,
  adminGetAuditLogs,
  adminGetStats,
  adminListCoupons,
  adminListKeys,
  adminListOrders,
  adminListPlans,
  adminListUsers,
  adminResetKeyHwid,
  adminUpdateCoupon,
  adminUpdateKey,
  adminUpdatePlan,
  adminUpdateUser,
} from '@/lib/api';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input, Select } from '@/components/ui/input';
import { Dialog } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const TABS = [
  { id: 'overview', label: 'Tổng quan', icon: LayoutDashboard },
  { id: 'users', label: 'Users', icon: Users },
  { id: 'plans', label: 'Gói dịch vụ', icon: Package },
  { id: 'keys', label: 'License Keys', icon: KeyRound },
  { id: 'coupons', label: 'Mã giảm giá', icon: Tag },
  { id: 'orders', label: 'Thanh toán', icon: CreditCard },
  { id: 'logs', label: 'Nhật ký', icon: History },
];

const fmtVnd = (n) => `${Number(n || 0).toLocaleString('vi-VN')}đ`;
const fmtDate = (d) => (d ? new Date(d).toLocaleString('vi-VN') : '—');

export function AdminPage({ onBackTool }) {
  const [tab, setTab] = useState('overview');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [stats, setStats] = useState(null);
  const [users, setUsers] = useState([]);
  const [plans, setPlans] = useState([]);
  const [keys, setKeys] = useState([]);
  const [coupons, setCoupons] = useState([]);
  const [orders, setOrders] = useState([]);
  const [logs, setLogs] = useState([]);
  const [search, setSearch] = useState('');

  // Modal state
  const [modal, setModal] = useState(null);
  const [form, setForm] = useState({});

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      if (tab === 'overview') {
        const res = await adminGetStats();
        if (res.ok) setStats(res.data);
        else setError(res.error);
      } else if (tab === 'users') {
        const res = await adminListUsers({ q: search, page_size: 100 });
        if (res.ok) setUsers(res.data.items || []);
        else setError(res.error);
      } else if (tab === 'plans') {
        const res = await adminListPlans();
        if (res.ok) setPlans(res.data || []);
        else setError(res.error);
      } else if (tab === 'keys') {
        const [kRes, pRes, uRes] = await Promise.all([
          adminListKeys({ q: search, page_size: 100 }),
          adminListPlans(),
          adminListUsers({ page_size: 100 }),
        ]);
        if (kRes.ok) setKeys(kRes.data.items || []);
        if (pRes.ok) setPlans(pRes.data || []);
        if (uRes.ok) setUsers(uRes.data.items || []);
      } else if (tab === 'coupons') {
        const res = await adminListCoupons({ q: search, page_size: 100 });
        if (res.ok) setCoupons(res.data.items || []);
        else setError(res.error);
      } else if (tab === 'orders') {
        const [oRes, pRes, uRes] = await Promise.all([
          adminListOrders({ q: search, page_size: 100 }),
          adminListPlans(),
          adminListUsers({ page_size: 100 }),
        ]);
        if (oRes.ok) setOrders(oRes.data.items || []);
        if (pRes.ok) setPlans(pRes.data || []);
        if (uRes.ok) setUsers(uRes.data.items || []);
      } else if (tab === 'logs') {
        const res = await adminGetAuditLogs({ page_size: 100 });
        if (res.ok) setLogs(res.data.items || []);
        else setError(res.error);
      }
    } finally {
      setLoading(false);
    }
  }, [tab, search]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  function openModal(type, initial = {}) {
    setError('');
    setForm(initial);
    setModal(type);
  }

  async function handleModalSubmit(e) {
    e.preventDefault();
    setError('');
    setNotice('');
    let res;
    if (modal === 'user-create') {
      res = await adminCreateUser(form);
    } else if (modal === 'user-edit') {
      const payload = { ...form };
      if (!payload.password) delete payload.password;
      res = await adminUpdateUser(form.id, payload);
    } else if (modal === 'plan-create') {
      res = await adminCreatePlan({
        ...form,
        duration_days: Number(form.duration_days),
        price_vnd: Number(form.price_vnd),
        max_devices: Number(form.max_devices || 1),
        allowed_schools: String(form.allowed_schools || 'vhu,huflit').split(',').map((s) => s.trim()).filter(Boolean),
      });
    } else if (modal === 'plan-edit') {
      res = await adminUpdatePlan(form.id, {
        name: form.name,
        description: form.description,
        duration_days: Number(form.duration_days),
        price_vnd: Number(form.price_vnd),
        max_devices: Number(form.max_devices || 1),
        allowed_schools: String(form.allowed_schools || 'vhu,huflit').split(',').map((s) => s.trim()).filter(Boolean),
        is_active: Boolean(form.is_active),
      });
    } else if (modal === 'key-create') {
      const qty = Number(form.quantity || 1);
      const body = {
        plan_id: form.plan_id || null,
        user_id: form.user_id || null,
        duration_days: Number(form.duration_days || 30),
        max_devices: Number(form.max_devices || 1),
        prefix: form.prefix || 'KEY',
        note: form.note || '',
      };
      res = qty > 1 ? await adminBatchCreateKeys({ ...body, quantity: qty }) : await adminCreateKey(body);
    } else if (modal === 'coupon-create') {
      res = await adminCreateCoupon({
        code: form.code,
        discount_type: form.discount_type || 'percent',
        discount_value: Number(form.discount_value),
        min_order_vnd: Number(form.min_order_vnd || 0),
        max_discount_vnd: form.max_discount_vnd ? Number(form.max_discount_vnd) : null,
        max_uses: form.max_uses ? Number(form.max_uses) : null,
        is_active: form.is_active !== false,
      });
    } else if (modal === 'coupon-edit') {
      res = await adminUpdateCoupon(form.id, {
        discount_type: form.discount_type,
        discount_value: Number(form.discount_value),
        min_order_vnd: Number(form.min_order_vnd || 0),
        max_discount_vnd: form.max_discount_vnd ? Number(form.max_discount_vnd) : null,
        max_uses: form.max_uses ? Number(form.max_uses) : null,
        is_active: Boolean(form.is_active),
      });
    } else if (modal === 'order-create') {
      res = await adminCreateOrder({
        user_id: form.user_id,
        plan_id: form.plan_id,
        coupon_code: form.coupon_code || null,
        payment_method: form.payment_method || 'manual',
        status: form.status || 'paid',
        transaction_ref: form.transaction_ref || '',
        note: form.note || '',
      });
    }

    if (res && !res.ok) {
      setError(res.error || 'Thao tác thất bại.');
      return;
    }
    setModal(null);
    setNotice('Đã lưu thay đổi thành công.');
    loadData();
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3 shadow-sm">
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" onClick={onBackTool}>
            <ArrowLeft className="h-4 w-4" />
            Về Tool
          </Button>
          <div>
            <h1 className="text-lg font-bold text-foreground">Admin Dashboard (PostgreSQL CRUD)</h1>
            <p className="text-xs text-muted-foreground">Quản lý Users, Gói dịch vụ, License Key, Mã giảm giá & Thanh toán</p>
          </div>
        </div>
        <Button variant="outline" size="sm" onClick={loadData} disabled={loading}>
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Làm mới
        </Button>
      </div>

      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <Button
              key={t.id}
              variant={active ? 'default' : 'outline'}
              size="sm"
              onClick={() => {
                setTab(t.id);
                setSearch('');
              }}
            >
              <Icon className="h-4 w-4" />
              {t.label}
            </Button>
          );
        })}
      </div>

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

      {/* TAB: OVERVIEW */}
      {tab === 'overview' && stats && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">Tổng doanh thu</CardTitle></CardHeader>
            <CardContent><div className="text-2xl font-bold text-primary">{fmtVnd(stats.total_revenue_vnd)}</div><div className="text-xs text-muted-foreground">Hôm nay: {fmtVnd(stats.today_revenue_vnd)}</div></CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">Người dùng</CardTitle></CardHeader>
            <CardContent><div className="text-2xl font-bold">{stats.total_users}</div><div className="text-xs text-muted-foreground">Đang hoạt động: {stats.active_users}</div></CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">License Keys</CardTitle></CardHeader>
            <CardContent><div className="text-2xl font-bold">{stats.total_keys}</div><div className="text-xs text-muted-foreground">Active: {stats.active_keys} • Chưa dùng: {stats.unused_keys}</div></CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">Đơn hàng</CardTitle></CardHeader>
            <CardContent><div className="text-2xl font-bold">{stats.total_orders}</div><div className="text-xs text-muted-foreground">Đã thanh toán: {stats.paid_orders} • Chờ duyệt: {stats.pending_orders}</div></CardContent>
          </Card>
        </div>
      )}

      {/* TAB: USERS */}
      {tab === 'users' && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <CardTitle>Quản lý Users ({users.length})</CardTitle>
            <div className="flex items-center gap-2">
              <Input placeholder="Tìm username/email..." value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-52 text-xs" />
              <Button size="sm" onClick={() => openModal('user-create', { role: 'user', is_active: true })}>
                <Plus className="h-4 w-4" /> Thêm User
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Username</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead>Họ tên</TableHead>
                  <TableHead>Quyền</TableHead>
                  <TableHead>Trạng thái</TableHead>
                  <TableHead className="text-right">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {users.map((u) => (
                  <TableRow key={u.id}>
                    <TableCell className="font-semibold">{u.username}</TableCell>
                    <TableCell>{u.email}</TableCell>
                    <TableCell>{u.full_name || '—'}</TableCell>
                    <TableCell><Badge variant={u.role === 'admin' ? 'info' : 'secondary'}>{u.role}</Badge></TableCell>
                    <TableCell><Badge variant={u.is_active ? 'success' : 'destructive'}>{u.is_active ? 'Active' : 'Khóa'}</Badge></TableCell>
                    <TableCell className="text-right space-x-1">
                      <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => openModal('user-edit', { ...u, password: '' })}>Sửa</Button>
                      <Button size="sm" variant="destructive" className="h-7 px-2" onClick={async () => { if (confirm(`Xóa user ${u.username}?`)) { await adminDeleteUser(u.id); loadData(); } }}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* TAB: PLANS */}
      {tab === 'plans' && (
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <CardTitle>Gói dịch vụ ({plans.length})</CardTitle>
            <Button size="sm" onClick={() => openModal('plan-create', { duration_days: 30, price_vnd: 69000, max_devices: 1, allowed_schools: 'vhu,huflit', is_active: true })}>
              <Plus className="h-4 w-4" /> Thêm Gói
            </Button>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Mã</TableHead>
                  <TableHead>Tên gói</TableHead>
                  <TableHead>Giá</TableHead>
                  <TableHead>Số ngày</TableHead>
                  <TableHead>Máy tối đa</TableHead>
                  <TableHead>Trường</TableHead>
                  <TableHead>Trạng thái</TableHead>
                  <TableHead className="text-right">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {plans.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell className="font-mono font-bold">{p.code}</TableCell>
                    <TableCell>{p.name}</TableCell>
                    <TableCell className="font-semibold text-primary">{fmtVnd(p.price_vnd)}</TableCell>
                    <TableCell>{p.duration_days} ngày</TableCell>
                    <TableCell>{p.max_devices}</TableCell>
                    <TableCell>{(p.allowed_schools || []).join(', ').toUpperCase()}</TableCell>
                    <TableCell><Badge variant={p.is_active ? 'success' : 'secondary'}>{p.is_active ? 'Đang bán' : 'Ẩn'}</Badge></TableCell>
                    <TableCell className="text-right space-x-1">
                      <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => openModal('plan-edit', { ...p, allowed_schools: (p.allowed_schools || []).join(',') })}>Sửa</Button>
                      <Button size="sm" variant="destructive" className="h-7 px-2" onClick={async () => { const r = await adminDeletePlan(p.id); if (!r.ok) setError(r.error); else loadData(); }}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* TAB: KEYS */}
      {tab === 'keys' && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <CardTitle>Quản lý License Keys ({keys.length})</CardTitle>
            <div className="flex items-center gap-2">
              <Input placeholder="Tìm mã Key..." value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-52 text-xs" />
              <Button size="sm" onClick={() => openModal('key-create', { quantity: 1, duration_days: 30, max_devices: 1, prefix: 'KEY', plan_id: plans[0]?.id || '' })}>
                <Plus className="h-4 w-4" /> Tạo Key / Hàng loạt
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Key Code</TableHead>
                  <TableHead>Chủ sở hữu</TableHead>
                  <TableHead>Thời hạn</TableHead>
                  <TableHead>Thiết bị</TableHead>
                  <TableHead>Trạng thái</TableHead>
                  <TableHead className="text-right">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {keys.map((k) => (
                  <TableRow key={k.id}>
                    <TableCell className="font-mono font-bold">{k.key_code}</TableCell>
                    <TableCell>{k.username || '—'}</TableCell>
                    <TableCell className="text-xs">
                      <div>{k.duration_days} ngày</div>
                      <div className="text-muted-foreground">Hết hạn: {fmtDate(k.expires_at)}</div>
                    </TableCell>
                    <TableCell>{k.devices?.length || 0}/{k.max_devices}</TableCell>
                    <TableCell>
                      <Badge variant={k.status === 'active' ? 'success' : k.status === 'unused' ? 'info' : 'destructive'}>{k.status}</Badge>
                    </TableCell>
                    <TableCell className="text-right space-x-1">
                      <Button size="sm" variant="outline" className="h-7 text-xs" onClick={async () => { await adminExtendKey(k.id, 30); loadData(); }}>+30d</Button>
                      <Button size="sm" variant="outline" className="h-7 text-xs" title="Reset HWID" onClick={async () => { await adminResetKeyHwid(k.id); loadData(); }}>
                        <RotateCcw className="h-3 w-3" /> HWID
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 text-xs"
                        onClick={async () => {
                          await adminUpdateKey(k.id, { status: k.status === 'revoked' ? 'active' : 'revoked' });
                          loadData();
                        }}
                      >
                        {k.status === 'revoked' ? 'Mở' : 'Thu hồi'}
                      </Button>
                      <Button size="sm" variant="destructive" className="h-7 px-2" onClick={async () => { await adminDeleteKey(k.id); loadData(); }}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* TAB: COUPONS */}
      {tab === 'coupons' && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <CardTitle>Quản lý Mã giảm giá ({coupons.length})</CardTitle>
            <div className="flex items-center gap-2">
              <Input placeholder="Tìm mã..." value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-48 text-xs" />
              <Button size="sm" onClick={() => openModal('coupon-create', { discount_type: 'percent', discount_value: 20, min_order_vnd: 0, is_active: true })}>
                <Plus className="h-4 w-4" /> Thêm Mã giảm giá
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Mã</TableHead>
                  <TableHead>Giảm</TableHead>
                  <TableHead>Đơn tối thiểu</TableHead>
                  <TableHead>Đã dùng</TableHead>
                  <TableHead>Trạng thái</TableHead>
                  <TableHead className="text-right">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {coupons.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell className="font-mono font-bold">{c.code}</TableCell>
                    <TableCell>
                      {c.discount_type === 'percent' ? `${c.discount_value}%` : fmtVnd(c.discount_value)}
                      {c.max_discount_vnd ? ` (tối đa ${fmtVnd(c.max_discount_vnd)})` : ''}
                    </TableCell>
                    <TableCell>{fmtVnd(c.min_order_vnd)}</TableCell>
                    <TableCell>{c.used_count} / {c.max_uses ?? '∞'}</TableCell>
                    <TableCell><Badge variant={c.is_active ? 'success' : 'secondary'}>{c.is_active ? 'Bật' : 'Tắt'}</Badge></TableCell>
                    <TableCell className="text-right space-x-1">
                      <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => openModal('coupon-edit', c)}>Sửa</Button>
                      <Button size="sm" variant="destructive" className="h-7 px-2" onClick={async () => { await adminDeleteCoupon(c.id); loadData(); }}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* TAB: ORDERS */}
      {tab === 'orders' && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <CardTitle>Quản lý Thanh toán / Đơn hàng ({orders.length})</CardTitle>
            <div className="flex items-center gap-2">
              <Input placeholder="Tìm mã đơn DH..." value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-48 text-xs" />
              <Button size="sm" onClick={() => openModal('order-create', { user_id: users[0]?.id || '', plan_id: plans[0]?.id || '', status: 'paid', payment_method: 'manual' })}>
                <Plus className="h-4 w-4" /> Tạo đơn thủ công
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Mã đơn</TableHead>
                  <TableHead>User</TableHead>
                  <TableHead>Gói</TableHead>
                  <TableHead>Thanh toán</TableHead>
                  <TableHead>Key sinh ra</TableHead>
                  <TableHead>Trạng thái</TableHead>
                  <TableHead className="text-right">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {orders.map((o) => (
                  <TableRow key={o.id}>
                    <TableCell className="font-mono font-bold">{o.order_code}</TableCell>
                    <TableCell>{o.username}</TableCell>
                    <TableCell>{o.plan_name}</TableCell>
                    <TableCell className="font-semibold text-primary">
                      {fmtVnd(o.final_amount)}
                      {o.coupon_code && <span className="block text-[11px] text-muted-foreground">Mã: {o.coupon_code}</span>}
                    </TableCell>
                    <TableCell className="font-mono text-xs">{o.license_key_code || '—'}</TableCell>
                    <TableCell>
                      <Badge variant={o.status === 'paid' ? 'success' : o.status === 'pending' ? 'warning' : 'secondary'}>{o.status}</Badge>
                    </TableCell>
                    <TableCell className="text-right space-x-1">
                      {o.status === 'pending' && (
                        <>
                          <Button size="sm" variant="success" className="h-7 text-xs" onClick={async () => { await adminApproveOrder(o.id, { transaction_ref: 'ADMIN-OK' }); loadData(); }}>
                            <Check className="h-3.5 w-3.5" /> Duyệt
                          </Button>
                          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={async () => { await adminCancelOrder(o.id); loadData(); }}>
                            <X className="h-3.5 w-3.5" /> Hủy
                          </Button>
                        </>
                      )}
                      <Button size="sm" variant="destructive" className="h-7 px-2" onClick={async () => { await adminDeleteOrder(o.id); loadData(); }}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* TAB: AUDIT LOGS */}
      {tab === 'logs' && (
        <Card>
          <CardHeader><CardTitle>Nhật ký hệ thống ({logs.length})</CardTitle></CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Thời gian</TableHead>
                  <TableHead>Người thực hiện</TableHead>
                  <TableHead>Hành động</TableHead>
                  <TableHead>Chi tiết</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {logs.map((l) => (
                  <TableRow key={l.id}>
                    <TableCell className="text-xs text-muted-foreground">{fmtDate(l.created_at)}</TableCell>
                    <TableCell className="font-semibold">{l.actor_username}</TableCell>
                    <TableCell><Badge variant="outline">{l.action}</Badge></TableCell>
                    <TableCell className="font-mono text-xs">{JSON.stringify(l.detail)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* MODALS CRUD */}
      <Dialog open={Boolean(modal)} onClose={() => setModal(null)} title="Cập nhật dữ liệu">
        <form onSubmit={handleModalSubmit} className="space-y-3">
          {(modal === 'user-create' || modal === 'user-edit') && (
            <>
              <Input placeholder="Email" type="email" value={form.email || ''} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
              <Input placeholder="Username" value={form.username || ''} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
              <Input placeholder="Họ tên" value={form.full_name || ''} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
              <Input placeholder={modal === 'user-edit' ? 'Mật khẩu mới (để trống nếu không đổi)' : 'Mật khẩu'} type="password" value={form.password || ''} onChange={(e) => setForm({ ...form, password: e.target.value })} required={modal === 'user-create'} />
              <div className="grid grid-cols-2 gap-2">
                <Select value={form.role || 'user'} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                  <option value="user">user</option>
                  <option value="admin">admin</option>
                </Select>
                <Select value={String(form.is_active !== false)} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'true' })}>
                  <option value="true">Hoạt động</option>
                  <option value="false">Khóa</option>
                </Select>
              </div>
            </>
          )}

          {(modal === 'plan-create' || modal === 'plan-edit') && (
            <>
              {modal === 'plan-create' && (
                <Input placeholder="Mã gói (VD: MONTH_ALL)" value={form.code || ''} onChange={(e) => setForm({ ...form, code: e.target.value })} required />
              )}
              <Input placeholder="Tên gói" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
              <div className="grid grid-cols-3 gap-2">
                <Input placeholder="Giá VNĐ" type="number" value={form.price_vnd ?? ''} onChange={(e) => setForm({ ...form, price_vnd: e.target.value })} required />
                <Input placeholder="Số ngày" type="number" value={form.duration_days ?? ''} onChange={(e) => setForm({ ...form, duration_days: e.target.value })} required />
                <Input placeholder="Số máy" type="number" value={form.max_devices ?? 1} onChange={(e) => setForm({ ...form, max_devices: e.target.value })} required />
              </div>
              <Input placeholder="Trường (vhu,huflit)" value={form.allowed_schools || ''} onChange={(e) => setForm({ ...form, allowed_schools: e.target.value })} />
              <Select value={String(form.is_active !== false)} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'true' })}>
                <option value="true">Đang bán</option>
                <option value="false">Ẩn</option>
              </Select>
            </>
          )}

          {modal === 'key-create' && (
            <>
              <Select value={form.plan_id || ''} onChange={(e) => setForm({ ...form, plan_id: e.target.value })}>
                <option value="">-- Không chọn gói (tự nhập ngày/máy) --</option>
                {plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
              <Select value={form.user_id || ''} onChange={(e) => setForm({ ...form, user_id: e.target.value })}>
                <option value="">-- Key trống (chưa gán user) --</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.username} ({u.email})</option>)}
              </Select>
              <div className="grid grid-cols-3 gap-2">
                <Input placeholder="Số lượng" type="number" min={1} max={200} value={form.quantity ?? 1} onChange={(e) => setForm({ ...form, quantity: e.target.value })} />
                <Input placeholder="Prefix" value={form.prefix || 'KEY'} onChange={(e) => setForm({ ...form, prefix: e.target.value })} />
                <Input placeholder="Số ngày" type="number" value={form.duration_days ?? 30} onChange={(e) => setForm({ ...form, duration_days: e.target.value })} />
              </div>
              <Input placeholder="Ghi chú" value={form.note || ''} onChange={(e) => setForm({ ...form, note: e.target.value })} />
            </>
          )}

          {(modal === 'coupon-create' || modal === 'coupon-edit') && (
            <>
              {modal === 'coupon-create' && (
                <Input placeholder="Mã giảm giá (VD: SALE50)" value={form.code || ''} onChange={(e) => setForm({ ...form, code: e.target.value })} required />
              )}
              <div className="grid grid-cols-2 gap-2">
                <Select value={form.discount_type || 'percent'} onChange={(e) => setForm({ ...form, discount_type: e.target.value })}>
                  <option value="percent">Giảm theo %</option>
                  <option value="fixed">Giảm tiền mặt (VNĐ)</option>
                </Select>
                <Input placeholder="Giá trị giảm" type="number" value={form.discount_value ?? ''} onChange={(e) => setForm({ ...form, discount_value: e.target.value })} required />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <Input placeholder="Đơn tối thiểu" type="number" value={form.min_order_vnd ?? 0} onChange={(e) => setForm({ ...form, min_order_vnd: e.target.value })} />
                <Input placeholder="Giảm tối đa" type="number" value={form.max_discount_vnd ?? ''} onChange={(e) => setForm({ ...form, max_discount_vnd: e.target.value })} />
                <Input placeholder="Lượt tối đa" type="number" value={form.max_uses ?? ''} onChange={(e) => setForm({ ...form, max_uses: e.target.value })} />
              </div>
              <Select value={String(form.is_active !== false)} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'true' })}>
                <option value="true">Đang bật</option>
                <option value="false">Tắt</option>
              </Select>
            </>
          )}

          {modal === 'order-create' && (
            <>
              <Select value={form.user_id || ''} onChange={(e) => setForm({ ...form, user_id: e.target.value })} required>
                {users.map((u) => <option key={u.id} value={u.id}>{u.username} ({u.email})</option>)}
              </Select>
              <Select value={form.plan_id || ''} onChange={(e) => setForm({ ...form, plan_id: e.target.value })} required>
                {plans.map((p) => <option key={p.id} value={p.id}>{p.name} - {fmtVnd(p.price_vnd)}</option>)}
              </Select>
              <Input placeholder="Mã giảm giá (nếu có)" value={form.coupon_code || ''} onChange={(e) => setForm({ ...form, coupon_code: e.target.value })} />
              <div className="grid grid-cols-2 gap-2">
                <Select value={form.status || 'paid'} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  <option value="paid">Đã thanh toán (sinh Key ngay)</option>
                  <option value="pending">Chờ duyệt</option>
                </Select>
                <Input placeholder="Mã giao dịch" value={form.transaction_ref || ''} onChange={(e) => setForm({ ...form, transaction_ref: e.target.value })} />
              </div>
            </>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setModal(null)}>Hủy</Button>
            <Button type="submit">Lưu</Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
