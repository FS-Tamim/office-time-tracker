import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  AppState,
  Linking,
  Pressable,
  SafeAreaView,
  ScrollView,
  Share,
  StyleSheet,
  Text,
  TextInput,
  View,
  useColorScheme,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import {
  DEFAULT_SETTINGS,
  clearAll,
  deleteSession,
  joinWithPrevious,
  getCheckLog,
  getLastCheck,
  savePendingExit,
  getOffice,
  getSessions,
  getSettings,
  markEnter,
  markExit,
  saveOffice,
  saveSettings,
} from './src/storage';
import {
  checkNow,
  getCurrentPosition,
  getPermissionState,
  isTracking,
  locationServicesOn,
  requestBackground,
  requestForeground,
  requestPermissions,
  startTracking,
  stopTracking,
  turnOnLocation,
} from './src/tracking';
import {
  clearStatusNotification,
  getNotificationPermission,
  requestNotificationPermission,
  setupNotifications,
  updateStatusNotification,
} from './src/notify';
import {
  DAY_NAMES,
  MONTH_NAMES,
  addDays,
  addMonths,
  buildCSV,
  buildTextReport,
  dailyTargetMs,
  dailyTotals,
  fmtDay,
  fmtDuration,
  fmtHours,
  fmtMonth,
  fmtTime,
  isWorkDay,
  monthlyTargetMs,
  monthlyTotals,
  overlapMs,
  sessionsForDay,
  startOfDay,
  startOfMonth,
  startOfWeek,
  weeklyTargetMs,
  weeklyTotals,
} from './src/reports';

// ---------------------------------------------------------------- Themes (day / night)
const LIGHT = {
  bg: '#F4F6F8',
  card: '#FFFFFF',
  text: '#1B2430',
  sub: '#667085',
  primary: '#2563EB',
  green: '#16A34A',
  greenBg: '#DCFCE7',
  grey: '#E5E7EB',
  line: '#F1F2F4',
  input: '#FAFAFA',
  off: '#CBD5E1',
  red: '#DC2626',
  amberBg: '#FEF3C7',
  amber: '#92400E',
};
const DARK = {
  bg: '#0F141A',
  card: '#1A212B',
  text: '#E6EAF0',
  sub: '#9AA4B2',
  primary: '#3B82F6',
  green: '#22C55E',
  greenBg: '#12301F',
  grey: '#2A3340',
  line: '#232B36',
  input: '#11171E',
  off: '#475569',
  red: '#EF4444',
  amberBg: '#3A2E12',
  amber: '#FCD34D',
};

const ThemeCtx = createContext({ C: LIGHT, S: null, dark: false });
const useTheme = () => useContext(ThemeCtx);

const MIN_RADIUS = 20;
const MAX_RADIUS = 2000;

const fmtInterval = (sec) => (sec < 60 ? `${sec} sec` : sec === 60 ? '1 min' : `${sec / 60} min`);

// Display order of weekdays, starting from the user's chosen first day.
const orderedDays = (weekStartsOn) => [0, 1, 2, 3, 4, 5, 6].map((i) => (i + weekStartsOn) % 7);

