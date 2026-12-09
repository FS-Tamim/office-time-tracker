import { Platform } from 'react-native';
import * as Notifications from 'expo-notifications';
import { updateServiceNotification } from '../modules/workpin-notify';
import { getSessions, getSettings } from './storage';
import {
  addDays,
  fmtDuration,
  monthlyTargetMs,
  overlapMs,
  startOfDay,
  startOfMonth,
  addMonths,
  startOfWeek,
  dailyTargetMs,
  weeklyTargetMs,
} from './reports';

const STATUS_ID = 'office-status';
const CHANNEL_ID = 'office-status';

// Show the status quietly: no sound, no pop-up, just in the notification bar.
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: false,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

async function ensureChannel() {
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
      name: 'Office time status',
      importance: Notifications.AndroidImportance.LOW,
      sound: null,
      vibrationPattern: null,
      enableVibrate: false,
      showBadge: false,
    });
  }
}

export async function getNotificationPermission() {
  try {
    const r = await Notifications.getPermissionsAsync();
    return r.status === 'granted';
  } catch {
    return false;
  }
}

export async function requestNotificationPermission() {
  try {
    await ensureChannel(); // Android 13+ needs a channel before it shows the permission dialog
    const r = await Notifications.requestPermissionsAsync();
    return { granted: r.status === 'granted', canAskAgain: r.canAskAgain };
  } catch {
    return { granted: false, canAskAgain: false };
  }
}

export async function setupNotifications() {
  try {
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
        name: 'Office time status',
        importance: Notifications.AndroidImportance.LOW,
        sound: null,
        vibrationPattern: null,
        enableVibrate: false,
        showBadge: false,
      });
    }
    const { status } = await Notifications.requestPermissionsAsync();
    return status === 'granted';
  } catch {
    return false;
  }
}

// Puts (or refreshes) the "Today / This week" line in the notification bar.
export async function updateStatusNotification(now = Date.now()) {
  try {
    const settings = await getSettings();
    if (settings.showNotification === false) {
      await Notifications.dismissNotificationAsync(STATUS_ID).catch(() => {});
      updateServiceNotification('WorkPin', 'Tracking your office time');
      return;
    }
    const sessions = await getSessions();
    const last = sessions[sessions.length - 1];
    const inside = !!(last && last.end == null);

    const today = startOfDay(now);
    const week = startOfWeek(now, settings.weekStartsOn);
    const month = startOfMonth(now);
    const todayMs = overlapMs(sessions, today, addDays(today, 1), now);
    const weekMs = overlapMs(sessions, week, addDays(week, 7), now);
    const monthMs = overlapMs(sessions, month, addMonths(month, 1), now);
    const dayT = dailyTargetMs(settings, today);

    const title = `${inside ? '🟢 In office' : '⚪ Away'} · Today ${fmtDuration(todayMs)}${dayT ? ` / ${fmtDuration(dayT)}` : ' (day off)'}`;
    const body = `This week ${fmtDuration(weekMs)} / ${fmtDuration(weeklyTargetMs(settings))} · This month ${fmtDuration(monthMs)} / ${fmtDuration(monthlyTargetMs(settings, month))}`;

    if (Platform.OS === 'android') {
      // ONE notification: write the times into the location service's own
      // notification (the blue WorkPin one) and remove the old separate one.
      updateServiceNotification(title, body);
      await Notifications.dismissNotificationAsync(STATUS_ID).catch(() => {});
      return;
    }

    await Notifications.scheduleNotificationAsync({
      identifier: STATUS_ID, // same id = the existing notification is replaced, not duplicated
      content: {
        title,
        body,
        sticky: true,
        autoDismiss: false,
        sound: false,
        priority: Notifications.AndroidNotificationPriority.LOW,
      },
      trigger: Platform.OS === 'android' ? { channelId: CHANNEL_ID } : null,
    });
  } catch {
    // Notifications are a convenience; never let them break tracking.
  }
}

export async function clearStatusNotification() {
  try {
    await Notifications.dismissNotificationAsync(STATUS_ID);
  } catch {}
}
