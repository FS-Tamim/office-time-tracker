import AsyncStorage from '@react-native-async-storage/async-storage';

const KEYS = {
  office: 'ot.office',
  sessions: 'ot.sessions',
  settings: 'ot.settings',
};

// If you step out and come back within this gap, it counts as one session
// (stops GPS jitter or a short tea break from splitting the day).
const MERGE_GAP_MS = 5 * 60 * 1000;
// Sessions shorter than this are discarded as noise.
const MIN_SESSION_MS = 60 * 1000;

const DEFAULT_SETTINGS = { targetHours: 8, weekStartsOn: 0 }; // 0 = Sunday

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
  return { ...DEFAULT_SETTINGS, ...(await readJSON(KEYS.settings, {})) };
}
export const saveSettings = (s) => AsyncStorage.setItem(KEYS.settings, JSON.stringify(s));

export async function clearAll() {
  await AsyncStorage.multiRemove([KEYS.office, KEYS.sessions, KEYS.settings]);
}

// Called when the user arrives at the office (automatic or manual).
export async function markEnter(ts = Date.now(), source = 'auto') {
  const sessions = await getSessions();
  const last = sessions[sessions.length - 1];
  if (last && last.end == null) return sessions; // already inside
  if (last && ts - last.end < MERGE_GAP_MS) {
    last.end = null; // short break: continue the previous session
  } else {
    sessions.push({ id: String(ts), start: ts, end: null, source });
  }
  await saveSessions(sessions);
  return sessions;
}

// Called when the user leaves the office.
export async function markExit(ts = Date.now()) {
  const sessions = await getSessions();
  const last = sessions[sessions.length - 1];
  if (!last || last.end != null) return sessions; // already outside
  last.end = Math.max(ts, last.start);
  if (last.end - last.start < MIN_SESSION_MS) sessions.pop();
  await saveSessions(sessions);
  return sessions;
}

export async function deleteSession(id) {
  const sessions = (await getSessions()).filter((s) => s.id !== id);
  await saveSessions(sessions);
  return sessions;
}