// ---------------------------------------------------------------- App root
export default function App() {
  const system = useColorScheme();
  const [loaded, setLoaded] = useState(false);
  const [office, setOffice] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [tracking, setTracking] = useState(false);
  const [perm, setPerm] = useState({ foreground: false, background: false, notifications: false });
  const [lastCheck, setLastCheck] = useState(null);
  const [gpsOn, setGpsOn] = useState(true);
  const [tab, setTab] = useState('today');
  const [editingOffice, setEditingOffice] = useState(false);
  const [now, setNow] = useState(Date.now());

  const themeMode = settings.theme || 'system';
  const dark = themeMode === 'dark' || (themeMode === 'system' && system === 'dark');
  const theme = useMemo(() => {
    const C = dark ? DARK : LIGHT;
    return { C, S: makeStyles(C), dark };
  }, [dark]);
  const { C, S } = theme;

  const reload = useCallback(async () => {
    const [o, s, st, trk, p, lc, g, nt] = await Promise.all([
      getOffice(),
      getSessions(),
      getSettings(),
      isTracking(),
      getPermissionState(),
      getLastCheck(),
      locationServicesOn(),
      getNotificationPermission(),
    ]);
    let tr = trk;
    // Everything allowed and an office is set, but tracking isn't running
    // (e.g. permissions were just granted): start it automatically.
    if (o && !tr && p.foreground && p.background) {
      try {
        await startTracking(o);
        tr = true;
      } catch {}
    }
    if (o && nt) updateStatusNotification();
    setGpsOn(g);
    setOffice(o);
    setSessions(s);
    setSettings(st);
    setTracking(tr);
    setPerm({ ...p, notifications: nt });
    setLastCheck(lc);
    setNow(Date.now());
    setLoaded(true);
    return o;
  }, []);

  const verifyLocation = useCallback(async (o) => {
    if (!o) return;
    // If the phone's Location switch is off, ask Android to turn it on.
    if (!(await locationServicesOn())) {
      const on = await turnOnLocation();
      setGpsOn(on);
      if (!on) return;
    }
    setGpsOn(true);
    try {
      setLastCheck(await checkNow(o));
    } catch (e) {
      setLastCheck({ error: e.message, at: Date.now() });
    }
    setSessions(await getSessions());
    updateStatusNotification();
  }, []);

  // Initial load + automatic re-check each time the app comes to the foreground.
  useEffect(() => {
    reload().then(verifyLocation);
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') reload().then(verifyLocation);
    });
    return () => sub.remove();
  }, [reload, verifyLocation]);

  // Live clock so the running timer updates.
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(id);
  }, []);

  const changeSettings = async (s) => {
    const restart = s.checkIntervalSec !== settings.checkIntervalSec;
    await saveSettings(s);
    setSettings(s);
    if (restart && office && tracking) await startTracking(office); // apply new check interval
    updateStatusNotification();
  };

  const refreshSessions = async (list) => {
    setSessions(list);
    updateStatusNotification();
  };

  const allAllowed = perm.foreground && perm.background && perm.notifications && gpsOn;

  let content;
  if (!loaded) {
    content = <SafeAreaView style={S.screen} />;
  } else if (!settings.termsAccepted) {
    // Step 1 (first launch only): terms & what is tracked
    content = <TermsScreen onAccept={() => changeSettings({ ...settings, termsAccepted: Date.now() })} />;
  } else if (!allAllowed) {
    // Step 2: every permission before anything else
    content = <PermissionsScreen perm={perm} gpsOn={gpsOn} onRefresh={reload} />;
  } else if (!office || editingOffice) {
    // Step 3: office, working days, target -> tracking + notification start
    content = (
      <SetupScreen
        existing={office}
        settings={settings}
        onCancel={office ? () => setEditingOffice(false) : null}
        onSaved={async () => {
          setEditingOffice(false);
          const fresh = await reload();
          verifyLocation(fresh);
        }}
      />
    );
  } else {
    const common = { office, sessions, settings, now, tracking, perm, gpsOn };
    content = (
      <SafeAreaView style={S.screen}>
        <View style={S.header}>
          <Text style={S.headerTitle}>WorkPin</Text>
          <Text style={S.headerSub}>{office.name}</Text>
        </View>

        <ScrollView contentContainerStyle={S.body}>
          {tab === 'today' && (
            <TodayScreen
              {...common}
              lastCheck={lastCheck}
              onCheck={() => verifyLocation(office)}
              onTurnOnGps={async () => {
                const on = await turnOnLocation();
                setGpsOn(on);
                if (on) verifyLocation(office);
                else Linking.sendIntent ? Linking.sendIntent('android.settings.LOCATION_SOURCE_SETTINGS').catch(() => Linking.openSettings()) : Linking.openSettings();
              }}
              onManualIn={async () => refreshSessions(await markEnter(Date.now(), 'manual'))}
              onManualOut={async () => {
                await savePendingExit(null);
                refreshSessions(await markExit(Date.now(), 'Checked out manually'));
              }}
              onDelete={(id) => {
                const i = sessions.findIndex((x) => x.id === id);
                const prev = i > 0 ? sessions[i - 1] : null;
                const canJoin = !!prev && prev.end != null && prev.end > startOfDay(now);
                Alert.alert(
                  'Edit this session',
                  canJoin
                    ? `Join it with the previous session (${fmtTime(prev.start)} → ${fmtTime(prev.end)}) if you didn't really leave the office in between, or delete it.`
                    : 'Delete it if it is wrong.',
                  [
                    { text: 'Cancel', style: 'cancel' },
                    ...(canJoin
                      ? [{ text: 'Join with previous', onPress: async () => refreshSessions(await joinWithPrevious(id)) }]
                      : []),
                    { text: 'Delete', style: 'destructive', onPress: async () => refreshSessions(await deleteSession(id)) },
                  ]
                );
              }}
              onFix={async () => {
                const r = await requestPermissions();
                if (r.ok) await startTracking(office);
                else
                  Alert.alert(
                    'Location permission needed',
                    'Please allow location "All the time" (Android) or "Always" (iPhone) so the app can check your location automatically.',
                    [
                      { text: 'Later', style: 'cancel' },
                      { text: 'Open Settings', onPress: () => Linking.openSettings() },
                    ]
                  );
                reload();
              }}
            />
          )}
          {tab === 'reports' && <ReportsScreen {...common} />}
          {tab === 'settings' && (
            <SettingsScreen
              {...common}
              onChangeOffice={() => setEditingOffice(true)}
              onRadius={async (r) => {
                const o = { ...office, radius: r };
                await saveOffice(o);
                setOffice(o);
                if (tracking) await startTracking(o); // apply the new distance immediately
                verifyLocation(o);
              }}
              onSettings={changeSettings}
              onToggleTracking={async () => {
                if (tracking) await stopTracking();
                else {
                  const r = await requestPermissions();
                  if (r.ok) await startTracking(office);
                  else Linking.openSettings();
                }
                reload();
              }}
              onClear={() =>
                Alert.alert('Erase everything?', 'This deletes your office, settings and all recorded hours on this phone.', [
                  { text: 'Cancel', style: 'cancel' },
                  {
                    text: 'Erase',
                    style: 'destructive',
                    onPress: async () => {
                      await stopTracking();
                      await clearStatusNotification();
                      await clearAll();
                      reload();
                    },
                  },
                ])
              }
            />
          )}
        </ScrollView>

        <View style={S.tabBar}>
          {[
            ['today', 'Today'],
            ['reports', 'Reports'],
            ['settings', 'Settings'],
          ].map(([key, label]) => (
            <Pressable key={key} style={S.tabBtn} onPress={() => setTab(key)}>
              <Text style={[S.tabText, tab === key && { color: C.primary }]}>{label}</Text>
            </Pressable>
          ))}
        </View>
      </SafeAreaView>
    );
  }

  return (
    <ThemeCtx.Provider value={theme}>
      <StatusBar style={dark ? 'light' : 'dark'} />
      {content}
    </ThemeCtx.Provider>
  );
}

// ---------------------------------------------------------------- Terms (first launch)
const TERMS = [
  {
    title: 'What WorkPin tracks',
    points: [
      "Your phone's GPS location, checked automatically every minute (you can change how often in Settings).",
      'Location is checked all the time, including when the app is closed or the phone is locked.',
      'From each check, WorkPin only works out whether you are inside your office area and records the times you arrive and leave.',
    ],
  },
  {
    title: 'What WorkPin does NOT do',
    points: [
      'It does not upload, sell or share your location or hours. Everything is stored only on this phone.',
      'It does not need Wi-Fi or mobile data. It uses GPS only.',
      'It does not keep a map or history of the places you go. It keeps only your office sessions.',
    ],
  },
  {
    title: 'What you will see',
    points: [
      'A permanent "WorkPin is checking your location" notification. Android requires this for background location.',
      "A notification with today's, this week's and this month's office time.",
    ],
  },
  {
    title: 'You stay in control',
    points: [
      'You can pause tracking, change the check frequency, hide the time notification, or erase all data at any time in Settings.',
      'Hours are worked out from phone GPS, which can be off by some metres, so treat them as a personal record, not an official attendance system.',
      'Uninstalling the app deletes all of its data.',
    ],
  },
];

