import React, { useCallback, useEffect, useState } from 'react';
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
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import {
  clearAll,
  deleteSession,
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
  requestPermissions,
  startTracking,
  stopTracking,
} from './src/tracking';
import {
  DAY_NAMES,
  buildCSV,
  buildTextReport,
  dailyTotals,
  fmtDay,
  fmtDuration,
  fmtTime,
  overlapMs,
  sessionsForDay,
  startOfDay,
  addDays,
  weeklyTotals,
} from './src/reports';

const C = {
  bg: '#F4F6F8',
  card: '#FFFFFF',
  text: '#1B2430',
  sub: '#667085',
  primary: '#2563EB',
  green: '#16A34A',
  greenBg: '#DCFCE7',
  grey: '#E5E7EB',
  red: '#DC2626',
  amberBg: '#FEF3C7',
  amber: '#92400E',
};

// ---------------------------------------------------------------- App root
export default function App() {
  const [loaded, setLoaded] = useState(false);
  const [office, setOffice] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [settings, setSettings] = useState({ targetHours: 8, weekStartsOn: 0 });
  const [tracking, setTracking] = useState(false);
  const [perm, setPerm] = useState({ foreground: false, background: false });
  const [tab, setTab] = useState('today');
  const [editingOffice, setEditingOffice] = useState(false);
  const [lastCheck, setLastCheck] = useState(null);
  const [now, setNow] = useState(Date.now());

  const reload = useCallback(async () => {
    const [o, s, st, tr, p] = await Promise.all([
      getOffice(),
      getSessions(),
      getSettings(),
      isTracking(),
      getPermissionState(),
    ]);
    setOffice(o);
    setSessions(s);
    setSettings(st);
    setTracking(tr);
    setPerm(p);
    setNow(Date.now());
    setLoaded(true);
    return o;
  }, []);

  const verifyLocation = useCallback(
    async (o) => {
      if (!o) return;
      try {
        const res = await checkNow(o);
        setLastCheck({ ...res, at: Date.now() });
      } catch (e) {
        setLastCheck({ error: e.message, at: Date.now() });
      }
      setSessions(await getSessions());
    },
    []
  );

  // Initial load + re-check each time the app comes to the foreground.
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

  if (!loaded) return <SafeAreaView style={styles.screen} />;

  if (!office || editingOffice) {
    return (
      <SetupScreen
        existing={office}
        onCancel={office ? () => setEditingOffice(false) : null}
        onSaved={async (o) => {
          setEditingOffice(false);
          const fresh = await reload();
          verifyLocation(fresh || o);
        }}
      />
    );
  }

  const common = { office, sessions, settings, now, tracking, perm };

  return (
    <SafeAreaView style={styles.screen}>
      <StatusBar style="dark" />
      <View style={styles.header}>
        <Text style={styles.headerTitle}>Office Time</Text>
        <Text style={styles.headerSub}>{office.name}</Text>
      </View>

      <ScrollView contentContainerStyle={styles.body}>
        {tab === 'today' && (
          <TodayScreen
            {...common}
            lastCheck={lastCheck}
            onCheck={() => verifyLocation(office)}
            onManualIn={async () => setSessions(await markEnter(Date.now(), 'manual'))}
            onManualOut={async () => setSessions(await markExit(Date.now()))}
            onDelete={(id) =>
              Alert.alert('Delete this session?', 'It will be removed from your reports.', [
                { text: 'Cancel', style: 'cancel' },
                {
                  text: 'Delete',
                  style: 'destructive',
                  onPress: async () => setSessions(await deleteSession(id)),
                },
              ])
            }
            onFix={async () => {
              const r = await requestPermissions();
              if (r.ok) {
                await startTracking(office);
              } else {
                Alert.alert(
                  'Location permission needed',
                  'Please allow location "All the time" (Android) or "Always" (iPhone) in Settings so the app can count your hours when it is closed.',
                  [
                    { text: 'Later', style: 'cancel' },
                    { text: 'Open Settings', onPress: () => Linking.openSettings() },
                  ]
                );
              }
              reload();
            }}
          />
        )}
        {tab === 'reports' && <ReportsScreen {...common} />}
        {tab === 'settings' && (
          <SettingsScreen
            {...common}
            onChangeOffice={() => setEditingOffice(true)}
            onSettings={async (s) => {
              await saveSettings(s);
              setSettings(s);
            }}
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
              Alert.alert('Erase everything?', 'This deletes your office and all recorded hours on this phone.', [
                { text: 'Cancel', style: 'cancel' },
                {
                  text: 'Erase',
                  style: 'destructive',
                  onPress: async () => {
                    await stopTracking();
                    await clearAll();
                    reload();
                  },
                },
              ])
            }
          />
        )}
      </ScrollView>

      <View style={styles.tabBar}>
        {[
          ['today', 'Today'],
          ['reports', 'Reports'],
          ['settings', 'Settings'],
        ].map(([key, label]) => (
          <Pressable key={key} style={styles.tabBtn} onPress={() => setTab(key)}>
            <Text style={[styles.tabText, tab === key && styles.tabTextActive]}>{label}</Text>
          </Pressable>
        ))}
      </View>
    </SafeAreaView>
  );
}

