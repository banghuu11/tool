import { Fragment, useMemo, useState } from 'react';
import { BookOpen, ChevronDown, ChevronRight, CornerDownRight, ListPlus, Plus, Search, X } from 'lucide-react';
import { getAllowRegistClasses, lookupCourse } from '@/lib/api';
import { cn } from '@/lib/utils';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input, Select } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

let nextRowId = 1;
function makeRow(code = '', studyType = 'KH') {
  return { id: nextRowId++, code, studyType };
}

function parseCourseCodes(raw) {
  return (raw || '')
    .split(/[,\s;]+/)
    .map((s) => s.trim().toUpperCase())
    .filter(Boolean);
}

function renderScheduleText(raw) {
  const parts = String(raw || '').split(/<br\s*\/?>/i);
  return parts.map((part, idx) => (
    <span key={idx}>
      {idx > 0 && <br />}
      {part}
    </span>
  ));
}

export function CourseLookupCard({ school, portal, onAddToQueue }) {
  const studyTypes = useMemo(() => {
    const raw = portal?.study_types;
    if (Array.isArray(raw) && raw.length > 0) {
      return raw.map((st) => ({
        value: st.LoaiHinh,
        label: `${st.LoaiHinh} - ${st.TenChucNang}`,
      }));
    }
    return [{ value: portal?.active_study_type || 'KH', label: portal?.active_study_type || 'KH' }];
  }, [portal?.study_types, portal?.active_study_type]);

  const [rows, setRows] = useState(() => [makeRow('', 'KH')]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [results, setResults] = useState([]);
  const [activeCourseId, setActiveCourseId] = useState('');
  const [selectedByCourse, setSelectedByCourse] = useState({});
  const [practiceByCourse, setPracticeByCourse] = useState({});
  const [showAllowList, setShowAllowList] = useState(false);
  const [allowList, setAllowList] = useState(null);
  const [allowLoading, setAllowLoading] = useState(false);

  const displayedAllowList = allowList ?? (portal?.allow_regist || []);

  async function handleToggleAllowList() {
    const next = !showAllowList;
    setShowAllowList(next);
    if (next && displayedAllowList.length === 0) {
      setAllowLoading(true);
      try {
        const st = rows[0]?.studyType || portal?.active_study_type || 'KH';
        const res = await getAllowRegistClasses(school, {
          study_type: st,
          program_id: portal?.program_id,
          year_study: portal?.quota?.YearStudy,
          term_id: portal?.quota?.TermID,
        });
        if (res.ok) setAllowList(res.data?.rows || []);
      } finally {
        setAllowLoading(false);
      }
    }
  }

  function pickAllowedCourse(code) {
    if (!code) return;
    setRows((prev) => {
      if (prev.some((r) => r.code.trim().toUpperCase() === code.toUpperCase())) return prev;
      const emptyIdx = prev.findIndex((r) => !r.code.trim());
      if (emptyIdx >= 0) {
        return prev.map((r, i) => (i === emptyIdx ? { ...r, code } : r));
      }
      return [...prev, makeRow(code, prev[prev.length - 1]?.studyType || 'KH')];
    });
  }

  function addRow() {
    setRows((prev) => [...prev, makeRow('', prev[prev.length - 1]?.studyType || 'KH')]);
  }

  function removeRow(id) {
    setRows((prev) => (prev.length > 1 ? prev.filter((r) => r.id !== id) : prev));
  }

  function updateRow(id, patch) {
    setRows((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  }

  async function handleLookup(e) {
    e.preventDefault();
    const pairs = [];
    const seen = new Set();
    for (const row of rows) {
      for (const code of parseCourseCodes(row.code)) {
        const key = `${code}::${row.studyType}`;
        if (!seen.has(key)) {
          seen.add(key);
          pairs.push({ code, studyType: row.studyType });
        }
      }
    }

    if (pairs.length === 0) {
      setError('Vui lòng nhập ít nhất 1 mã môn.');
      return;
    }

    setError('');
    setNotice('');
    setLoading(true);
    try {
      const settled = [];
      for (let i = 0; i < pairs.length; i++) {
        const { code, studyType } = pairs[i];
        if (i > 0) {
          await new Promise((r) => setTimeout(r, 350));
        }
        try {
          const data = await lookupCourse(school, { course_id: code, study_type: studyType });
          if (!data.ok) {
            settled.push({ ok: false, code, error: data.error || `Không tìm thấy môn ${code}.` });
          } else {
            settled.push({ ok: true, code, data: data.data });
          }
        } catch {
          settled.push({ ok: false, code, error: `Lỗi kết nối khi tìm môn ${code}.` });
        }
      }

      const found = [];
      const errs = [];
      for (const item of settled) {
        if (item.ok) found.push(item.data);
        else errs.push(`${item.code}: ${item.error}`);
      }

      if (errs.length > 0) setError(errs.join(' | '));

      if (found.length > 0) {
        const prevIds = new Set(results.map((r) => r.course_id));
        const newest = found.find((r) => !prevIds.has(r.course_id));
        setResults(found);
        setActiveCourseId((cur) => {
          if (newest) return newest.course_id;
          if (found.some((r) => r.course_id === cur)) return cur;
          return found[0].course_id;
        });
        setSelectedByCourse((prev) => {
          const next = {};
          for (const r of found) {
            const validIds = new Set(r.classes.map((c) => c.CurriculumID));
            // Mặc định không chọn sẵn lớp nào cho môn mới
            next[r.course_id] = (prev[r.course_id] || []).filter((cid) => validIds.has(cid));
          }
          return next;
        });
        setPracticeByCourse((prev) => {
          const next = {};
          for (const r of found) {
            const prevMap = prev[r.course_id] || {};
            const courseMap = {};
            for (const c of r.classes) {
              const childIds = new Set((c.children || []).map((ch) => ch.CurriculumID));
              if (childIds.size > 0 && Array.isArray(prevMap[c.CurriculumID])) {
                const kept = prevMap[c.CurriculumID].filter((id) => childIds.has(id));
                if (kept.length > 0) courseMap[c.CurriculumID] = kept;
              }
            }
            next[r.course_id] = courseMap;
          }
          return next;
        });
      } else {
        setResults([]);
        setActiveCourseId('');
        setSelectedByCourse({});
        setPracticeByCourse({});
      }
    } finally {
      setLoading(false);
    }
  }

  function toggleClass(courseId, cls) {
    const classId = cls.CurriculumID;
    const children = Array.isArray(cls.children) ? cls.children : [];
    const curSelected = selectedByCourse[courseId] || [];
    const isRemoving = curSelected.includes(classId);

    setError('');
    setSelectedByCourse((prev) => {
      const cur = prev[courseId] || [];
      const next = cur.includes(classId) ? cur.filter((x) => x !== classId) : [...cur, classId];
      return { ...prev, [courseId]: next };
    });

    if (children.length > 0) {
      setPracticeByCourse((prev) => {
        const courseMap = { ...(prev[courseId] || {}) };
        if (isRemoving) {
          delete courseMap[classId];
        } else if (children.length === 1 && !(courseMap[classId]?.length > 0)) {
          // Tự chọn luôn nếu lớp Lý thuyết chỉ có duy nhất 1 nhóm Thực hành
          courseMap[classId] = [children[0].CurriculumID];
        }
        return { ...prev, [courseId]: courseMap };
      });
    }
  }

  function togglePracticeClass(courseId, theoryId, practiceId) {
    setError('');
    setPracticeByCourse((prev) => {
      const courseMap = { ...(prev[courseId] || {}) };
      const cur = courseMap[theoryId] || [];
      const next = cur.includes(practiceId)
        ? cur.filter((x) => x !== practiceId)
        : [...cur, practiceId];
      if (next.length > 0) {
        courseMap[theoryId] = next;
      } else {
        delete courseMap[theoryId];
      }
      return { ...prev, [courseId]: courseMap };
    });
  }

  function toggleAllForCourse(course) {
    const allIds = course.classes.map((c) => c.CurriculumID);
    const cur = selectedByCourse[course.course_id] || [];
    const selectingAll = cur.length !== allIds.length;
    setError('');
    setSelectedByCourse((prev) => ({
      ...prev,
      [course.course_id]: selectingAll ? allIds : [],
    }));
    setPracticeByCourse((prev) => {
      if (!selectingAll) {
        return { ...prev, [course.course_id]: {} };
      }
      const courseMap = { ...(prev[course.course_id] || {}) };
      for (const c of course.classes) {
        if (Array.isArray(c.children) && c.children.length === 1 && !(courseMap[c.CurriculumID]?.length > 0)) {
          courseMap[c.CurriculumID] = [c.children[0].CurriculumID];
        }
      }
      return { ...prev, [course.course_id]: courseMap };
    });
  }

  function removeCourseResult(courseId) {
    setResults((prev) => {
      const next = prev.filter((r) => r.course_id !== courseId);
      if (activeCourseId === courseId) setActiveCourseId(next[0]?.course_id || '');
      return next;
    });
    setSelectedByCourse((prev) => {
      const next = { ...prev };
      delete next[courseId];
      return next;
    });
    setPracticeByCourse((prev) => {
      const next = { ...prev };
      delete next[courseId];
      return next;
    });
  }

  const activeCourse = results.find((r) => r.course_id === activeCourseId) || results[0] || null;
  const selectedCourses = results
    .map((r) => {
      const classIds = selectedByCourse[r.course_id] || [];
      const hasAnyChildren = r.classes.some((c) => Array.isArray(c.children) && c.children.length > 0);
      const coursePracticeMap = practiceByCourse[r.course_id] || {};
      const classMap = new Map(r.classes.map((c) => [c.CurriculumID, c]));

      let pairs;
      if (school === 'huflit' || hasAnyChildren) {
        pairs = [];
        for (const cid of classIds) {
          const cls = classMap.get(cid);
          const children = Array.isArray(cls?.children) ? cls.children : [];
          if (children.length > 0) {
            const pickedTh = coursePracticeMap[cid] || [];
            for (const thId of pickedTh) {
              pairs.push({ theory_id: cid, practice_id: thId });
            }
          } else {
            pairs.push({ theory_id: cid, practice_id: '' });
          }
        }
      }

      return {
        course_id: r.course_id,
        study_type: r.study_type,
        class_ids: classIds,
        ...(pairs ? { pairs } : {}),
      };
    })
    .filter((r) => r.class_ids.length > 0);

  const totalSelectedClasses = selectedCourses.reduce((sum, r) => sum + r.class_ids.length, 0);

  function handleStageToQueue() {
    if (selectedCourses.length === 0) return;
    // Kiểm tra nếu có lớp Lý thuyết kèm Thực hành nhưng chưa chọn nhóm Thực hành nào
    const missingPractice = [];
    for (const r of results) {
      const selectedIds = selectedByCourse[r.course_id] || [];
      const practiceMap = practiceByCourse[r.course_id] || {};
      for (const c of r.classes) {
        if (
          selectedIds.includes(c.CurriculumID) &&
          Array.isArray(c.children) &&
          c.children.length > 0 &&
          !(practiceMap[c.CurriculumID]?.length > 0)
        ) {
          missingPractice.push(c.ScheduleStudyUnitAlias || c.CurriculumID);
        }
      }
    }
    if (missingPractice.length > 0) {
      setError(
        `Lớp Lý thuyết ${missingPractice.join(', ')} có nhóm Thực hành đi kèm — vui lòng tick chọn ít nhất 1 nhóm Thực hành trong danh sách xổ xuống.`
      );
      return;
    }

    setError('');
    onAddToQueue(selectedCourses);
    setNotice(
      `Đã đưa ${selectedCourses.length} môn (${totalSelectedClasses} lớp) vào hàng chờ bên dưới. Bấm "Bắt đầu canh" ở Mục 2 khi sẵn sàng.`
    );
  }

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0 pb-3">
        <CardTitle>1. Tìm môn & Chọn lớp muốn canh</CardTitle>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={handleToggleAllowList}>
            <BookOpen className="h-3.5 w-3.5" />
            Môn được phép ĐK ({displayedAllowList.length})
          </Button>
          <Button variant="outline" size="sm" onClick={addRow}>
            <Plus className="h-3.5 w-3.5" />
            Thêm môn
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {showAllowList && (
          <div className="rounded-xl border border-border bg-secondary/50 p-3">
            <div className="mb-2 flex items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-foreground">
                Chọn nhanh môn được phép đăng ký từ cổng trường (bấm để điền mã môn):
              </span>
              <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" onClick={() => setShowAllowList(false)}>
                Đóng
              </Button>
            </div>
            {allowLoading ? (
              <div className="text-xs text-muted-foreground">Đang tải danh sách môn...</div>
            ) : displayedAllowList.length === 0 ? (
              <div className="text-xs text-muted-foreground">
                Chưa có danh sách môn được phép đăng ký (kiểm tra đăng nhập hoặc đợt đăng ký).
              </div>
            ) : (
              <div className="flex max-h-36 flex-wrap gap-1.5 overflow-y-auto">
                {displayedAllowList.map((m, i) => {
                  const code = m.CurriculumID || m.StudyUnitID || m.MaMonHoc || '';
                  const name = m.CurriculumName || m.StudyUnitName || m.TenMonHoc || '';
                  if (!code) return null;
                  return (
                    <button
                      key={`${code}-${i}`}
                      type="button"
                      onClick={() => pickAllowedCourse(code)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-2.5 py-1 text-xs transition-colors hover:border-primary hover:bg-blue-50 cursor-pointer"
                      title={name}
                    >
                      <strong className="text-primary">{code}</strong>
                      {name && <span className="max-w-[180px] truncate text-muted-foreground">{name}</span>}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}

        <form onSubmit={handleLookup} className="space-y-2">
          {rows.map((row, idx) => (
            <div key={row.id} className="flex flex-wrap items-center gap-2">
              <Input
                value={row.code}
                onChange={(e) => updateRow(row.id, { code: e.target.value })}
                placeholder={`Nhập mã môn ${rows.length > 1 ? `#${idx + 1}` : ''}`}
                className="min-w-[200px] flex-1"
              />
              <Select
                value={row.studyType}
                onChange={(e) => updateRow(row.id, { studyType: e.target.value })}
              >
                {studyTypes.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
              {idx === rows.length - 1 && (
                <Button type="button" variant="outline" size="icon" onClick={addRow} title="Thêm môn khác">
                  <Plus className="h-4 w-4" />
                </Button>
              )}
              {rows.length > 1 && (
                <Button
                  type="button"
                  variant="destructive"
                  size="icon"
                  onClick={() => removeRow(row.id)}
                  title="Xoá dòng này"
                >
                  <X className="h-4 w-4" />
                </Button>
              )}
              {idx === rows.length - 1 && (
                <Button type="submit" disabled={loading} className="min-w-[116px]">
                  <Search className="h-4 w-4" />
                  {loading ? 'Đang tải...' : 'Tìm lớp'}
                </Button>
              )}
            </div>
          ))}
        </form>

        <div className="flex h-[390px] flex-col">
          {error && (
            <div className="mb-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
              {error}
            </div>
          )}
          {notice && (
            <div className="mb-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-700">
              {notice}
            </div>
          )}

          {results.length === 0 ? (
            <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-border bg-secondary/40 p-6 text-center text-sm text-muted-foreground">
              {loading
                ? 'Đang tải danh sách lớp học phần...'
                : 'Nhập mã môn (bấm dấu + để thêm nhiều môn) rồi bấm "Tìm lớp" để xem danh sách lớp.'}
            </div>
          ) : (
            <>
              <div className="mb-2.5 flex flex-wrap gap-2">
                {results.map((course) => {
                  const selCount = (selectedByCourse[course.course_id] || []).length;
                  const isActive = activeCourse?.course_id === course.course_id;
                  return (
                    <button
                      key={course.course_id}
                      type="button"
                      onClick={() => setActiveCourseId(course.course_id)}
                      className={cn(
                        'inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer',
                        isActive
                          ? 'border-primary bg-primary text-primary-foreground'
                          : 'border-border bg-secondary text-foreground hover:bg-slate-200/80'
                      )}
                    >
                      <span>{course.course_id}</span>
                      <span
                        className={cn(
                          'rounded-full px-1.5 py-0.5 text-[11px] font-bold',
                          isActive ? 'bg-white/20 text-white' : 'bg-slate-900/10 text-foreground'
                        )}
                      >
                        {selCount}/{course.classes.length}
                      </span>
                    </button>
                  );
                })}
              </div>

              {activeCourse && (() => {
                const selected = selectedByCourse[activeCourse.course_id] || [];
                const allSelected =
                  selected.length === activeCourse.classes.length && activeCourse.classes.length > 0;
                return (
                  <>
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs text-muted-foreground">
                        Môn <strong className="text-foreground">{activeCourse.course_id}</strong> ({activeCourse.study_type} •{' '}
                        {activeCourse.classes.length} lớp) • Đã chọn{' '}
                        <strong className="text-primary">{selected.length}</strong> lớp
                      </span>
                      <div className="flex items-center gap-1.5">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => toggleAllForCourse(activeCourse)}
                        >
                          {allSelected ? 'Bỏ chọn tất cả' : 'Chọn tất cả'}
                        </Button>
                        {results.length > 1 && (
                          <Button
                            variant="destructive"
                            size="sm"
                            onClick={() => removeCourseResult(activeCourse.course_id)}
                            title="Ẩn môn này khỏi danh sách"
                          >
                            <X className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                    </div>

                    <div
                      className={cn(
                        'min-h-0 flex-1 overflow-auto rounded-lg border border-border transition-opacity',
                        loading && 'opacity-60'
                      )}
                    >
                      <Table className="border-0">
                        <TableHeader>
                          <TableRow className="hover:bg-secondary">
                            <TableHead className="w-10" />
                            <TableHead>Mã lớp</TableHead>
                            <TableHead>Lịch học</TableHead>
                            <TableHead>Giảng viên</TableHead>
                            <TableHead className="w-20 text-center">Trống</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {activeCourse.classes.map((c) => {
                            const empty = Number(c.NumberRegistOfEmpty || 0);
                            const checked = selected.includes(c.CurriculumID);
                            const children = Array.isArray(c.children) ? c.children : [];
                            const hasChildren = children.length > 0;
                            const pickedPractices =
                              (practiceByCourse[activeCourse.course_id] || {})[c.CurriculumID] || [];
                            return (
                              <Fragment key={c.CurriculumID}>
                                <TableRow
                                  onClick={() => toggleClass(activeCourse.course_id, c)}
                                  className={cn('cursor-pointer', checked && 'bg-blue-50/60 hover:bg-blue-50')}
                                >
                                  <TableCell>
                                    <div className="flex items-center gap-1">
                                      <input
                                        type="checkbox"
                                        checked={checked}
                                        onChange={() => {}}
                                        className="h-4 w-4 rounded border-input accent-primary"
                                      />
                                      {hasChildren &&
                                        (checked ? (
                                          <ChevronDown className="h-3.5 w-3.5 text-primary" />
                                        ) : (
                                          <ChevronRight className="h-3.5 w-3.5 text-muted-foreground" />
                                        ))}
                                    </div>
                                  </TableCell>
                                  <TableCell>
                                    <div className="flex flex-wrap items-center gap-1.5 font-semibold text-foreground">
                                      <span>{c.ScheduleStudyUnitAlias || c.CurriculumID}</span>
                                      {hasChildren && (
                                        <Badge
                                          variant={
                                            !checked
                                              ? 'secondary'
                                              : pickedPractices.length > 0
                                                ? 'info'
                                                : 'warning'
                                          }
                                          className="text-[10px] font-semibold"
                                        >
                                          {checked
                                            ? pickedPractices.length > 0
                                              ? `Đã chọn ${pickedPractices.length}/${children.length} TH`
                                              : `Chọn nhóm TH (${children.length})`
                                            : `${children.length} nhóm TH`}
                                        </Badge>
                                      )}
                                    </div>
                                    <div className="text-[11px] text-muted-foreground">
                                      Sĩ số: {c.NumberOfStudents}
                                    </div>
                                  </TableCell>
                                  <TableCell className="text-xs leading-relaxed text-slate-700">
                                    {renderScheduleText(c.Schedules)}
                                  </TableCell>
                                  <TableCell className="text-xs text-slate-700">
                                    {(c.ProfessorName || '').trim()}
                                  </TableCell>
                                  <TableCell className="text-center">
                                    <Badge variant={empty > 0 ? 'success' : 'secondary'}>{empty}</Badge>
                                  </TableCell>
                                </TableRow>

                                {checked && hasChildren && (
                                  <TableRow className="bg-slate-50/90 hover:bg-slate-50/90">
                                    <TableCell colSpan={5} className="p-0">
                                      <div className="border-l-2 border-primary/70 bg-blue-50/25 py-2 pl-6 pr-3">
                                        <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold text-primary">
                                          <CornerDownRight className="h-3.5 w-3.5" />
                                          <span>
                                            Chọn nhóm Thực hành đi kèm lớp Lý thuyết{' '}
                                            {c.ScheduleStudyUnitAlias || c.CurriculumID}:
                                          </span>
                                        </div>
                                        <div className="overflow-hidden rounded-md border border-blue-200/80 bg-card">
                                          <table className="w-full text-left text-xs">
                                            <tbody>
                                              {children.map((th) => {
                                                const thEmpty = Number(th.NumberRegistOfEmpty || 0);
                                                const thChecked = pickedPractices.includes(th.CurriculumID);
                                                return (
                                                  <tr
                                                    key={`${c.CurriculumID}::${th.CurriculumID}`}
                                                    onClick={(ev) => {
                                                      ev.stopPropagation();
                                                      togglePracticeClass(
                                                        activeCourse.course_id,
                                                        c.CurriculumID,
                                                        th.CurriculumID
                                                      );
                                                    }}
                                                    className={cn(
                                                      'cursor-pointer border-b border-border/60 last:border-b-0 transition-colors hover:bg-blue-50/60',
                                                      thChecked && 'bg-blue-50/80'
                                                    )}
                                                  >
                                                    <td className="w-9 px-2.5 py-2">
                                                      <input
                                                        type="checkbox"
                                                        checked={thChecked}
                                                        onChange={() => {}}
                                                        className="h-3.5 w-3.5 rounded border-input accent-primary"
                                                      />
                                                    </td>
                                                    <td className="w-40 px-2 py-2">
                                                      <div className="flex items-center gap-1.5 font-semibold text-foreground">
                                                        <Badge variant="outline" className="px-1 py-0 text-[10px]">
                                                          TH
                                                        </Badge>
                                                        <span>{th.ScheduleStudyUnitAlias || th.CurriculumID}</span>
                                                      </div>
                                                      <div className="text-[11px] text-muted-foreground">
                                                        Sĩ số: {th.NumberOfStudents}
                                                      </div>
                                                    </td>
                                                    <td className="px-2 py-2 leading-relaxed text-slate-700">
                                                      {renderScheduleText(th.Schedules)}
                                                    </td>
                                                    <td className="w-36 px-2 py-2 text-slate-700">
                                                      {(th.ProfessorName || '').trim()}
                                                    </td>
                                                    <td className="w-16 px-2 py-2 text-center">
                                                      <Badge variant={thEmpty > 0 ? 'success' : 'secondary'}>
                                                        {thEmpty}
                                                      </Badge>
                                                    </td>
                                                  </tr>
                                                );
                                              })}
                                            </tbody>
                                          </table>
                                        </div>
                                      </div>
                                    </TableCell>
                                  </TableRow>
                                )}
                              </Fragment>
                            );
                          })}
                        </TableBody>
                      </Table>
                    </div>
                  </>
                );
              })()}

              <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                <span className="text-xs text-muted-foreground">
                  Bước 1: Chọn lớp rồi đưa vào hàng chờ. Bước 2: Bấm <strong>Bắt đầu canh</strong> ở mục bên dưới.
                </span>
                <Button
                  variant="default"
                  disabled={totalSelectedClasses === 0}
                  onClick={handleStageToQueue}
                >
                  <ListPlus className="h-4 w-4" />
                  Đưa vào hàng chờ ({selectedCourses.length} môn • {totalSelectedClasses} lớp)
                </Button>
              </div>
            </>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
