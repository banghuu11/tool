async function callRpc(school, op, data = {}) {
  const res = await fetch('/api/rpc', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ school, op, data }),
  });
  return res.json();
}

export function getSchoolStatus(school) {
  return callRpc(school, 's0');
}

export function loginAccount(school, { username, password, phonenumber = '' }) {
  return callRpc(school, 'a1', { username, password, phonenumber });
}

export function startBrowserLogin(school, { username = '', password = '' } = {}) {
  return callRpc(school, 'a2', { username, password });
}

export function saveSchoolToken(school, token) {
  return callRpc(school, 'a3', { token });
}

export function lookupCourse(school, { course_id, study_type }) {
  return callRpc(school, 'c1', { course_id, study_type });
}

export function startWatchJob(school, { course_id, study_type, class_ids, interval, dry_run }) {
  return callRpc(school, 'j1', {
    course_id,
    study_type,
    class_ids,
    interval,
    dry_run,
  });
}

export function stopWatchJob(school, job_id) {
  return callRpc(school, 'j2', { job_id });
}

export function clearFinishedJobs(school) {
  return callRpc(school, 'j3');
}

export function getPortalOverview(school, { study_type, program_id } = {}) {
  return callRpc(school, 'p5', { study_type, program_id });
}

export function getRegisteredClasses(school, { turn_id, program_id } = {}) {
  return callRpc(school, 'p4', { turn_id, program_id });
}

export function getAllowRegistClasses(school, { study_type, program_id, year_study, term_id, keyword = '' }) {
  return callRpc(school, 'p6', {
    study_type,
    program_id,
    year_study,
    term_id,
    keyword,
  });
}

export function startHuflitLhpJobs({ pairs, interval, dry_run, study_type }) {
  return callRpc('huflit', 'h1', {
    pairs,
    interval,
    dry_run,
    study_type,
  });
}

export function cancelHuflitRegisteredClass({ row, turn_id, program_id }) {
  return callRpc('huflit', 'h2', {
    row,
    turn_id,
    program_id,
  });
}

export function changeHuflitRegisteredGroup({
  row,
  target_theory_id,
  target_practice_id = '',
  study_type = 'NKH',
  turn_id,
  program_id,
}) {
  return callRpc('huflit', 'h3', {
    row,
    target_theory_id,
    target_practice_id,
    study_type,
    turn_id,
    program_id,
  });
}

export function playBeep(freq = 880, duration = 0.25) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = freq;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + duration);
    osc.stop(ctx.currentTime + duration);
  } catch {
    // ignore browser autoplay block
  }
}
