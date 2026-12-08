const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const DAY_NAMES = DAYS;
export const MONTH_NAMES = MONTHS;
const H = 3600000;

export function startOfDay(t) {
  const d = new Date(t);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

export function addDays(t, n) {
  const d = new Date(t);
  d.setDate(d.getDate() + n);
  return d.getTime();
}

export function startOfWeek(t, weekStartsOn) {
  const d0 = startOfDay(t);
  const diff = (new Date(d0).getDay() - weekStartsOn + 7) % 7;
  return addDays(d0, -diff);
}

export function startOfMonth(t) {
  const d = new Date(t);
  return new Date(d.getFullYear(), d.getMonth(), 1).getTime();
}

export function addMonths(t, n) {
  const d = new Date(t);
  return new Date(d.getFullYear(), d.getMonth() + n, 1).getTime();
}

export const isWorkDay = (t, settings) => settings.workDays.includes(new Date(t).getDay());

export function countWorkDays(from, to, workDays) {
  let n = 0;
  for (let d = startOfDay(from); d < to; d = addDays(d, 1)) {
    if (workDays.includes(new Date(d).getDay())) n++;
  }
  return n;
}

// Targets in milliseconds. Weekly/monthly targets left on "Auto" (null) are
// the daily target × the number of working days in that week / month.
export function dailyTargetMs(settings, dayStart) {
  return isWorkDay(dayStart, settings) ? settings.dailyTarget * H : 0;
}
export function weeklyTargetMs(settings) {
  const h = settings.weeklyTarget != null ? settings.weeklyTarget : settings.dailyTarget * settings.workDays.length;
  return h * H;
}
export function monthlyTargetMs(settings, monthStart) {
  if (settings.monthlyTarget != null) return settings.monthlyTarget * H;
  return settings.dailyTarget * countWorkDays(monthStart, addMonths(monthStart, 1), settings.workDays) * H;
}

// Time (ms) spent in the office between `from` and `to`.
// Sessions crossing midnight are split correctly; an open session counts up to `now`.
export function overlapMs(sessions, from, to, now = Date.now()) {
  let total = 0;
  for (const s of sessions) {
    const end = s.end == null ? now : s.end;
    const ms = Math.min(end, to) - Math.max(s.start, from);
    if (ms > 0) total += ms;
  }
  return total;
}

function daysWorked(sessions, from, to, now) {
  let n = 0;
  for (let d = from; d < to; d = addDays(d, 1)) {
    if (overlapMs(sessions, d, addDays(d, 1), now) >= 15 * 60 * 1000) n++;
  }
  return n;
}

export function dailyTotals(sessions, settings, days = 7, now = Date.now()) {
  const today = startOfDay(now);
  const out = [];
  for (let i = days - 1; i >= 0; i--) {
    const from = addDays(today, -i);
    out.push({
      start: from,
      ms: overlapMs(sessions, from, addDays(from, 1), now),
      target: dailyTargetMs(settings, from),
      workDay: isWorkDay(from, settings),
    });
  }
  return out;
}

export function weeklyTotals(sessions, settings, weeks = 6, now = Date.now()) {
  const thisWeek = startOfWeek(now, settings.weekStartsOn);
  const out = [];
  for (let i = weeks - 1; i >= 0; i--) {
    const from = addDays(thisWeek, -7 * i);
    const to = addDays(from, 7);
    out.push({
      start: from,
      ms: overlapMs(sessions, from, to, now),
      target: weeklyTargetMs(settings),
      daysWorked: daysWorked(sessions, from, to, now),
    });
  }
  return out;
}

export function monthlyTotals(sessions, settings, months = 6, now = Date.now()) {
  const thisMonth = startOfMonth(now);
  const out = [];
  for (let i = months - 1; i >= 0; i--) {
    const from = addMonths(thisMonth, -i);
    const to = addMonths(from, 1);
    out.push({
      start: from,
      ms: overlapMs(sessions, from, to, now),
      target: monthlyTargetMs(settings, from),
      daysWorked: daysWorked(sessions, from, to, now),
    });
  }
  return out;
}

export function sessionsForDay(sessions, dayStart) {
  const dayEnd = addDays(dayStart, 1);
  return sessions.filter((s) => s.start < dayEnd && (s.end == null || s.end > dayStart));
}

const pad = (n) => String(n).padStart(2, '0');

export function fmtDuration(ms) {
  const mins = Math.floor(ms / 60000);
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h > 0 ? `${h}h ${pad(m)}m` : `${m}m`;
}

export const fmtHours = (h) => `${Number.isInteger(h) ? h : h.toFixed(1)}h`;

export function fmtTime(t) {
  const d = new Date(t);
  let h = d.getHours();
  const ampm = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  return `${h}:${pad(d.getMinutes())} ${ampm}`;
}

export function fmtDay(t) {
  const d = new Date(t);
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

export function fmtMonth(t) {
  const d = new Date(t);
  return `${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

export function fmtDate(t) {
  const d = new Date(t);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const pct = (ms, target) => (target > 0 ? ` (${Math.round((ms / target) * 100)}%)` : '');

export function buildTextReport(sessions, settings, officeName, now = Date.now()) {
  const lines = [
    `WorkPin office time report — ${officeName}`,
    `Generated ${fmtDay(now)} ${fmtTime(now)}`,
    `Working days: ${settings.workDays.slice().sort().map((d) => DAYS[d]).join(', ')}`,
    '',
    'Last 7 days:',
  ];
  dailyTotals(sessions, settings, 7, now).forEach((d) =>
    lines.push(
      `  ${fmtDay(d.start)}: ${fmtDuration(d.ms)}` +
        (d.workDay ? ` / ${fmtDuration(d.target)}${pct(d.ms, d.target)}` : ' (day off)')
    )
  );
  lines.push('', 'Last 4 weeks:');
  weeklyTotals(sessions, settings, 4, now).forEach((w) =>
    lines.push(`  Week of ${fmtDay(w.start)}: ${fmtDuration(w.ms)} / ${fmtDuration(w.target)}${pct(w.ms, w.target)}, ${w.daysWorked} days`)
  );
  lines.push('', 'Last 3 months:');
  monthlyTotals(sessions, settings, 3, now).forEach((m) =>
    lines.push(`  ${fmtMonth(m.start)}: ${fmtDuration(m.ms)} / ${fmtDuration(m.target)}${pct(m.ms, m.target)}, ${m.daysWorked} days`)
  );
  return lines.join('\n');
}

export function buildCSV(sessions, now = Date.now()) {
  const rows = ['date,arrived,left,duration_minutes,source'];
  sessions.forEach((s) => {
    const end = s.end == null ? now : s.end;
    rows.push(
      [
        fmtDate(s.start),
        fmtTime(s.start),
        s.end == null ? 'still in office' : fmtTime(s.end),
        Math.round((end - s.start) / 60000),
        s.source || 'auto',
      ].join(',')
    );
  });
  return rows.join('\n');
}
