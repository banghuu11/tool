import { useRef, useState } from 'react';
import { ArrowLeftRight, BookCheck, Loader2, RefreshCw, Trash2 } from 'lucide-react';
import { cancelHuflitRegisteredClass, changeHuflitRegisteredGroup, lookupCourse } from '@/lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { cn } from '@/lib/utils';

export function HuflitRegisteredCoursesCard({ school = 'huflit', portal, loading, onRefresh, tokenValid }) {
  const registered = portal?.registered || [];
  const quota = portal?.quota;
  const programs = portal?.programs || [];
  const defaultStudyType = portal?.active_study_type || (school === 'vhu' ? 'KH' : 'NKH');

  const [cancelingId, setCancelingId] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [changeTarget, setChangeTarget] = useState(null);
  const [studyType, setStudyType] = useState(defaultStudyType);
  const [groupsLoading, setGroupsLoading] = useState(false);
  const [groupsError, setGroupsError] = useState('');
  const [groupClasses, setGroupClasses] = useState([]);
  const [selectedTheoryId, setSelectedTheoryId] = useState('');
  const [selectedPracticeId, setSelectedPracticeId] = useState('');
  const [changing, setChanging] = useState(false);
  const fetchSeqRef = useRef(0);

  // HUFLIT trả 2 dòng (Lý thuyết + Thực hành) cho cùng 1 học phần; chỉ tính tín chỉ & số học phần trên dòng cha (Lý thuyết)
  const parentRows = registered.filter((r) => !r.ParentScheduleStudyUnitID);
  const courseCount = parentRows.length || registered.length;
  const totalCredits = (parentRows.length ? parentRows : registered).reduce(
    (sum, r) => sum + Number(r.Credits || 0),
    0
  );

  async function handleCancel(row) {
    const id = row.ScheduleStudyUnitID || row.ScheduleStudyUnitAlias || '';
    const label = `${row.CurriculumName || ''} (${id})`;
    if (!window.confirm(`Xác nhận hủy đăng ký môn ${label}?\n(Nếu có nhóm Thực hành đi kèm sẽ tự hủy theo.)`)) {
      return;
    }
    setError('');
    setNotice('');
    setCancelingId(id);
    try {
      const res = await cancelHuflitRegisteredClass({
        school,
        row,
        turn_id: quota?.IdDot,
        program_id: portal?.program_id,
      });
      if (!res.ok) {
        setError(res.error || 'Hủy học phần thất bại.');
      } else {
        setNotice(res.message || `Đã hủy ${label}`);
        await onRefresh?.();
      }
    } catch {
      setError('Lỗi kết nối server cục bộ khi hủy môn.');
    } finally {
      setCancelingId('');
    }
  }

  async function loadGroupsForCourse(row, nextType) {
    const seq = ++fetchSeqRef.current;
    const rawCode = row.StudyUnitID || row.CurriculumID || row.ScheduleStudyUnitID || '';
    setGroupsLoading(true);
    setGroupsError('');
    setGroupClasses([]);
    setSelectedTheoryId('');
    setSelectedPracticeId('');
    try {
      const res = await lookupCourse(school, { course_id: rawCode, study_type: nextType });
      if (seq !== fetchSeqRef.current) return;
      if (!res.ok) {
        setGroupsError(res.error || 'Không tải được danh sách nhóm.');
        return;
      }
      const list = res.data?.classes || [];
      setGroupClasses(list);
      if (list.length > 0) {
        const currentLtId = (row.ScheduleStudyUnitID || row.ScheduleStudyUnitAlias || '').toUpperCase();
        const currentThRow = registered.find(
          (r) =>
            (r.ParentScheduleStudyUnitID || '').toUpperCase() === currentLtId &&
            (r.ScheduleStudyUnitID || r.ScheduleStudyUnitAlias)
        );
        const currentThId = (
          currentThRow?.ScheduleStudyUnitID ||
          currentThRow?.ScheduleStudyUnitAlias ||
          ''
        ).toUpperCase();
        const matchedLt =
          list.find((lt) => (lt.CurriculumID || '').toUpperCase() === currentLtId) || list[0];
        const children = matchedLt.children || [];
        const matchedTh =
          children.find((th) => (th.CurriculumID || '').toUpperCase() === currentThId) ||
          children[0];
        setSelectedTheoryId(matchedLt.CurriculumID || '');
        setSelectedPracticeId(matchedTh?.CurriculumID || '');
      }
    } catch {
      if (seq === fetchSeqRef.current) {
        setGroupsError('Lỗi kết nối server cục bộ khi tải danh sách nhóm.');
      }
    } finally {
      if (seq === fetchSeqRef.current) {
        setGroupsLoading(false);
      }
    }
  }

  function openChangeModal(row) {
    setError('');
    setNotice('');
    setChangeTarget(row);
    const initialType = defaultStudyType;
    setStudyType(initialType);
    loadGroupsForCourse(row, initialType);
  }

  function closeChangeModal() {
    if (changing) return;
    fetchSeqRef.current += 1;
    setChangeTarget(null);
  }

  async function handleConfirmChange() {
    if (!changeTarget || !selectedTheoryId) return;
    setChanging(true);
    setGroupsError('');
    try {
      const res = await changeHuflitRegisteredGroup({
        school,
        row: changeTarget,
        target_theory_id: selectedTheoryId,
        target_practice_id: selectedPracticeId,
        study_type: studyType,
        turn_id: quota?.IdDot,
        program_id: portal?.program_id,
      });
      if (!res.ok) {
        setGroupsError(res.error || 'Chuyển nhóm thất bại.');
        return;
      }
      setNotice(
        res.message ||
          `Đã chuyển nhóm ${changeTarget.CurriculumName || ''} sang ${selectedTheoryId}${selectedPracticeId ? ` + ${selectedPracticeId}` : ''}`
      );
      setChangeTarget(null);
      await onRefresh?.();
    } catch {
      setGroupsError('Lỗi kết nối server cục bộ khi chuyển nhóm.');
    } finally {
      setChanging(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0 pb-3">
        <div>
          <CardTitle className="flex items-center gap-2">
            <BookCheck className="h-4 w-4 text-primary" />
            <span>
              Các môn đã đăng ký ({courseCount} học phần{registered.length !== courseCount ? ` / ${registered.length} lớp` : ''})
            </span>
          </CardTitle>
          <CardDescription className="mt-1 flex flex-wrap items-center gap-2">
            <span>
              Tổng tín chỉ: <strong className="text-foreground">{totalCredits}</strong>
            </span>
            {quota && (
              <>
                <span>•</span>
                <span>
                  Hạn mức: {quota.MainTermMinCredits ?? 0}–{quota.MainTermMaxCredits ?? '?'} TC
                </span>
                {quota.YearStudy && quota.TermID && (
                  <>
                    <span>•</span>
                    <span>
                      {quota.YearStudy} ({quota.TermID})
                    </span>
                  </>
                )}
              </>
            )}
            {programs.length > 0 && (
              <>
                <span>•</span>
                <span>{programs[0].StudyProgramName || programs[0].StudyProgramID}</span>
              </>
            )}
          </CardDescription>
        </div>

        <div className="flex items-center gap-2">
          {quota && (
            <Badge variant={quota.RegistAble ? 'success' : 'warning'}>
              {quota.RegistAble ? 'Đang mở đăng ký' : quota.RegistAbleDescr || 'Chưa mở đăng ký'}
            </Badge>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={!tokenValid || loading}
            onClick={() => onRefresh()}
          >
            <RefreshCw className={cn('h-3.5 w-3.5', loading && 'animate-spin')} />
            {loading ? 'Đang tải...' : 'Tải lại'}
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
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

        {!tokenValid ? (
          <div className="rounded-xl border border-dashed border-border bg-secondary/40 p-5 text-center text-sm text-muted-foreground">
            Đăng nhập để tải danh sách các môn đã đăng ký từ cổng HUFLIT.
          </div>
        ) : registered.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-secondary/40 p-5 text-center text-sm text-muted-foreground">
            {loading
              ? 'Đang đồng bộ dữ liệu từ cổng HUFLIT...'
              : portal?.errors?.registered
                ? `Không tải được danh sách: ${portal.errors.registered}`
                : 'Chưa có môn học nào được đăng ký trong đợt này.'}
          </div>
        ) : (
          <div className="max-h-80 overflow-auto rounded-lg border border-border">
            <Table className="border-0">
              <TableHeader>
                <TableRow className="hover:bg-secondary">
                  <TableHead className="w-24">Loại</TableHead>
                  <TableHead>Mã LHP</TableHead>
                  <TableHead>Tên môn học</TableHead>
                  <TableHead className="w-14 text-center">TC</TableHead>
                  <TableHead>Lịch học</TableHead>
                  <TableHead>Giảng viên</TableHead>
                  <TableHead className="w-28 text-center">Trạng thái</TableHead>
                  <TableHead className="w-24 text-center">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {registered.map((row) => {
                  const id = row.ScheduleStudyUnitID || row.ScheduleStudyUnitAlias;
                  const isPractice = Boolean(row.ParentScheduleStudyUnitID) || row.StudyUnitTypeID === 2;
                  const canDelete = Boolean(row.IsDelete) && !row.ParentScheduleStudyUnitID;
                  return (
                    <TableRow key={id} className={cn(isPractice && 'bg-slate-50/70')}>
                      <TableCell className="text-xs font-medium">
                        <Badge variant={isPractice ? 'secondary' : 'info'}>
                          {row.StudyUnitTypeName || (isPractice ? 'Thực hành' : 'Lý thuyết')}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <div className="font-mono text-xs font-semibold text-foreground">{id}</div>
                        <div className="text-[11px] text-muted-foreground">{row.CurriculumID}</div>
                      </TableCell>
                      <TableCell>
                        <div className="font-medium text-foreground">{row.CurriculumName}</div>
                      </TableCell>
                      <TableCell className="text-center font-semibold">
                        {isPractice ? '—' : Number(row.Credits || 0)}
                      </TableCell>
                      <TableCell className="text-xs leading-relaxed text-slate-700">
                        {(row.Schedules || '').replace(/<br\s*\/?>/gi, ' · ')}
                      </TableCell>
                      <TableCell className="text-xs text-slate-700">
                        {(row.ProfessorName || '').trim()}
                      </TableCell>
                      <TableCell className="text-center">
                        {row.TrungLich ? (
                          <Badge variant="destructive">Trùng lịch</Badge>
                        ) : (
                          <Badge variant="success">Đã đăng ký</Badge>
                        )}
                      </TableCell>
                      <TableCell className="text-center">
                        {canDelete ? (
                          <div className="flex items-center justify-center gap-1.5">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 px-2 text-xs"
                              disabled={cancelingId === id}
                              onClick={() => openChangeModal(row)}
                            >
                              <ArrowLeftRight className="h-3 w-3" />
                              C.Nhóm
                            </Button>
                            <Button
                              type="button"
                              variant="destructive"
                              size="sm"
                              className="h-7 px-2 text-xs"
                              disabled={cancelingId === id}
                              onClick={() => handleCancel(row)}
                            >
                              <Trash2 className="h-3 w-3" />
                              {cancelingId === id ? 'Đang hủy...' : 'Hủy'}
                            </Button>
                          </div>
                        ) : (
                          <span className="text-[11px] text-muted-foreground">
                            {isPractice ? 'Theo LT' : '—'}
                          </span>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>

      <Dialog
        open={Boolean(changeTarget)}
        onClose={closeChangeModal}
        title="Chuyển nhóm học phần"
        description={
          changeTarget
            ? `${changeTarget.CurriculumName || ''} · Hiện tại: ${changeTarget.ScheduleStudyUnitID || changeTarget.ScheduleStudyUnitAlias || ''}`
            : ''
        }
        className="max-w-2xl"
      >
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs">
              <span className="text-muted-foreground">Loại ĐK:</span>
              {['NKH', 'KH'].map((t) => (
                <Button
                  key={t}
                  type="button"
                  size="sm"
                  variant={studyType === t ? 'default' : 'outline'}
                  className="h-7 px-2.5 text-xs"
                  disabled={groupsLoading || changing}
                  onClick={() => {
                    setStudyType(t);
                    if (changeTarget) loadGroupsForCourse(changeTarget, t);
                  }}
                >
                  {t}
                </Button>
              ))}
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-7 px-2.5 text-xs"
              disabled={groupsLoading || changing}
              onClick={() => changeTarget && loadGroupsForCourse(changeTarget, studyType)}
            >
              <RefreshCw className={cn('h-3 w-3', groupsLoading && 'animate-spin')} />
              Tải lại nhóm
            </Button>
          </div>

          {groupsError && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
              {groupsError}
            </div>
          )}

          {groupsLoading ? (
            <div className="flex items-center justify-center gap-2 rounded-xl border border-dashed border-border py-8 text-xs text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              Đang tải danh sách nhóm có thể chuyển...
            </div>
          ) : groupClasses.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border py-6 text-center text-xs text-muted-foreground">
              Không có nhóm nào khả dụng ở loại {studyType}. Thử chuyển giữa NKH và KH.
            </div>
          ) : (
            (() => {
              const selectedLtObj = groupClasses.find((lt) => (lt.CurriculumID || '') === selectedTheoryId);
              const practiceList = selectedLtObj?.children || [];
              const currentLtId = (
                changeTarget?.ScheduleStudyUnitID ||
                changeTarget?.ScheduleStudyUnitAlias ||
                ''
              ).toUpperCase();
              return (
                <div className="space-y-3">
                  <div>
                    <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      1. Chọn lớp Lý thuyết ({groupClasses.length})
                    </div>
                    <div className="max-h-44 space-y-1.5 overflow-auto pr-1">
                      {groupClasses.map((lt) => {
                        const ltId = lt.CurriculumID || '';
                        const isSelectedLt = selectedTheoryId === ltId;
                        const isCurrentLt = ltId.toUpperCase() === currentLtId;
                        const children = lt.children || [];
                        return (
                          <div
                            key={ltId}
                            onClick={() => {
                              setSelectedTheoryId(ltId);
                              setSelectedPracticeId(children[0]?.CurriculumID || '');
                            }}
                            className={cn(
                              'cursor-pointer rounded-xl border px-3 py-2 transition-colors',
                              isSelectedLt
                                ? 'border-primary bg-primary/5'
                                : 'border-border hover:bg-secondary/50'
                            )}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-mono text-xs font-bold text-foreground">{ltId}</span>
                                {lt.ListOfClassStudentID && (
                                  <Badge variant="secondary" className="text-[10px]">
                                    {lt.ListOfClassStudentID}
                                  </Badge>
                                )}
                                {isCurrentLt && (
                                  <Badge variant="info" className="text-[10px]">Đang học</Badge>
                                )}
                                {lt.NumberRegistOfEmpty != null && (
                                  <Badge
                                    variant={Number(lt.NumberRegistOfEmpty) > 0 ? 'success' : 'secondary'}
                                    className="text-[10px]"
                                  >
                                    Còn {lt.NumberRegistOfEmpty} ({lt.NumberOfStudents ?? '?'}/{lt.StudentQuotas ?? '?'})
                                  </Badge>
                                )}
                              </div>
                              <span className="text-[11px] text-muted-foreground">
                                {(lt.ProfessorName || '').trim()}
                              </span>
                            </div>
                            {lt.Schedules && (
                              <div className="mt-1 text-xs text-slate-700">
                                {lt.Schedules.replace(/<br\s*\/?>/gi, ' · ')}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {practiceList.length > 0 && (
                    <div>
                      <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                        2. Chọn nhóm Thực hành đi kèm ({practiceList.length})
                      </div>
                      <div className="max-h-44 space-y-1.5 overflow-auto pr-1">
                        {practiceList.map((th) => {
                          const thId = th.CurriculumID || '';
                          const isSelectedTh = selectedPracticeId === thId;
                          return (
                            <div
                              key={thId}
                              onClick={() => setSelectedPracticeId(thId)}
                              className={cn(
                                'flex cursor-pointer flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs transition-colors',
                                isSelectedTh
                                  ? 'border-primary bg-primary/5 font-medium'
                                  : 'border-border/70 bg-background hover:bg-secondary/50'
                              )}
                            >
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono font-semibold">{thId}</span>
                                <span className="text-slate-700">
                                  {(th.Schedules || '').replace(/<br\s*\/?>/gi, ' · ')}
                                </span>
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="text-[11px] text-muted-foreground">
                                  {(th.ProfessorName || '').trim()}
                                </span>
                                {th.NumberRegistOfEmpty != null && (
                                  <Badge
                                    variant={Number(th.NumberRegistOfEmpty) > 0 ? 'success' : 'secondary'}
                                    className="text-[10px]"
                                  >
                                    Còn {th.NumberRegistOfEmpty}
                                  </Badge>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              );
            })()
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" disabled={changing} onClick={closeChangeModal}>
              Đóng
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={changing || groupsLoading || !selectedTheoryId}
              onClick={handleConfirmChange}
            >
              {changing && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {changing ? 'Đang chuyển nhóm...' : 'Xác nhận chuyển nhóm'}
            </Button>
          </div>
        </div>
      </Dialog>
    </Card>
  );
}
