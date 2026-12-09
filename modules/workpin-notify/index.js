// Updates the text of the location service's own notification, so WorkPin
// shows ONE notification (with today's / this week's time) instead of two.
import { Platform } from 'react-native';
import { requireOptionalNativeModule } from 'expo-modules-core';

const Native = Platform.OS === 'android' ? requireOptionalNativeModule('WorkpinNotify') : null;

export function updateServiceNotification(title, body) {
  try {
    return Native ? Native.updateServiceNotification(title, body) : false;
  } catch {
    return false;
  }
}
