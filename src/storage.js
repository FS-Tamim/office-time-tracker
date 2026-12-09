import AsyncStorage from '@react-native-async-storage/async-storage';

const KEYS = {
  office: 'ot.office',
  sessions: 'ot.sessions',
  settings: 'ot.settings',
  lastCheck: 'ot.lastCheck',
  pendingExit: 'ot.pendingExit',
  checkLog: 'ot.checkLog',
};

// If you step out and come back within this gap, it counts as one session
// (stops GPS jitter or a short tea break from splitting the day).
const MERGE_GAP_MS = 15 * 60 * 1000;
// Sessions shorter than this are discarded as noise.
const MIN_SESSION_MS = 60 * 1000;

// weeklyTarget / monthlyTarget = null means "Auto" (worked out from the daily
// target and the working days).
export const DEFAULT_SETTINGS = {
  workDays: [0, 1, 2, 3, 4], // Sun–Thu
  dailyTarget: 8,
  weeklyTarget: null,
  monthlyTarget: null,
  weekStartsOn: 0, // Sunday
  theme: 'system', // 'system' | 'light' | 'dark'
  showNotification: true,
  checkIntervalSec: 60, // automatic location check every 60 s // today & this week in the notification bar
};

async function readJSON(key, fallback) {
  try {
    const v = await AsyncStorage.getItem(key);
    return v ? JSON.parse(v) : fallback;
  } catch {
    return fallback;
  }
}

export const getOffice = () => readJSON(KEYS.office, null);
export const saveOffice = (o) => AsyncStorage.setItem(KEYS.office, JSON.stringify(o));

export const getSessions = () => readJSON(KEYS.sessions, []);
export const saveSessions = (s) => AsyncStorage.setItem(KEYS.sessions, JSON.stringify(s));

export async function getSettings() {
  const saved = await readJSON(KEYS.settings, {});
  // Version 1.0 stored the daily target as `targetHours`.
  if (saved.dailyTarget == null && saved.targetHours != null) saved.dailyTarget = saved.targetHours;
  delete saved.targetHours;
  const s = { ...DEFAULT_SETTINGS, ...saved };
  if (!Array.isArray(s.workDays) || s.workDays.length === 0) s.workDays = DEFAULT_SETTINGS.workDays;
  return s;
}
export const saveSettings = (s) => AsyncStorage.setItem(KEYS.settings, JSON.stringify(s));

export const getLastCheck = () => readJSON(KEYS.lastCheck, null);

// A "probably left" reading waiting for a second reading to confirm it.
export const getPendingExit = () => readJSON(KEYS.pendingExit, null);
export const savePendingExit = (p) =>
  p ? AsyncStorage.setItem(KEYS.pendingExit, JSON.stringify(p)) : AsyncStorage.removeItem(KEYS.pendingExit);

// Last 40 location checks, shown in Settings so you can see what the app saw.
export const getCheckLog = () => readJSON(KEYS.checkLog, []);
export async function addCheckLog(entry) {
  const log = await getCheckLog();
  log.push(entry);
  await AsyncStorage.setItem(KEYS.checkLog, JSON.stringify(log.slice(-40)));
}
export const saveLastCheck = (c) => AsyncStorage.setItem(KEYS.lastCheck, JSON.stringify(c));

export async function clearAll() {
  await AsyncStorage.multiRemove(Object.values(KEYS));
}

// Called when the user arrives at the office (automatic or manual).
export async function markEnter(ts = Date.now(), source = 'auto') {
  const sessions = await getSessions();
  const last = sessions[sessions.length - 1];
  if (last && last.end == null) return sessions; // already inside
  if (last && ts - last.end < MERGE_GAP_MS) {
    last.end = null; // short break: continue the previous session
    delete last.endReason;
  } else {
    sessions.push({ id: String(ts), start: ts, end: null, source });
  }
  await saveSessions(sessions);
  return sessions;
}

// Called when the user leaves the office.
export async function markExit(ts = Date.now(), reason = '') {
  const sessions = await getSessions();
  const last = sessions[sessions.length - 1];
  if (!last || last.end != null) return sessions; // already outside
  last.end = Math.max(ts, last.start);
  last.endReason = reason; // shown under the session, e.g. "Left: 180 m away (±12 m)"
  delete last.reopened;
  if (last.end - last.start < MIN_SESSION_MS) sessions.pop();
  await saveSessions(sessions);
  return sessions;
}

// Joins a session with the one before it (fixes a false "left the office" split).
export async function joinWithPrevious(id) {
  const sessions = await getSessions();
  const i = sessions.findIndex((s) => s.id === id);
  if (i <= 0) return sessions;
  const prev = sessions[i - 1];
  const cur = sessions[i];
  prev.end = cur.end; // null if the later one is still running
  if (cur.endReason) prev.endReason = cur.endReason;
  else delete prev.endReason;
  sessions.splice(i, 1);
  await saveSessions(sessions);
  return sessions;
}

export async function deleteSession(id) {
  const sessions = (await getSessions()).filter((s) => s.id !== id);
  await saveSessions(sessions);
  return sessions;
}
