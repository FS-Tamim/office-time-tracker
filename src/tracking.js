import * as Location from 'expo-location';
import * as TaskManager from 'expo-task-manager';
import { markEnter, markExit } from './storage';

export const GEOFENCE_TASK = 'office-geofence-task';

// Runs in the background whenever the phone crosses the office boundary,
// even when the app is closed.
TaskManager.defineTask(GEOFENCE_TASK, async ({ data, error }) => {
  if (error) {
    console.warn('Geofence error:', error.message);
    return;
  }
  const eventType = data && data.eventType;
  if (eventType === Location.GeofencingEventType.Enter) {
    await markEnter(Date.now(), 'auto');
  } else if (eventType === Location.GeofencingEventType.Exit) {
    await markExit(Date.now());
  }
});

export async function requestPermissions() {
  const fg = await Location.requestForegroundPermissionsAsync();
  if (fg.status !== 'granted') return { ok: false, reason: 'foreground' };
  const bg = await Location.requestBackgroundPermissionsAsync();
  if (bg.status !== 'granted') return { ok: false, reason: 'background' };
  return { ok: true };
}

export async function getPermissionState() {
  const fg = await Location.getForegroundPermissionsAsync();
  const bg = await Location.getBackgroundPermissionsAsync();
  return { foreground: fg.status === 'granted', background: bg.status === 'granted' };
}

export async function isTracking() {
  try {
    return await Location.hasStartedGeofencingAsync(GEOFENCE_TASK);
  } catch {
    return false;
  }
}

export async function startTracking(office) {
  if (await isTracking()) await Location.stopGeofencingAsync(GEOFENCE_TASK);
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
}

export async function stopTracking() {
  if (await isTracking()) await Location.stopGeofencingAsync(GEOFENCE_TASK);
}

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

export async function getCurrentPosition() {
  const pos = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
  return {
    latitude: pos.coords.latitude,
    longitude: pos.coords.longitude,
    accuracy: pos.coords.accuracy,
  };
}

// Foreground double-check, run whenever the app is opened.
// Fixes the record if the background event was delayed or missed.
export async function checkNow(office) {
  const here = await getCurrentPosition();
  const d = distanceMeters(here, office);
  const BUFFER = 30; // metres of slack to avoid flip-flopping at the edge
  if (d <= office.radius) await markEnter(Date.now(), 'check');
  else if (d > office.radius + BUFFER) await markExit(Date.now());
  return { distance: Math.round(d), accuracy: Math.round(here.accuracy || 0) };
}