function TermsContent() {
  const { S } = useTheme();
  return TERMS.map((sec) => (
    <View key={sec.title} style={S.card}>
      <Text style={[S.listMain, { marginBottom: 6 }]}>{sec.title}</Text>
      {sec.points.map((pt) => (
        <Text key={pt} style={[S.sub, { marginBottom: 6 }]}>•  {pt}</Text>
      ))}
    </View>
  ));
}

function TermsScreen({ onAccept }) {
  const { C, S } = useTheme();
  const [agree, setAgree] = useState(false);
  return (
    <SafeAreaView style={S.screen}>
      <ScrollView contentContainerStyle={S.body}>
        <Text style={S.bigTitle}>Welcome to WorkPin</Text>
        <Text style={[S.sub, { marginBottom: 12 }]}>
          WorkPin counts the time you spend at your office automatically. Please read how it works before you start.
        </Text>
        <Text style={S.section}>Terms & privacy</Text>
        <TermsContent />
        <Pressable style={[S.row, { alignItems: 'center', paddingVertical: 8 }]} onPress={() => setAgree(!agree)}>
          <View style={[S.checkbox, agree && { backgroundColor: C.primary, borderColor: C.primary }]}>
            {agree && <Text style={{ color: '#fff', fontWeight: '800' }}>✓</Text>}
          </View>
          <Text style={[S.listMain, S.flex]}>I have read and agree to these terms</Text>
        </Pressable>
        <Btn title="Agree and continue" onPress={onAccept} disabled={!agree} />
      </ScrollView>
    </SafeAreaView>
  );
}

// ---------------------------------------------------------------- Permissions (before setup)
async function openBatterySettings() {
  try {
    await Linking.sendIntent('android.settings.IGNORE_BATTERY_OPTIMIZATION_SETTINGS');
  } catch {
    Linking.openSettings();
  }
}

