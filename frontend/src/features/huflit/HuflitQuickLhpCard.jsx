import { useEffect, useMemo, useState } from 'react';
import { ClipboardPaste, Play, Plus, X, Zap } from 'lucide-react';
import { startHuflitLhpJobs } from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input, Select } from '@/components/ui/input';

let nextPairId = 1;
function makePair(theoryId = '', practiceId = '', studyType = 'NKH') {
  return { id: nextPairId++, theoryId, practiceId, studyType };
}

/**
 * Tách danh sách mã LHP dán nhanh thành các cặp { theoryId, practiceId }:
 * - Nếu 1 dòng có 2 mã (vd: "262123038406, 262123038454"): mã 1 = Lý thuyết, mã 2 = Thực hành.
 * - Nếu dán nhiều mã mỗi dòng 1 mã (vd 8 mã cho 4 môn): tự ghép 2 mã liên tiếp/cùng mã môn (10 ký tự đầu) thành 1 cặp LT + TH.
 */
function parseBulkLhp(raw, defaultStudyType) {
  const lines = (raw || '')
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);

  const pairs = [];
  const looseTokens = [];

  for (const line of lines) {
    const parts = line
      .split(/[,\s;+/|]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    if (parts.length === 2) {
      pairs.push(makePair(parts[0], parts[1], defaultStudyType));
    } else if (parts.length > 2) {
      looseTokens.push(...parts);
    } else if (parts.length === 1) {
      looseTokens.push(parts[0]);
    }
  }

  // Ghép các mã lẻ theo cùng mã môn (10 ký tự đầu): mã trước = LT, mã sau = TH
  const byCourse = new Map();
  for (const code of looseTokens) {
    const courseKey = code.length > 10 ? code.slice(0, 10) : code;
    const existing = byCourse.get(courseKey);
    if (existing && !existing.practiceId && existing.theoryId !== code) {
      existing.practiceId = code;
    } else {
      const p = makePair(code, '', defaultStudyType);
      pairs.push(p);
      byCourse.set(courseKey, p);
    }
  }

  return pairs;
}

