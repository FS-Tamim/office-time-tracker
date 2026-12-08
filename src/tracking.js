import * as Location from 'expo-location';
import * as TaskManager from 'expo-task-manager';
import { getOffice, getSettings, markEnter, markExit, saveLastCheck } from './storage';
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

// Decide inside / outside from one position reading and update the record.
async function evaluate(office, coords, ts, source) {
  const d = distanceMeters(coords, office);
  const acc = coords.accuracy || 0;
  let inside = null;
  if (acc <= 250) {
    // A reading this vague can't tell us anything; ignore it.
    const buffer = Math.max(30, Math.min(acc, 100)); // slack against GPS jitter at the edge
    if (d <= office.radius) {
      inside = true;
      await markEnter(ts, source);
    } else if (d > office.radius + buffer) {
      inside = false;
      await markExit(ts);
    }
  }
  const result = { at: ts, distance: Math.round(d), accuracy: Math.round(acc), inside };
  await saveLastCheck(result);
  return result;
}

// 1) Geofence: instant event when the phone crosses the office boundary.
TaskManager.defineTask(GEOFENCE_TASK, async ({ data, error }) => {
  if (error) return;
  const eventType = data && data.eventType;
  if (eventType === Location.GeofencingEventType.Enter) await markEnter(Date.now(), 'auto');
  else if (eventType === Location.GeofencingEventType.Exit) await markExit(Date.now());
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
      radius: office.radius,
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