function PermissionsScreen({ perm, gpsOn, onRefresh }) {
  const { C, S } = useTheme();
  const ask = (fn) => async () => {
    const r = await fn();
    // Already refused twice: Android won't show the dialog again, so open Settings.
    if (r && r.granted === false && r.canAskAgain === false) Linking.openSettings();
    onRefresh();
  };
  const items = [
    {
      key: 'fg',
      title: '1. Location while using the app',
      desc: 'Needed to set your office location and check whether you are there.',
      ok: perm.foreground,
      button: 'Allow',
      onPress: ask(requestForeground),
    },
    {
      key: 'bg',
      title: '2. Location all the time',
      desc: 'Needed so office time is counted when the app is closed. On the next screen choose "Allow all the time".',
      ok: perm.background,
      locked: !perm.foreground,
      button: 'Allow',
      onPress: ask(requestBackground),
    },
    {
      key: 'nt',
      title: '3. Notifications',
      desc: "Needed to show today's and this week's office time in the notification bar.",
      ok: perm.notifications,
      button: 'Allow',
      onPress: ask(requestNotificationPermission),
    },
    {
      key: 'gps',
      title: '4. Turn on Location (GPS)',
      desc: "The phone's Location switch must be on. No Wi-Fi or mobile data is needed.",
      ok: gpsOn,
      button: 'Turn on',
      onPress: async () => {
        await turnOnLocation();
        onRefresh();
      },
    },
  ];
  const done = items.filter((i) => i.ok).length;

  return (
    <SafeAreaView style={S.screen}>
      <ScrollView contentContainerStyle={S.body}>
        <Text style={S.bigTitle}>Allow access</Text>
        <Text style={[S.sub, { marginBottom: 12 }]}>
          WorkPin needs these permissions to count your office time automatically. ({done} of {items.length} done)
        </Text>
        {items.map((it) => (
          <View key={it.key} style={[S.card, it.ok && { backgroundColor: C.greenBg }]}>
            <View style={S.spread}>
              <Text style={[S.listMain, S.flex]}>{it.title}</Text>
              {it.ok && <Text style={{ color: C.green, fontWeight: '800' }}>✓ Allowed</Text>}
            </View>
            <Text style={[S.sub, { marginTop: 4 }]}>{it.desc}</Text>
            {!it.ok && (
              <Btn
                title={it.locked ? 'Allow step 1 first' : it.button}
                onPress={it.onPress}
                disabled={!!it.locked}
              />
            )}
          </View>
        ))}
        <View style={S.card}>
          <Text style={S.listMain}>Recommended: let WorkPin run in the background</Text>
          <Text style={[S.sub, { marginTop: 4 }]}>
            Some phones stop apps to save battery. In the list that opens, find WorkPin and choose "Don't optimise" / "Unrestricted".
          </Text>
          <Btn title="Open battery settings" variant="outline" onPress={openBatterySettings} />
        </View>
        <Text style={S.hint}>This page moves on automatically once steps 1–4 are done. If a dialog doesn't appear, Android's Settings opens so you can allow it there.</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

// ---------------------------------------------------------------- Setup
function SetupScreen({ existing, settings, onSaved, onCancel }) {
  const { C, S } = useTheme();
  const [name, setName] = useState(existing ? existing.name : '');
  const [lat, setLat] = useState(existing ? String(existing.latitude) : '');
  const [lng, setLng] = useState(existing ? String(existing.longitude) : '');
  const [radiusText, setRadiusText] = useState(String(existing ? existing.radius : 100));
  const radius = parseInt(radiusText, 10);
  const [workDays, setWorkDays] = useState(settings.workDays);
  const [daily, setDaily] = useState(settings.dailyTarget);
  const [busy, setBusy] = useState(false);
  const [accuracy, setAccuracy] = useState(null);

  const useHere = async () => {
    setBusy(true);
    try {
      const r = await requestPermissions();
      if (!r.ok && r.reason === 'foreground') {
        Alert.alert('Location permission needed', 'Allow location access to set your office.');
        return;
      }
      const p = await getCurrentPosition();
      setLat(p.latitude.toFixed(6));
      setLng(p.longitude.toFixed(6));
      setAccuracy(Math.round(p.accuracy || 0));
    } catch (e) {
      Alert.alert('Could not get location', e.message);
    } finally {
      setBusy(false);
    }
  };

  // Accepts "23.7465, 90.3760" pasted from Google Maps into the latitude box.
  const onLatChange = (v) => {
    const parts = v.split(',');
    if (parts.length === 2) {
      setLat(parts[0].trim());
      setLng(parts[1].trim());
    } else setLat(v);
  };

  const save = async () => {
    const latitude = parseFloat(lat);
    const longitude = parseFloat(lng);
    if (!name.trim()) return Alert.alert('Enter an office name');
    if (!isFinite(latitude) || !isFinite(longitude) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180) {
      return Alert.alert('Set the office location', 'Tap "Use my current location" while at the office, or paste coordinates from Google Maps.');
    }
    if (!(radius >= MIN_RADIUS && radius <= MAX_RADIUS)) {
      return Alert.alert('Check the distance limit', `Enter a distance between ${MIN_RADIUS} m and ${MAX_RADIUS} m.`);
    }
    setBusy(true);
    try {
      const office = { name: name.trim(), latitude, longitude, radius };
      await saveOffice(office);
      await saveSettings({ ...settings, workDays, dailyTarget: daily });
      const r = await requestPermissions();
      await setupNotifications();
      if (r.ok) {
        await startTracking(office);
      } else {
        Alert.alert(
          'Background location is off',
          'Your office is saved, but hours will only be counted while the app is open. Choose "Allow all the time" / "Always" in Settings so the location is checked automatically.',
          [{ text: 'OK' }, { text: 'Open Settings', onPress: () => Linking.openSettings() }]
        );
      }
      await updateStatusNotification();
      onSaved(office);
    } catch (e) {
      Alert.alert('Could not start tracking', e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <SafeAreaView style={S.screen}>
      <ScrollView contentContainerStyle={S.body}>
        <Text style={S.bigTitle}>{existing ? 'Change office' : 'Welcome to WorkPin'}</Text>
        <Text style={S.sub}>
          The app checks your location automatically and counts the time your phone is inside the office area.
        </Text>

        <View style={S.card}>
          <Text style={S.label}>Office name</Text>
          <TextInput style={S.input} value={name} onChangeText={setName} placeholder="Your office name" placeholderTextColor={C.sub} />

          <Text style={S.label}>Office location</Text>
          <Btn title={busy ? 'Getting location…' : '📍 Use my current location'} onPress={useHere} disabled={busy} />
          {accuracy != null && <Text style={S.hint}>GPS accuracy about ±{accuracy} m</Text>}
          <Text style={S.hint}>Not at the office now? Paste coordinates from Google Maps (long-press the building → copy).</Text>
          <View style={S.row}>
            <TextInput style={[S.input, S.flex]} value={lat} onChangeText={onLatChange} placeholder="Latitude" placeholderTextColor={C.sub} keyboardType="numbers-and-punctuation" />
            <TextInput style={[S.input, S.flex]} value={lng} onChangeText={setLng} placeholder="Longitude" placeholderTextColor={C.sub} keyboardType="numbers-and-punctuation" />
          </View>

          <Text style={S.label}>Distance limit (office area)</Text>
          <Text style={S.hint}>You count as "in office" when you are within this distance of the office location.</Text>
          <View style={[S.row, { alignItems: 'center' }]}>
            <TextInput
              style={[S.input, S.flex, { marginTop: 0 }]}
              value={radiusText}
              onChangeText={(v) => setRadiusText(v.replace(/[^0-9]/g, ''))}
              placeholder="Distance"
              placeholderTextColor={C.sub}
              keyboardType="number-pad"
              maxLength={4}
            />
            <Text style={[S.listMain, { width: 60 }]}>metres</Text>
          </View>
          <Text style={S.hint}>Enter any distance from {MIN_RADIUS} m to {MAX_RADIUS} m.</Text>
        </View>

        <View style={S.card}>
          <Text style={S.label}>Working days</Text>
          <DayPicker value={workDays} onChange={setWorkDays} weekStartsOn={settings.weekStartsOn} />
          <Text style={S.label}>Daily target</Text>
          <Stepper
            value={fmtHours(daily)}
            onMinus={() => setDaily(Math.max(0.5, daily - 0.5))}
            onPlus={() => setDaily(Math.min(16, daily + 0.5))}
          />
          <Text style={S.hint}>Weekly and monthly targets can be set later in Settings.</Text>
        </View>

        <Btn title={busy ? 'Saving…' : 'Save and start tracking'} onPress={save} disabled={busy} />
        {onCancel && <Btn title="Cancel" variant="ghost" onPress={onCancel} />}
      </ScrollView>
    </SafeAreaView>
  );
}

// ---------------------------------------------------------------- Today
function TodayScreen({ sessions, settings, now, tracking, perm, gpsOn, lastCheck, onTurnOnGps, onCheck, onManualIn, onManualOut, onDelete, onFix }) {
  const { C, S } = useTheme();
  const today = startOfDay(now);
  const workDay = isWorkDay(today, settings);
  const todayMs = overlapMs(sessions, today, addDays(today, 1), now);
  const last = sessions[sessions.length - 1];
  const inside = last && last.end == null;
  const dayTarget = dailyTargetMs(settings, today);

  const week = startOfWeek(now, settings.weekStartsOn);
  const weekMs = overlapMs(sessions, week, addDays(week, 7), now);
  const month = startOfMonth(now);
  const monthMs = overlapMs(sessions, month, addMonths(month, 1), now);
  const todays = sessionsForDay(sessions, today);

  return (
    <View>
      {!gpsOn && (
        <Pressable style={S.warn} onPress={onTurnOnGps}>
          <Text style={S.warnText}>📍 Location (GPS) is turned off on this phone, so office time can't be counted. Tap here to turn it on.</Text>
        </Pressable>
      )}
      {(!tracking || !perm.background) && (
        <Pressable style={S.warn} onPress={onFix}>
          <Text style={S.warnText}>
            ⚠️ Automatic location check is off. Tap here and allow location “All the time” so hours are counted while the app is closed.
          </Text>
        </Pressable>
      )}

      <View style={[S.card, inside && { backgroundColor: C.greenBg }]}>
        <View style={S.spread}>
          <Text style={[S.status, { color: inside ? C.green : C.sub }]}>
            {inside ? '● In office' : '○ Away from office'}
          </Text>
          {!workDay && <Text style={S.offTag}>Day off</Text>}
        </View>
        {inside && <Text style={S.sub}>since {fmtTime(last.start)}</Text>}
        <Text style={S.bigNumber}>{fmtDuration(todayMs)}</Text>
        {workDay ? (
          <>
            <Text style={S.sub}>today · target {fmtDuration(dayTarget)}</Text>
            <Progress ms={todayMs} target={dayTarget} />
          </>
        ) : (
          <Text style={S.sub}>today · not a working day (time is still recorded)</Text>
        )}
      </View>

      <View style={S.card}>
        <TargetLine label="This week" ms={weekMs} target={weeklyTargetMs(settings)} />
        <View style={{ height: 14 }} />
        <TargetLine label={`This month (${MONTH_NAMES[new Date(now).getMonth()]})`} ms={monthMs} target={monthlyTargetMs(settings, month)} />
      </View>

      <View style={S.row}>
        <Btn style={S.flex} title="Check now" variant="outline" onPress={onCheck} />
        {inside ? (
          <Btn style={S.flex} title="Check out" variant="outline" onPress={onManualOut} />
        ) : (
          <Btn style={S.flex} title="Check in manually" variant="outline" onPress={onManualIn} />
        )}
      </View>
      {lastCheck && (
        <Text style={S.hint}>
          {lastCheck.error
            ? `Location check failed: ${lastCheck.error}`
            : `Last location check ${fmtTime(lastCheck.at)}: ${lastCheck.distance} m from office (±${lastCheck.accuracy} m)${lastCheck.result ? `, ${lastCheck.result}` : ''}. Checked automatically every ${fmtInterval(settings.checkIntervalSec || 60)} by GPS. Leaving is only recorded after two readings confirm it.`}
        </Text>
      )}

      <Text style={S.section}>Today's sessions</Text>
      <View style={S.card}>
        {todays.length === 0 && <Text style={S.sub}>No office time recorded yet today.</Text>}
        {todays.map((s) => (
          <Pressable key={s.id} onLongPress={() => onDelete(s.id)} style={S.listRow}>
            <Text style={S.listMain}>
              {fmtTime(s.start)} → {s.end == null ? 'now' : fmtTime(s.end)}
            </Text>
            <View style={{ alignItems: 'flex-end', flexShrink: 1 }}>
              <Text style={S.listSide}>
                {fmtDuration((s.end == null ? now : s.end) - s.start)}
                {s.source === 'manual' ? ' ✎' : ''}
              </Text>
              {!!s.endReason && <Text style={[S.hint, { marginTop: 2, marginBottom: 0, textAlign: 'right' }]}>{s.endReason}</Text>}
            </View>
          </Pressable>
        ))}
        {todays.length > 0 && <Text style={S.hint}>Long-press a session to join it with the previous one or delete it.</Text>}
      </View>
    </View>
  );
}

// ---------------------------------------------------------------- Reports
function ReportsScreen({ office, sessions, settings, now }) {
  const { C, S } = useTheme();
  const [mode, setMode] = useState('daily');

  let data;
  if (mode === 'daily') {
    data = dailyTotals(sessions, settings, 7, now).map((d) => ({
      key: d.start,
      label: DAY_NAMES[new Date(d.start).getDay()],
      title: fmtDay(d.start),
      ms: d.ms,
      target: d.target,
      off: !d.workDay,
      extra: '',
    }));
  } else if (mode === 'weekly') {
    data = weeklyTotals(sessions, settings, 6, now).map((w) => ({
      key: w.start,
      label: `${new Date(w.start).getDate()}/${new Date(w.start).getMonth() + 1}`,
      title: `Week of ${fmtDay(w.start)}`,
      ms: w.ms,
      target: w.target,
      off: false,
      extra: `${w.daysWorked} days`,
    }));
  } else {
    data = monthlyTotals(sessions, settings, 6, now).map((m) => ({
      key: m.start,
      label: MONTH_NAMES[new Date(m.start).getMonth()],
      title: fmtMonth(m.start),
      ms: m.ms,
      target: m.target,
      off: false,
      extra: `${m.daysWorked} days`,
    }));
  }

  const total = data.reduce((a, b) => a + b.ms, 0);
  const targetTotal = data.reduce((a, b) => a + b.target, 0);
  const max = Math.max(1, ...data.map((d) => Math.max(d.ms, d.target)));
  const met = data.filter((d) => d.target > 0 && d.ms >= d.target).length;
  const counted = data.filter((d) => d.target > 0).length;
  const unit = mode === 'daily' ? 'working days' : mode === 'weekly' ? 'weeks' : 'months';

  const share = async () => {
    const text = buildTextReport(sessions, settings, office.name, now);
    await Share.share({ message: `${text}\n\nAll sessions (CSV):\n${buildCSV(sessions, now)}` });
  };

  return (
    <View>
      <View style={S.wrapRow}>
        <Chip label="Daily" active={mode === 'daily'} onPress={() => setMode('daily')} />
        <Chip label="Weekly" active={mode === 'weekly'} onPress={() => setMode('weekly')} />
        <Chip label="Monthly" active={mode === 'monthly'} onPress={() => setMode('monthly')} />
      </View>

      <View style={S.row}>
        <Stat label="Total" value={fmtDuration(total)} />
        <Stat label="Target" value={fmtDuration(targetTotal)} />
        <Stat label="Achieved" value={targetTotal ? `${Math.round((total / targetTotal) * 100)}%` : '–'} />
      </View>

      <View style={S.card}>
        <View style={S.chart}>
          {data.map((d) => (
            <View key={d.key} style={S.barCol}>
              <Text style={S.barValue}>{d.ms > 0 ? (d.ms / 3600000).toFixed(mode === 'monthly' ? 0 : 1) : ''}</Text>
              <View style={S.barArea}>
                {d.target > 0 && <View style={[S.targetMark, { bottom: `${(d.target / max) * 100}%` }]} />}
                <View
                  style={[
                    S.bar,
                    {
                      height: `${(d.ms / max) * 100}%`,
                      backgroundColor: d.off ? C.off : d.target > 0 && d.ms >= d.target ? C.green : C.primary,
                    },
                  ]}
                />
              </View>
              <Text style={[S.barLabel, d.off && { color: C.off }]}>{d.label}</Text>
            </View>
          ))}
        </View>
        <Text style={S.hint}>
          Hours per {mode === 'daily' ? 'day' : mode === 'weekly' ? 'week' : 'month'}. Line = target. Green = target reached
          {mode === 'daily' ? ', grey = day off' : ''}. Target met on {met} of {counted} {unit}.
        </Text>
      </View>

      <View style={S.card}>
        {data
          .slice()
          .reverse()
          .map((d) => (
            <View key={d.key} style={S.listRow}>
              <Text style={S.listMain}>{d.title}</Text>
              <Text style={S.listSide}>
                {fmtDuration(d.ms)}
                {d.off ? ' · off' : ` / ${fmtDuration(d.target)}`}
                {d.extra ? ` · ${d.extra}` : ''}
              </Text>
            </View>
          ))}
      </View>

      <Btn title="Share report" onPress={share} />
    </View>
  );
}

// ---------------------------------------------------------------- Settings
function SettingsScreen({ office, settings, now, tracking, perm, onChangeOffice, onRadius, onSettings, onToggleTracking, onClear }) {
  const { S } = useTheme();
  const set = (patch) => onSettings({ ...settings, ...patch });
  const autoWeekly = settings.dailyTarget * settings.workDays.length;
  const weekly = settings.weeklyTarget != null ? settings.weeklyTarget : autoWeekly;
  const autoMonthly = monthlyTargetMs({ ...settings, monthlyTarget: null }, startOfMonth(now)) / 3600000;
  const monthly = settings.monthlyTarget != null ? settings.monthlyTarget : autoMonthly;
  const theme = settings.theme || 'system';
  const [showTerms, setShowTerms] = useState(false);

  return (
    <View>
      <Text style={S.section}>Appearance</Text>
      <View style={S.wrapRow}>
        <Chip label="System" active={theme === 'system'} onPress={() => set({ theme: 'system' })} />
        <Chip label="☀️ Light" active={theme === 'light'} onPress={() => set({ theme: 'light' })} />
        <Chip label="🌙 Dark" active={theme === 'dark'} onPress={() => set({ theme: 'dark' })} />
      </View>

      <Text style={S.section}>Office</Text>
      <View style={S.card}>
        <Text style={S.listMain}>{office.name}</Text>
        <Text style={S.sub}>
          {office.latitude.toFixed(5)}, {office.longitude.toFixed(5)}
        </Text>
        <RadiusEditor value={office.radius} onSave={onRadius} />
        <Btn title="Change office location" variant="outline" onPress={onChangeOffice} />
      </View>

      <Text style={S.section}>Working days</Text>
      <View style={S.card}>
        <DayPicker value={settings.workDays} onChange={(workDays) => set({ workDays })} weekStartsOn={settings.weekStartsOn} />
        <Text style={S.hint}>Days off are not counted against your targets. Time at the office on those days is still recorded.</Text>
      </View>

      <Text style={S.section}>Targets</Text>
      <View style={S.card}>
        <Text style={S.label}>Daily (each working day)</Text>
        <Stepper
          value={fmtHours(settings.dailyTarget)}
          onMinus={() => set({ dailyTarget: Math.max(0.5, settings.dailyTarget - 0.5) })}
          onPlus={() => set({ dailyTarget: Math.min(16, settings.dailyTarget + 0.5) })}
        />

        <View style={[S.spread, { marginTop: 12 }]}>
          <Text style={S.label}>Weekly</Text>
          <Chip label={settings.weeklyTarget == null ? 'Auto ✓' : 'Use auto'} active={settings.weeklyTarget == null} onPress={() => set({ weeklyTarget: null })} />
        </View>
        <Stepper
          value={fmtHours(weekly)}
          onMinus={() => set({ weeklyTarget: Math.max(1, weekly - 1) })}
          onPlus={() => set({ weeklyTarget: Math.min(100, weekly + 1) })}
        />
        <Text style={S.hint}>Auto = daily target × {settings.workDays.length} working days = {fmtHours(autoWeekly)}</Text>

        <View style={[S.spread, { marginTop: 12 }]}>
          <Text style={S.label}>Monthly</Text>
          <Chip label={settings.monthlyTarget == null ? 'Auto ✓' : 'Use auto'} active={settings.monthlyTarget == null} onPress={() => set({ monthlyTarget: null })} />
        </View>
        <Stepper
          value={fmtHours(monthly)}
          onMinus={() => set({ monthlyTarget: Math.max(5, Math.round(monthly) - 5) })}
          onPlus={() => set({ monthlyTarget: Math.min(400, Math.round(monthly) + 5) })}
        />
        <Text style={S.hint}>Auto = daily target × working days in each month ({fmtHours(autoMonthly)} this month)</Text>
      </View>

      <Text style={S.section}>Week starts on</Text>
      <View style={S.wrapRow}>
        {DAY_NAMES.map((d, i) => (
          <Chip key={d} label={d} active={settings.weekStartsOn === i} onPress={() => set({ weekStartsOn: i })} />
        ))}
      </View>

      <Text style={S.section}>Automatic location check</Text>
      <View style={S.card}>
        <Text style={S.listMain}>{tracking ? `On — GPS check every ${fmtInterval(settings.checkIntervalSec || 60)}` : 'Off'}</Text>
        <Text style={[S.label, { marginTop: 8 }]}>Check location every</Text>
        <View style={S.wrapRow}>
          {[15, 30, 60, 120, 300].map((sec) => (
            <Chip key={sec} label={fmtInterval(sec)} active={(settings.checkIntervalSec || 60) === sec} onPress={() => set({ checkIntervalSec: sec })} />
          ))}
        </View>
        <Text style={S.hint}>Uses GPS, so no Wi-Fi or mobile data is needed. More frequent checks use more battery; 1 min is a good balance.</Text>
        <Text style={S.sub}>Background location: {perm.background ? 'Allowed' : 'Not allowed'}</Text>
        <Btn title={tracking ? 'Pause tracking' : 'Turn tracking on'} variant="outline" onPress={onToggleTracking} />
      </View>

      <Text style={S.section}>Notification bar</Text>
      <View style={S.card}>
        <Text style={S.sub}>Show today's, this week's and this month's office time in WorkPin's notification. When hidden, it just says "Tracking your office time".</Text>
        <View style={[S.wrapRow, { marginTop: 8 }]}>
          <Chip
            label="Show"
            active={settings.showNotification !== false}
            onPress={async () => {
              await setupNotifications();
              set({ showNotification: true });
            }}
          />
          <Chip label="Hide" active={settings.showNotification === false} onPress={() => set({ showNotification: false })} />
        </View>
      </View>

      <CheckLog />

      <Text style={S.section}>Background running</Text>
      <View style={S.card}>
        <Text style={S.sub}>If tracking stops when the phone is idle, set WorkPin to "Don't optimise" / "Unrestricted".</Text>
        <Btn title="Open battery settings" variant="outline" onPress={openBatterySettings} />
      </View>

      <Text style={S.section}>Terms & privacy</Text>
      <Btn title={showTerms ? 'Hide terms' : 'View terms & what is tracked'} variant="outline" onPress={() => setShowTerms(!showTerms)} />
      {showTerms && (
        <View style={{ marginTop: 12 }}>
          <TermsContent />
        </View>
      )}

      <Text style={S.section}>Data</Text>
      <Text style={S.hint}>All data stays on this phone only. Nothing is uploaded.</Text>
      <Btn title="Erase all data" variant="danger" onPress={onClear} />
    </View>
  );
}

// ---------------------------------------------------------------- Small UI pieces
function CheckLog() {
  const { S } = useTheme();
  const [open, setOpen] = useState(false);
  const [log, setLog] = useState([]);
  const toggle = async () => {
    if (!open) setLog((await getCheckLog()).slice().reverse());
    setOpen(!open);
  };
  return (
    <>
      <Text style={S.section}>Recent location checks</Text>
      <Btn title={open ? 'Hide recent checks' : 'Show recent location checks'} variant="outline" onPress={toggle} />
      {open && (
        <View style={[S.card, { marginTop: 12 }]}>
          {log.length === 0 && <Text style={S.sub}>No checks yet.</Text>}
          {log.map((c, i) => (
            <View key={`${c.at}-${i}`} style={S.listRow}>
              <Text style={S.listMain}>{fmtTime(c.at)}</Text>
              <Text style={[S.listSide, { flexShrink: 1, textAlign: 'right' }]}>
                {c.distance != null ? `${c.distance} m (±${c.accuracy} m) · ` : ''}
                {c.result || (c.inside ? 'inside' : 'outside')}
              </Text>
            </View>
          ))}
          <Text style={S.hint}>The last 40 checks. Use this to see why a session started or ended.</Text>
        </View>
      )}
    </>
  );
}

function RadiusEditor({ value, onSave }) {
  const { C, S } = useTheme();
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const n = parseInt(text, 10);
  const changed = n !== value;
  const save = () => {
    if (!(n >= MIN_RADIUS && n <= MAX_RADIUS)) {
      return Alert.alert('Check the distance limit', `Enter a distance between ${MIN_RADIUS} m and ${MAX_RADIUS} m.`);
    }
    onSave(n);
    Alert.alert('Saved', `Distance limit is now ${n} m.`);
  };
  return (
    <>
      <Text style={S.label}>Distance limit (metres)</Text>
      <View style={[S.row, { alignItems: 'center' }]}>
        <TextInput
          style={[S.input, S.flex, { marginTop: 0 }]}
          value={text}
          onChangeText={(v) => setText(v.replace(/[^0-9]/g, ''))}
          keyboardType="number-pad"
          maxLength={4}
          placeholder="Distance"
          placeholderTextColor={C.sub}
        />
        <Btn title="Save" onPress={save} disabled={!changed} style={{ marginTop: 0, width: 90 }} />
      </View>
      <Text style={S.hint}>You count as "in office" within this distance of the office location.</Text>
    </>
  );
}

function DayPicker({ value, onChange, weekStartsOn }) {
  const { S } = useTheme();
  const toggle = (d) => {
    if (value.includes(d)) {
      if (value.length === 1) return Alert.alert('Keep at least one working day');
      onChange(value.filter((x) => x !== d));
    } else onChange([...value, d].sort());
  };
  return (
    <View style={S.wrapRow}>
      {orderedDays(weekStartsOn).map((d) => (
        <Chip key={d} label={DAY_NAMES[d]} active={value.includes(d)} onPress={() => toggle(d)} />
      ))}
    </View>
  );
}

function Stepper({ value, onMinus, onPlus }) {
  const { S } = useTheme();
  return (
    <View style={[S.row, { alignItems: 'center' }]}>
      <Btn title="−" variant="outline" onPress={onMinus} style={S.stepBtn} />
      <Text style={S.stepValue}>{value}</Text>
      <Btn title="+" variant="outline" onPress={onPlus} style={S.stepBtn} />
    </View>
  );
}

function Progress({ ms, target }) {
  const { C, S } = useTheme();
  const pct = target > 0 ? Math.min(1, ms / target) : 0;
  return (
    <>
      <View style={S.progressTrack}>
        <View style={[S.progressFill, { width: `${pct * 100}%`, backgroundColor: pct >= 1 ? C.green : C.primary }]} />
      </View>
      {target > 0 &&
        (ms < target ? (
          <Text style={S.hint}>{fmtDuration(target - ms)} left to reach the target</Text>
        ) : (
          <Text style={[S.hint, { color: C.green }]}>Target reached ✓</Text>
        ))}
    </>
  );
}

function TargetLine({ label, ms, target }) {
  const { S } = useTheme();
  return (
    <View>
      <View style={S.spread}>
        <Text style={S.listMain}>{label}</Text>
        <Text style={S.listSide}>
          {fmtDuration(ms)} / {fmtDuration(target)}
        </Text>
      </View>
      <Progress ms={ms} target={target} />
    </View>
  );
}

function Btn({ title, onPress, variant = 'primary', disabled, style }) {
  const { S } = useTheme();
  const v = {
    primary: [S.btnPrimary, S.btnTextLight],
    outline: [S.btnOutline, S.btnTextDark],
    ghost: [null, S.btnTextDark],
    danger: [S.btnDanger, S.btnTextLight],
  }[variant];
  return (
    <Pressable onPress={onPress} disabled={disabled} style={[S.btn, v[0], disabled && { opacity: 0.5 }, style]}>
      <Text style={[S.btnText, v[1]]}>{title}</Text>
    </Pressable>
  );
}

function Chip({ label, active, onPress }) {
  const { S } = useTheme();
  return (
    <Pressable onPress={onPress} style={[S.chip, active && S.chipActive]}>
      <Text style={[S.chipText, active && { color: '#fff' }]}>{label}</Text>
    </Pressable>
  );
}

function Stat({ label, value }) {
  const { S } = useTheme();
  return (
    <View style={[S.card, S.flex, { padding: 12 }]}>
      <Text style={S.sub}>{label}</Text>
      <Text style={[S.bigNumber, { fontSize: 20, marginTop: 4 }]}>{value}</Text>
    </View>
  );
}

// ---------------------------------------------------------------- Styles
function makeStyles(C) {
  return StyleSheet.create({
    screen: { flex: 1, backgroundColor: C.bg },
    header: { paddingHorizontal: 20, paddingTop: 44, paddingBottom: 12, backgroundColor: C.card, borderBottomWidth: 1, borderColor: C.grey },
    headerTitle: { fontSize: 22, fontWeight: '700', color: C.text },
    headerSub: { fontSize: 14, color: C.sub },
    body: { padding: 16, paddingBottom: 40 },
    bigTitle: { fontSize: 26, fontWeight: '700', color: C.text, marginTop: 40, marginBottom: 6 },
    card: { backgroundColor: C.card, borderRadius: 14, padding: 16, marginBottom: 12 },
    row: { flexDirection: 'row', gap: 8, marginBottom: 8 },
    wrapRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 4 },
    spread: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
    flex: { flex: 1 },
    label: { fontSize: 14, fontWeight: '600', color: C.text, marginTop: 12, marginBottom: 6 },
    sub: { fontSize: 14, color: C.sub },
    hint: { fontSize: 12, color: C.sub, marginTop: 6, marginBottom: 6 },
    section: { fontSize: 13, fontWeight: '700', color: C.sub, textTransform: 'uppercase', marginTop: 12, marginBottom: 6 },
    input: { borderWidth: 1, borderColor: C.grey, borderRadius: 10, padding: 12, fontSize: 16, color: C.text, marginTop: 6, backgroundColor: C.input },
    status: { fontSize: 16, fontWeight: '700' },
    offTag: { fontSize: 12, fontWeight: '700', color: C.sub, backgroundColor: C.grey, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 10, overflow: 'hidden' },
    bigNumber: { fontSize: 44, fontWeight: '800', color: C.text, marginTop: 8 },
    progressTrack: { height: 10, borderRadius: 5, backgroundColor: C.grey, marginTop: 10, overflow: 'hidden' },
    progressFill: { height: 10 },
    warn: { backgroundColor: C.amberBg, borderRadius: 12, padding: 12, marginBottom: 12 },
    warnText: { color: C.amber, fontSize: 14 },
    listRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 10, borderBottomWidth: 1, borderColor: C.line },
    listMain: { fontSize: 15, color: C.text, fontWeight: '600' },
    listSide: { fontSize: 14, color: C.sub },
    chart: { flexDirection: 'row', height: 180, alignItems: 'flex-end', gap: 6 },
    barCol: { flex: 1, alignItems: 'center', height: '100%' },
    barValue: { fontSize: 10, color: C.sub, height: 14 },
    barArea: { flex: 1, width: '100%', justifyContent: 'flex-end' },
    bar: { width: '100%', borderTopLeftRadius: 6, borderTopRightRadius: 6, minHeight: 2 },
    targetMark: { position: 'absolute', left: -2, right: -2, height: 2, backgroundColor: C.text, zIndex: 1 },
    barLabel: { fontSize: 11, color: C.sub, marginTop: 4 },
    tabBar: { flexDirection: 'row', backgroundColor: C.card, borderTopWidth: 1, borderColor: C.grey, paddingBottom: 20 },
    tabBtn: { flex: 1, paddingVertical: 14, alignItems: 'center' },
    tabText: { fontSize: 15, color: C.sub, fontWeight: '600' },
    btn: { borderRadius: 12, paddingVertical: 14, paddingHorizontal: 16, alignItems: 'center', marginTop: 8 },
    btnPrimary: { backgroundColor: C.primary },
    btnOutline: { borderWidth: 1.5, borderColor: C.primary, backgroundColor: C.card },
    btnDanger: { backgroundColor: C.red },
    btnText: { fontSize: 15, fontWeight: '700' },
    btnTextLight: { color: '#fff' },
    btnTextDark: { color: C.primary },
    stepBtn: { width: 56, marginTop: 0 },
    stepValue: { flex: 1, textAlign: 'center', fontSize: 24, fontWeight: '800', color: C.text },
    checkbox: { width: 26, height: 26, borderRadius: 6, borderWidth: 2, borderColor: C.sub, alignItems: 'center', justifyContent: 'center', marginRight: 4 },
    chip: { paddingVertical: 8, paddingHorizontal: 14, borderRadius: 20, backgroundColor: C.card, borderWidth: 1, borderColor: C.grey },
    chipActive: { backgroundColor: C.primary, borderColor: C.primary },
    chipText: { fontSize: 14, color: C.text, fontWeight: '600' },
  });
}
