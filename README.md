# WorkPin — automatic office time tracker

A phone app (Android and iPhone) that counts how long you stay at your office, using the phone's location in the background. It shows daily and weekly reports. Anyone can install it and set up **their own** office, and each person's data stays on their own phone.

## What it does

- **Automatic tracking (geofencing):** you set an office location and a radius (100–400 m). When your phone enters that area a session starts; when you leave it ends. This works even when the app is closed.
- **Double-check on open:** each time you open the app it checks your GPS position and fixes the record if a background event was missed.
- **Short breaks are merged:** if you step out and come back within 5 minutes, it stays one session. Sessions under 1 minute are ignored as GPS noise.
- **Today screen:** In office / Away status, today's total, progress toward your daily target, list of sessions. You can also check in or out manually, and long-press a session to delete it.
- **Reports:** a daily view (last 7 days) and a weekly view (last 6 weeks) with bar charts, totals and averages. **Share report** sends a text summary plus a CSV of all sessions to WhatsApp, email and other apps.
- **Settings:** change office, daily target hours, which day the week starts on (e.g. Sunday or Saturday), pause tracking, erase data.
- **Privacy:** nothing is uploaded. Data is stored only on the phone.

## Files

```
App.js            all screens (Setup, Today, Reports, Settings)
index.js          entry point (loads the background task first)
src/tracking.js   geofencing + background task + permission handling
src/storage.js    saving sessions on the phone
src/reports.js    daily/weekly calculations, text + CSV report
app.json          app name, permissions, background-location config
eas.json          build profiles (APK for sharing)
```

## 1. One-time setup on your computer

1. Install **Node.js (LTS)** from nodejs.org.
2. Open a terminal in this folder and run:
   ```
   npm install
   npm run setup
   ```
   `npm run setup` installs the matching versions of all the libraries the app needs.

## 2. Build an installable Android app (APK), the easiest way to share

Background location does **not** work inside the Expo Go test app, so you need a real build. Expo builds it free in the cloud:

```
npm install -g eas-cli
eas login            (create a free account at expo.dev if you don't have one)
eas build -p android --profile preview
```

After about 10–20 minutes you get a **download link to an .apk file**. Send that link or file to anyone (WhatsApp, Drive, email). They install it, open it, and set up their own office.

> On Android they may need to allow "Install unknown apps" for the browser or file manager they open the APK from.

## 3. iPhone

iPhones don't allow installing apps from a file. Options:
- Publish through the App Store / TestFlight (requires an Apple Developer account, $99/year): `eas build -p ios` then `eas submit -p ios`.
- For your own testing, connect an iPhone to a Mac and run `npx expo run:ios --device`.

## 4. First run (for every user)

1. Open the app → enter an office name.
2. Stand in the office and tap **Use my current location**, or paste coordinates from Google Maps (long-press the building → tap the coordinates to copy → paste in the Latitude box).
3. Choose a radius (150 m is good for most buildings).
4. Tap **Save and start tracking**, then allow location **"Allow all the time"** (Android) or **"Always"** (iPhone). Without this, time is counted only while the app is open; the app shows a yellow warning until it is fixed.

### Android tips for reliable tracking
Some phones (Xiaomi, Oppo, Vivo, Realme, Samsung) kill background apps to save battery. In phone Settings → Apps → Office Time Tracker → Battery, choose **Unrestricted / No restrictions**. Keep Location turned on.

## 5. Publishing on Google Play (optional, later)

`eas build -p android --profile production` creates an `.aab` file for the Play Store. Google reviews apps that use background location strictly. You will need a privacy policy and a short video showing why the app needs location "all the time".

## Accuracy notes
- Geofence events can arrive a few minutes late, especially on exit. The check that runs when you open the app corrects most of this.
- If the app closes a session only when you reopen it later, the end time is when you reopened it. Long-press and delete it, or use manual check-in/out on such days.
- Indoor GPS can be off by 20–50 m, so a radius below 100 m isn't recommended.
