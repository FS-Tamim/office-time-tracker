import * as Location from 'expo-location';
import * as TaskManager from 'expo-task-manager';
import {
  addCheckLog,
  getOffice,
  getPendingExit,
  getSessions,
  getSettings,
  markEnter,
  markExit,
  savePendingExit,
  saveLastCheck,
} from './storage';
import { updateStatusNotification } from './notify';

export const GEOFENCE_TASK = 'office-geofence-task';
export const LOCATION_TASK = 'office-location-task';

// How often the phone re-checks its position in the background (user setting,
// default every 60 seconds). Uses GPS, so it works without Wi-Fi or mobile data.
const DEFAULT_CHECK_SEC = 60;

export function distanceMeters(a, b) {
  const R = 6371000;
  const toRad = (x) => (x * Math.PI) / 180;
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.latitude)) * Math.cos(toRad(b.latitude)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

// Leaving must be confirmed: two readings that are clearly outside, at least
// this far apart. One jumpy GPS reading indoors can no longer close a session.
const CONFIRM_EXIT_MS = 50 * 1000;
const MAX_USEFUL_ACCURACY = 150; // metres; vaguer readings are ignored

// Start (or continue) a pending exit. Closes the session only when confirmed.
async function exitEvidence(ts, note) {
  const sessions = await getSessions();
  const last = sessions[sessions.length - 1];
  if (!last || last.end != null) {
    await savePendingExit(null); // not in the office anyway
    return 'outside';
  }
  const pending = await getPendingExit();
  if (!pending) {
    await savePendingExit({ since: ts, count: 1, note });
    return 'leaving?';
  }
  pending.count += 1;
  pending.note = note;
  if (pending.count >= 2 && ts - pending.since >= CONFIRM_EXIT_MS) {
    // Session ends at the FIRST outside reading, which is when you really left.
    await markExit(pending.since, `Left: ${note}`);
    await savePendingExit(null);
    return 'left';
  }
  await savePendingExit(pending);
  return 'leaving?';
}

// Decide inside / outside from one position reading and update the record.
async function evaluate(office, coords, ts, source) {
  const d = distanceMeters(coords, office);
  const acc = Math.round(coords.accuracy || 0);
  let inside = null;
  let result = 'unsure';
  if (acc > MAX_USEFUL_ACCURACY) {
    result = 'weak GPS, ignored';
  } else if (d <= office.radius) {
    inside = true;
    result = 'inside';
    await savePendingExit(null); // any "leaving?" was a false alarm
    await markEnter(ts, source);
  } else if (d - acc > office.radius + 15) {
    // Even allowing for the GPS error you are clearly outside.
    inside = false;
    result = await exitEvidence(ts, `${Math.round(d)} m away (±${acc} m)`);
  } else {
    result = 'near the edge, no change';
  }
  const check = { at: ts, distance: Math.round(d), accuracy: acc, inside, result };
  await saveLastCheck(check);
  await addCheckLog(check);
  return check;
}

// 1) Geofence: instant event when the phone crosses the office boundary.
TaskManager.defineTask(GEOFENCE_TASK, async ({ data, error }) => {
  if (error) return;
  const eventType = data && data.eventType;
  if (eventType === Location.GeofencingEventType.Enter) {
    const office = await getOffice();
    // The phone's area is at least 100 m; with a smaller distance limit the next
    // GPS check decides instead, so arriving isn't counted too early.
    if (office && office.radius >= 100) {
      await savePendingExit(null);
      await markEnter(Date.now(), 'auto');
    }
  } else if (eventType === Location.GeofencingEventType.Exit) {
    // Android's boundary alerts are unreliable for small areas, so this only
    // starts a "leaving?" check; the next GPS reading has to confirm it.
    await exitEvidence(Date.now(), 'phone reported leaving the area');
    await addCheckLog({ at: Date.now(), result: 'phone: left area? (waiting to confirm)' });
  }
  await updateStatusNotification();
});

// 2) Regular automatic check every few minutes, as a backup in case a
//    geofence event is missed or delayed.
TaskManager.defineTask(LOCATION_TASK, async ({ data, error }) => {
  if (error) return;
  const locations = data && data.locations;
  if (!locations || locations.length === 0) return;
  const office = await getOffice();
  if (!office) return;
  const loc = locations[locations.length - 1];
  await evaluate(office, loc.coords, loc.timestamp || Date.now(), 'auto');
  await updateStatusNotification(); // refreshes "Today / This week" in the notification bar
});

export async function requestPermissions() {
  const fg = await Location.requestForegroundPermissionsAsync();
  if (fg.status !== 'granted') return { ok: false, reason: 'foreground' };
  const bg = await Location.requestBackgroundPermissionsAsync();
  if (bg.status !== 'granted') return { ok: false, reason: 'background' };
  return { ok: true };
}

export async function requestForeground() {
  const r = await Location.requestForegroundPermissionsAsync();
  return { granted: r.status === 'granted', canAskAgain: r.canAskAgain };
}

export async function requestBackground() {
  const r = await Location.requestBackgroundPermissionsAsync();
  return { granted: r.status === 'granted', canAskAgain: r.canAskAgain };
}

export async function getPermissionState() {
  const fg = await Location.getForegroundPermissionsAsync();
  const bg = await Location.getBackgroundPermissionsAsync();
  return { foreground: fg.status === 'granted', background: bg.status === 'granted' };
}

async function safe(fn) {
  try {
    return await fn();
  } catch {
    return false;
  }
}

export async function isTracking() {
  const geo = await safe(() => Location.hasStartedGeofencingAsync(GEOFENCE_TASK));
  const upd = await safe(() => Location.hasStartedLocationUpdatesAsync(LOCATION_TASK));
  return geo || upd;
}

export async function stopTracking() {
  if (await safe(() => Location.hasStartedGeofencingAsync(GEOFENCE_TASK)))
    await Location.stopGeofencingAsync(GEOFENCE_TASK);
  if (await safe(() => Location.hasStartedLocationUpdatesAsync(LOCATION_TASK)))
    await Location.stopLocationUpdatesAsync(LOCATION_TASK);
}

// Is the phone's Location (GPS) switch on?
export async function locationServicesOn() {
  return safe(() => Location.hasServicesEnabledAsync());
}

// Android: shows the system "Turn on location?" dialog. (Phones don't allow an
// app to switch GPS on silently; the user taps OK once.)
export async function turnOnLocation() {
  try {
    await Location.enableNetworkProviderAsync();
  } catch {}
  return locationServicesOn();
}

export async function startTracking(office) {
  const settings = await getSettings();
  const everyMs = (settings.checkIntervalSec || DEFAULT_CHECK_SEC) * 1000;
  await stopTracking();
  await Location.startGeofencingAsync(GEOFENCE_TASK, [
    {
      identifier: 'office',
      latitude: office.latitude,
      longitude: office.longitude,
      radius: Math.max(office.radius, 100), // Android geofences are unreliable below ~100 m
      notifyOnEnter: true,
      notifyOnExit: true,
    },
  ]);
  await Location.startLocationUpdatesAsync(LOCATION_TASK, {
    accuracy: Location.Accuracy.High, // GPS: no Wi-Fi or internet needed
    timeInterval: everyMs,
    distanceInterval: 0, // check on schedule even when standing still
    deferredUpdatesInterval: everyMs,
    pausesUpdatesAutomatically: false,
    activityType: Location.ActivityType.Other,
    showsBackgroundLocationIndicator: false,
    foregroundService: {
      notificationTitle: 'WorkPin',
      notificationBody: 'Checking automatically whether you are at the office',
      notificationColor: '#2563EB',
    },
  });
}

export async function getCurrentPosition() {
  const pos = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
  return {
    latitude: pos.coords.latitude,
    longitude: pos.coords.longitude,
    accuracy: pos.coords.accuracy,
  };
}

// Immediate check, run whenever the app is opened or "Check now" is tapped.
export async function checkNow(office) {
  const here = await getCurrentPosition();
  return evaluate(office, here, Date.now(), 'check');
}