export function HuflitQuickLhpCard({ school = 'huflit', portal, tokenValid, onStarted }) {
  const defaultStudyType = portal?.active_study_type || (school === 'vhu' ? 'KH' : 'NKH');

  const studyTypes = useMemo(() => {
    const raw = portal?.study_types;
    if (Array.isArray(raw) && raw.length > 0) {
      return raw.map((st) => ({
        value: st.LoaiHinh,
        label: `${st.LoaiHinh} - ${st.TenChucNang}`,
      }));
    }
    return [
      { value: 'NKH', label: 'NKH - Ngoài kế hoạch' },
      { value: 'KH', label: 'KH - Đúng kế hoạch' },
    ];
  }, [portal?.study_types]);

  const [pairs, setPairs] = useState(() => [makePair('', '', defaultStudyType)]);
  const [intervalSec, setIntervalSec] = useState(3.0);
  const [dryRun, setDryRun] = useState(false);
  const [showBulk, setShowBulk] = useState(false);
  const [bulkText, setBulkText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Cập nhật loại hình mặc định cho các dòng chưa nhập khi portal vừa tải xong
  useEffect(() => {
    if (!portal?.active_study_type) return;
    setPairs((prev) =>
      prev.map((p) =>
        !p.theoryId && !p.practiceId ? { ...p, studyType: portal.active_study_type } : p
      )
    );
  }, [portal?.active_study_type]);

  function updatePair(id, patch) {
    setPairs((prev) => prev.map((p) => (p.id === id ? { ...p, ...patch } : p)));
  }

  function addPair() {
    const lastSt = pairs[pairs.length - 1]?.studyType || defaultStudyType;
    setPairs((prev) => [...prev, makePair('', '', lastSt)]);
  }

  function removePair(id) {
    setPairs((prev) => (prev.length > 1 ? prev.filter((p) => p.id !== id) : prev));
  }

  function handleApplyBulk() {
    const parsed = parseBulkLhp(bulkText, defaultStudyType);
    if (parsed.length === 0) {
      setError('Chưa nhận diện được mã LHP nào trong ô dán nhanh.');
      return;
    }
    setError('');
    setNotice(`Đã tách ${parsed.length} môn từ danh sách mã LHP. Kiểm tra lại Lý thuyết → Thực hành rồi bấm Bắt đầu canh.`);
    setPairs(parsed);
    setBulkText('');
    setShowBulk(false);
  }

  const validPairs = pairs
    .map((p) => ({
      theory_id: p.theoryId.trim().toUpperCase(),
      practice_id: p.practiceId.trim().toUpperCase(),
      study_type: p.studyType || defaultStudyType,
    }))
    .filter((p) => p.theory_id);

  async function handleStartAll(e) {
    e.preventDefault();
    if (validPairs.length === 0) {
      setError('Vui lòng nhập ít nhất 1 Mã LHP Lý thuyết.');
      return;
    }
    setError('');
    setNotice('');
    setSubmitting(true);
    try {
      const data = await startHuflitLhpJobs({
        school,
        pairs: validPairs,
        interval: Math.max(2.0, Number(intervalSec) || 3.0),
        dry_run: dryRun,
        study_type: defaultStudyType,
      });
      if (!data.ok) {
        setError(data.error || 'Không thể khởi chạy canh nhanh theo Mã LHP.');
      } else {
        const count = Array.isArray(data.jobs) ? data.jobs.length : validPairs.length;
        setNotice(`Đã khởi chạy song song ${count} luồng canh LHP! Theo dõi trạng thái ở mục 2 và Nhật ký bên dưới.`);
        onStarted?.();
      }
    } catch {
      setError('Lỗi kết nối server cục bộ.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="border-blue-200/80 bg-gradient-to-b from-blue-50/30 to-card">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0 pb-3">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Zap className="h-4 w-4 text-primary" />
            <span>Đăng ký nhanh theo Mã LHP (Lý thuyết + Thực hành)</span>
            <Badge variant="info">{school.toUpperCase()}</Badge>
          </CardTitle>
          <CardDescription className="mt-1">
            Nhập trực tiếp nhiều môn cùng lúc (Lý thuyết trước, Thực hành sau — bỏ trống ô Thực hành nếu môn không có TH). Tool tự canh đủ slot cả cặp rồi gửi đăng ký song song.
          </CardDescription>
        </div>

        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setShowBulk((v) => !v)}
          >
            <ClipboardPaste className="h-3.5 w-3.5" />
            Dán nhanh nhiều mã
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={addPair}>
            <Plus className="h-3.5 w-3.5" />
            Thêm môn
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {showBulk && (
          <div className="space-y-2 rounded-xl border border-border bg-secondary/50 p-3">
            <div className="text-xs font-semibold text-foreground">
              Dán nhiều mã LHP (mỗi dòng 1 cặp <code>LT, TH</code> hoặc dán liền 8 mã cho 4 môn — tự ghép cặp theo cùng mã môn):
            </div>
            <textarea
              value={bulkText}
              onChange={(e) => setBulkText(e.target.value)}
              rows={4}
              placeholder={'Ví dụ:\n262123038406, 262123038454\n262125007408, 262125007401\n262101046202'}
              className="w-full rounded-lg border border-input bg-card px-3 py-2 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring"
            />
            <div className="flex items-center justify-end gap-2">
              <Button type="button" variant="ghost" size="sm" onClick={() => setShowBulk(false)}>
                Hủy
              </Button>
              <Button type="button" size="sm" onClick={handleApplyBulk}>
                Tách vào danh sách
              </Button>
            </div>
          </div>
        )}

        <form onSubmit={handleStartAll} className="space-y-2.5">
          <div className="space-y-2">
            {pairs.map((p, idx) => (
              <div key={p.id} className="flex flex-wrap items-center gap-2">
                <span className="w-6 text-center text-xs font-semibold text-muted-foreground">
                  #{idx + 1}
                </span>
                <Input
                  value={p.theoryId}
                  onChange={(e) => updatePair(p.id, { theoryId: e.target.value })}
                  placeholder={school === 'vhu' ? 'Mã LHP Lý thuyết (vd: 262MMC40701)' : 'Mã LHP Lý thuyết (vd: 262123038406)'}
                  className="min-w-[210px] flex-1 font-mono"
                />
                <Input
                  value={p.practiceId}
                  onChange={(e) => updatePair(p.id, { practiceId: e.target.value })}
                  placeholder="Mã LHP Thực hành (bỏ trống nếu không có)"
                  className="min-w-[210px] flex-1 font-mono"
                />
                <Select
                  value={p.studyType}
                  onChange={(e) => updatePair(p.id, { studyType: e.target.value })}
                  className="w-44"
                >
                  {studyTypes.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </Select>
                {pairs.length > 1 && (
                  <Button
                    type="button"
                    variant="destructive"
                    size="icon"
                    onClick={() => removePair(p.id)}
                    title="Xóa môn này"
                  >
                    <X className="h-4 w-4" />
                  </Button>
                )}
              </div>
            ))}
          </div>

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
              {error}
            </div>
          )}
          {notice && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-700">
              {notice}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card/80 px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
              <label className="flex items-center gap-2">
                <span>Kiểm tra mỗi</span>
                <Input
                  type="number"
                  min={2}
                  step={0.5}
                  value={intervalSec}
                  onChange={(e) => setIntervalSec(e.target.value)}
                  className="h-8 w-20 text-center"
                />
                <span>giây</span>
              </label>

              <label className="flex cursor-pointer items-center gap-1.5 select-none">
                <input
                  type="checkbox"
                  checked={dryRun}
                  onChange={(e) => setDryRun(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                <span>Chạy thử (Dry-run, không gửi ĐK thật)</span>
              </label>
            </div>

            <Button
              type="submit"
              disabled={!tokenValid || submitting || validPairs.length === 0}
              className="min-w-[200px]"
            >
              <Play className="h-4 w-4" />
              {submitting
                ? 'Đang khởi chạy...'
                : `Bắt đầu canh tất cả (${validPairs.length} môn)`}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