// ---------------------------------------------------------------- Setup
function SetupScreen({ existing, onSaved, onCancel }) {
  const [name, setName] = useState(existing ? existing.name : '');
  const [lat, setLat] = useState(existing ? String(existing.latitude) : '');
  const [lng, setLng] = useState(existing ? String(existing.longitude) : '');
  const [radius, setRadius] = useState(existing ? existing.radius : 150);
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
    setBusy(true);
    try {
      const office = { name: name.trim(), latitude, longitude, radius };
      await saveOffice(office);
      const r = await requestPermissions();
      if (r.ok) {
        await startTracking(office);
      } else {
        Alert.alert(
          'Background location is off',
          'Your office is saved, but hours will only be counted while the app is open. Choose "Allow all the time" / "Always" in Settings to track automatically.',
          [{ text: 'OK' }, { text: 'Open Settings', onPress: () => Linking.openSettings() }]
        );
      }
      onSaved(office);
    } catch (e) {
      Alert.alert('Could not start tracking', e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <SafeAreaView style={styles.screen}>
      <StatusBar style="dark" />
      <ScrollView contentContainerStyle={styles.body}>
        <Text style={styles.bigTitle}>{existing ? 'Change office' : 'Set up your office'}</Text>
        <Text style={styles.sub}>
          The app records time automatically whenever your phone is inside the office area.
        </Text>

        <View style={styles.card}>
          <Text style={styles.label}>Office name</Text>
          <TextInput style={styles.input} value={name} onChangeText={setName} placeholder="e.g. UAP Campus" />

          <Text style={styles.label}>Office location</Text>
          <Btn title={busy ? 'Getting location…' : '📍 Use my current location'} onPress={useHere} disabled={busy} />
          {accuracy != null && <Text style={styles.hint}>GPS accuracy about ±{accuracy} m</Text>}
          <Text style={styles.hint}>Not at the office now? Paste coordinates from Google Maps (long-press the building → copy).</Text>
          <View style={styles.row}>
            <TextInput style={[styles.input, styles.flex]} value={lat} onChangeText={onLatChange} placeholder="Latitude" keyboardType="numbers-and-punctuation" />
            <TextInput style={[styles.input, styles.flex]} value={lng} onChangeText={setLng} placeholder="Longitude" keyboardType="numbers-and-punctuation" />
          </View>

          <Text style={styles.label}>Office area radius</Text>
          <View style={styles.row}>
            {[100, 150, 250, 400].map((r) => (
              <Chip key={r} label={`${r} m`} active={radius === r} onPress={() => setRadius(r)} />
            ))}
          </View>
          <Text style={styles.hint}>150 m suits most buildings. Use a larger value for big campuses.</Text>
        </View>

        <Btn title={busy ? 'Saving…' : 'Save and start tracking'} onPress={save} disabled={busy} />
        {onCancel && <Btn title="Cancel" variant="ghost" onPress={onCancel} />}
      </ScrollView>
    </SafeAreaView>
  );
}

// ---------------------------------------------------------------- Today
function TodayScreen({ sessions, settings, now, tracking, perm, lastCheck, onCheck, onManualIn, onManualOut, onDelete, onFix }) {
  const today = startOfDay(now);
  const todayMs = overlapMs(sessions, today, addDays(today, 1), now);
  const last = sessions[sessions.length - 1];
  const inside = last && last.end == null;
  const targetMs = settings.targetHours * 3600000;
  const pct = Math.min(1, todayMs / targetMs);
  const todays = sessionsForDay(sessions, today);

  return (
    <View>
      {(!tracking || !perm.background) && (
        <Pressable style={styles.warn} onPress={onFix}>
          <Text style={styles.warnText}>
            ⚠️ Automatic tracking is off. Tap here and allow location “All the time” so hours are counted while the app is closed.
          </Text>
        </Pressable>
      )}

      <View style={[styles.card, { backgroundColor: inside ? C.greenBg : C.card }]}>
        <Text style={[styles.status, { color: inside ? C.green : C.sub }]}>
          {inside ? '● In office' : '○ Away from office'}
        </Text>
        {inside && <Text style={styles.sub}>since {fmtTime(last.start)}</Text>}
        <Text style={styles.bigNumber}>{fmtDuration(todayMs)}</Text>
        <Text style={styles.sub}>today · target {settings.targetHours}h</Text>
        <View style={styles.progressTrack}>
          <View style={[styles.progressFill, { width: `${pct * 100}%` }]} />
        </View>
        {todayMs < targetMs ? (
          <Text style={styles.hint}>{fmtDuration(targetMs - todayMs)} left to reach your target</Text>
        ) : (
          <Text style={[styles.hint, { color: C.green }]}>Target reached ✓</Text>
        )}
      </View>

      <View style={styles.row}>
        <Btn style={styles.flex} title="Check location now" variant="outline" onPress={onCheck} />
        {inside ? (
          <Btn style={styles.flex} title="Check out" variant="outline" onPress={onManualOut} />
        ) : (
          <Btn style={styles.flex} title="Check in manually" variant="outline" onPress={onManualIn} />
        )}
      </View>
      {lastCheck && (
        <Text style={styles.hint}>
          {lastCheck.error
            ? `Location check failed: ${lastCheck.error}`
            : `Last check ${fmtTime(lastCheck.at)} — ${lastCheck.distance} m from office (±${lastCheck.accuracy} m)`}
        </Text>
      )}

      <Text style={styles.section}>Today's sessions</Text>
      <View style={styles.card}>
        {todays.length === 0 && <Text style={styles.sub}>No office time recorded yet today.</Text>}
        {todays.map((s) => (
          <Pressable key={s.id} onLongPress={() => onDelete(s.id)} style={styles.listRow}>
            <Text style={styles.listMain}>
              {fmtTime(s.start)} → {s.end == null ? 'now' : fmtTime(s.end)}
            </Text>
            <Text style={styles.listSide}>
              {fmtDuration((s.end == null ? now : s.end) - s.start)}
              {s.source === 'manual' ? ' ✎' : ''}
            </Text>
          </Pressable>
        ))}
        {todays.length > 0 && <Text style={styles.hint}>Long-press a session to delete it.</Text>}
      </View>
    </View>
  );
}

// ---------------------------------------------------------------- Reports
function ReportsScreen({ office, sessions, settings, now }) {
  const [mode, setMode] = useState('daily');
  const targetMs = settings.targetHours * 3600000;

  const data =
    mode === 'daily'
      ? dailyTotals(sessions, 7, now).map((d) => ({
          key: d.start,
          label: DAY_NAMES[new Date(d.start).getDay()],
          title: fmtDay(d.start),
          ms: d.ms,
          extra: '',
        }))
      : weeklyTotals(sessions, 6, settings.weekStartsOn, now).map((w) => ({
          key: w.start,
          label: `${new Date(w.start).getDate()}/${new Date(w.start).getMonth() + 1}`,
          title: `Week of ${fmtDay(w.start)}`,
          ms: w.ms,
          extra: `${w.daysWorked} days`,
        }));

  const total = data.reduce((a, b) => a + b.ms, 0);
  const worked = data.filter((d) => d.ms > 0);
  const avg = worked.length ? total / worked.length : 0;
  const refLine = mode === 'daily' ? targetMs : targetMs * 5;
  const max = Math.max(refLine, ...data.map((d) => d.ms), 1);

  const share = async () => {
    const text = buildTextReport(sessions, settings, office.name, now);
    await Share.share({ message: `${text}\n\nAll sessions (CSV):\n${buildCSV(sessions, now)}` });
  };

  return (
    <View>
      <View style={styles.row}>
        <Chip label="Daily (7 days)" active={mode === 'daily'} onPress={() => setMode('daily')} />
        <Chip label="Weekly (6 weeks)" active={mode === 'weekly'} onPress={() => setMode('weekly')} />
      </View>

      <View style={styles.row}>
        <Stat label={mode === 'daily' ? 'This 7 days' : 'This 6 weeks'} value={fmtDuration(total)} />
        <Stat label={mode === 'daily' ? 'Avg per work day' : 'Avg per week'} value={fmtDuration(avg)} />
      </View>

      <View style={styles.card}>
        <View style={styles.chart}>
          {data.map((d) => (
            <View key={d.key} style={styles.barCol}>
              <Text style={styles.barValue}>{d.ms > 0 ? (d.ms / 3600000).toFixed(1) : ''}</Text>
              <View style={styles.barArea}>
                <View
                  style={[
                    styles.bar,
                    { height: `${(d.ms / max) * 100}%`, backgroundColor: d.ms >= refLine ? C.green : C.primary },
                  ]}
                />
              </View>
              <Text style={styles.barLabel}>{d.label}</Text>
            </View>
          ))}
        </View>
        <Text style={styles.hint}>
          Hours per {mode === 'daily' ? 'day' : 'week'}. Green = reached target ({mode === 'daily' ? `${settings.targetHours}h/day` : `${settings.targetHours * 5}h/week`}).
        </Text>
      </View>

      <View style={styles.card}>
        {data
          .slice()
          .reverse()
          .map((d) => (
            <View key={d.key} style={styles.listRow}>
              <Text style={styles.listMain}>{d.title}</Text>
              <Text style={styles.listSide}>
                {fmtDuration(d.ms)}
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
function SettingsScreen({ office, settings, tracking, perm, onChangeOffice, onSettings, onToggleTracking, onClear }) {
  return (
    <View>
      <Text style={styles.section}>Office</Text>
      <View style={styles.card}>
        <Text style={styles.listMain}>{office.name}</Text>
        <Text style={styles.sub}>
          {office.latitude.toFixed(5)}, {office.longitude.toFixed(5)} · radius {office.radius} m
        </Text>
        <Btn title="Change office location" variant="outline" onPress={onChangeOffice} />
      </View>

      <Text style={styles.section}>Tracking</Text>
      <View style={styles.card}>
        <Text style={styles.listMain}>Automatic tracking: {tracking ? 'On' : 'Off'}</Text>
        <Text style={styles.sub}>Background location: {perm.background ? 'Allowed' : 'Not allowed'}</Text>
        <Btn title={tracking ? 'Pause tracking' : 'Turn tracking on'} variant="outline" onPress={onToggleTracking} />
      </View>

      <Text style={styles.section}>Daily target</Text>
      <View style={[styles.card, styles.row, { alignItems: 'center' }]}>
        <Btn title="−" variant="outline" onPress={() => onSettings({ ...settings, targetHours: Math.max(1, settings.targetHours - 0.5) })} />
        <Text style={[styles.bigNumber, styles.flex, { textAlign: 'center', fontSize: 28 }]}>{settings.targetHours} h</Text>
        <Btn title="+" variant="outline" onPress={() => onSettings({ ...settings, targetHours: Math.min(16, settings.targetHours + 0.5) })} />
      </View>

      <Text style={styles.section}>Week starts on</Text>
      <View style={[styles.row, { flexWrap: 'wrap' }]}>
        {DAY_NAMES.map((d, i) => (
          <Chip key={d} label={d} active={settings.weekStartsOn === i} onPress={() => onSettings({ ...settings, weekStartsOn: i })} />
        ))}
      </View>

      <Text style={styles.section}>Data</Text>
      <Text style={styles.hint}>All data stays on this phone only. Nothing is uploaded.</Text>
      <Btn title="Erase all data" variant="danger" onPress={onClear} />
    </View>
  );
}

// ---------------------------------------------------------------- Small UI pieces
function Btn({ title, onPress, variant = 'primary', disabled, style }) {
  const v = {
    primary: [styles.btnPrimary, styles.btnTextLight],
    outline: [styles.btnOutline, styles.btnTextDark],
    ghost: [null, styles.btnTextDark],
    danger: [styles.btnDanger, styles.btnTextLight],
  }[variant];
  return (
    <Pressable onPress={onPress} disabled={disabled} style={[styles.btn, v[0], disabled && { opacity: 0.5 }, style]}>
      <Text style={[styles.btnText, v[1]]}>{title}</Text>
    </Pressable>
  );
}

function Chip({ label, active, onPress }) {
  return (
    <Pressable onPress={onPress} style={[styles.chip, active && styles.chipActive]}>
      <Text style={[styles.chipText, active && { color: '#fff' }]}>{label}</Text>
    </Pressable>
  );
}

function Stat({ label, value }) {
  return (
    <View style={[styles.card, styles.flex]}>
      <Text style={styles.sub}>{label}</Text>
      <Text style={[styles.bigNumber, { fontSize: 24 }]}>{value}</Text>
    </View>
  );
}

// ---------------------------------------------------------------- Styles
const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg },
  header: { paddingHorizontal: 20, paddingTop: 44, paddingBottom: 12, backgroundColor: C.card, borderBottomWidth: 1, borderColor: C.grey },
  headerTitle: { fontSize: 22, fontWeight: '700', color: C.text },
  headerSub: { fontSize: 14, color: C.sub },
  body: { padding: 16, paddingBottom: 40 },
  bigTitle: { fontSize: 26, fontWeight: '700', color: C.text, marginTop: 40, marginBottom: 6 },
  card: { backgroundColor: C.card, borderRadius: 14, padding: 16, marginBottom: 12 },
  row: { flexDirection: 'row', gap: 8, marginBottom: 8 },
  flex: { flex: 1 },
  label: { fontSize: 14, fontWeight: '600', color: C.text, marginTop: 12, marginBottom: 6 },
  sub: { fontSize: 14, color: C.sub },
  hint: { fontSize: 12, color: C.sub, marginTop: 6, marginBottom: 6 },
  section: { fontSize: 13, fontWeight: '700', color: C.sub, textTransform: 'uppercase', marginTop: 12, marginBottom: 6 },
  input: { borderWidth: 1, borderColor: C.grey, borderRadius: 10, padding: 12, fontSize: 16, color: C.text, marginTop: 6, backgroundColor: '#FAFAFA' },
  status: { fontSize: 16, fontWeight: '700' },
  bigNumber: { fontSize: 44, fontWeight: '800', color: C.text, marginTop: 8 },
  progressTrack: { height: 10, borderRadius: 5, backgroundColor: C.grey, marginTop: 12, overflow: 'hidden' },
  progressFill: { height: 10, backgroundColor: C.green },
  warn: { backgroundColor: C.amberBg, borderRadius: 12, padding: 12, marginBottom: 12 },
  warnText: { color: C.amber, fontSize: 14 },
  listRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 10, borderBottomWidth: 1, borderColor: '#F1F2F4' },
  listMain: { fontSize: 15, color: C.text, fontWeight: '600' },
  listSide: { fontSize: 15, color: C.sub },
  chart: { flexDirection: 'row', height: 180, alignItems: 'flex-end', gap: 6 },
  barCol: { flex: 1, alignItems: 'center', height: '100%' },
  barValue: { fontSize: 10, color: C.sub, height: 14 },
  barArea: { flex: 1, width: '100%', justifyContent: 'flex-end' },
  bar: { width: '100%', borderTopLeftRadius: 6, borderTopRightRadius: 6, minHeight: 2 },
  barLabel: { fontSize: 11, color: C.sub, marginTop: 4 },
  tabBar: { flexDirection: 'row', backgroundColor: C.card, borderTopWidth: 1, borderColor: C.grey, paddingBottom: 20 },
  tabBtn: { flex: 1, paddingVertical: 14, alignItems: 'center' },
  tabText: { fontSize: 15, color: C.sub, fontWeight: '600' },
  tabTextActive: { color: C.primary },
  btn: { borderRadius: 12, paddingVertical: 14, paddingHorizontal: 16, alignItems: 'center', marginTop: 8 },
  btnPrimary: { backgroundColor: C.primary },
  btnOutline: { borderWidth: 1.5, borderColor: C.primary, backgroundColor: C.card },
  btnDanger: { backgroundColor: C.red },
  btnText: { fontSize: 15, fontWeight: '700' },
  btnTextLight: { color: '#fff' },
  btnTextDark: { color: C.primary },
  chip: { paddingVertical: 8, paddingHorizontal: 14, borderRadius: 20, backgroundColor: C.card, borderWidth: 1, borderColor: C.grey, marginBottom: 6 },
  chipActive: { backgroundColor: C.primary, borderColor: C.primary },
  chipText: { fontSize: 14, color: C.text, fontWeight: '600' },
});
