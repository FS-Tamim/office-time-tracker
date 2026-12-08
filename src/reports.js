const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const DAY_NAMES = DAYS;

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

export function dailyTotals(sessions, days = 7, now = Date.now()) {
  const today = startOfDay(now);
  const out = [];
  for (let i = days - 1; i >= 0; i--) {
    const from = addDays(today, -i);
    const to = addDays(from, 1);
    out.push({ start: from, ms: overlapMs(sessions, from, to, now) });
  }
  return out;
}

export function weeklyTotals(sessions, weeks = 6, weekStartsOn = 0, now = Date.now()) {
  const thisWeek = startOfWeek(now, weekStartsOn);
  const out = [];
  for (let i = weeks - 1; i >= 0; i--) {
    const from = addDays(thisWeek, -7 * i);
    let ms = 0;
    let daysWorked = 0;
    for (let k = 0; k < 7; k++) {
      const d = addDays(from, k);
      const dayMs = overlapMs(sessions, d, addDays(d, 1), now);
      ms += dayMs;
      if (dayMs >= 15 * 60 * 1000) daysWorked++;
    }
    out.push({ start: from, ms, daysWorked });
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

export function fmtDate(t) {
  const d = new Date(t);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function buildTextReport(sessions, settings, officeName, now = Date.now()) {
  const daily = dailyTotals(sessions, 7, now);
  const weekly = weeklyTotals(sessions, 4, settings.weekStartsOn, now);
  const lines = [`Office time report — ${officeName}`, `Generated ${fmtDay(now)} ${fmtTime(now)}`, '', 'Last 7 days:'];
  daily.forEach((d) => lines.push(`  ${fmtDay(d.start)}: ${fmtDuration(d.ms)}`));
  lines.push('', 'Last 4 weeks:');
  weekly.forEach((w) =>
    lines.push(`  Week of ${fmtDay(w.start)}: ${fmtDuration(w.ms)} (${w.daysWorked} days)`)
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
