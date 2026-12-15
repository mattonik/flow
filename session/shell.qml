import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import QtCore as Core
import Quickshell
import Quickshell.Bluetooth
import Quickshell.Io
import Quickshell.Networking
import Quickshell.Services.Pipewire
import Quickshell.Services.Mpris
import Quickshell.Services.Notifications
import Quickshell.Services.Pam
import Quickshell.Services.UPower
import Quickshell.Wayland

ShellRoot {
    id: root
    property bool deskOpen: false
    property bool settingsOpen: false
    property bool editPins: false
    property bool quickSettingsOpen: false
    property bool notificationsOpen: false
    // The notification the banner shows: the newest that arrived, or changed, while the panel was closed.
    property var bannerNotification: null
    function showBanner(notification) {
        // A low-urgency notification waits quietly in the panel, with the bell's dot.
        if (notification.urgency === NotificationUrgency.Low || notificationsOpen) return
        // A critical banner gives way only to another critical one; anything else waits in the panel.
        if (bannerNotification && bannerNotification !== notification
            && bannerNotification.urgency === NotificationUrgency.Critical
            && notification.urgency !== NotificationUrgency.Critical) return
        bannerNotification = notification
        if (bannerCounting) bannerTimer.restart()
    }
    // The banner's 5 s count only while it can be seen, and never for a critical one. Each time it starts, it starts
    // from the full 5 s.
    readonly property bool bannerCounting: notificationBanner.visible
        && !!bannerNotification && bannerNotification.urgency !== NotificationUrgency.Critical
    onBannerCountingChanged: bannerCounting ? bannerTimer.restart() : bannerTimer.stop()
    Timer { id: bannerTimer; interval: 5000; onTriggered: root.bannerNotification = null }
    readonly property var audioSink: Pipewire.ready ? Pipewire.defaultAudioSink : null
    readonly property bool audioAvailable: !!(audioSink && audioSink.audio)
    readonly property string volumeStatus: !Pipewire.ready ? "Checking audio…" : !audioAvailable ? "Audio unavailable" :
        Math.round(audioSink.audio.volume * 100) + "%" + (audioSink.audio.muted ? " · muted" : "") + (btAudioName(audioSink) ? " · " + btAudioName(audioSink) : "")
    // The microphone is the input side of the same: the default source, with its own words when there is none. Each row
    // names a Bluetooth device when it is the default (WirePlumber makes a headset the default when it connects: its
    // nodes outrank a built-in card's, 1010 to 1009 for output and 2010 to 2009 for input, unless a default was chosen).
    readonly property var audioSource: Pipewire.ready ? Pipewire.defaultAudioSource : null
    readonly property bool micAvailable: !!(audioSource && audioSource.audio)
    readonly property string micStatus: !Pipewire.ready ? "Checking audio…" : !micAvailable ? "No microphone" :
        Math.round(audioSource.audio.volume * 100) + "%" + (audioSource.audio.muted ? " · muted" : "") + (btAudioName(audioSource) ? " · " + btAudioName(audioSource) : "")
    // Bluetooth is the default adapter BlueZ reports: on or off, and the devices connected to it.
    readonly property var btAdapter: Bluetooth.defaultAdapter
    readonly property bool btAvailable: !!btAdapter
    readonly property var btConnected: btAdapter ? btAdapter.devices.values.filter(device => device.connected) : []
    readonly property string btStatus: !btAvailable ? "No Bluetooth" : !btAdapter.enabled ? "Off" : btConnected.length === 0 ? "On" :
        btConnected.length === 1 ? "On · " + (btConnected[0].name || btConnected[0].deviceName || btConnected[0].address) : "On · " + btConnected.length + " connected"
    // Battery is UPower's display device (a laptop's batteries summed into one). The row shows only when it is a laptop battery: a
    // desktop has none, and "No battery" there is noise. Quickshell 0.3.2 gives percentage as 0-1, times in seconds.
    readonly property var battery: UPower.displayDevice
    readonly property bool batteryAvailable: !!battery && battery.isLaptopBattery
    function batteryTime(seconds) {
        const minutes = Math.round(seconds / 60)
        return minutes >= 60 ? Math.floor(minutes / 60) + " h" + (minutes % 60 ? " " + minutes % 60 + " min" : "") : minutes + " min"
    }
    readonly property string batteryStatus: !batteryAvailable ? "" : Math.round(battery.percentage * 100) + "%" +
        (battery.state === UPowerDeviceState.Charging ? " · charging" : battery.state === UPowerDeviceState.FullyCharged ? " · full" :
        battery.state === UPowerDeviceState.Discharging && Math.round(battery.timeToEmpty / 60) > 0 ? " · " + batteryTime(battery.timeToEmpty) + " left" : "")
    // Low-battery warnings. Quickshell 0.3.2's UPowerDevice does not expose UPower's WarningLevel, so the level comes from the
    // percentage against UPower's own thresholds. The installed launcher (modules/flow.nix) exports them from
    // services.upower.percentageLow and percentageCritical as FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL, so a machine that
    // changes those options warns at its own numbers; it uses them also when usePercentageForPolicy is false (UPower then
    // decides by time left, which Quickshell does not expose). A shell run without the launcher, or with a value that is
    // not a number from 0 to 100 or a critical not below low, uses NixOS's defaults, 20 and 5, and logs one warning for it.
    // 0 = none, 1 = low, 2 = critical; only while discharging and once UPower has told us.
    readonly property var batteryThresholds: {
        const defaults = { low: 20, critical: 5 }
        const read = name => {
            const text = Quickshell.env(name)
            if (text === undefined || text === null || text === "") return null
            if (/^[0-9]+(\.[0-9]+)?$/.test(text) && Number(text) <= 100) return Number(text)
            console.warn("battery: " + name + "=" + JSON.stringify(text) + " is not a number from 0 to 100; using " + defaults.low + " and " + defaults.critical)
            return NaN
        }
        const low = read("FLOW_BATTERY_LOW"), critical = read("FLOW_BATTERY_CRITICAL")
        if (low === null && critical === null) return defaults
        if (low === null || critical === null) {
            console.warn("battery: FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL come as a pair; using " + defaults.low + " and " + defaults.critical)
            return defaults
        }
        if (isNaN(low) || isNaN(critical)) return defaults
        if (critical >= low) {
            console.warn("battery: FLOW_BATTERY_CRITICAL=" + critical + " is not below FLOW_BATTERY_LOW=" + low + "; using " + defaults.low + " and " + defaults.critical)
            return defaults
        }
        return { low: low, critical: critical }
    }
    readonly property real batteryLowPercent: batteryThresholds.low
    readonly property real batteryCriticalPercent: batteryThresholds.critical
    readonly property bool batteryCharging: batteryAvailable && (battery.state === UPowerDeviceState.Charging || battery.state === UPowerDeviceState.FullyCharged)
    readonly property int batteryLevel: !batteryAvailable || !battery.ready || battery.state !== UPowerDeviceState.Discharging ? 0 :
        battery.percentage * 100 <= batteryCriticalPercent ? 2 : battery.percentage * 100 <= batteryLowPercent ? 1 : 0
    // The highest level warned about in this discharge. Plugging in resets it; a shell restart starts it at 0, so a shell that
    // starts at a low level warns once more.
    property int batteryWarned: 0
    // The Island's battery item and its neighbours, read from the items (scene x and width), for battery_view.
    function islandBatteryView(island) {
        const at = item => ({ x: item.mapToItem(null, 0, 0).x, width: item.width, visible: item.visible })
        const item = island.batteryItem
        return { visible: item.visible, text: item.text, color: String(item.color), accessible: item.accessibleName,
                 warning: String(floeTheme.warning), danger: String(floeTheme.danger), text_primary: String(floeTheme.textPrimary),
                 battery: at(item), chip: Object.assign(at(island.chipItem), { compact: island.chipItem.compact, budget: island.chipItem.budget }),
                 clock: at(island.clockItem), controls: at(island.controlsItem), island: at(island),
                 screen_width: workIsland.screen ? workIsland.screen.width : -1 }
    }
    // Power mode (power-profiles-daemon, over UPower's service). Quickshell 0.3.2's PowerProfiles has no "daemon is there": with none it
    // logs "Could not start PowerProfilesDaemon" and reports Balanced, no Performance and no reason, the same as a daemon with two
    // profiles. So a one-shot busctl read at start says whether the daemon answers (busctl also starts it, as Quickshell does).
    // Quickshell does not reconnect, so a daemon that only appears later shows after the shell restarts.
    property bool powerProfilesAnswered: false
    Process {
        id: powerProfilesProbe
        command: ["busctl", "--system", "--timeout=5", "get-property", "org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles",
                  "org.freedesktop.UPower.PowerProfiles", "ActiveProfile"]
        running: true
        stderr: SplitParser { onRead: line => console.warn("power-profiles: " + line) }
        onExited: code => { root.powerProfilesAnswered = code === 0; root.powerProbeDone = true }
    }
    property bool powerProbeDone: false
    // Asked again each time Quick settings opens, so a daemon that went away (a switch restarts it) hides the row.
    function probePowerProfiles() { if (!powerProfilesProbe.running) powerProfilesProbe.running = true }
    Connections { target: root; function onQuickSettingsOpenChanged() { if (root.quickSettingsOpen) root.probePowerProfiles() } }
    readonly property var powerProfileChoices: [{ profile: PowerProfile.PowerSaver, name: "power-saver", label: "Power saver" },
                                                { profile: PowerProfile.Balanced, name: "balanced", label: "Balanced" }]
        .concat(PowerProfiles.hasPerformanceProfile ? [{ profile: PowerProfile.Performance, name: "performance", label: "Performance" }] : [])
    readonly property string powerDegradedText: !powerProfilesAnswered || !PowerProfiles.hasPerformanceProfile ? "" :
        PowerProfiles.degradationReason === PerformanceDegradationReason.LapDetected ? "Performance is reduced: the computer is on a lap" :
        PowerProfiles.degradationReason === PerformanceDegradationReason.HighTemperature ? "Performance is reduced: the computer is hot" : ""
    // systemd-oomd closed an app because memory ran out (ADR-0019): the controller names it from its unit
    // (session/oom_notice.py). Said through the shell's own server, as the battery warnings are, so it is a banner and
    // an inbox row; one for each app closed.
    readonly property string memoryNoticeApp: "Flow memory"
    // Critical (2): the banner stays up until the Island or the notifications are opened, as the critical battery warning's does
    // (1 would be normal: a banner for 5 s, then the inbox). The user's choice (ADR-0019).
    readonly property int memoryNoticeUrgency: 2
    function memoryNoticeTitle(app) { return app ? app + " was closed" : "An app was closed" }
    function memoryNoticeBody(app) { return "Memory ran out. Unsaved work in " + (app || "it") + " may be lost." }
    function appClosedForMemory(notice) {
        const app = notice.app || ""
        Quickshell.execDetached(["busctl", "--user", "--", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", memoryNoticeApp, "0", "",
            memoryNoticeTitle(app), memoryNoticeBody(app), "0", "1", "urgency", "y", String(memoryNoticeUrgency), "-1"])
    }
    readonly property string batteryWarningApp: "Flow battery"
    function checkBatteryWarning() {
        if (batteryCharging) {
            batteryWarned = 0
            // Charging takes the warning back: it leaves the banner and the inbox (an old one nobody has seen is noise).
            for (const n of [...notificationServer.trackedNotifications.values]) if (n.appName === batteryWarningApp) n.dismiss()
            return
        }
        if (batteryLevel <= batteryWarned) return
        batteryWarned = batteryLevel
        // The shell's own notification goes through its own server, on the session bus, so it is a banner and an inbox row like any other.
        // The banner's 5 s (showBanner) applies to Low; Critical's urgency keeps it until the notifications are opened.
        const critical = batteryLevel === 2
        const process = critical ? batteryCriticalProcess : batteryLowProcess
        process.command = ["busctl", "--user", "--", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", batteryWarningApp, "0", "",
            critical ? "Battery critically low" : "Battery low",
            Math.round(battery.percentage * 100) + "% left" + (critical ? ". The computer will soon sleep or turn off. Plug it in." : ". Plug in soon."),
            "0", "1", "urgency", "y", critical ? "2" : "1", "-1"]
        process.running = true
    }
    // A call that fails (another daemon owns the name, or the server is not up yet, as at start-up) does not use up the level:
    // the next change of level or of charging tries again.
    Process {
        id: batteryLowProcess
        stderr: SplitParser { onRead: line => console.warn("busctl: " + line) }
        onExited: code => { if (code !== 0) { console.warn("battery warning: busctl exited " + code); if (root.batteryWarned === 1) root.batteryWarned = 0 } }
    }
    Process {
        id: batteryCriticalProcess
        stderr: SplitParser { onRead: line => console.warn("busctl: " + line) }
        onExited: code => { if (code !== 0) { console.warn("battery warning: busctl exited " + code); if (root.batteryWarned === 2) root.batteryWarned = 1 } }
    }
    onBatteryLevelChanged: checkBatteryWarning()
    onBatteryChargingChanged: checkBatteryWarning()
    readonly property var controllablePlayers: Mpris.players.values.filter(player => player.canTogglePlaying)
    readonly property var playingPlayers: controllablePlayers.filter(player => player.isPlaying)
    // shortcut: hide media controls when players are ambiguous; add a player picker if this occurs in practice.
    readonly property var mediaPlayer: playingPlayers.length === 1 ? playingPlayers[0] :
        playingPlayers.length === 0 && controllablePlayers.length === 1 ? controllablePlayers[0] : null
    property string networkStatus: "Checking network…"
    // Quick settings' page: "" (its rows), "wifi" (the Wi-Fi picker) or "bluetooth" (Bluetooth devices).
    property string quickPage: ""
    onQuickSettingsOpenChanged: if (!quickSettingsOpen) { quickPage = ""; wifiClose(); btClose() }
    // The Wi-Fi picker, on Quickshell's NetworkManager client. It gives NetworkManager a network's password itself
    // (connectWithPsk). It is no secret agent: when NetworkManager needs a password for a join asked for elsewhere,
    // only an agent (nm-applet, run with GNOME's panels: modules/flow.nix) can ask for it.
    readonly property bool wifiShown: quickSettingsOpen && quickPage === "wifi"
    readonly property var wifiDevices: Networking.devices.values.filter(d => d.type === DeviceType.Wifi)
    // Ethernet, on the same client. Quick settings' Network row shows NetworkManager's connectivity, which counts
    // any link, so a wired guest reads Connected there; an Ethernet row for each wired device says which link that is.
    // Quickshell 0.3.2 does not expose NetworkManager's primary connection, so the shell does not pick between
    // Wi-Fi and Ethernet: wired devices always have their rows, in NetworkManager's order, and the Wi-Fi picker (a
    // page of its own) is not touched by them. A device NetworkManager leaves alone (a container's veth) is not listed.
    readonly property var wiredDevices: Networking.devices.values.filter(d => d.type === DeviceType.Wired && d.nmManaged)
    // What a wired device's row says: the cable first when there is none (NetworkManager keeps a connection with a
    // static address up when the carrier drops, so "connected" alone would hide an unplugged cable). The row's label
    // names the device: Quickshell's wired Network is named after the device, not its NetworkManager profile.
    function wiredStatus(d: var): string {
        return !d.hasLink ? "Cable unplugged"
            : d.connected ? "Connected"
            : d.state === ConnectionState.Connecting ? "Connecting…"
            : d.state === ConnectionState.Disconnecting ? "Disconnecting…"
            : "Not connected"
    }
    // The networks the radios see, by name (a hidden network has none), each name once (two radios see the same
    // network twice): the connected one first, then the saved ones, then by name. The order never depends on signal
    // strength, which changes all the time.
    readonly property var wifiNetworksLive: [].concat(...wifiDevices.map(d => d.networks.values))
        .filter(n => n.name !== "")
        .sort((a, b) => (b.connected - a.connected) || (b.known - a.known) || a.name.localeCompare(b.name))
        .filter((n, i, all) => all.findIndex(m => m.name === n.name) === i)
    // What the picker lists: the live list, held while a row is open or has focus, so a scan never rebuilds the row
    // being typed in or the one the keyboard is on. A list with the same networks in the same order is not replaced.
    property var wifiNetworks: []
    property bool wifiRowFocused: false
    function wifiRefresh() {
        if (wifiTarget || wifiRowFocused) return
        const live = wifiNetworksLive
        if (live.length !== wifiNetworks.length || live.some((n, i) => n !== wifiNetworks[i])) wifiNetworks = live
    }
    onWifiNetworksLiveChanged: Qt.callLater(wifiRefresh)
    onWifiShownChanged: if (wifiShown) wifiRefresh()
    onWifiRowFocusedChanged: Qt.callLater(wifiRefresh)
    // The open row's network, what it asks for ("password", "forget" or ""), and what it says (a failure).
    property var wifiTarget: null
    onWifiTargetChanged: Qt.callLater(wifiRefresh)
    property string wifiAsk: ""
    property string wifiMessage: ""
    // The join asked for here, one at a time, until it connects or fails; whether a password was typed for it.
    property var wifiPending: null
    property bool wifiPendingTyped: false
    // The profiles a join here made, until the network connects: { network, made: their uuids }. Only a network with
    // no profile gets one (a saved network's join makes none), and only profiles that appear while its join is pending
    // count. A join that fails and is given up deletes those and no others, so no wrong password is kept and a profile
    // another program adds meanwhile stays. Quickshell keeps no such record: a shell that ends mid-join leaves them.
    property var wifiFresh: null
    function wifiFreshFor(network) { return !!wifiFresh && !!network && wifiFresh.network === network }
    function wifiGiveUp() {
        const fresh = wifiFresh
        wifiFresh = null
        if (!fresh || !fresh.network || fresh.network.connected) return
        const all = fresh.network.nmSettings
        for (let i = 0; i < all.length; i++) if (fresh.made.includes(all[i].uuid)) all[i].forget()
    }
    function wifiNeedsPassword(network) {
        return [WifiSecurityType.WpaPsk, WifiSecurityType.Wpa2Psk, WifiSecurityType.Sae].includes(network.security)
    }
    // A saved profile whose password NetworkManager doesn't keep: one kept by a secret agent for one user (psk-flags 1)
    // or asked for each time (2). The picker can't give it: Quickshell's connectWithPsk keeps the profile's flags, so
    // NetworkManager would still ask an agent, and there is none.
    function wifiAgentOwned(network) {
        const all = network.nmSettings
        for (let i = 0; i < all.length; i++) {
            const security = all[i].read()["802-11-wireless-security"]
            if (security && (security["psk-flags"] & 3)) return true
        }
        return false
    }
    // What the picker can join: a saved network, an open one, or one that asks for a password. The rest (work networks
    // with a user name, WEP, a password kept for one user) are for GNOME's panel.
    function wifiSupported(network) {
        if (network.known) return !wifiAgentOwned(network)
        return wifiNeedsPassword(network) || network.security === WifiSecurityType.Open || network.security === WifiSecurityType.Owe
    }
    // WPA: 8 to 63 characters, or 64 hexadecimal digits. WPA3 (SAE) takes any password.
    function wifiPasswordFits(network, password) {
        return network.security === WifiSecurityType.Sae ? password.length > 0
            : (password.length >= 8 && password.length <= 63) || /^[0-9a-fA-F]{64}$/.test(password)
    }
    function wifiOpen(network) {
        wifiClose()
        wifiTarget = network
        wifiAsk = !network.known && wifiNeedsPassword(network) ? "password" : ""
    }
    function wifiClose() {
        const network = wifiTarget
        wifiTarget = null; wifiAsk = ""; wifiMessage = ""
        // A join that failed, given up: the profiles it made go.
        if (wifiFreshFor(network) && network !== wifiPending) wifiGiveUp()
    }
    function wifiJoin(network, password) {
        if (wifiPending) return
        if (!wifiFreshFor(network)) {
            wifiGiveUp()
            if (!network.known) wifiFresh = { network: network, made: [] }
        }
        if (password === undefined) network.connect()
        else network.connectWithPsk(password)
        wifiPending = network; wifiPendingTyped = password !== undefined
        wifiTarget = null; wifiAsk = ""; wifiMessage = ""
        wifiSettle.stop(); wifiStart.restart(); wifiWatchdog.restart()
    }
    function wifiFailed(network, reason) {
        if (network !== wifiPending) return   // not a join asked for here: NetworkManager's own, or another app's
        wifiPending = null
        wifiSettle.stop(); wifiStart.stop(); wifiWatchdog.stop()
        // Nobody would see the question (Quick settings closed, another network's row open, or Wi-Fi turned off, which
        // ends a join with a stale reason): the join is given up, and the profiles it made go, or NetworkManager would
        // keep trying a wrong password on its own.
        if (!wifiShown || !Networking.wifiEnabled || (wifiTarget && wifiTarget !== network)) {
            if (wifiFreshFor(network)) wifiGiveUp()
            return
        }
        const password = wifiNeedsPassword(network)
        wifiMessage = reason === ConnectionFailReason.NoSecrets
            ? (!password ? "This network needs a password Flow can't give it. Use Wi-Fi settings."
               : wifiPendingTyped ? "Wrong password. Try again." : "The saved password didn't work. Type it again.")
            : reason === ConnectionFailReason.WifiAuthTimeout ? "The network didn't answer in time. Try again."
            : reason === ConnectionFailReason.WifiNetworkLost ? "The network is out of range."
            : "Couldn't connect."
        wifiTarget = network
        wifiAsk = reason === ConnectionFailReason.NoSecrets && password ? "password" : ""
    }
    Connections {
        target: root.wifiPending
        function onConnectionFailed(reason) { root.wifiFailed(root.wifiPending, reason) }
        function onConnectedChanged() {
            if (!root.wifiPending.connected) return
            root.wifiPending = null
            wifiSettle.stop(); wifiStart.stop(); wifiWatchdog.stop()
        }
        // Quickshell reports only some reasons; a join that ends otherwise (no address) has none. Give a reported one
        // time to arrive first.
        function onStateChanged() {
            if (root.wifiPending.state !== ConnectionState.Disconnected) wifiStart.stop()
            else wifiSettle.restart()
        }
    }
    // A network that connects keeps its profile, however the join ended here.
    Connections {
        target: root.wifiFresh ? root.wifiFresh.network : null
        function onConnectedChanged() { if (root.wifiFresh && root.wifiFresh.network.connected) root.wifiFresh = null }
        function onNmSettingsChanged() {
            const fresh = root.wifiFresh
            if (!fresh || fresh.network !== root.wifiPending) return
            const all = fresh.network.nmSettings
            for (let i = 0; i < all.length; i++) if (!fresh.made.includes(all[i].uuid)) fresh.made.push(all[i].uuid)
        }
    }
    Timer {
        id: wifiSettle; interval: 1000
        onTriggered: if (root.wifiPending && !root.wifiPending.connected && root.wifiPending.state === ConnectionState.Disconnected)
            root.wifiFailed(root.wifiPending, ConnectionFailReason.Unknown)
    }
    // A join NetworkManager refused never starts: no state changes. One that starts and stalls ends at the watchdog.
    Timer {
        id: wifiStart; interval: 15000
        onTriggered: if (root.wifiPending && root.wifiPending.state === ConnectionState.Disconnected)
            root.wifiFailed(root.wifiPending, ConnectionFailReason.Unknown)
    }
    Timer {
        id: wifiWatchdog; interval: 90000
        onTriggered: if (root.wifiPending && !root.wifiPending.connected) root.wifiFailed(root.wifiPending, ConnectionFailReason.Unknown)
    }
    // The radios scan while the picker shows (Quickshell asks NetworkManager again every few seconds at most).
    Variants {
        model: root.wifiDevices
        Binding {
            required property var modelData
            target: modelData; property: "scannerEnabled"; value: true
            when: root.wifiShown; restoreMode: Binding.RestoreValue
        }
    }
    property string quickError: ""
    // The notification control the keyboard is on, "open:<id>" or "dismiss:<id>", given back after the list is rebuilt.
    property string notificationFocusKey: ""
    onNotificationsOpenChanged: if (!notificationsOpen) notificationFocusKey = ""
    function trimTrackedNotifications() {
        const tracked = [...notificationServer.trackedNotifications.values]
        for (let i = 0; i < tracked.length - 20; i++) tracked[i].dismiss()
    }
    PwObjectTracker { objects: [root.audioSink, root.audioSource].filter(node => !!node) }
    // Notifications not yet seen, by the window each came from: the controller's {"unread": ...}, which maps each
    // notification's sender to a window (session/notify_sender.py) and drops those whose app has been focused.
    // The switcher, Overview and Desk show a dot on a space or pin that holds one.
    property var unreadWindows: ({})
    // What uses the camera, the microphone or the screen (ADR-0023): the controller's {"in_use": ...}, each kind a list of
    // {app, binary, pid, windows}, a screen's also {target, sessions, kinds, shared_window}. The kinds in use, in a fixed
    // order, rest at the top of each plain screen as a capsule of glyphs that takes no clicks (inUseCapsules), and show
    // in the Island's, Desk's and Overview's top row, the clock pill and a notched screen's band.
    property var inUse: ({ camera: [], microphone: [], screen: [] })
    readonly property var inUseKinds: ["camera", "microphone", "screen"].filter(kind => (inUse[kind] || []).length > 0)
    function inUseColor(kind) { return kind === "camera" ? floeTheme.success : kind === "microphone" ? floeTheme.warning : floeTheme.danger }
    // "Microphone in use by Chromium", "Screen shared: the whole screen", for each kind in use.
    function inUseText(kind) {
        const entries = inUse[kind] || []
        if (kind === "screen") {
            const what = entries.map(e => e.shared_window !== null && e.shared_window !== undefined ? "a window"
                : e.target && e.target.Output ? "the whole screen" : "the screen")
            return "Screen shared: " + Array.from(new Set(what)).join(", ")
        }
        return (kind === "camera" ? "Camera" : "Microphone") + " in use by " + Array.from(new Set(entries.map(e => e.app))).join(", ")
    }
    // Hidden where something else shows the glyphs: a notched screen's band, the clock pill while it shows, the open
    // Island, and Desk or Overview, which open on Niri's focused output (workScreen).
    function inUseCapsuleOn(screen) {
        return !!screen && inUseKinds.length > 0 && !bandFor(screen) && !pillShown(screen)
            && !(workCovered && (!workScreen || workScreen.name === screen.name))
            && !(islandOpen && islandScreenName === screen.name)
    }
    function unreadCount(ids) { return (ids || []).reduce((sum, id) => sum + (unreadWindows[String(id)] || 0), 0) }
    // For a name: ", 2 unread" for one app's space or pin, ", Teams 2 unread" for each app of a Group's that has some.
    function unreadPhrase(members) {
        if (!members || !members.length) return ""
        if (members.length === 1) { const n = unreadCount([members[0].id]); return n ? ", " + n + " unread" : "" }
        const parts = members.map(m => [m.app_name || m.label, unreadCount([m.id])]).filter(part => part[1] > 0)
        return parts.length ? ", " + parts.map(part => part[0] + " " + part[1] + " unread").join(", ") : ""
    }
    function notificationSender(notification) {
        const pid = notification.hints ? notification.hints["sender-pid"] : undefined
        return { id: notification.id, app_name: notification.appName, desktop_entry: notification.desktopEntry,
                 pid: typeof pid === "number" && pid > 0 ? Math.trunc(pid) : null, body: originHint(notification.body) }
    }
    // Of a notification's body, only what session/notify_sender.py reads: a first line that could be a web page's
    // origin, and whether a blank line follows it. The message itself stays off flow-spaces' command line.
    function originHint(body) {
        const text = String(body || "").trim(), end = text.indexOf("\n"), first = (end < 0 ? text : text.slice(0, end)).trim()
        if (first.length > 300 || !/^(?:https?:\/\/)?(?:[a-z0-9-]+\.)+[a-z0-9-]+(?::\d+)?\/?$/i.test(first)) return ""
        return end < 0 ? first : first + (text.charAt(end + 1) === "\n" ? "\n\n" : "\n.")
    }
    // Every tracked notification goes to the controller whenever the list changes, and again when it reconnects;
    // renewed: one replaced with new text (a chat's next message), which is unseen again.
    function tellNotifications(renewed) {
        if (!controller.connected) return
        controller.write(JSON.stringify({ notifications: [...notificationServer.trackedNotifications.values].map(root.notificationSender),
                                          renewed: renewed === undefined ? [] : [renewed] }) + "\n")
        controller.flush()
    }
    Connections {
        target: notificationServer.trackedNotifications
        function onValuesChanged() { root.tellNotifications() }
    }
    // A click on a notification in the panel: the app's default action, as freedesktop apps expect (a chat opens the
    // conversation), then Flow goes to the window that sent it, on its display, with its whole space in view as
    // Super+number shows a pinned Group (flow-spaces focus-sender). Under Niri an app's own activation does not
    // focus its window (docs/IMPLEMENTATION_STATUS.md, *Notifications to their place*). Without a default action the
    // notification is dismissed: it has been acted on.
    function openNotification(notification) {
        const sender = JSON.stringify(notificationSender(notification))
        const action = notification.actions.find(a => a.identifier === "default")
        notificationsOpen = false
        if (action) action.invoke()
        else notification.dismiss()
        spaceAction("focus-sender", sender)
    }
    NotificationServer {
        id: notificationServer
        actionsSupported: true
        bodyMarkupSupported: false
        keepOnReload: false
        onNotification: notification => {
            notification.tracked = true
            root.showBanner(notification)
            // A notification that replaces this one (replaces_id: a chat's next message, a download's
            // progress) updates this object in place, with no new signal: show it again when its text
            // changes. The connections end with the object.
            const changed = () => { root.showBanner(notification); root.tellNotifications(notification.id) }
            notification.summaryChanged.connect(changed)
            notification.bodyChanged.connect(changed)
            // Quickshell adds the notification to its model after this handler returns.
            Qt.callLater(root.trimTrackedNotifications)
        }
    }
    Process {
        id: networkStatusProcess
        command: ["nmcli", "-t", "-f", "CONNECTIVITY", "general"]
        stderr: SplitParser { onRead: line => console.warn("nmcli: " + line) }
        stdout: StdioCollector { onStreamFinished: {
            const state = this.text.trim()
            root.networkStatus = ({full: "Connected", limited: "Limited", portal: "Sign-in required", none: "Offline", unknown: "Unknown"})[state] || "Network unavailable"
        } }
        onExited: (code, status) => { if (code !== 0) root.networkStatus = "Network unavailable" }
    }
    Timer { interval: 4000; running: root.quickSettingsOpen; repeat: true; triggeredOnStart: true; onTriggered: if (!networkStatusProcess.running) networkStatusProcess.running = true }
    // One surface at a time: opening a surface closes the others (its FloeSurface calls surfaceOpened, ADR-0025).
    function toggleNotifications() {
        if (!notificationsOpen) bannerNotification = null   // the panel shows it now
        notificationsOpen = !notificationsOpen
    }
    function toggleQuickSettings() {
        if (!quickSettingsOpen) quickError = ""
        quickSettingsOpen = !quickSettingsOpen
    }
    function setVolume(level) {
        if (!audioAvailable) { quickError = "Audio control unavailable"; return }
        quickError = ""
        audioSink.audio.volume = Math.max(0, Math.min(1, level))
    }
    function toggleMute() {
        if (!audioAvailable) { quickError = "Audio control unavailable"; return }
        quickError = ""
        audioSink.audio.muted = !audioSink.audio.muted
    }
    function setMicVolume(level) {
        if (!micAvailable) { quickError = "Microphone control unavailable"; return }
        quickError = ""
        audioSource.audio.volume = Math.max(0, Math.min(1, level))
    }
    function toggleMicMute() {
        if (!micAvailable) { quickError = "Microphone control unavailable"; return }
        quickError = ""
        audioSource.audio.muted = !audioSource.audio.muted
    }
    function toggleBluetooth() {
        if (!btAvailable) { quickError = "Bluetooth control unavailable"; return }
        quickError = ""
        btAdapter.enabled = !btAdapter.enabled
    }
    // Quick settings' Bluetooth page: the default adapter's devices, paired ones first (connected at the top), then the
    // named devices a scan found nearby. Quickshell 0.3.2 brings no pairing agent, and Flow registers none, so BlueZ
    // pairs from here as a device with no display and no keyboard: a device that needs no code (most headsets) pairs,
    // and one that shows or asks for a code fails here and is paired in Bluetooth settings, whose panel brings an agent.
    // With no agent BlueZ also leaves the adapter not pairable (AlwaysPairable is off), and a pair then keeps no key: it
    // works once and the device must pair again after it is turned off. So a pair from here makes the adapter pairable
    // for its own time, and puts it back after.
    readonly property bool btShown: quickSettingsOpen && quickPage === "bluetooth"
    function btName(device) { return device.name || device.deviceName || device.address }
    // A device a scan saw with no name is left out: it is rarely what anyone wants to pair, and a scan finds many.
    readonly property var btDevicesLive: !btAdapter ? [] : btAdapter.devices.values
        .filter(d => d.paired || d.deviceName !== "")
        .sort((a, b) => (b.paired - a.paired) || (b.connected - a.connected) || btName(a).localeCompare(btName(b))
              || a.address.localeCompare(b.address))
    // What the page lists: the live list, held while a row is open or the keyboard is on a row, as the Wi-Fi picker's.
    property var btDevices: []
    property bool btRowFocused: false
    function btRefresh() {
        const live = btDevicesLive
        // A device BlueZ removed (one a scan found, after a while or after a pair that failed) takes its open row along.
        if (btTarget && !live.includes(btTarget)) { btTarget = null; btAsk = "" }
        if (btTarget || btRowFocused) return
        if (live.length !== btDevices.length || live.some((d, i) => d !== btDevices[i])) btDevices = live
    }
    onBtDevicesLiveChanged: Qt.callLater(btRefresh)
    onBtShownChanged: { if (btShown) btRefresh(); else { btScanStop(); btClose(); btMessage = "" } }
    onBtRowFocusedChanged: Qt.callLater(btRefresh)
    // The open row's device and what it asks ("forget" or ""); and the page's message, a failure. The message is the
    // page's, above Bluetooth settings, not a row's: BlueZ removes a device it never paired when its pair fails.
    property var btTarget: null
    onBtTargetChanged: Qt.callLater(btRefresh)
    property string btAsk: ""
    property string btMessage: ""
    // What was asked for here, one at a time, until it ends: { device, action: "pair" or "connect", name }. A pair that
    // succeeds marks the device trusted (so it reconnects by itself, and BlueZ asks no agent when it does) and connects.
    property var btPending: null
    // The adapter was not pairable and a pair from here made it so: that adapter, and its PairableTimeout, go back when
    // the pair ends. With no agent BlueZ accepts any pair while the adapter is pairable, an incoming one too, with nobody
    // asked (Just Works), so the window is kept short: the pair's own time, and BlueZ's timeout if the shell dies in it.
    property var btPairableAdapter: null
    property int btPairableTimeoutWas: 0
    readonly property int btPairableSeconds: 90   // past the watchdog's minute
    function btPairableRestore() {
        const adapter = btPairableAdapter
        btPairableAdapter = null
        if (!adapter) return
        adapter.pairable = false
        adapter.pairableTimeout = btPairableTimeoutWas
    }
    function btOpen(device) { btClose(); btMessage = ""; btTarget = device }
    function btClose() { btTarget = null; btAsk = "" }
    function btStart(device, action) {
        if (btPending || !device) return
        btScanStop()   // a scan slows paging and pairing down
        btPending = { device: device, action: action, name: btName(device) }
        btClose(); btMessage = ""
        btSettle.stop(); btWatchdog.restart()
        if (action === "pair") {
            if (!btAdapter.pairable) {
                btPairableAdapter = btAdapter
                btPairableTimeoutWas = btAdapter.pairableTimeout
                btAdapter.pairableTimeout = btPairableSeconds
                btAdapter.pairable = true
            }
            device.pair()
        } else device.connect()
    }
    function btCancelPair(device) {
        if (!btPending || btPending.device !== device) return
        btPending = null
        btSettle.stop(); btWatchdog.stop()
        if (device.pairing) device.cancelPair()
        btPairableRestore()
    }
    function btPaired() {
        const device = btPending.device
        btPending = null
        btPairableRestore()
        device.trusted = true
        if (!device.connected) { btStart(device, "connect"); return }
        // The pair left a link up, which Quickshell's connect() skips as connected. BlueZ's own Connect adds the profiles
        // the device has not opened itself and keeps any it has (a headset often opens its own right after a pair).
        btPending = { device: device, action: "connect", name: btName(device) }
        btSettle.stop(); btWatchdog.restart()
        btProfiles.device = device
        btProfiles.command = ["busctl", "--system", "--timeout=50", "call", "org.bluez", device.dbusPath, "org.bluez.Device1", "Connect"]
        btProfiles.running = true
    }
    Process {
        id: btProfiles
        property var device: null
        stderr: SplitParser { onRead: line => console.warn("bluetooth-connect: " + line) }
        // BlueZ answers an error when every profile is already connected: still connected is still a success.
        onExited: code => {
            const pending = root.btPending
            if (!pending || pending.action !== "connect" || pending.device !== btProfiles.device) return
            if (code === 0 || pending.device.connected) { root.btPending = null; btSettle.stop(); btWatchdog.stop() }
            else root.btFailed()
        }
    }
    function btFailed() {
        const pending = btPending
        btPending = null
        btSettle.stop(); btWatchdog.stop()
        btPairableRestore()
        if (!btShown) return   // nobody would see it
        btMessage = pending.action === "pair"
            ? "Couldn't pair " + pending.name + ". If it shows or asks for a code, pair it in Bluetooth settings."
            : "Couldn't connect " + pending.name + ". Check that it is on and nearby."
    }
    Connections {
        target: root.btPending ? root.btPending.device : null
        function onPairedChanged() { if (root.btPending.action === "pair" && root.btPending.device.paired) root.btPaired() }
        // Quickshell ends "pairing" when BlueZ answers; "paired" may come just before or after. Give it a moment.
        function onPairingChanged() { if (root.btPending.action === "pair" && !root.btPending.device.pairing) btSettle.restart() }
        function onConnectedChanged() {
            if (root.btPending.action !== "connect" || !root.btPending.device.connected || btProfiles.running) return
            root.btPending = null
            btSettle.stop(); btWatchdog.stop()
        }
        // A connect BlueZ refused goes back to Disconnected.
        function onStateChanged() {
            if (root.btPending.action === "connect" && root.btPending.device.state === BluetoothDeviceState.Disconnected) btSettle.restart()
        }
    }
    Timer {
        id: btSettle; interval: 1000
        onTriggered: {
            const pending = root.btPending
            if (!pending) return
            const device = pending.device
            if (!device) { root.btFailed(); return }
            if (pending.action === "pair" && device.paired) root.btPaired()
            else if (pending.action === "pair" ? !device.pairing : !device.connected && device.state === BluetoothDeviceState.Disconnected) root.btFailed()
        }
    }
    // BlueZ ends a pair or connect that stalls on its own; this ends one it never answers.
    Timer {
        id: btWatchdog; interval: 60000
        onTriggered: {
            const pending = root.btPending
            if (!pending) return
            if (pending.device && pending.device.pairing) pending.device.cancelPair()
            root.btFailed()
        }
    }
    // GNOME's Bluetooth panel (modules/flow.nix: flow-bluetooth-settings), for what the page does not do.
    function openBluetoothSettings() {
        quickSettingsOpen = false
        launchApp(["flow-bluetooth-settings"], "gnome\\x2dbluetooth\\x2dpanel")
    }
    // A scan asked for here: it runs for a minute at most, and stops when the page closes or a pair or connect starts.
    property bool btScanning: false
    function btScan() {
        if (!btAvailable || !btAdapter.enabled) return
        btScanning = true
        btAdapter.discovering = true
        btScanTimer.restart()
    }
    function btScanStop() {
        btScanTimer.stop()
        if (btScanning && btAdapter && btAdapter.discovering) btAdapter.discovering = false
        btScanning = false
    }
    Timer { id: btScanTimer; interval: 60000; onTriggered: root.btScanStop() }
    Connections {
        target: root.btAdapter
        function onEnabledChanged() { if (!root.btAdapter.enabled) root.btScanning = false }
    }
    // A Bluetooth audio device's name, for the Sound and Microphone rows; "" for any other. Its microphone is a loopback
    // WirePlumber makes (bluez_input.ADDRESS, "bluez5.loopback"), which carries no "device.api".
    function btAudioName(node) {
        if (!node) return ""
        const p = node.properties || {}
        const bluetooth = p["device.api"] === "bluez5" || p["bluez5.loopback"] === "true" || node.name.startsWith("bluez_")
        return bluetooth ? (node.description || node.nickname || node.name) : ""
    }
    property bool appMenuOpen: false
    property bool appMenuFocusChanged: false
    onAppMenuOpenChanged: {
        if (!appMenuOpen) {   // a menu is read afresh each time it opens
            appMenu = null
            appMenuFocusChanged = false
            appMenuError = ""
            appMenuActivateAsked = 0
        }
    }
    property bool overviewOpen: false
    property var appMenu: null   // the open menu: {id (window), name, menus}
    property string appMenuError: ""
    // One setting per Core.Settings. Qt 6.12's Settings, loading a file without one of its keys, writes back the
    // values its later properties had before they were loaded: their defaults, over what the file held. Alone in
    // its object, a missing key is only ever written with its own default.
    readonly property string settingsFile: "file://" + (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/flow-settings.ini"
    Core.Settings {
        id: menuPreferences
        location: root.settingsFile
        property bool appMenuEnabled: false
    }
    // Automatic recovery, on unless switched off; a switch-off is kept.
    Core.Settings {
        id: recoveryPreferences
        location: root.settingsFile
        property bool sessionRecovery: true
    }
    property var appMenuPath: []
    function currentAppItems() {
        let items = root.appMenu ? root.appMenu.menus : []
        for (const index of root.appMenuPath) items = (items[index] && items[index].children) || []
        return items
    }
    // The opt-in app menu (F-020). While the setting is on, one resident reader (session/appmenu.py, `flow-appmenu
    // serve`) answers JSON lines: a probe when focus settles, the menu when it opens, and a command. A probe answers
    // for the window Niri has focused: the first probe of a window chooses its accessible frame, which only works
    // while the window has the keyboard, so probes are asked only while no Flow surface has it. Niri says which
    // window has focus only sometimes (not for a window that opens focused), so every settle asks, and so does a
    // change of the active window in Flow's state; the reader answers a window it knows from memory. The App button
    // shows only for a window whose probe found a menu. Answers are kept per window until it closes; Super+M on a
    // window with no menu known asks afresh before it says so.
    property int appMenuWindow: -1   // the focused window as the last probe (or Niri's event) gave it; -1 for none
    property int appMenuFocusMoves: 0   // Niri's focus events; a probe asked before the latest one is stale
    property int appMenuProbeMoves: 0
    property double appMenuProbeSent: 0
    property var appMenuProbeTimes: []   // the last probes' round trips in ms, for tests/niri_performance_smoke.py
    property int appMenuProbesAnswered: 0
    property var appMenuProbes: ({})   // window id → the reader's probe answer
    readonly property var appMenuProbe: appMenuProbes[appMenuWindow] || null
    readonly property bool appMenuAvailable: menuPreferences.appMenuEnabled && !!appMenuProbe && appMenuProbe.has_menu === true
    // The request each kind of answer is waited for by, 0 for none.
    property int appMenuProbeAsked: 0
    property int appMenuReadAsked: 0
    property int appMenuActivateAsked: 0
    property bool openMenuWhenReady: false   // cleared when another surface opens before the menu's answer
    property int appMenuRequests: 0
    property bool openMenuAfterProbe: false   // Super+M on a window with no menu known: open it if a fresh probe finds one
    // A probe that found nothing final is asked again, 1.5, 4 and 10 s later, while focus stays: a window that opens
    // focused gets the keyboard a moment after Niri's event, and its app registers on the bus after that.
    readonly property var appMenuRetryDelays: [1500, 4000, 10000]
    property int appMenuRetryMove: -1   // the focus move those retries are for
    property int appMenuRetries: 0
    function setAppMenuProbe(window, answer) {
        const probes = Object.assign({}, appMenuProbes)
        if (answer) probes[window] = answer
        else delete probes[window]
        appMenuProbes = probes
    }
    function appMenuSend(op, fields) {
        if (!appMenuReader.running) return 0
        appMenuRequests += 1
        appMenuReader.write(JSON.stringify(Object.assign({ id: appMenuRequests, op: op }, fields)) + "\n")
        return appMenuRequests
    }
    function sendAppMenuProbe(fresh) {
        appMenuProbeMoves = appMenuFocusMoves
        appMenuProbeSent = Date.now()
        appMenuProbeAsked = appMenuSend("probe", fresh ? { fresh: true } : {})
    }
    function requestAppMenu() {
        if (!menuPreferences.appMenuEnabled || root.deskOpen || root.overviewOpen || root.spacesOverviewOpen || root.searchOpen || appMenuReadAsked) return
        if (!appMenuReader.running) { showToast("App menu unavailable"); return }
        if (!appMenuAvailable) {
            // Asked afresh, as the window still has the keyboard: its app may have registered, or shown its menu
            // bar, since its last probe. Under another Flow surface the frame cannot be chosen.
            if (appIdentityBlocked || appMenuProbeAsked) { showToast("No app menu"); return }
            openMenuAfterProbe = true
            sendAppMenuProbe(true)
            return
        }
        appMenuReadAsked = appMenuSend("read", { window: appMenuWindow })
        openMenuWhenReady = appMenuReadAsked !== 0
        // Waiting for the menu counts as open: the other surfaces close now, and any that opens meanwhile cancels it.
        if (openMenuWhenReady) surfaceOpened("appmenu")
        if (!appMenuReadAsked) showToast("App menu unavailable")
    }
    function activateAppMenuItem(item) {
        if (!root.appMenu || appMenuActivateAsked) return
        appMenuError = ""
        appMenuActivateAsked = appMenuSend("activate", { window: root.appMenu.id, path: item.path, label: item.label })
        if (!appMenuActivateAsked) appMenuError = "App menu unavailable"
    }
    function appMenuAnswer(line) {
        let answer = null
        try { answer = JSON.parse(line) } catch (e) { return }
        if (!answer || !answer.id) return
        if (answer.id === appMenuProbeAsked) {
            appMenuProbeAsked = 0
            appMenuProbeTimes = appMenuProbeTimes.slice(-19).concat([Date.now() - appMenuProbeSent])
            appMenuProbesAnswered += 1
            if (answer.error || answer.window === null || !answer.final) {
                if (appMenuRetryMove !== appMenuProbeMoves) { appMenuRetryMove = appMenuProbeMoves; appMenuRetries = 0 }
                if (appMenuRetries < appMenuRetryDelays.length) {
                    appMenuRetry.interval = appMenuRetryDelays[appMenuRetries]
                    appMenuRetries += 1
                    appMenuRetry.restart()
                }
            }
            const opening = openMenuAfterProbe
            openMenuAfterProbe = false
            if (!answer.error) {
                if (appMenuProbeMoves === appMenuFocusMoves) appMenuWindow = answer.window === null ? -1 : answer.window
                if (answer.window !== null)
                    setAppMenuProbe(answer.window, { name: answer.name, has_menu: answer.has_menu, final: answer.final })
            }
            if (opening) {
                if (appMenuAvailable) requestAppMenu()
                else showToast("No app menu")
            }
        } else if (answer.id === appMenuReadAsked) {
            appMenuReadAsked = 0
            const wanted = openMenuWhenReady
            openMenuWhenReady = false
            if (answer.error) {
                setAppMenuProbe(answer.window, null)   // probed again when focus next settles
                showToast(answer.error)
                requestAppIdentity()
            } else if (wanted && answer.window === appMenuWindow && !appIdentityBlocked) {
                appMenu = { id: answer.window, workspace: answer.workspace, name: answer.name, menus: answer.menus }
                appMenuPath = []
                appMenuOpen = true
            }
        } else if (answer.id === appMenuActivateAsked) {
            appMenuActivateAsked = 0
            // "unknown": the app has not answered yet, as with a modal dialog. The command was sent.
            if (answer.done) appMenuOpen = false
            else appMenuError = answer.error || "App menu unavailable"
        }
    }
    function requestAppIdentity() { appIdentityTimer.restart() }
    // Any Flow surface that takes the keyboard: the window's frame is no longer `active` under it.
    readonly property bool appIdentityBlocked: appMenuOpen || deskOpen || overviewOpen || spacesOverviewOpen || searchOpen || shortcutsOpen
                                               || switcherOpen || quickSettingsOpen || notificationsOpen
    onAppIdentityBlockedChanged: if (!appIdentityBlocked) requestAppIdentity()
    Connections {
        target: menuPreferences
        function onAppMenuEnabledChanged() {
            root.appMenuOpen = false
            root.appMenuProbes = ({})
            if (menuPreferences.appMenuEnabled) {
                root.appMenuExits = 0
                if (!appMenuRelease.running) appMenuReader.running = true   // else once the release has run
            } else if (appMenuReader.running) appMenuReader.running = false   // its exit releases accessibility
            else appMenuRelease.running = true
        }
    }
    Timer {
        id: appIdentityTimer; interval: 300
        onTriggered: {
            if (!menuPreferences.appMenuEnabled || root.appIdentityBlocked) return
            if (root.appMenuProbeAsked || root.appMenuReadAsked) { restart(); return }
            root.sendAppMenuProbe(false)
        }
    }
    Timer { id: appMenuRetry; onTriggered: if (root.appMenuRetryMove === root.appMenuFocusMoves) root.requestAppIdentity() }
    // Started only while the setting is on, and again if it stops, as the controller is (below). When the setting
    // goes off, the reader is stopped and `flow-appmenu release` switches accessibility off, if Flow switched it on
    // and no screen reader listens on the accessibility bus. A reader started again meanwhile waits for the release:
    // started first, it would see accessibility still on, record nothing, and then run with it switched off. A shell
    // that starts with the setting off releases too: one stopped between the setting and its release, or a release
    // declined under a screen reader, left Flow's mark.
    Process {
        id: appMenuRelease
        stderr: SplitParser { onRead: line => console.warn("flow-appmenu: " + line) }
        command: ["flow-appmenu", "release"]
        Component.onCompleted: if (!menuPreferences.appMenuEnabled) running = true
        onExited: if (menuPreferences.appMenuEnabled && !appMenuReader.running) appMenuReader.running = true
    }
    Process {
        id: appMenuReader
        command: ["sh", "-c", "command -v setpriv >/dev/null && exec setpriv --pdeathsig TERM flow-appmenu serve; exec flow-appmenu serve"]
        Component.onCompleted: if (menuPreferences.appMenuEnabled && !appMenuRelease.running) running = true
        stdinEnabled: true
        stdout: SplitParser { onRead: line => root.appMenuAnswer(line) }
        stderr: SplitParser { onRead: line => console.warn("flow-appmenu: " + line) }
        onStarted: { appMenuHealthy.restart(); root.requestAppIdentity() }
        onExited: {
            appMenuHealthy.stop()
            const opening = root.openMenuWhenReady
            root.appMenuProbeAsked = 0; root.appMenuReadAsked = 0; root.appMenuActivateAsked = 0
            root.openMenuWhenReady = false
            root.appMenuProbes = ({})
            if (root.appMenuOpen) root.appMenuError = "App menu unavailable"
            if (!menuPreferences.appMenuEnabled) { appMenuRelease.running = true; return }
            if (opening) root.showToast("App menu unavailable")
            appMenuRestart.interval = Math.min(2000 * Math.pow(2, root.appMenuExits), 60000)
            root.appMenuExits += 1
            appMenuRestart.restart()
        }
    }
    property int appMenuExits: 0   // since one last served for 30 s
    Timer { id: appMenuRestart; onTriggered: if (menuPreferences.appMenuEnabled && !appMenuReader.running && !appMenuRelease.running) appMenuReader.running = true }
    Timer { id: appMenuHealthy; interval: 30000; onTriggered: root.appMenuExits = 0 }
    // Flow's resident controller (session/flow_controller.py) reads Niri's events, refreshes Flow's state
    // in-process when they ask for it, and sends that state here, with the few Niri events the shell reacts to.
    // The shell starts it, and starts it again if it stops: 2 s later, then twice as long each time it stops
    // again (at most a minute), until it has served for 30 s. While another controller serves this runtime
    // folder and Flow state (a shell restarting), a new one waits for it to go.
    Process {
        id: controllerProcess
        // The kernel stops the controller when the shell dies, even by SIGKILL, so restarts never leak one.
        // Without setpriv it still runs, only without that guarantee.
        command: ["sh", "-c", "command -v setpriv >/dev/null && exec setpriv --pdeathsig TERM flow-controller; exec flow-controller"]
        running: true
        onExited: (code, status) => {
            // ADR-0020's daily log (session/trial_log.py): a controller that failed. One the shell's end stopped exits 0.
            if (code !== 0 || status !== 0) Quickshell.execDetached(["flow-trial-log", "controller-exit", String(code), String(status)])
            controllerRestart.interval = Math.min(2000 * Math.pow(2, root.controllerExits), 60000)
            root.controllerExits += 1
            controllerRestart.restart()
        }
        stderr: SplitParser { onRead: line => console.warn("flow-controller: " + line) }
        // It serves: connect now (startup used to wait up to a quarter of a second for a timer).
        stdout: SplitParser { onRead: line => { if (line === "listening" && !controller.connected) controller.connected = true } }
    }
    property int controllerExits: 0   // since one last served for 30 s
    Timer { id: controllerRestart; onTriggered: if (!controllerProcess.running) controllerProcess.running = true }
    Timer { id: controllerHealthy; interval: 30000; onTriggered: if (controller.connected) root.controllerExits = 0 }
    // session/flow_controller.py, socket_path(): one controller per runtime folder and Flow state.
    readonly property string stateHome: Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state"
    Socket {
        id: controller
        path: Quickshell.env("XDG_RUNTIME_DIR")
            ? Quickshell.env("XDG_RUNTIME_DIR") + "/flow-controller-" + Qt.md5(root.stateHome).slice(0, 12) + ".sock" : ""
        onConnectionStateChanged: {
            if (connected) { write('{"watch": true, "auto_save": ' + root.autoSaveWanted + '}\n'); flush(); controllerHealthy.restart(); root.tellInputIdle(); root.tellNotifications() }
            else { controllerHealthy.stop(); controllerConnect.restart() }
        }
        parser: SplitParser {
            onRead: data => {
                let message = null
                try { message = JSON.parse(data) } catch (e) { return }
                if (message.state) {
                    root.applySpaces(message.state)
                    if (message.refreshed !== undefined && message.refreshed >= root.deskRefresh && root.deskOpen) {
                        root.deskAnswered = true
                        if (root.deskDrawn) root.openEnds("desk", { refresh: root.deskRefresh })
                    }
                } else if (message.event) root.niriEvent(message.event)
                else if (message.auto_saved) root.autoSaved(message.auto_saved)
                else if (message.unread) { if (JSON.stringify(root.unreadWindows) !== JSON.stringify(message.unread)) root.unreadWindows = message.unread }
                else if (message.in_use) { if (JSON.stringify(root.inUse) !== JSON.stringify(message.in_use)) root.inUse = message.in_use }
                else if (message.oom_killed) root.appClosedForMemory(message.oom_killed)
                // A Group app resized with the mouse that Flow put back (below the minimum, or refused by an app).
                else if (message.resize_refused) root.showToast(message.resize_refused)
            }
        }
    }
    // Whether the user's input has been still for the controller's RESIZE_QUIET: it settles a Group app resized with the
    // mouse only then, as Niri says nothing when a drag ends, and a slow drag can go longer than that between sizes
    // (a terminal's height moves a line at a time). Input counts even while an app holds idle off (a video, a call).
    IdleMonitor {
        id: inputIdle
        timeout: 0.3
        respectInhibitors: false
        onIsIdleChanged: root.tellInputIdle()
    }
    function tellInputIdle() {
        if (!controller.connected) return
        controller.write(JSON.stringify({ input_idle: inputIdle.isIdle }) + "\n")
        controller.flush()
    }
    // The shell connects when the controller says it listens (it starts with the shell, and again after it
    // stops). Should that line not come, or the connection drop, it tries again every second.
    Timer { id: controllerConnect; interval: 1000; running: true; repeat: true; onTriggered: if (controller.connected) stop(); else controller.connected = true }
    property int refreshAsked: 0
    property int deskRefresh: 0
    property bool deskAnswered: false   // for open_took: the refresh Desk asked for has come
    // A refresh now, answered even if nothing changed: Desk opening, an action that finished, a display resized.
    function requestRefresh() {
        if (!controller.connected) return 0
        refreshAsked += 1
        controller.write(JSON.stringify({ refresh: refreshAsked }) + "\n")
        controller.flush()
        return refreshAsked
    }
    function niriEvent(event) {
        if (event.WindowFocusChanged || event.WorkspaceActiveWindowChanged || event.WindowsChanged) {
            appMenuFocusMoves += 1
            requestAppIdentity()
        }
        // A Flow surface taking the keyboard (the menu's own) moves Niri's focus to no window: not a move.
        if (event.WindowFocusChanged && (event.WindowFocusChanged.id !== null || !appIdentityBlocked)) {
            appMenuWindow = event.WindowFocusChanged.id === null ? -1 : event.WindowFocusChanged.id
            if (appMenu && event.WindowFocusChanged.id !== null && appMenu.id !== appMenuWindow) appMenuFocusChanged = true
        }
        // Focus moving to another window of the menu's workspace while the menu holds the keyboard: Niri sends no
        // WindowFocusChanged then, only this.
        const moved = event.WorkspaceActiveWindowChanged
        if (moved && appMenu && moved.workspace_id === appMenu.workspace && moved.active_window_id !== null
                && moved.active_window_id !== appMenu.id)
            appMenuFocusChanged = true
        if (event.WindowsChanged) {
            const focused = event.WindowsChanged.windows.find(w => w.is_focused)
            appMenuWindow = focused ? focused.id : -1
            const live = event.WindowsChanged.windows.map(w => String(w.id))
            const probes = {}
            for (const id in appMenuProbes) if (live.includes(id)) probes[id] = appMenuProbes[id]
            appMenuProbes = probes
        }
        if (event.WindowClosed) {
            setAppMenuProbe(event.WindowClosed.id, null)
            if (appMenu && appMenu.id === event.WindowClosed.id) appMenuFocusChanged = true
        }
        if (event.OverviewOpenedOrClosed) {
            overviewOpen = event.OverviewOpenedOrClosed.is_open
            if (overviewOpen) closeAllSurfaces()
        }
    }
    property string recoveryMessage: ""
    property bool autoRecoveryBlocked: true
    // The pause is automatic saving's own (an app with no desktop entry, a save that failed): the controller keeps
    // saving, and the first clean save lifts it (restore.automatic, "lifts"). Any other waits for Save session.
    property bool autoSaveLifts: false
    // Each said once while saving flaps: a pause and its lift can follow each other (a save checks the focused
    // workspace, so moving between one with two windows of an app and one without lifts and pauses it), and Settings
    // holds it. A pause after a resume that held autoSaveToldAgain (ms) is said again, and its lift (autoSaved).
    property bool autoSavePauseTold: false
    property bool autoSaveResumeTold: false
    property double autoSaveResumedAt: 0
    readonly property int autoSaveToldAgain: 10 * 60 * 1000
    // Why automatic saving is paused, kept apart from recoveryMessage, which the next recovery command replaces
    // (a Group rename, say). Settings shows it while the pause lasts.
    property string recoveryPauseReason: ""
    // What automatic recovery at login noted with every saved window back (a window an app opened that was not
    // saved): nobody reads its answer then, so it is said in a toast and Settings keeps it until Save session (auto-ready) or the next start.
    property string recoveryLoginNotes: ""
    function sayLoginNotes(command, result) {
        root.recoveryLoginNotes = command === "auto-start" && !result.error && result.notices ? result.notices.join("; ") : ""
        if (root.recoveryLoginNotes && !result.set_aside) root.showToast("Every saved window is back. Settings says what recovery left alone")
    }
    // A saved session recovery set aside instead of reopening it, shown in Settings (the first automatic save soon
    // replaces recoveryMessage), with Reopen, which restores from that file itself: a copy put back as session.json
    // would be replaced by the next automatic save before Restore session read it. Read from disk at each start
    // (restore.kept_aside), so a shell restart keeps it, until it is reopened in full or dismissed.
    property string recoverySetAside: ""
    // What a Reopen it that opened something left out, or its record's refusal after a restart: the line says so,
    // and Reopen it is not offered again, since a second run would open what the first did twice.
    property string recoverySetAsideLeft: ""
    // The set-aside session flow-recovery reports (auto-start and auto-seen, a dismiss, a complete reopen): null, none.
    function keepAside(aside) {
        recoverySetAside = aside ? aside.file : ""
        recoverySetAsideLeft = aside ? aside.left : ""
    }
    // Settings' Dismiss: the line goes, the file stays (Flow never removes one); the next one there is is shown.
    function dismissSetAside() {
        const busy = recoveryProcess.running ? "Wait for session recovery to finish" : spacesWorking ? "Wait for the current action" : ""
        if (busy) { recoveryMessage = busy; return }
        if (!recoverySetAside) return
        recoveryProcess.command = ["flow-recovery", "dismiss", recoverySetAside]
        recoveryProcess.running = true
    }
    // Settings' Reopen it, and tests/niri_set_aside_reopen_smoke.py: restores from the set-aside file itself, on
    // the display's empty workspace (the work is open), and is offered until every window is back ("complete").
    // Not an automatic command, so automatic saving waits while it runs (recoveryWorking).
    function reopenSetAside() {
        const busy = recoveryProcess.running ? "Wait for session recovery to finish" : spacesWorking ? "Wait for the current action" : ""
        if (busy) { recoveryMessage = busy; return }
        if (!recoverySetAside || recoverySetAsideLeft) return
        recoveryMessage = "Reopening applications…"
        recoveryProcess.command = ["flow-recovery", "restore", recoverySetAside]
        recoveryProcess.running = true
    }
    onAutoRecoveryBlockedChanged: if (!autoRecoveryBlocked) recoveryPauseReason = ""
    // Automatic saving stopped with the setting on (paused, or waiting for Save session), once this start's recovery
    // answered: what is open now would not come back after a log out. Kept in view, in the opened Island and at the
    // top of Quick settings, and said at Log out, Restart and Power off.
    property bool recoveryAnswered: false
    readonly property bool savingPaused: recoveryAnswered && recoveryPreferences.sessionRecovery && autoRecoveryBlocked
        && !recoveryWorking
    readonly property string savingPausedText: "Automatic saving is paused: what is open now won’t come back after a log out or restart."
    function showSavingPause() {
        quickSettingsOpen = false; deskOpen = true; settingsOpen = true
        Qt.callLater(function() { root.reveal(autoRecoverySwitch) })
    }
    // Open all: a Group's apps opened at once, as a login reopens a pinned Group (flow-recovery open-group), then its
    // pin focused when one was chosen (Super+number, its Desk card, Search). Not one click per app.
    property string openGroupPin: ""
    // The pin to focus once open-group has ended, and the pin just focused after one: a Group still closed then is
    // said, never opened again (an app whose window never came would open again and again).
    property string openGroupFocus: ""
    property string openGroupOpened: ""
    function focusOpenedGroup() {
        if (!openGroupFocus || recoveryProcess.running) return
        const pin = openGroupFocus
        openGroupFocus = ""
        // An action chosen while the Group opened (another Super+number) is the later choice: it runs, and the
        // Group's pin is not focused over it. Else the focus runs at once, so the next answer is its own.
        if (pendingSpaceActions.length || spacesProcess.running) return
        openGroupOpened = pin
        spaceAction("focus", pin)
    }
    function openGroup(groupId, pinId) {
        if (recoveryProcess.running) { spacesError = "Wait for session recovery to finish"; return }
        openGroupPin = pinId || ""
        showToast("Opening the Group’s apps…")
        recoveryProcess.command = ["flow-recovery", "open-group", groupId]
        recoveryProcess.running = true
    }
    property string renameGroupId: ""
    property bool switcherOpen: false
    // Where the switcher's keyboard focus belongs. "current" from opening until the person moves it: the current
    // space's card, after every refresh too (the first one can be from before the switch that opened it). Then
    // the card, app or Layer they moved to or into ("space:<id>", "member:<id>", "layer:<id>"), which a refresh
    // rebuilds and gives focus back to; "" once a tool has it or the row is scrolled by hand, which a refresh
    // leaves alone.
    property string switcherFocusKey: ""
    onSwitcherOpenChanged: if (!switcherOpen) renameGroupId = ""
    property var windows: []
    property var displaySpaces: []
    // Activities published by apps through the Platform API (ADR-0010), newest first.
    property var activities: []
    function activityText(activity) {
        const progress = activity.progress >= 0 ? "  " + Math.round(activity.progress * 100) + "%" : "  …"
        return activity.owner + "  ·  " + activity.title + progress
    }
    FileView {
        id: activityFile
        // Without a runtime directory nothing is published; never fall back to a world-writable place.
        path: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR") + "/flow-activities.json" : ""
        watchChanges: true
        onFileChanged: reload()
        onLoaded: {
            try {
                const data = JSON.parse(text())
                root.activities = data && data.version === 1 && Array.isArray(data.activities) ? data.activities : []
            } catch (e) { root.activities = [] }
        }
        onLoadFailed: root.activities = []
    }
    // Floating windows over this workspace's spaces; they are never spaces themselves.
    property var layers: []
    readonly property var activeLayer: layers.find(layer => layer.active) || null
    property var incompleteGroups: []
    property var pins: []
    // Pins owned by other, disconnected or unidentified displays; Super+number uses only `pins`.
    property var otherPins: []
    property string displayLabel: ""
    property int displayCount: 1
    // Connected displays in screen order: {key, label, name, number, current}; number 0 is Main.
    property var displays: []
    property string displayName: ""
    // The focused display's screen, from the last refresh. The work view's Island, indicators and app-menu trigger are put
    // there: a layer surface without a screen goes wherever the compositor's focus is when it maps, so after Desk opened
    // on the second display and closed, the Island and indicators had moved there from the first (seen in the guest,
    // F-007). So they follow the display the work indicator describes, a refresh (0.15 to 0.6 s) after focus moves.
    // Desk and Overview keep no screen of their own: they map where Niri's focus is as they open, which is never late.
    property string displayOutput: ""
    readonly property var workScreen: Quickshell.screens.find(screen => screen.name === displayOutput) || null

    // Resting chrome by device (ADR-0014). Each screen decides how the Island appears over apps. A plain screen (a
    // keyboard and pointer, no cutout) shows nothing at rest: the 1 px strip along its top edge, Super+B or the
    // optional clock pill opens the Island over the app, and it goes again when the pointer leaves. A notched MacBook
    // in Asahi's full-panel mode (appledrm.show_notch=1) keeps the band beside the camera for the shell, as an
    // exclusive zone, so apps get the rectangle Asahi gives them by default and the Island lives in the band.
    // Known notched panels, matched on the full-panel size an output's current mode has, in physical pixels (from Niri,
    // through the controller's displays: Qt's screen ratio is a whole number on Wayland, 2 at a scale of 1.6). The band is the panel's
    // height less Asahi's default, the largest 16:10 area below the notch (m1n1 crops to it). No Asahi source has the
    // cutout's width or corner: those are approximate, from third-party measurements (the 15-inch Air's and 16-inch
    // Pro's taken as the 13-inch's and 14-inch's). None of this has been checked on a MacBook.
    readonly property var notchPanels: [
        { id: "air-13", name: "MacBook Air 13-inch", size: [2560, 1664], band: 64, cutout: 312, radius: 14 },
        { id: "air-15", name: "MacBook Air 15-inch", size: [2880, 1864], band: 64, cutout: 312, radius: 14 },
        { id: "pro-14", name: "MacBook Pro 14-inch", size: [3024, 1964], band: 74, cutout: 360, radius: 17 },
        { id: "pro-16", name: "MacBook Pro 16-inch", size: [3456, 2234], band: 74, cutout: 360, radius: 17 }
    ]
    // A screen's band in its logical pixels, or null for a plain screen. notchPanel in flow-settings.ini overrides the
    // match, for testing: "none" (every screen plain), or a panel's id (every screen that panel, scaled to its width,
    // with the cutout drawn, since there is no hole to see).
    function bandFor(screen) {
        if (!screen || devicePreferences.notchPanel === "none") return null
        const forced = devicePreferences.notchPanel
        const mode = (displays.find(d => d.output === screen.name) || {}).mode
        const panel = forced ? notchPanels.find(p => p.id === forced)
            : mode ? notchPanels.find(p => p.size[0] === mode[0] && p.size[1] === mode[1]) : null
        if (!panel) return null
        // The panel's pixels in this screen's logical pixels, whatever its scale.
        const k = screen.width / panel.size[0]
        return { panel: panel.id, name: panel.name, simulated: !!forced, height: Math.round(panel.band * k),
                 cutout: Math.round(panel.cutout * k), radius: Math.round(panel.radius * k) }
    }
    Core.Settings {
        id: devicePreferences
        location: root.settingsFile
        property string notchPanel: ""
    }
    // Each screen's band in logical pixels, for flow-spaces: Niri's columns get the output less the band, and a
    // stacked Group's heights are shares of a column (spaces.py, reserved_height). In the runtime directory, and
    // written again when the shell starts: a file left by a shell that stopped is replaced by the next one.
    readonly property var screenBands: {
        const out = {}
        for (const screen of Quickshell.screens) {
            const band = bandFor(screen)
            if (band && band.height > 0) out[screen.name] = band.height
        }
        return out
    }
    FileView {
        id: bandsFile
        path: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR") + "/flow-bands.json" : ""
        printErrors: false
    }
    function writeBands() { if (bandsFile.path) bandsFile.setText(JSON.stringify(screenBands)) }
    onScreenBandsChanged: writeBands()
    // The clock pill on plain screens: "off" (the default), "main" (the main display only) or "all".
    Core.Settings {
        id: pillPreferences
        location: root.settingsFile
        property string clockPill: "off"
    }
    // The main display's connector, as Super+number has it (spaces.py): Main (number 0), or with Main away the
    // lowest-numbered connected one. Before the first refresh, the first screen.
    readonly property string mainDisplayName: {
        const ranked = displays.filter(d => d.output).sort((a, b) => (a.number ?? 99) - (b.number ?? 99))
        return ranked.length ? ranked[0].output : (Quickshell.screens.length ? Quickshell.screens[0].name : "")
    }
    // The clock pill on this screen, as it shows: set on, and nothing over the work view.
    function pillShown(screen) {
        return pillOn(screen) && restingView && !workCovered && !(islandOpen && islandScreenName === screen.name)
    }
    function pillOn(screen) {
        if (!screen || bandFor(screen)) return false
        return pillPreferences.clockPill === "all" || (pillPreferences.clockPill === "main" && screen.name === mainDisplayName)
    }
    // The opened Island on a plain screen: where (a screen's name), and what opened it: "edge" (the pointer resting
    // against the top edge), "press" (a press there), "pill" or "shortcut".
    property bool islandOpen: false
    property string islandScreenName: ""
    property string islandOpenedBy: ""
    property double islandAskedAt: 0
    readonly property var islandScreen: Quickshell.screens.find(screen => screen.name === islandScreenName) || null
    // What the Island opened keeps it open until it closes: a panel, search or the app menu.
    readonly property bool islandHeld: notificationsOpen || quickSettingsOpen || appMenuOpen || searchOpen
    readonly property int islandDwell: 150
    function openIsland(screenName, by) {
        const screen = Quickshell.screens.find(s => s.name === screenName)
        if (!screen || bandFor(screen) || workCovered || switcherOpen) return
        islandScreenName = screenName
        islandOpenedBy = by
        islandAskedAt = Date.now()
        islandOpen = true
    }
    function closeIsland() { islandOpen = false; islandOpenedBy = "" }
    function toggleIsland() {
        const name = displayOutput || (Quickshell.screens.length ? Quickshell.screens[0].name : "")
        if (islandOpen) closeIsland()
        else if (bandFor(Quickshell.screens.find(s => s.name === name))) showToast("The Island is in the band beside the camera")
        else openIsland(name, "shortcut")
    }
    onWorkCoveredChanged: if (workCovered) closeIsland()
    // The opened Island shows what the banner did (the bell's dot, the activity): a banner, critical or not, is done.
    onIslandOpenChanged: if (islandOpen) bannerNotification = null
    // Its screen unplugged: nothing would close it.
    onIslandScreenChanged: if (!islandScreen) closeIsland()
    // A touchscreen: a direct input device (INPUT_PROP_DIRECT) with multitouch positions. The home line
    // shows only with one; looked for at start, every 30 s and when the screens change.
    property bool touchPresent: false
    Process {
        id: touchProbe
        command: ["sh", "-c", 'for d in /sys/class/input/event*/device; do p=$(cat "$d/properties" 2>/dev/null); p=${p##* }; a=$(cat "$d/capabilities/abs" 2>/dev/null); a=${a##* }; [ -n "$p" ] && [ $((0x$p & 2)) -ne 0 ] && [ $((0x${a:-0} & 0x20000000000000)) -ne 0 ] && { echo touch; exit 0; }; done; echo none']
        stderr: SplitParser { onRead: line => console.warn("touch-probe: " + line) }
        stdout: StdioCollector { onStreamFinished: root.touchPresent = this.text.trim() === "touch" }
    }
    Timer { interval: 30000; running: true; repeat: true; triggeredOnStart: true; onTriggered: if (!touchProbe.running) touchProbe.running = true }
    readonly property int screenCount: Quickshell.screens.length
    onScreenCountChanged: if (!touchProbe.running) touchProbe.running = true
    // Displays & Docks (spec §10.2, F-019; ADR-0016): flow-displays (session/displays.py) prints the DRM connectors, Niri's
    // outputs and DisplayLink's state once per run. It runs when Quick settings or the page opens, on the page's Refresh,
    // and a moment after a USB device or DRM card comes or goes (udevadm monitor, which waits on udev and costs nothing
    // between events); never on a timer.
    property var displaysStatus: null
    property string displaysError: ""
    property bool displaysAgain: false
    function readDisplays() { if (displaysProcess.running) displaysAgain = true; else displaysProcess.running = true }
    Process {
        id: displaysProcess
        command: ["flow-displays"]
        stderr: SplitParser { onRead: line => console.warn("flow-displays: " + line) }
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const status = JSON.parse(this.text)
                    if (!status || status.version !== 1 || !status.displaylink) throw new Error(status && status.error || "no status")
                    root.displaysStatus = status
                    root.displaysError = ""
                } catch (e) {
                    console.warn("flow-displays: " + e)
                    root.displaysError = "Could not read the displays' status"
                }
            }
        }
        onExited: if (root.displaysAgain) { root.displaysAgain = false; Qt.callLater(root.readDisplays) }
    }
    // A dock brings a burst of events (its hub, audio, network, then EVDI's card): one read once they settle.
    Timer { id: displaysSettle; interval: 1200; onTriggered: root.readDisplays() }
    Process {
        id: displaysMonitor
        // The kernel stops the monitor when the shell dies, as it does the controller. Quickshell ends its processes only
        // when it quits by itself: SIGTERM (a stop) or SIGKILL leaves them, the unit's KillMode=process keeps them, and
        // udevadm, which writes only when a device comes or goes, would never notice. (A crash is different: Quickshell's
        // handler execs a new shell in the same process, so nothing dies and this does not fire.)
        command: ["sh", "-c", 'command -v setpriv >/dev/null && exec setpriv --pdeathsig TERM "$@"; exec "$@"', "sh",
                  "udevadm", "monitor", "--udev", "--subsystem-match=usb/usb_device", "--subsystem-match=drm"]
        running: true
        onStarted: root.readDisplays()
        stdout: SplitParser { onRead: line => { if (line.startsWith("UDEV  [")) displaysSettle.restart() } }
        stderr: SplitParser { onRead: line => console.warn("udevadm: " + line) }
        // Not started again: Quick settings and the page still read on opening, and a monitor that keeps failing would
        // only fill the log.
        onExited: code => console.warn("displays: udevadm monitor exited " + code + "; docks are read when Quick settings or the page opens")
    }
    readonly property var displaysOutputs: displaysStatus ? displaysStatus.outputs.filter(o => o.enabled).concat(displaysStatus.outputs.filter(o => !o.enabled)) : []
    readonly property int displaysShown: displaysStatus ? displaysStatus.outputs.filter(o => o.enabled).length : Quickshell.screens.length
    readonly property var displayLink: displaysStatus ? displaysStatus.displaylink : null
    // A dock is plugged in and something stops it: what the row, the page and the warning say.
    readonly property bool displaysDockTrouble: !!displayLink && displayLink.docks.length > 0 && displayLink.problem !== ""
    readonly property string displaysRowValue: displaysDockTrouble ? "DisplayLink dock not working"
        : displaysShown + (displaysShown === 1 ? " display" : " displays") + (displayLink && displayLink.in_use ? " · DisplayLink" : "")
    function displayBackendLabel(backend) {
        return ({ native: "Built-in graphics", virtual: "Virtual", displaylink: "DisplayLink" })[backend] || "Unknown backend"
    }
    function displayFlowName(output) {
        const display = displays.find(d => d.output === output.name)
        return display && display.name ? display.name : output.enabled ? "Not numbered yet" : "Off"
    }
    function displayDetail(output) {
        const mode = output.mode ? output.mode.width + " × " + output.mode.height + (output.mode.refresh ? " · " + Math.round(output.mode.refresh) + " Hz" : "") : ""
        return [output.name, mode, output.scale ? "scale " + Math.round(output.scale * 100) / 100 : "", displayBackendLabel(output.backend)]
            .filter(part => part !== "").join("  ·  ")
    }
    function displaysProblemFor(problem) {
        return ({
            "driver-off": "A DisplayLink dock is plugged in, but DisplayLink's driver is off.",
            "evdi-missing": "DisplayLink's driver is on, but its kernel module, EVDI, is not loaded.",
            "service-stopped": "A DisplayLink dock is plugged in, but DisplayLink's service is not running."
        })[problem] || ""
    }
    readonly property string displaysProblemText: displayLink ? displaysProblemFor(displayLink.problem) : ""
    // The fix, in steps: words, and commands (command: true) shown in the technical font, to select and copy. The driver's
    // download and the two commands are the ones nixpkgs' displaylink package asks for (its requireFile message).
    readonly property var displaysFixSteps: !displayLink ? [] : ({
        "driver-off": [
            { text: "1. Turn it on in your NixOS configuration. DisplayLink's driver is not free software, so your configuration allows it, not Flow:" },
            { command: true, text: "services.flow.displaylink.enable = true;\nnixpkgs.config.allowUnfreePackages = [ \"displaylink\" ];" },
            { text: "2. Download the driver once, accepting DisplayLink's licence, from https://www.synaptics.com/products/displaylink-usb-graphics-software-ubuntu-63. Then, in the folder it downloaded to, add it to the Nix store as NixOS asks:" },
            { command: true, text: "mv \"DisplayLink USB Graphics Software for Ubuntu6.3-EXE.zip\" displaylink-630.zip\nnix-prefetch-url file://$PWD/displaylink-630.zip" },
            { text: "3. Rebuild your system (sudo nixos-rebuild switch), restart the computer, and plug the dock in again." }],
        "evdi-missing": [
            { text: "Restart the computer: EVDI loads at startup, and a system switch alone does not load it. If it is still not loaded after a restart, the kernel's log says why:" },
            { command: true, text: "journalctl -k -b | grep -i evdi" }],
        "service-stopped": [
            { text: "Restart the service, or unplug the dock and plug it in again, which starts it too. If it stops again, its log says why:" },
            { command: true, text: "sudo systemctl restart dlm\njournalctl -u dlm -b" }]
    })[displayLink.problem] || []
    // Opened from Quick settings, Desk is not laid out yet, and a reveal then scrolls nothing: it waits for Desk's first
    // frame (deskDrawn).
    property bool displaysRevealPending: false
    // ---- The lock screen's PIN (docs/engineering/ADR-0017-lock-pin.md): Settings, Lock screen ----------------------------
    // Root keeps it (ADR-0018: a scrypt hash behind flow-lock-pin's socket) and checks the account password before any change.
    // The password is asked first, and checked through Flow's lock's own PAM service for an answer at once; it is then held
    // until the PIN is confirmed (or, to remove the PIN, sent at once), and goes to flow-lock-pin on its standard input with the
    // PIN, never in its arguments. Cancel, a wrong password and closing the page drop it, and so does a minute after its step: a
    // form left at "The new PIN" in an unattended, unlocked session never lets the next person at the keyboard set a PIN with it. Tests name PAM services, a store's
    // socket and a state folder of their own, taken only with names starting with flow-lock-test; nothing Flow ships sets them.
    readonly property string lockPinTestService: Quickshell.env("FLOW_LOCK_TEST_PIN_SERVICE") || ""
    readonly property bool lockPinTest: /^flow-lock-test[a-z0-9-]*$/.test(lockPinTestService)
    readonly property string lockPinService: lockPinTest ? lockPinTestService : "flow-lock-pin"
    readonly property string lockPinState: lockPinTest ? (Quickshell.env("FLOW_LOCK_TEST_PIN_STATE") || "") : ""
    readonly property string lockPinSocket: lockPinTest ? (Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET") || "") : ""
    readonly property string lockPasswordTestService: Quickshell.env("FLOW_LOCK_TEST_PAM_SERVICE") || ""
    readonly property string lockPasswordService: /^flow-lock-test[a-z0-9-]*$/.test(lockPasswordTestService) ? lockPasswordTestService : "flow-lock"
    property var lockPinStatus: null
    property string lockPinStep: ""  // "", then "password", "pin", "confirm" and "saving" (to remove: "password", "saving")
    property string lockPinAction: "set"  // or "remove"
    property string lockPinFirst: ""  // the new PIN, until it is confirmed or the form closes
    property string lockPinPassword: ""  // the account password, from its step until it is sent or the form closes
    property string lockPinMessage: ""
    property bool lockPinMessageIsError: false
    readonly property string lockPinSummary: !lockPinStatus ? "Couldn’t read whether a PIN is set."
        : lockPinStatus.service === false ? "PIN unlock isn’t available here: its PAM service, flow-lock-pin, is not installed."
        : !lockPinStatus.set && lockPinStatus.legacy ? "No PIN: the lock screen asks for your password. A PIN set before Flow kept it safe from other programs no longer works: set it up again."
        : !lockPinStatus.set ? "No PIN: the lock screen asks for your password."
        : lockPinStatus.locked_out ? "PIN set, but turned off after " + lockPinStatus.limit + " wrong tries, until your password unlocks the lock screen."
        : "PIN set: the lock screen asks for it first, with a number pad. Your password still works."
    function lockPinCommand(args) {
        return ["flow-lock-pin"].concat(lockPinSocket !== "" ? ["--socket", lockPinSocket] : [])
            .concat(lockPinState !== "" ? ["--state", lockPinState] : []).concat(args)
    }
    function readLockPin() { lockPinStatusProcess.running = true }
    function lockPinBegin(action) {
        lockPinFirst = ""
        lockPinPassword = ""
        lockPinMessage = ""
        lockPinAction = action
        lockPinStep = "password"
    }
    // The held password's minute, from the password step's success.
    Timer {
        id: lockPinPasswordLife
        interval: 60000
        onTriggered: {
            if (root.lockPinPassword === "" || root.lockPinStep === "saving") return
            root.lockPinPassword = ""
            root.lockPinFirst = ""
            root.lockPinStep = "password"
            root.lockPinSay("More than a minute passed: enter your password again.", true)
        }
    }
    onLockPinPasswordChanged: if (lockPinPassword === "") lockPinPasswordLife.stop()
    function lockPinCancel() {
        if (lockPinPam.active) lockPinPam.abort()
        lockPinPam.pending = ""
        lockPinFirst = ""
        lockPinPassword = ""
        if (lockPinStep !== "saving") lockPinStep = ""
    }
    // What flow-lock-pin's exit status says (session/lock_pin.py): 2 not a PIN, 3 a wrong password, else the store didn't answer.
    function lockPinRefused(code, failed) {
        lockPinSay(code === 3 ? "Wrong password" : code === 2 ? "A PIN has 4 to 12 digits" : failed, true)
    }
    function lockPinSay(text, isError) { lockPinMessage = text; lockPinMessageIsError = isError }
    function lockPinNext(text) {
        if (lockPinStep === "password") {
            if (text === "" || lockPinPam.active) return
            lockPinPassword = text
            lockPinPam.pending = text
            lockPinSay("Checking…", false)
            if (!lockPinPam.start()) { lockPinPam.pending = ""; lockPinPassword = ""; lockPinSay("Couldn’t check the password", true) }
        } else if (lockPinStep === "pin") {
            if (!/^[0-9]{4,12}$/.test(text)) { lockPinSay("A PIN has 4 to 12 digits", true); return }
            lockPinFirst = text
            lockPinSay("", false)
            lockPinStep = "confirm"
        } else if (lockPinStep === "confirm") {
            if (text !== lockPinFirst) {
                lockPinFirst = ""
                lockPinSay("The two PINs differ. Enter the new PIN again.", true)
                lockPinStep = "pin"
                return
            }
            lockPinStep = "saving"
            lockPinSay("Saving…", false)
            lockPinSetProcess.running = true
        }
    }
    PamContext {
        id: lockPinPam
        property string pending: ""
        config: root.lockPasswordService
        configDirectory: "/etc/pam.d"
        onPamMessage: {
            if (!responseRequired) return
            if (pending !== "") { const answer = pending; pending = ""; respond(answer) } else abort()
        }
        onCompleted: result => {
            pending = ""
            if (root.lockPinStep !== "password") return
            if (result !== PamResult.Success) { root.lockPinPassword = ""; lockPinField.clear(); root.lockPinSay("Wrong password", true) }
            else if (root.lockPinAction === "remove") {
                root.lockPinStep = "saving"
                root.lockPinSay("Removing…", false)
                lockPinClearProcess.running = true
            } else { root.lockPinSay("", false); root.lockPinStep = "pin"; lockPinPasswordLife.restart() }
        }
        onError: error => {
            pending = ""
            root.lockPinPassword = ""
            if (active) abort()
            lockPinField.clear()
            root.lockPinSay("Couldn’t check the password", true)
        }
    }
    Process {
        id: lockPinStatusProcess
        stderr: SplitParser { onRead: line => console.warn("flow-lock-pin: " + line) }
        command: root.lockPinCommand(["status", "--service", root.lockPinService])
        stdout: StdioCollector { onStreamFinished: { try { root.lockPinStatus = JSON.parse(this.text) } catch (error) { root.lockPinStatus = null } } }
        onExited: (code, status) => { if (code !== 0) root.lockPinStatus = null }
    }
    Process {
        id: lockPinSetProcess
        stderr: SplitParser { onRead: line => console.warn("flow-lock-pin: " + line) }
        command: root.lockPinCommand(["set"])
        stdinEnabled: true
        onStarted: { write(root.lockPinPassword + "\n" + root.lockPinFirst + "\n"); root.lockPinFirst = ""; root.lockPinPassword = "" }
        onExited: (code, status) => {
            root.lockPinFirst = ""
            root.lockPinPassword = ""
            root.lockPinStep = ""
            if (code === 0) root.lockPinSay("PIN set. The lock screen asks for it first; your password still works.", false)
            else root.lockPinRefused(code, "Couldn’t save the PIN")
            root.readLockPin()
        }
    }
    Process {
        id: lockPinClearProcess
        stderr: SplitParser { onRead: line => console.warn("flow-lock-pin: " + line) }
        command: root.lockPinCommand(["clear"])
        stdinEnabled: true
        onStarted: { write(root.lockPinPassword + "\n"); root.lockPinPassword = "" }
        onExited: (code, status) => {
            root.lockPinPassword = ""
            root.lockPinStep = ""
            if (code === 0) root.lockPinSay("PIN removed: the lock screen asks for your password.", false)
            else root.lockPinRefused(code, "Couldn’t remove the PIN")
            root.readLockPin()
        }
    }
    function openLockPinPage() {
        quickSettingsOpen = false
        if (!deskOpen) toggleDesk()
        settingsOpen = true
        readLockPin()
        lockPinReveal.restart()
    }
    Timer { id: lockPinReveal; interval: 250; onTriggered: { root.reveal(lockPinFoot); root.reveal(lockPinHeading) } }
    // Each step and each message moves the buttons down: they are kept on screen (once laid out).
    Timer { id: lockPinFootReveal; interval: 50; onTriggered: root.reveal(lockPinFoot) }
    onLockPinStepChanged: if (lockPinPageShown) lockPinFootReveal.restart()
    onLockPinMessageChanged: if (lockPinPageShown) lockPinFootReveal.restart()
    readonly property bool lockPinPageShown: deskOpen && settingsOpen
    onLockPinPageShownChanged: if (lockPinPageShown) readLockPin(); else lockPinCancel()

    function openDisplaysPage() {
        quickSettingsOpen = false
        if (!deskOpen) toggleDesk()
        settingsOpen = true
        displaysRevealPending = true
        if (deskDrawn) Qt.callLater(revealDisplaysPage)
    }
    // deskDrawn's handler, with the overview's, is by deskDrawn's declaration.
    function revealDisplaysPage() {
        displaysRevealPending = false
        // The section's foot, then its heading: as much of it as fits, from the top.
        reveal(displaysRefresh)
        reveal(displaysHeading)
    }
    readonly property bool displaysPageShown: deskOpen && settingsOpen
    onDisplaysPageShownChanged: if (displaysPageShown) readDisplays()
    Connections { target: root; function onQuickSettingsOpenChanged() { if (root.quickSettingsOpen) root.readDisplays() } }
    // The Island's warning: once per plug-in (a dock's bus and device number, new each time it is plugged in), through the
    // shell's own notification server as the low-battery warning goes. A dock that works again, or goes, takes it back.
    readonly property string displaysWarningApp: "Flow displays"
    property var displaysWarnedPlugs: []
    // Kept in the runtime directory, so a shell restart does not warn again for the same plug-in. It is cleared at reboot,
    // as USB device numbers are.
    property bool displaysWarnedLoaded: false
    FileView {
        id: displaysWarnedFile
        path: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR") + "/flow-displays-warned.json" : ""
        blockLoading: true
        printErrors: false
    }
    onDisplaysWarnedPlugsChanged: if (displaysWarnedLoaded && displaysWarnedFile.path) displaysWarnedFile.setText(JSON.stringify(displaysWarnedPlugs))
    property var displaysSending: []
    onDisplaysStatusChanged: checkDisplaysWarning()
    // It reads the new status itself: bindings on displaysStatus (displayLink, displaysDockTrouble) may not have caught up
    // when this handler runs.
    function checkDisplaysWarning() {
        const dl = displaysStatus ? displaysStatus.displaylink : null
        if (!dl) return
        if (!displaysWarnedLoaded) {
            try {
                const saved = JSON.parse(displaysWarnedFile.text() || "[]")
                if (Array.isArray(saved)) displaysWarnedPlugs = saved.filter(plug => typeof plug === "string")
            } catch (e) {}
            displaysWarnedLoaded = true
        }
        const plugs = dl.docks.map(dock => dock.plug)
        displaysWarnedPlugs = displaysWarnedPlugs.filter(plug => plugs.includes(plug))
        if (!(plugs.length > 0 && dl.problem !== "")) {
            for (const n of [...notificationServer.trackedNotifications.values]) if (n.appName === displaysWarningApp) n.dismiss()
            return
        }
        const fresh = plugs.filter(plug => !displaysWarnedPlugs.includes(plug))
        if (!fresh.length || displaysWarnProcess.running) return
        displaysWarnedPlugs = displaysWarnedPlugs.concat(fresh)
        displaysSending = fresh
        const dock = dl.docks.find(d => fresh.includes(d.plug))
        displaysWarnProcess.command = ["busctl", "--user", "--", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", displaysWarningApp, "0", "", "DisplayLink dock not working",
            (dock && dock.product ? dock.product + ": " : "") + displaysProblemFor(dl.problem) + " Settings, Displays & Docks says how to fix it.",
            "0", "1", "urgency", "y", "1", "-1"]
        displaysWarnProcess.running = true
    }
    // A call that fails does not use up the plug-in: the next read tries again.
    Process {
        id: displaysWarnProcess
        stderr: SplitParser { onRead: line => console.warn("busctl: " + line) }
        onExited: code => {
            if (code !== 0) {
                console.warn("displays warning: busctl exited " + code)
                root.displaysWarnedPlugs = root.displaysWarnedPlugs.filter(plug => !root.displaysSending.includes(plug))
            }
            root.displaysSending = []
        }
    }
    // Moving between spaces on a display: the work indicator shows for a moment, then goes.
    property bool spacesMoving: false
    property string movedFrom: ""
    readonly property string activeSpaceKey: displayOutput + "\n" + (activeSpace ? activeSpace.id : "")
    onActiveSpaceKeyChanged: {
        if (movedFrom && activeSpace && movedFrom.split("\n")[0] === displayOutput && movedFrom !== activeSpaceKey) {
            spacesMoving = true
            movingTimer.restart()
        }
        movedFrom = activeSpace ? activeSpaceKey : ""
    }
    Timer { id: movingTimer; interval: 1200; onTriggered: root.spacesMoving = false }
    // Super+Alt, display digit, then space digit: the display digit waits here for the space digit.
    property int pendingDisplay: -1
    property string toast: ""
    function showToast(text) { toast = text; toastTimer.restart() }
    function displayDigit(digit) {
        if (pendingDisplay < 0) {
            const target = displays.find(d => d.number === digit)
            if (displays.length && !target) { showToast("External " + digit + " is not connected"); return }
            pendingDisplay = digit
            toastTimer.stop()
            toast = "External " + digit + (target ? " · " + target.label : "") + " — choose a pinned space"
            displayDigitTimer.restart()
            return
        }
        const display = pendingDisplay
        pendingDisplay = -1
        displayDigitTimer.stop()
        showToast("External " + display + " · space " + digit)
        spaceAction("focus-number", display + ":" + digit)
    }
    Timer {
        id: displayDigitTimer; interval: 1500
        onTriggered: if (root.pendingDisplay >= 0) { root.pendingDisplay = -1; root.showToast("Display shortcut cancelled") }
    }
    Timer { id: toastTimer; interval: 1800; onTriggered: root.toast = "" }
    // The active space as Work shows it: its place in this display's Flow and, for a Group, the focused app.
    readonly property int activeSpaceIndex: displaySpaces.findIndex(space => space.active)
    readonly property var activeSpace: activeSpaceIndex >= 0 ? displaySpaces[activeSpaceIndex] : null
    property string lastFocusedGroup: ""
    property var lastFocusedMember: null
    onActiveSpaceChanged: {
        const space = activeSpace
        const member = space && space.group_id ? space.members.find(m => m.active) : null
        if (member && space.group_id === lastFocusedGroup && lastFocusedMember !== null && member.id !== lastFocusedMember)
            showToast((member.app_name || member.label).slice(0, 40) + " is now focused" + (menuPreferences.appMenuEnabled ? " · menus updated" : ""))
        lastFocusedGroup = member ? space.group_id : ""
        lastFocusedMember = member ? member.id : null
        // Overview's snapshot of this space once it has settled; a refresh hands over a new object
        // for the same space (a title changes), which is not a move.
        if (space && String(space.id) !== settledSpaceId) { settledSpaceId = String(space.id); snapshotSettle.restart() }
    }
    property string spacesError: ""
    property var pendingSpaceActions: []
    // Actions of the user's, not background jobs. Controls stay enabled through refreshes, automatic layout
    // (when a Group asks for it and its display turned) and automatic recovery: a control that
    // turned disabled would drop keyboard focus. Space actions queue behind them, and flow-recovery waits for
    // flow-spaces on spaces.lock.
    readonly property bool spacesWorking: spacesProcess.running && !["refresh", "auto-layout"].includes(spacesProcess.command[1])
    readonly property bool recoveryWorking: recoveryProcess.running && !String(recoveryProcess.command[1]).startsWith("auto-")
    // Desk's Save session button, and search's. From search, Desk is closed, so the result is a toast.
    property bool recoveryToast: false
    function startSaveSession(fromSearch) {
        const busy = recoveryProcess.running ? "Wait for automatic recovery to finish" : spacesWorking ? "Wait for the current action" : ""
        if (busy) { if (fromSearch) showToast(busy); else recoveryMessage = busy; return }
        recoveryToast = fromSearch
        recoveryProcess.command = ["flow-recovery", "save"]
        recoveryProcess.running = true
    }
    function renameGroup(id, label) {
        if (recoveryProcess.running || spacesWorking || pendingSpaceActions.length) { spacesError = "Wait for the current action"; return }
        recoveryProcess.command = ["flow-recovery", "rename-group", id, label]
        recoveryProcess.running = true
    }
    function spaceAction(action, id) {
        if (action === "refresh") { requestRefresh(); return }
        // A recovery the user started refuses; an automatic one (every 30 s) is waited for.
        if (recoveryWorking) { if (action !== "refresh") spacesError = "Wait for session recovery to finish"; return }
        if (recoveryProcess.running || spacesProcess.running || pendingSpaceActions.length) {
            if (action !== "refresh") {
                if (pendingSpaceActions.length >= 8) spacesError = "Too many pending actions"
                else pendingSpaceActions = pendingSpaceActions.concat([{action: action, id: id}])
            }
            return
        }
        runSpaces(action, id)
    }
    function drainSpaceActions() {
        if (spacesProcess.running || recoveryProcess.running || !pendingSpaceActions.length) return
        const next = pendingSpaceActions[0]
        pendingSpaceActions = pendingSpaceActions.slice(1)
        runSpaces(next.action, next.id)
    }
    function runSpaces(action, id) {
        spacesProcess.command = id ? ["flow-spaces", action, id] : ["flow-spaces", action]
        spacesProcess.running = true
    }
    // Flow's state as flow-spaces or the controller reported it.
    function applySpaces(result) {
        if (result.error) { spacesError = result.error; return }
        if (JSON.stringify(windows) !== JSON.stringify(result.windows)) {
            const active = w => (w.find(item => item.active) || { id: -1 }).id
            if (active(windows) !== active(result.windows)) { appMenuFocusMoves += 1; requestAppIdentity() }
            windows = result.windows
        }
        if (JSON.stringify(displaySpaces) !== JSON.stringify(result.spaces)) displaySpaces = result.spaces
        if (JSON.stringify(layers) !== JSON.stringify(result.layers || [])) layers = result.layers || []
        if (JSON.stringify(incompleteGroups) !== JSON.stringify(result.incomplete_groups || [])) incompleteGroups = result.incomplete_groups || []
        if (JSON.stringify(pins) !== JSON.stringify(result.pins)) pins = result.pins
        if (JSON.stringify(otherPins) !== JSON.stringify(result.other_pins || [])) otherPins = result.other_pins || []
        displayLabel = result.display ? result.display.label : ""
        displayName = result.display ? result.display.name || "" : ""
        displayOutput = result.display ? result.display.output || "" : ""
        displayCount = result.display_count || 1
        if (JSON.stringify(displays) !== JSON.stringify(result.displays || [])) displays = result.displays || []
        displayOrientation = result.orientation || ""
    }
    Process {
        id: spacesProcess
        // The controller reads what the action changed, which Niri may not have sent an event for (a pin).
        onRunningChanged: if (!running) { root.requestRefresh(); if (root.pendingSpaceActions.length) Qt.callLater(root.drainSpaceActions) }
        // Its messages and tracebacks reach the shell's log (the flow-shell unit's journal), as the controller's do.
        stderr: SplitParser { onRead: line => console.warn("flow-spaces: " + line) }
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const result = JSON.parse(this.text)
                    const opened = root.openGroupOpened
                    root.openGroupOpened = ""
                    if (result.error && result.open_group && opened && result.pin === opened) {
                        root.showToast("Not every app of this Group opened")
                    } else if (result.error && result.open_group) {
                        // A pinned Group with an app closed: all of them open, then the pin is focused.
                        Qt.callLater(function() { root.openGroup(result.open_group, result.pin) })
                    } else if (result.error && spacesProcess.command[1] === "resize") {
                        // A resize key's refusal is a toast, and nothing more: no line left in Desk or the switcher
                        // for a key the user pressed by habit.
                        root.showToast(result.error)
                    } else if (result.error) {
                        root.spacesError = result.error
                        if (spacesProcess.command[1] !== "refresh" && spacesProcess.command[1] !== "auto-layout" && !root.switcherOpen) {
                            // Over Overview or search the error is a toast; elsewhere Desk shows it.
                            if (root.spacesOverviewOpen || root.searchOpen) root.showToast(result.error)
                            else root.deskOpen = true
                        }
                    } else {
                        root.applySpaces(result)
                        if (result.action !== "refresh") root.spacesError = ""
                        if (result.notice) root.showToast(result.notice)
                        if (["focus", "focus-number", "focus-window", "move-to-display"].includes(result.action)) { root.deskOpen = false; root.switcherOpen = false }
                        else if (result.action === "pin" && !root.spacesOverviewOpen) root.deskOpen = true
                    }
                } catch (e) { root.spacesError = "Could not read pinned spaces" }
            }
        }
    }
    Process {
        id: recoveryProcess
        // Ended, answer read or not: the marker now says what saving does. Space actions held back meanwhile run;
        // the opened Group's pin is focused only when none was.
        onRunningChanged: if (!running) {
            if (["auto-start", "auto-seen"].includes(recoveryProcess.command[1])) root.recoveryAnswered = true
            if (root.openGroupFocus) Qt.callLater(root.focusOpenedGroup)
            if (root.pendingSpaceActions.length) Qt.callLater(root.drainSpaceActions)
        }
        stderr: SplitParser { onRead: line => console.warn("flow-recovery: " + line) }
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const result = JSON.parse(this.text)
                    root.recoveryMessage = result.error || result.message || "Recovery unavailable"
                    if (recoveryProcess.command[1] === "save" && root.recoveryToast) { root.recoveryToast = false; root.showToast(root.recoveryMessage) }
                    if (recoveryProcess.command[1] === "open-group") {
                        const pin = root.openGroupPin
                        root.openGroupPin = ""
                        if (result.error || !result.complete) root.showToast(result.error || result.message)
                        if (!result.error && result.complete && pin) { root.openGroupFocus = pin; Qt.callLater(root.focusOpenedGroup) }
                    }
                    if (recoveryProcess.command[1] === "auto-start" || recoveryProcess.command[1] === "auto-ready") {
                        root.autoSaveLifts = !!result.error && !!result.lifts  // first: autoSaveWanted stays as it is
                        root.autoRecoveryBlocked = !!result.error
                        if (!result.error) root.autoSaveResumedAt = Date.now()  // Save session resumed it, or a start
                        root.sayLoginNotes(recoveryProcess.command[1], result)
                        if (result.error) root.recoveryPauseReason = result.error
                        // Nothing was reopened, and the saved session was moved aside: said, as the user expected it back.
                        if (result.set_aside && result.pinned && result.complete === false) root.showToast("Not every pinned space opened; the saved session was kept aside. See Settings")
                        else if (result.set_aside && result.pinned) root.showToast("Your pinned spaces are back; the rest of the saved session was kept aside. See Settings")
                        else if (result.set_aside) root.showToast("Nothing was reopened; the saved session was kept aside. See Settings")
                        // A pause from earlier in this session (a shell restart since): said, as when it came.
                        // A recovery that ran and could not finish opens Settings: it runs only at a Niri instance's first
                        // shell start, and not into windows open past its first ten minutes (restore.automatic), so as a
                        // rule before work; a shell restarted early with no marker is the exception.
                        if (result.error && result.paused) root.showToast("Automatic saving is paused. Open Settings to review the session")
                        else if (result.error) { root.deskOpen = true; root.settingsOpen = true; Qt.callLater(function() { root.reveal(recoveryStatus) }) }
                    }
                    // At each start, whatever the setting: the set-aside session to show, kept across a restart.
                    if ((recoveryProcess.command[1] === "auto-start" || recoveryProcess.command[1] === "auto-seen") && "aside" in result) root.keepAside(result.aside)
                    if (recoveryProcess.command[1] === "dismiss" && !result.error && "aside" in result) root.keepAside(result.aside)
                    if (recoveryProcess.command[1] === "save" && !result.error && recoveryPreferences.sessionRecovery) autoReadyTimer.restart()
                    if (recoveryProcess.command[1] === "restore" && recoveryProcess.command.length > 2) {
                        if (result.complete) root.keepAside("aside" in result ? result.aside : null)
                        else if (result.launched || result.recorded) root.recoverySetAsideLeft = result.recorded ? result.error
                            : "Reopening " + root.recoverySetAside + " did not bring everything back (" + (result.error || result.message).replace(/\.$/, "") + "). Apps that started may still open. Open the rest yourself: reopening it again would open those twice. Once you have checked your workspaces, remove " + root.recoverySetAside + ".reopened to try again."
                    }
                    if (recoveryProcess.command[1] === "rename-group") {
                        root.spacesError = result.error || ""
                        if (!result.error) root.renameGroupId = ""
                    }
                    if (!result.error) root.requestRefresh()
                } catch (e) { root.recoveryMessage = "Could not read recovery result" }
            }
        }
    }
    // At each start, whatever the setting: auto-start when it is on, auto-seen when it is off. Either marks this
    // Niri instance as having had a shell, so a shell started again in it (a crash, an upgrade, the setting
    // switched on by hand) never reopens the saved session into the windows already open (restore.automatic).
    Timer {
        id: autoStartTimer; interval: 3000
        Component.onCompleted: start()
        onTriggered: {
            if (recoveryProcess.running || spacesProcess.running) { restart(); return }
            recoveryProcess.command = ["flow-recovery", recoveryPreferences.sessionRecovery ? "auto-start" : "auto-seen"]
            recoveryProcess.running = true
        }
    }
    Timer {
        id: autoReadyTimer; interval: 200
        onTriggered: {
            if (!recoveryPreferences.sessionRecovery) return
            if (recoveryProcess.running || spacesProcess.running) { restart(); return }
            recoveryProcess.command = ["flow-recovery", "auto-ready"]; recoveryProcess.running = true
        }
    }
    // Automatic saving is the controller's (flow_controller.py): it saves while the shell asks it to, with the
    // setting on, recovery not paused and no Save session, Restore session or rename running (a save during a
    // restore would replace the session it restores, and stop it). It says how each save went. A save that went
    // well leaves the pause as it is: one that ended as the setting was switched must not undo that pause.
    readonly property bool autoSaveWanted: recoveryPreferences.sessionRecovery && (!autoRecoveryBlocked || autoSaveLifts) && !recoveryWorking
    onAutoSaveWantedChanged: if (controller.connected) {
        controller.write(JSON.stringify({ auto_save: autoSaveWanted }) + "\n")
        controller.flush()
    }
    function autoSaved(result) {
        if (!recoveryPreferences.sessionRecovery) return  // switched off since
        recoveryMessage = result.error || result.message || "Recovery unavailable"
        // A save that ran ("written", saved or not) since automatic saving's own pause: the pause is lifted (restore
        // says "resumed"; one made ready another way saves too). A skipped empty workspace is no save.
        if (result.written !== undefined && autoRecoveryBlocked && autoSaveLifts) {
            autoRecoveryBlocked = false; autoSaveLifts = false; autoSaveResumedAt = Date.now()
            if (!autoSaveResumeTold) { autoSaveResumeTold = true; showToast("Automatic saving resumed") }
            return
        }
        if (!result.error) return
        // Still paused, tried again: the reason may be new, the pause is not; unless one that lifted now waits.
        const told = autoRecoveryBlocked && (!autoSaveLifts || !!result.lifts)
        autoSaveLifts = !!result.lifts  // first: autoSaveWanted stays true through a pause that lifts
        autoRecoveryBlocked = true
        recoveryPauseReason = result.error
        // Said, not shown: the pause comes while the user works (two windows of one app is enough), so the Desk
        // stays closed. Settings holds the reason and Save session. A pause that lifts is said once while saving
        // flaps (moving between a workspace it refuses and one it saves), and again once a resume has held
        // autoSaveToldAgain: a pause that then held to logout would leave nothing reopened at the next login,
        // unsaid. One that waits for Save session does not flap, and is always said.
        const heldSince = autoSaveResumedAt > 0 && Date.now() - autoSaveResumedAt >= autoSaveToldAgain
        if (!told && (!result.lifts || !autoSavePauseTold || heldSince)) {
            autoSavePauseTold = true; autoSaveResumeTold = false
            showToast("Automatic saving paused. Open Settings to review the session")
        }
    }
    // A display that changes size (a rotation) reshapes the Layers Flow shaped on the next refresh, and Niri
    // may send no window event for a workspace with only floating windows.
    readonly property string screenSizes: Quickshell.screens.map(screen => screen.name + " " + screen.width + "x" + screen.height).join(",")
    onScreenSizesChanged: requestRefresh()
    // Automatic layout runs when a Group that asks for it does not suit its display's orientation: after a
    // rotation, a move to another display or the toggle. It waits while a shell surface is open or another
    // action runs, and a pass that leaves the same Groups unsuited is not repeated until something changes.
    property string displayOrientation: ""
    readonly property string autoLayoutDue: {
        if (!displayOrientation) return ""
        const target = displayOrientation === "portrait" ? "stack" : "side-by-side"
        const unsuited = displaySpaces.filter(space => space.auto_layout && space.group_layout !== target)
        return unsuited.length ? displayOrientation + " " + unsuited.map(space => space.group_id + ":" + space.group_layout).join(",") : ""
    }
    readonly property bool autoLayoutIdle: !deskOpen && !switcherOpen && !overviewOpen && !spacesOverviewOpen && !searchOpen && !shortcutsOpen
        && !appMenuOpen && !quickSettingsOpen && !notificationsOpen && !spacesProcess.running && !recoveryProcess.running
        && !pendingSpaceActions.length
    property string autoLayoutTried: ""
    onAutoLayoutDueChanged: { if (!autoLayoutDue) autoLayoutTried = ""; autoLayoutCheck.restart() }
    onAutoLayoutIdleChanged: if (autoLayoutIdle) autoLayoutCheck.restart()
    Timer {
        id: autoLayoutCheck; interval: 300
        onTriggered: if (root.autoLayoutDue && root.autoLayoutDue !== root.autoLayoutTried && root.autoLayoutIdle) {
            root.autoLayoutTried = root.autoLayoutDue
            root.spaceAction("auto-layout")
        }
    }
    // For tests/niri_performance_smoke.py: how long the last opening of each surface took inside the shell, from
    // the request to its content. Desk: until its first frame is drawn and the refresh it asked the controller
    // for has come, whichever is later (the answer usually waits for that frame, but not always). Overview:
    // until its first frame with every card, after its snapshot. Search: until it shows a listing. Each entry
    // is {ms, count}; Desk's also has the id of the refresh it asked for (refresh), which the smoke finds among
    // the asks the controller answered, with how long each waited there.
    property var openStarted: ({})
    property var openTook: ({})
    function openBegins(name) { openStarted[name] = Date.now() }
    function openEnds(name, more) {
        if (!openStarted[name]) return
        openTook[name] = Object.assign({ ms: Date.now() - openStarted[name], count: ((openTook[name] || {}).count || 0) + 1 }, more || {})
        delete openStarted[name]
    }
    Connections {
        target: root
        function onDeskDrawnChanged() { if (root.deskDrawn && root.deskAnswered) root.openEnds("desk", { refresh: root.deskRefresh }) }
        // An opening that closed before it ended times nothing later (Desk opened without toggleDesk is not timed).
        function onDeskOpenChanged() { if (!root.deskOpen) { root.deskAnswered = false; delete root.openStarted.desk } }
    }
    // Toggles that came while a transition was still running, for tests/niri_desk_overview_smoke.py: each must count.
    property int deskTogglesMidRise: 0
    // Desk and Overview are on screen: shown, and their first frame drawn. The work view's Island and indicators stay
    // until then (Desk and Overview are mapped above them), so the screen never shows work without them first: with
    // Reduce motion, five frames (about 110 ms) of that came before Desk in the guest.
    property bool deskDrawn: false
    property bool overviewDrawn: false
    // Between Overview and Desk, the one going stays on screen until the one coming has drawn its first frame, so the
    // work never shows between them.
    property bool deskHeld: false
    property bool overviewHeld: false
    readonly property bool workCovered: (deskOpen && deskDrawn) || (spacesOverviewOpen && overviewDrawn) || deskHeld || overviewHeld
    onDeskDrawnChanged: {
        if (deskDrawn) overviewHeld = false
        if (deskDrawn && displaysRevealPending) Qt.callLater(revealDisplaysPage)
    }
    onOverviewDrawnChanged: if (overviewDrawn) deskHeld = false
    onDeskOpenChanged: if (!deskOpen) overviewHeld = false
    onSpacesOverviewOpenChanged: if (!spacesOverviewOpen && !overviewPending) deskHeld = false
    onOverviewPendingChanged: if (!overviewPending && !spacesOverviewOpen) deskHeld = false
    // Held where the change is made, whoever asks for it (a key, a button, search, the IPC): toggleDesk from Overview,
    // openSpacesOverview from Desk. Never longer than 0.6 s from the latest hold.
    function holdDesk() { deskHeld = true; holdTimer.restart() }
    function holdOverview() { overviewHeld = true; holdTimer.restart() }
    Timer { id: holdTimer; interval: 600; onTriggered: { root.deskHeld = false; root.overviewHeld = false } }
    property int overviewAgainWhilePending: 0
    function toggleDesk() {
        if (deskOpen && deskEnter.running) deskTogglesMidRise += 1
        // Opening, the registry closes every other surface, Overview held until Desk has drawn (surfaceOpened).
        if (!deskOpen) { Quickshell.execDetached(["niri", "msg", "action", "close-overview"]); openBegins("desk"); deskAnswered = false }
        overviewPending = false
        deskOpen = !deskOpen
        if (deskOpen) deskRefresh = requestRefresh()
    }

    // The search panel is the launcher; closeLauncher remains the name its callers know.
    function closeLauncher() { closeSearch() }
    function openSearch() {
        if (searchOpen) { closeSearch(); return }
        openSearchPanel(false)
    }

    function launcherBusy() { return searchOpen }
    function otherSurfaceOpen() { return switcherOpen || quickSettingsOpen || notificationsOpen || appMenuOpen || shortcutsOpen }
    function openApps() {
        if (searchOpen) { closeSearch(); return }
        openSearchPanel(true)
    }

    function toggleSwitcher() {
        if (switcherOpen) { switcherOpen = false; return }
        switcherFocusKey = "current"
        switcherOpen = true
        spaceAction("refresh")
    }

    // Niri's live Overview: real windows, zoomed out. It stays a button in the Spaces switcher.
    function showOverview(action = "open-overview") {
        closeAllSurfaces()
        Quickshell.execDetached(["niri", "msg", "action", action])
    }

    // Flow's Overview, as in the prototype: this display's spaces in one row. Niri offers no capture of
    // a single window, but a space fills its display while it is focused, so each card shows the
    // snapshot taken the last time its space was on screen, the way a phone's app switcher does.
    // Snapshots are taken by grim (wlr-screencopy) into the session's runtime directory: Qt's own
    // grabToImage crashed Quickshell 0.3.2 on Niri, and Niri's screenshot action fills the clipboard.
    property bool spacesOverviewOpen: false
    // Opening waits for a fresh snapshot; any other surface opening meanwhile cancels it.
    property bool overviewPending: false
    // The selection is a space, not a position: refreshes replace the list (a title changes, a window
    // opens) and the selection must stay on the same space.
    property string overviewSpaceId: ""
    readonly property int overviewIndex: {
        const found = displaySpaces.findIndex(space => String(space.id) === overviewSpaceId)
        return found >= 0 ? found : Math.max(0, Math.min(displaySpaces.length - 1, activeSpaceIndex))
    }
    property var spaceSnapshots: ({})   // space id -> {version, look, at} of its snapshot file
    // Snapshots are screen contents: only in the session's private runtime directory, never /tmp.
    readonly property string snapshotDir: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR") + "/flow-snapshots" : ""
    function snapshotUrl(space) {
        const taken = space ? spaceSnapshots[String(space.id)] : null
        const version = taken ? taken.version : 0
        return version ? "file://" + snapshotDir + "/" + space.id + ".jpg?v=" + version : ""
    }
    readonly property var overviewSpace: displaySpaces[overviewIndex] || null
    function pinOfSpace(space) {
        return space ? pins.find(pin => (pin.window_ids || []).some(id => space.members.some(m => m.id === id))) || null : null
    }
    function openSpacesOverview() {
        // Only the plain work view shows the space itself; from Desk or a panel the screen shows them instead.
        const plain = workViewOnly
        // Waiting for its snapshot counts as open: every other surface closes now (Desk held until Overview has
        // drawn), and any that opens meanwhile closes it.
        overviewPending = true
        surfaceOpened("overview")
        openBegins("overview")
        const show = () => {
            // Desk, search or another panel opened meanwhile: they win, Overview does not stack on them.
            if (!overviewPending || deskOpen || searchOpen || switcherOpen || quickSettingsOpen
                || notificationsOpen || appMenuOpen || overviewOpen) { overviewPending = false; return }
            // Open first, then no longer pending: the cards built during the snapshot stay.
            overviewSpaceId = activeSpace ? String(activeSpace.id) : ""
            spacesOverviewOpen = true
            overviewPending = false
        }
        // The space on screen now is the freshest: snapshot it, then show the row. Not while a move is
        // still settling, which would catch the scroll halfway under the old space's name.
        if (plain && !snapshotSettle.running) snapshotActiveSpace(show)
        else show()
    }
    function closeSpacesOverview() { overviewPending = false; spacesOverviewOpen = false }
    function selectOverview(index) {
        const space = displaySpaces[Math.max(0, Math.min(displaySpaces.length - 1, index))]
        if (space) overviewSpaceId = String(space.id)
    }
    function moveOverview(step) { selectOverview(overviewIndex + step) }
    function chooseOverviewSpace(index) {
        const space = displaySpaces[index]
        closeSpacesOverview()
        if (space && !space.active) spaceAction("focus-window", String(space.id))
    }
    // "Again to reveal your desk": the same gesture or key that opened Overview goes one level further.
    function revealDeskFromOverview() {
        if (deskOpen) closeSpacesOverview()
        else toggleDesk()   // which closes Overview, held until Desk has drawn
    }
    function toggleSpacesOverview() {
        // Again while Overview is still opening (taking its snapshot) is again all the same: on to Desk. Ignored, a
        // quick Super+O Super+O left Overview open, the second press lost.
        if (overviewPending) { overviewAgainWhilePending += 1; revealDeskFromOverview(); return }
        if (spacesOverviewOpen) revealDeskFromOverview()
        else if (deskOpen) toggleDesk()
        else openSpacesOverview()
    }

    // Snapshots: only in the plain work view, after a space has settled, never of the shell's own surfaces.
    property string settledSpaceId: ""
    // The work view with no shell surface over it but what rests there (the clock pill, the band, the edge strip).
    readonly property bool restingView: !deskOpen && !switcherOpen && !spacesOverviewOpen && !overviewOpen
        && !searchOpen && !shortcutsOpen && !appMenuOpen && !quickSettingsOpen && !notificationsOpen
    readonly property bool workViewOnly: restingView && !islandOpen
    // A settled space is not taken again while its picture is current: under a minute old, and of the same look
    // (what the shell knows of the space, and the display's size). Opening Overview takes the space on screen
    // afresh (openSpacesOverview).
    readonly property int snapshotFresh: 60000
    readonly property var snapshotIgnores: ["add_label", "can_add", "can_remove"]  // controls' state
    function spaceLook(space, screen) {
        return JSON.stringify(space, (key, value) => snapshotIgnores.includes(key) ? undefined : value)
            + " " + screen.name + " " + screen.width + "x" + screen.height
    }
    function snapshotCurrent(space, screen) {
        const taken = space && screen ? spaceSnapshots[String(space.id)] : null
        return !!taken && taken.look === spaceLook(space, screen) && Date.now() - taken.at < snapshotFresh
    }
    Timer {
        id: snapshotSettle; interval: 700
        onTriggered: if (root.workViewOnly && !root.snapshotCurrent(root.activeSpace, root.workScreen)) root.snapshotActiveSpace(null)
    }
    Component.onDestruction: if (snapshotDir) Quickshell.execDetached(["rm", "-rf", "--", snapshotDir])
    function snapshotActiveSpace(done) {
        const space = activeSpace
        const screen = workScreen
        if (!space || !workViewOnly || !screen || !snapshotDir || snapshotProcess.running) { if (done) done(); return }
        snapshotProcess.key = String(space.id)
        snapshotProcess.look = spaceLook(space, screen)
        snapshotProcess.done = done
        // At the display's own resolution: asking grim for a smaller picture costs more than the whole capture
        // (docs/performance.md), and Overview waits for it. Its card decodes it at its own size. Written
        // whole, then renamed, so a card never shows half.
        snapshotProcess.command = ["sh", "-c", 'mkdir -p -m 700 "$1" && grim -o "$2" -t jpeg -q 72 "$1/$3.tmp" && mv -f "$1/$3.tmp" "$1/$3.jpg"',
            "sh", root.snapshotDir, screen.name, snapshotProcess.key]
        snapshotProcess.running = true
    }
    Process {
        id: snapshotProcess
        stderr: SplitParser { onRead: line => console.warn("snapshot: " + line) }
        property string key: ""
        property string look: ""
        property var done: null
        onExited: code => {
            const done = snapshotProcess.done
            snapshotProcess.done = null
            if (code === 0) {
                const next = {}, gone = []
                // Keep only spaces that still exist; the others' pictures are deleted.
                for (const id in root.spaceSnapshots)
                    if (root.displaySpaces.some(space => String(space.id) === id)) next[id] = root.spaceSnapshots[id]
                    else gone.push(root.snapshotDir + "/" + id + ".jpg")
                const before = root.spaceSnapshots[snapshotProcess.key]
                next[snapshotProcess.key] = { version: (before ? before.version : 0) + 1, look: snapshotProcess.look, at: Date.now() }
                root.spaceSnapshots = next
                if (gone.length) Quickshell.execDetached(["rm", "-f", "--"].concat(gone))
            }
            if (done) done()
        }
    }

    // The keyboard shortcuts sheet (Super+Shift+/): every bind in niri.kdl, in sections, from shortcuts.json beside
    // this file; tests/test_shortcuts.py fails when the two differ. Typing filters, Up/Down move through the rows,
    // Escape or the shade closes. It replaces Niri's hotkey overlay, which could not scroll, filter or take a key.
    property bool shortcutsOpen: false
    property string shortcutsQuery: ""
    property int shortcutsIndex: 0
    property var shortcutSections: []
    FileView {
        path: Quickshell.shellDir + "/shortcuts.json"
        onLoaded: {
            try { root.shortcutSections = JSON.parse(text()).sections || [] }
            catch (e) { root.shortcutSections = [] }
        }
        onLoadFailed: root.shortcutSections = []
    }
    // A shortcut's keys as drawn: the modifiers its binds share, then each bind's own key (an arrow, "Scroll" for the
    // wheel, or a run of digits as "1–9"), and the same in words for a screen reader.
    function shortcutKeys(binds) {
        const drawn = { Left: "←", Right: "→", Up: "↑", Down: "↓", Return: "Enter", Minus: "-", Equal: "=", Slash: "/" }
        const said = { Return: "Enter", Minus: "Minus", Equal: "Equals", Slash: "Slash" }
        const parts = binds.map(bind => bind.split("+"))
        const keys = [], spoken = []
        parts.forEach(part => {
            const key = part[part.length - 1], wheel = key.startsWith("Wheel")
            const label = wheel ? "Scroll" : drawn[key] || key
            if (!keys.includes(label)) { keys.push(label); spoken.push(wheel ? "scroll wheel" : said[key] || key) }
        })
        const run = keys.length > 2 && keys.every((key, i) => /^[0-9]$/.test(key) && Number(key) === Number(keys[0]) + i)
        return { mods: parts[0].slice(0, -1), keys: run ? [keys[0] + "–" + keys[keys.length - 1]] : keys,
                 spoken: run ? [keys[0] + " to " + keys[keys.length - 1]] : spoken }
    }
    readonly property var shortcutRows: shortcutRowsOf(shortcutSections)
    function shortcutRowsOf(sections) {
        const rows = []
        sections.forEach(section => (section.shortcuts || []).forEach(shortcut => {
            // binds: each bind's keys, with what it does in niri.kdl ("desk resize wider").
            const binds = Object.keys(shortcut.binds), keys = shortcutKeys(binds)
            const does = Object.values(shortcut.binds).map(action => action.replace(/^desk /, "").replace(/[-_]/g, " "))
            rows.push({ section: section.title, title: shortcut.title, detail: shortcut.detail || "", binds: binds,
                        mods: keys.mods, keys: keys.keys, spoken: keys.mods.join(" ") + " " + keys.spoken.join(" or "),
                        haystack: [section.title, shortcut.title, shortcut.detail || "", keys.mods.join(" "), keys.keys.join(" "),
                                   keys.spoken.join(" "), binds.join(" "), does.join(" ")].join(" ").toLowerCase() })
        }))
        return rows
    }
    readonly property var shortcutMatches: filterShortcuts(shortcutRows, shortcutsQuery)
    // Every word typed must appear in the row: its title, detail, section, keys or what its binds do in niri.kdl ("shift",
    // "super+k", "resize": the desk IPC's resize, less the "desk" every IPC call starts with).
    function filterShortcuts(rows, query) {
        const words = query.trim().toLowerCase().split(/\s+/).filter(word => word)
        return rows.filter(row => words.every(word => row.haystack.includes(word)))
    }
    onShortcutsQueryChanged: shortcutsIndex = 0
    function toggleShortcuts() {
        if (shortcutsOpen) { shortcutsOpen = false; return }
        shortcutsQuery = ""
        shortcutsIndex = 0
        shortcutsOpen = true
    }
    // One surface at a time: any other that opens closes the sheet (its FloeSurface and the registry, ADR-0025). A sheet
    // opened over Desk leaves Desk under it, as Search does, and Desk gives the sheet the keyboard.

    // Flow's search, as in the prototype: one palette for apps, spaces, windows, files and settings.
    // search.py --json lists the results; the shell filters them as you type and runs the chosen one.
    property bool searchOpen: false
    property bool searchAppsOnly: false
    property var searchResults: []
    property bool searchFailed: false   // flow-search has not printed a list of results: say so, not "Nothing matches"
    property string searchQuery: ""
    property int searchIndex: 0
    readonly property var searchMatches: {
        const query = searchQuery.trim().toLowerCase()
        // Files found by name while typing come after search.py's results, less the recent files among them.
        const listed = new Set(searchResults.filter(r => r.kind === "file").map(r => r.value))
        const pool = searchAppsOnly ? searchResults.filter(r => r.kind === "app")
            : searchResults.concat(searchFileResults.filter(r => !listed.has(r.value)))
        if (!query) return pool.slice(0, 60)
        const scored = []
        pool.forEach((result, index) => {
            const title = result.title.toLowerCase(), detail = result.detail.toLowerCase()
            const words = title.split(/[\s·:/._-]+/)
            const score = title === query ? 0 : title.startsWith(query) ? 1 : words.some(w => w.startsWith(query)) ? 2
                : title.includes(query) ? 3 : detail.includes(query) ? 4
                : query.split(/\s+/).every(w => title.includes(w)) ? 5 : -1
            if (score >= 0) scored.push({score: score, index: index, result: result})
        })
        // Ties keep search.py's order (an app before the same app as a Layer): V4's sort is not stable.
        scored.sort((a, b) => a.score - b.score || a.index - b.index)
        return scored.slice(0, 60).map(entry => entry.result)
    }
    // The chosen row stays chosen while results arrive for the same query (files come in as they are found);
    // a new query chooses the first row again.
    property string searchChosenKey: ""
    property string searchChosenFor: ""
    // Super+Shift+E's Log out, chosen before the listing has it: new rows keep the choice (and its arm), no row is
    // drawn chosen and Enter does nothing until it comes. Choosing a row or typing ends the wait.
    property bool searchChoiceWaits: false
    onSearchIndexChanged: {
        searchChoiceWaits = false
        const chosen = searchMatches[searchIndex]
        // Choosing another row disarms a command armed to ask first; the same row moving down does not.
        if (!(chosen && chosen.confirm && chosen.value === searchArmed)) searchArmed = ""
        searchChosenKey = chosen ? chosen.kind + "\n" + chosen.value : ""
        searchChosenFor = searchQuery
    }
    onSearchMatchesChanged: {
        const kept = searchChosenFor === searchQuery
            ? searchMatches.findIndex(r => r.kind + "\n" + r.value === searchChosenKey) : -1
        if (kept >= 0) { searchIndex = kept; searchChoiceWaits = false }
        else if (!searchChoiceWaits) { searchIndex = 0; searchIndexChanged() }
        // A new model scrolls the list back to its top; the chosen row stays in sight.
        if (searchMatches.length) Qt.callLater(() => searchView.positionViewAtIndex(searchIndex, ListView.Contain))
    }
    // One listing per opening of search. A listing still running when search opens again lists what was there
    // before (windows since closed): it is sent SIGTERM and its answer dropped, so only the newest one is shown.
    // That stops search.py, not the `flow-spaces refresh` it started, which finishes under spaces.lock.
    property var searchListing: null   // the listing this opening waits for; null once it has answered
    Component {
        id: searchLister
        Process {
            id: lister
            stderr: SplitParser { onRead: line => console.warn("flow-search: " + line) }
            command: ["flow-search", "--json"]
            // Quickshell finishes the stream before running turns false (a stopped listing's ends at once,
            // empty); one that never starts only turns running false, and search says it failed.
            stdout: StdioCollector {
                onStreamFinished: {
                    if (root.searchListing !== lister) return
                    let rows = null
                    try { rows = JSON.parse(this.text) } catch (error) {}
                    root.searchFailed = !Array.isArray(rows)
                    root.searchResults = Array.isArray(rows) ? rows : []
                    if (root.searchResults.length) root.openEnds("search")
                }
            }
            onRunningChanged: if (!running) {
                if (root.searchListing === lister) root.searchListing = null
                destroy()
            }
        }
    }
    // Files by name, walked in the user folders while typing (flow-search --files): one walk per query. A walk for
    // an older query is stopped as soon as the query changes, and an answer it still gives is dropped. Nothing is
    // indexed or stored, and the query goes on stdin: a command line is readable by every user of the machine.
    property var searchFileResults: []
    property var searchWalk: null   // the walk for the current query; null once it has answered
    Component {
        id: searchWalker
        Process {
            id: walker
            stderr: SplitParser { onRead: line => console.warn("flow-search: " + line) }
            property string query: ""
            command: ["flow-search", "--files"]
            stdinEnabled: true
            onStarted: write(query + "\n")
            stdout: StdioCollector {
                onStreamFinished: {
                    if (root.searchWalk !== walker) return
                    let rows = null
                    try { rows = JSON.parse(this.text) } catch (error) {}
                    root.searchFileResults = Array.isArray(rows) ? rows : []
                }
            }
            onRunningChanged: if (!running) {
                if (root.searchWalk === walker) root.searchWalk = null
                destroy()
            }
        }
    }
    Timer { id: searchWalkTimer; interval: 150; onTriggered: root.walkSearchFiles() }
    onSearchQueryChanged: {
        searchArmed = ""
        searchChoiceWaits = false
        dropSearchWalk()
        if (searchQuery.trim().length < 3) searchFileResults = []
        searchWalkTimer.restart()
    }
    onSearchOpenChanged: if (!searchOpen) { searchArmed = ""; searchChoiceWaits = false; walkSearchFiles() }
    function dropSearchWalk() {
        const stale = searchWalk
        searchWalk = null
        if (stale) stale.running = false
    }
    function walkSearchFiles() {
        const query = searchQuery.trim()
        dropSearchWalk()
        if (!searchOpen || searchAppsOnly || query.length < 3) { searchFileResults = []; return }
        searchWalk = searchWalker.createObject(root, { query: query })
        searchWalk.running = true
    }
    function listSearchResults() {
        const stale = searchListing
        searchListing = searchLister.createObject(root)
        if (stale) stale.running = false
        searchListing.running = true
    }
    // Apps and files open through flow-search, whose wrapper has gio. One process per open, so each failure
    // is shown: one that ran and failed, and one that never started (a Process that cannot start never exits).
    Component {
        id: searchOpener
        Process {
            // Why an open failed: flow-search --open says it on stderr.
            stderr: SplitParser { onRead: line => console.warn("flow-search: " + line) }
            property string failure: ""
            property bool began: false
            property bool done: false
            function finish(failed) {
                if (done) return
                done = true
                if (failed) root.showToast(failure)
                destroy()
            }
            onStarted: began = true
            onExited: exitCode => finish(exitCode !== 0)
            onRunningChanged: if (!running && !began) finish(true)
        }
    }
    // An app goes to its window when one is open (flow-search --open app, through flow-spaces focus-app, on any
    // workspace or display: the window focused last) and starts only when none is; newWindow (Shift+Enter or
    // Shift+click) always starts it (app-new), which opens another window of a running app.
    function openSearchResult(result, newWindow) {
        const failure = result.kind === "command" ? "Couldn’t " + result.title.toLowerCase() : "Couldn’t open " + result.title
        const kind = result.kind === "app" && newWindow ? "app-new" : result.kind
        const opener = searchOpener.createObject(root, { failure: failure, command: ["flow-search", "--open", kind, result.value] })
        opener.running = true
    }
    function openSearchPanel(appsOnly) {
        closeLauncher()
        searchAppsOnly = appsOnly
        searchQuery = ""
        searchIndex = 0
        searchResults = []   // never the last run's: its windows may have closed
        searchFileResults = []
        searchFailed = true    // until flow-search prints its list: one that never starts never answers
        searchOpen = true
        openBegins("search")
        listSearchResults()
    }
    function closeSearch() { searchOpen = false }
    // The footer's keys. On a running app (search.py's "running": it has a window open), Enter goes to its window,
    // the one focused last, and Shift+Enter (or Shift+click) opens a new one.
    // Log out, Restart or Power off chosen while saving is paused: the footer says what would be lost.
    readonly property bool searchEndsSession: savingPaused && !searchChoiceWaits
        && ["logout", "restart", "poweroff"].includes((searchMatches[searchIndex] || {}).value) && (searchMatches[searchIndex] || {}).kind === "command"
    readonly property string searchFooterText: searchEndsSession ? "Saving is paused: what is open now won’t come back. Choose Save session first."
        : (searchMatches[searchIndex] || {}).running && !searchChoiceWaits
        ? "Enter to go to its window  ·  Shift+Enter for a new window  ·  Esc to close"
        : "Enter to open  ·  ↑ ↓ to choose  ·  Esc to close"
    // A command that ends the session or stops the computer runs only when chosen twice within 5 s: the first
    // choice arms it and its row says so. Typing, choosing another row or closing search disarms it.
    property string searchArmed: ""
    property real searchArmedAt: 0
    Timer { id: searchArmTimer; interval: 5000; onTriggered: root.searchArmed = "" }
    // Super+Shift+E (session/niri.kdl, through the desk IPC's logout): Search with Log out chosen and armed, as if
    // chosen once, so Enter logs out as Search's Log out does (flow-logout, ADR-0022) and a stray chord ends nothing.
    // The arm lasts as a first choice's does; the chord again arms it again and never logs out. The row is chosen by
    // its key, wherever it ranks; a file found by name or other rows listed before it don't take the choice.
    function askLogout() {
        if (!searchOpen || searchAppsOnly) openSearchPanel(false)
        searchQuery = "Log out"   // disarms
        searchChosenKey = "command\nlogout"
        searchChosenFor = searchQuery
        const listed = searchMatches.findIndex(r => r.kind === "command" && r.value === "logout")
        if (listed >= 0) { searchIndex = listed; searchIndexChanged() }
        searchChoiceWaits = listed < 0
        searchArmed = "logout"
        searchArmedAt = Date.now()
        searchArmTimer.restart()
    }
    // newWindow: Shift was held (Shift+Enter, Shift+click); only an app row heeds it (openSearchResult).
    function runSearchResult(result, newWindow) {
        if (!result || searchChoiceWaits) return
        if (result.confirm && searchArmed !== result.value) {
            searchArmed = result.value
            searchArmedAt = Date.now()
            searchArmTimer.restart()
            return
        }
        // A double-click, or Enter pressed twice at once, is one choice, not a second one.
        if (result.confirm && Date.now() - searchArmedAt < 500) return
        searchArmed = ""
        searchOpen = false
        if (result.kind !== "settings" && !(result.kind === "action" && (result.value === "desk" || result.value === "overview"))) deskOpen = false
        if (result.kind === "app" || result.kind === "file" || result.kind === "command") openSearchResult(result, !!newWindow)
        else if (result.kind === "pin") spaceAction("focus", result.value)
        else if (result.kind === "window") spaceAction("focus-window", result.value)
        else if (result.kind === "layer") spaceAction("open-layer", result.value)
        else if (result.kind === "action") {
            if (result.value === "desk") { if (!deskOpen) toggleDesk() }
            else if (result.value === "overview") openSpacesOverview()
            else if (result.value === "notifications") { if (!notificationsOpen) toggleNotifications() }
            else if (result.value === "pin") spaceAction("pin")
            else if (result.value === "save-session") startSaveSession(true)
        }
        else if (result.kind === "settings") {
            if (result.value === "quick_open") { if (!quickSettingsOpen) toggleQuickSettings() }
            else {
                if (!deskOpen) toggleDesk()
                settingsOpen = true
                Qt.callLater(function() { root.reveal(menuSwitch) })
            }
        }
    }

    // Floe's appearance preference is per-user and does not change app/window state.
    FloeTheme { id: floeTheme; light: appearancePreferences.lightMode; accentName: accentPreferences.accent }
    // One setting per Core.Settings, as for flow-settings.ini above.
    readonly property string appearanceFile: "file://" + (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/floe-appearance.ini"
    Core.Settings {
        id: appearancePreferences
        location: root.appearanceFile
        property bool lightMode: false
    }
    Core.Settings {
        id: motionPreferences
        location: root.appearanceFile
        property bool reduceMotion: false
    }
    // The accent (ADR-0024): a swatch's id from the tokens; FloeTheme shows the default for anything else.
    Core.Settings {
        id: accentPreferences
        location: root.appearanceFile
        property string accent: "sea-glass"
    }
    // A change of appearance, accent or Reduce motion is written to the file at once, then Niri and apps follow it
    // (session/flow-niri-appearance.sh reads the file). Qt's Settings writes a changed property about half a second
    // later, and its sync() doesn't write that pending value; setValue() puts it in the file before the script starts.
    function saveAppearance(settings, key, value) {
        settings[key] = value
        settings.setValue(key, value)
        settings.sync()
        root.syncCompositorAppearance()
    }
    function setLightMode(on) {
        if (appearancePreferences.lightMode !== on) root.saveAppearance(appearancePreferences, "lightMode", on)
    }
    function setAccent(name) {
        if (floeTheme.accentNames.indexOf(name) >= 0 && accentPreferences.accent !== name) root.saveAppearance(accentPreferences, "accent", name)
    }
    // Motion follows the brand's quick token (120 ms). Linux offers Quickshell no reduced-motion signal,
    // so it is a per-user preference in Desk settings; with it on, every change is instant.
    readonly property int motionQuick: motionPreferences.reduceMotion ? 0 : 120
    readonly property int motionStandard: motionPreferences.reduceMotion ? 0 : 220
    // The brand's standard curve, cubic-bezier(.22, 1, .36, 1).
    readonly property var standardCurve: [0.22, 1, 0.36, 1, 1, 1]
    // One clock for every "busy, amount unknown" indicator, so a card rebuilt by an activity update
    // picks up where the last one was instead of starting its sweep again. 0–1, looping every 1.6 s, by
    // elapsed time. It runs only while an indicator is on screen, since each step repaints the surface showing
    // it: a breathing dot in the island, Overview's or Desk's (each island says whether its dot breathes), or a
    // sweeping bar on Desk. Dots step 12.5 times a second; a sweeping bar needs 60. docs/performance.md has
    // the measurements.
    property real busyPhase: 0
    readonly property bool busySweeping: deskWindow.visible && root.motionQuick > 0 && root.activities.some(a => !(a.progress >= 0))
    readonly property bool busyBreathing: (workIsland.visible && workIslandContent.breathing)
        || (spacesOverview.visible && overviewIsland.breathing) || (deskWindow.visible && deskIsland.breathing)
    property real busyLast: 0
    Timer {
        id: busyClock
        interval: root.busySweeping ? 16 : 80; repeat: true
        running: root.busySweeping || root.busyBreathing
        onRunningChanged: root.busyLast = Date.now()
        onTriggered: {
            const now = Date.now()
            root.busyPhase = (root.busyPhase + Math.max(0, Math.min(now - root.busyLast, 200)) / 1600) % 1
            root.busyLast = now
        }
    }
    // Line icons on a 24-unit grid, drawn by the shell so no icon font is needed.
    readonly property var iconPaths: ({
        "bell": "M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z M10 21h4",
        "sliders": "M4 8h8 M18 8h2 M4 16h2 M12 16h8 M13 8a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0 M6 16a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0",
        "search": "M4.5 11a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0 -13 0 M16 16l4 4",
        "left": "M14.5 6l-6 6l6 6", "right": "M9.5 6l6 6l-6 6",
        "up": "M6 14.5l6 -6l6 6", "down": "M6 9.5l6 6l6 -6",
        "close": "M7 7l10 10 M17 7l-10 10", "plus": "M12 5.5v13 M5.5 12h13", "minus": "M5.5 12h13",
        // Search result kinds.
        "app": "M8 4.5h8a3.5 3.5 0 0 1 3.5 3.5v8a3.5 3.5 0 0 1 -3.5 3.5h-8a3.5 3.5 0 0 1 -3.5 -3.5v-8a3.5 3.5 0 0 1 3.5 -3.5z",
        "window": "M7 4.5h10a2.5 2.5 0 0 1 2.5 2.5v10a2.5 2.5 0 0 1 -2.5 2.5h-10a2.5 2.5 0 0 1 -2.5 -2.5v-10a2.5 2.5 0 0 1 2.5 -2.5z M4.5 9h15",
        "file": "M7.5 3.5h6l5 5v10.5a1.5 1.5 0 0 1 -1.5 1.5h-9.5a1.5 1.5 0 0 1 -1.5 -1.5v-14a1.5 1.5 0 0 1 1.5 -1.5z M13.5 3.5v5h5",
        "pin": "M9 4h6 M10 4l-1 6l-3 3h12l-3 -3l-1 -6 M12 13v7",
        "layer": "M12 4.5l7.5 4l-7.5 4l-7.5 -4z M4.5 12.5l7.5 4l7.5 -4 M4.5 16.5l7.5 4l7.5 -4",
        "power": "M12 4v7.5 M7.8 6.8a7 7 0 1 0 8.4 0",
        "lock": "M8 11v-3a4 4 0 0 1 8 0v3 M6.5 11h11v8.5h-11z",
        // Desk's tools.
        "grid": "M5 5h5v5h-5z M14 5h5v5h-5z M5 14h5v5h-5z M14 14h5v5h-5z",
        "folder": "M4 7.5a2 2 0 0 1 2 -2h3.5l2 2h6.5a2 2 0 0 1 2 2v7a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2z",
        // The devices in use (ADR-0023).
        "camera": "M5 7.5h9a1.5 1.5 0 0 1 1.5 1.5v6a1.5 1.5 0 0 1 -1.5 1.5h-9a1.5 1.5 0 0 1 -1.5 -1.5v-6a1.5 1.5 0 0 1 1.5 -1.5z M15.5 10.5l5 -2.5v8l-5 -2.5",
        "microphone": "M9.5 6.5a2.5 2.5 0 0 1 5 0v5a2.5 2.5 0 0 1 -5 0z M6.5 11a5.5 5.5 0 0 0 11 0 M12 16.5v3.5",
        "screen": "M4.5 5.5h15v10h-15z M9 19.5h6 M12 15.5v4"
    })
    // The glyphs of the devices in use (root.inUseKinds), each in its colour. Read as one: "Camera in use by …".
    component InUseGlyphs: Row {
        property real size: 14
        spacing: Math.round(size / 3)
        visible: root.inUseKinds.length > 0
        Repeater {
            model: root.inUseKinds
            FlowIcon { required property string modelData; name: modelData; size: parent.size; color: root.inUseColor(modelData) }
        }
        Accessible.role: Accessible.StaticText
        Accessible.name: root.inUseKinds.map(kind => root.inUseText(kind)).join(". ")
    }
    component FlowIcon: Item {
        id: flowIcon
        property string name
        property color color: floeTheme.textPrimary
        property real size: 18
        implicitWidth: size; implicitHeight: size
        Shape {
            // Geometry rendering with 4× multisampling: the curve renderer's strokes break up under virgl.
            anchors.fill: parent
            preferredRendererType: Shape.GeometryRenderer
            layer.enabled: true; layer.samples: 4
            ShapePath {
                scale: Qt.size(flowIcon.size / 24, flowIcon.size / 24)
                strokeColor: flowIcon.color; strokeWidth: 1.6; fillColor: "transparent"
                capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                PathSvg { path: root.iconPaths[flowIcon.name] || "" }
            }
        }
    }
    // Notifications not yet seen in a space, a pin or a Group's app (root.unreadWindows): a small dot in the accent,
    // at the host's top right, ringed in the surface under it so it reads on a snapshot too. It grows in over the quick
    // motion, or appears at once with Reduce motion. Not read on its own: the host's name says "2 unread".
    component UnreadDot: Rectangle {
        id: unreadDot
        property int count: 0
        property color ring: floeTheme.surfaceRaised
        visible: count > 0
        width: 12; height: 12; radius: 6
        color: floeTheme.accent; border.width: 2; border.color: ring
        Accessible.ignored: true
        onVisibleChanged: if (visible && root.motionQuick) unreadAppear.restart()
        NumberAnimation { id: unreadAppear; target: unreadDot; property: "scale"; from: 0.4; to: 1; duration: root.motionQuick; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
    }
    // Small capitals that name a section; they never compete with the content below them.
    component SectionLabel: Text {
        textFormat: Text.PlainText; color: floeTheme.textMuted
        font.pixelSize: 11; font.weight: Font.DemiBold; font.letterSpacing: 1.6; font.family: floeTheme.interfaceFont
    }
    // One key of a shortcut (the shortcuts sheet), as Desk's search field shows Super K: the technical font in a
    // quiet outline. The row it sits in is read whole, so the key itself is not.
    component Keycap: Rectangle {
        property alias label: keycapText.text
        width: Math.max(26, keycapText.implicitWidth + 14); height: 26; radius: 6
        color: floeTheme.surfaceRaised; border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.6)
        Accessible.ignored: true
        Text {
            id: keycapText
            anchors.centerIn: parent; textFormat: Text.PlainText
            color: floeTheme.textSecondary; font.pixelSize: 12; font.family: floeTheme.technicalFont
        }
    }
    // Selected is not focused (ADR-0025 rule 6): the current choice among siblings, and a button whose panel is showing,
    // rest on a fill tinted with the accent; the 2 px ring in the focus colour means keyboard focus and nothing else.
    // The fill is the accent at a quarter strength over what the control sits on (a panel's surface, a raised card, the
    // Island's canvas). Text on it keeps AA contrast in both modes and every accent (tests/test_keyboard_ownership.py).
    readonly property real selectedTint: 0.24
    readonly property color selectedFill: Qt.alpha(floeTheme.accent, selectedTint)
    // How far a control scrolled into view keeps from the edge: its focus ring is 3 px outside it.
    readonly property real focusRoom: 8
    // Scroll every Flickable around a control (Desk, the switcher and its row of cards, the panels' scroll
    // views) so the control shows whole, with room for its focus ring. Controls call it when they take focus.
    // A surface that opens takes the keyboard itself. Its FocusScope remembers the control that had focus when it
    // last closed (the Island's Quick settings after a click, Clear all in Notifications), and would hand it Enter.
    // So focus goes to the scope's KeySink, its first child, which displaces that control whether or not the window
    // has the keyboard yet (until it has, no item has active focus to clear). The scope's own Keys handlers get the
    // keys from the sink, and Tab goes on from it to the first control.
    function takeKeys(sink) { sink.forceActiveFocus() }
    component KeySink: Item { width: 0; height: 0 }

    // ADR-0025: one keyboard rule for every shell surface that takes the keyboard. Each is a FloeSurface (below), which
    // carries the rule; the surfaces themselves repeat none of it. The registry here is what the FloeSurfaces call.
    property var floeSurfaces: []
    readonly property var surfaceNames: ["desk", "overview", "search", "switcher", "quick", "notifications", "shortcuts", "appmenu", "island"]
    // Rule 1's stacks: what was opened from a base may stay open over it. The Desk's own Island opens the panels, and
    // the Island stays open under what its buttons open (islandHeld).
    readonly property var surfaceStacks: ({ desk: ["search", "shortcuts", "quick", "notifications"],
                                            island: ["quick", "notifications", "search", "appmenu"] })
    function surfaceIsOpen(name: string): bool {
        switch (name) {
        case "desk": return deskOpen
        case "overview": return spacesOverviewOpen || overviewPending
        case "search": return searchOpen
        case "switcher": return switcherOpen
        case "quick": return quickSettingsOpen
        case "notifications": return notificationsOpen
        case "shortcuts": return shortcutsOpen
        case "appmenu": return appMenuOpen || openMenuWhenReady
        case "island": return islandOpen
        }
        return false
    }
    function closeSurface(name: string): void {
        switch (name) {
        case "desk": deskOpen = false; break
        case "overview": overviewPending = false; spacesOverviewOpen = false; break
        case "search": searchOpen = false; break
        case "switcher": switcherOpen = false; break
        case "quick": quickSettingsOpen = false; break
        case "notifications": notificationsOpen = false; break
        case "shortcuts": shortcutsOpen = false; break
        case "appmenu": appMenuOpen = false; openMenuWhenReady = false; break
        case "island": closeIsland(); break
        }
    }
    function closeAllSurfaces(): void { for (const name of surfaceNames) closeSurface(name) }
    // The base under a surface, open now: "desk", "island" or "".
    function surfaceBase(name: string): string {
        for (const base of ["desk", "island"]) if (surfaceStacks[base].includes(name) && surfaceIsOpen(base)) return base
        return ""
    }
    // A base with a surface open over it: that surface has the keys.
    function surfaceCovered(name: string): bool {
        return (surfaceStacks[name] || []).some(over => surfaceIsOpen(over))
    }
    // The open surface the keys are on, for the IPC: the one over a base, else the base, else "".
    readonly property string topSurface: {
        const open = surfaceNames.filter(name => surfaceIsOpen(name))
        return open.find(name => !surfaceCovered(name)) || ""
    }
    // Rule 1, called by a FloeSurface whenever it opens, whatever opened it (a key, a button, Search, the IPC, code
    // that sets deskOpen), and by Overview and the app menu while they wait to open: every other surface closes, but
    // a base the surface stacks over.
    function surfaceOpened(name: string): void {
        const base = surfaceBase(name)
        const keep = base ? [base] : []
        for (const other of surfaceNames) {
            if (other === name || keep.includes(other) || !surfaceIsOpen(other)) continue
            // Desk and Overview close the Island through workCovered, once they have drawn: the work is never seen
            // without it first. Between them, the one going stays until the one coming has drawn.
            if (other === "island" && (name === "desk" || name === "overview")) continue
            if (other === "overview" && name === "desk" && spacesOverviewOpen) holdOverview()
            if (other === "desk" && name === "overview") holdDesk()
            closeSurface(other)
        }
        if (overviewOpen && name !== "island") Quickshell.execDetached(["niri", "msg", "action", "close-overview"])
    }
    // Called by a FloeSurface when it closes: what was stacked over it closes too. Rule 3's focus back to the opener
    // needs nothing here: the base's window keeps its focused control while the surface over it has the keyboard, and
    // the base takes the keys again without moving focus (FloeSurface's active handler).
    function surfaceClosed(name: string): void {
        for (const over of surfaceStacks[name] || []) if (surfaceIsOpen(over)) closeSurface(over)
    }
    // Rule 2's click-away: on with any surface open, but the Island opened by the pointer resting at the edge (it has no
    // keys until it is clicked, and closes when the pointer leaves).
    readonly property bool surfaceCatching: surfaceNames.some(name => name === "island" ? islandOpen && islandOpenedBy !== "edge" : surfaceIsOpen(name))
    // Rule 4: Up and Down move to the nearest row above or below, Left and Right along the row, by where the controls
    // are drawn, among the controls Tab reaches in the surface's window. From no control, Down and Right go to the
    // first, Up and Left to the last. A control that uses an arrow itself (a slider, a text field, a choice) has
    // accepted it before it gets here.
    function arrowFocus(event, scope: Item): void {
        if ((event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier) return
        if (![Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right].includes(event.key)) return
        const box = item => {
            const at = item.mapToItem(null, 0, 0)
            return { item: item, x: at.x, y: at.y, w: item.width, h: item.height, cx: at.x + item.width / 2, cy: at.y + item.height / 2 }
        }
        const found = []
        for (let item = scope.nextItemInFocusChain(true), n = 0; item && n < 500; item = item.nextItemInFocusChain(true), n++) {
            if (found.some(c => c.item === item)) break
            if (item.visible && item.enabled && item.width > 0 && item.height > 0) found.push(box(item))
        }
        if (!found.length) return
        const focused = scope.Window.activeFocusItem
        // A text field keeps every arrow, even one it does not use (Up, Right at the end): typing is never left by one.
        if (focused && focused.cursorPosition !== undefined) return
        const here = found.find(c => c.item === focused)
        let target = null
        if (!here) target = event.key === Qt.Key_Down || event.key === Qt.Key_Right ? found[0] : found[found.length - 1]
        else {
            // One row: they overlap by at least half the shorter one's height (a tall notification and its top-aligned ×).
            const sameRow = (a, b) => Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) >= Math.min(a.h, b.h) / 2
            const others = found.filter(c => c.item !== here.item)
            if (event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
                const side = others.filter(c => sameRow(c, here) && (event.key === Qt.Key_Left ? c.cx < here.cx : c.cx > here.cx))
                target = side.reduce((best, c) => !best || Math.abs(c.cx - here.cx) < Math.abs(best.cx - here.cx) ? c : best, null)
            } else {
                const ahead = others.filter(c => !sameRow(c, here) && (event.key === Qt.Key_Down ? c.cy > here.cy : c.cy < here.cy))
                const nearest = ahead.reduce((best, c) => !best || Math.abs(c.cy - here.cy) < Math.abs(best.cy - here.cy) ? c : best, null)
                // In the nearest row, the control most over this one: the least gap between them across, then the
                // closest centre.
                const gap = c => Math.max(0, Math.max(c.x, here.x) - Math.min(c.x + c.w, here.x + here.w))
                if (nearest) target = ahead.filter(c => sameRow(c, nearest))
                    .reduce((best, c) => !best || gap(c) < gap(best) || (gap(c) === gap(best) && Math.abs(c.cx - here.cx) < Math.abs(best.cx - here.cx)) ? c : best, null)
            }
        }
        if (!target) return
        target.item.forceActiveFocus(Qt.TabFocusReason)
        event.accepted = true
    }
    // A shell surface that takes the keyboard (ADR-0025). Declare it with surfaceName, open bound to the surface's flag
    // (its registry name's, as surfaceIsOpen reads it) and visible; its content goes into its focus scope. It:
    // - asks the registry, when it opens, to close every other surface (rule 1);
    // - takes the keyboard (Exclusive) while open and not covered by a surface stacked over it, unless asksKeys is off
    //   (the Island opened at the edge, until it is pressed; rule 2); a covered base catches clicks itself and closes
    //   what is over it;
    // - puts focus on its KeySink, or on entry (a text field), each time it shows (rule 3; takeKeys);
    // - closes on Escape, whatever control has focus, or steps back a page when it shows one (hasPage; rule 4);
    // - moves focus with the arrows by place unless arrows is off (rule 4; arrowFocus);
    // - gives what it stacks over the keys back, and closes what is stacked over it (surfaceClosed); the base below
    //   keeps its focused control, so focus is back on the one that opened it (rule 3).
    // Its layer namespace is "flow-" + surfaceName, which the IPC's surface_registry lists for the focus-walk smoke.
    component FloeSurface: PanelWindow {
        id: floeSurface
        required property string surfaceName
        property bool open: false
        property Item entry: surfaceKeys
        // Off for a surface that is open without the keys: the Island opened by the pointer resting at the edge.
        property bool asksKeys: true
        property bool arrows: true
        // A covered base catches clicks (the Desk under a panel); the Island lets them reach its buttons, so a click
        // there switches straight to what it opens. (A panel over the Desk covers the Desk's own Island.)
        property bool catchWhenCovered: true
        // Escape's first say: while the surface shows a page past its first (Quick settings' Wi-Fi, a submenu), Escape
        // asks it to step back one (stepBackRequested) instead of closing.
        property bool hasPage: false
        signal stepBackRequested()
        readonly property bool covered: root.surfaceCovered(surfaceName)
        readonly property bool takesKeys: visible && open && !covered && asksKeys
        readonly property string keyboard: takesKeys ? "exclusive" : "none"
        // The control with focus in this window now, if any (not the scope or the sink).
        readonly property Item focusedControl: {
            const item = surfaceScope.Window.activeFocusItem
            return item && item !== surfaceScope && item !== surfaceKeys ? item : null
        }
        default property alias content: surfaceScope.data
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        readonly property string layerNamespace: "flow-" + surfaceName
        WlrLayershell.namespace: layerNamespace
        WlrLayershell.keyboardFocus: takesKeys ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
        Component.onCompleted: root.floeSurfaces = root.floeSurfaces.concat([floeSurface])
        Component.onDestruction: root.floeSurfaces = root.floeSurfaces.filter(s => s !== floeSurface)
        Connections {
            // Fresh focus each time it shows (rule 3). Its visible and open may change together, in either order (Desk's
            // visible is open or held): it takes the keys on whichever comes second.
            target: floeSurface
            function onOpenChanged() {
                if (floeSurface.open) root.surfaceOpened(floeSurface.surfaceName); else root.surfaceClosed(floeSurface.surfaceName)
                if (floeSurface.open && floeSurface.visible) root.takeKeys(floeSurface.entry)
            }
            function onVisibleChanged() { if (floeSurface.visible && floeSurface.open) root.takeKeys(floeSurface.entry) }
        }
        Connections {
            // The compositor gives the keyboard a moment after the surface maps: focus on the sink or entry then too,
            // unless a control already has it. That unless is rule 3's focus back to the opener: a base under a surface
            // keeps its focused control (the Desk's Quick settings button) and has it again when the keys come back.
            target: surfaceScope.Window.window
            function onActiveChanged() {
                if (surfaceScope.Window.window.active && floeSurface.open && !floeSurface.focusedControl) root.takeKeys(floeSurface.entry)
            }
        }
        Shortcut {
            sequence: "Escape"
            // A held Escape steps back once, not back and then closed.
            autoRepeat: false
            enabled: floeSurface.takesKeys
            onActivated: floeSurface.hasPage ? floeSurface.stepBackRequested() : root.closeSurface(floeSurface.surfaceName)
        }
        FocusScope {
            id: surfaceScope
            anchors.fill: parent
            focus: true
            Keys.onPressed: event => { if (floeSurface.arrows) root.arrowFocus(event, surfaceScope) }
            KeySink { id: surfaceKeys }
            MouseArea {
                // A click on a base while a surface is open over it closes that surface and goes no further.
                z: 1000
                anchors.fill: parent
                enabled: floeSurface.covered && floeSurface.catchWhenCovered
                onPressed: {
                    for (const over of root.surfaceStacks[floeSurface.surfaceName] || []) root.closeSurface(over)
                }
            }
        }
    }
    // Rule 2's click-away (ADR-0025): one catcher on each screen. Niri draws the layer surfaces of one layer in the order
    // they were mapped, the latest on top, so the catcher is mapped once, when the shell starts (or the screen comes),
    // and every surface, mapped as it opens, is above it. So is other chrome mapped later (the edge strip hides itself).
    // At rest it is 1 × 1 px and takes no input; while a surface is open it is the whole screen, and a press on it closes every surface and goes no further, as a
    // menu's does. Not the top layer: Niri draws a fullscreen window over that one, and the click would reach the app.
    Variants {
        id: surfaceCatchers
        model: Quickshell.screens
        PanelWindow {
            id: surfaceCatcher
            required property var modelData
            screen: modelData
            anchors { top: true; left: true }
            implicitWidth: root.surfaceCatching ? modelData.width : 1
            implicitHeight: root.surfaceCatching ? modelData.height : 1
            mask: Region { width: root.surfaceCatching ? surfaceCatcher.width : 0; height: root.surfaceCatching ? surfaceCatcher.height : 0 }
            color: "transparent"; exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "flow-catcher"
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            MouseArea {
                anchors.fill: parent
                enabled: root.surfaceCatching
                onPressed: mouse => {
                    // A press at the edge only closes: the strip, mapped again under the pointer, waits for it to leave
                    // the edge before a rest there opens the Island.
                    if (mouse.y < 1) root.edgeDisarmedScreen = surfaceCatcher.modelData.name
                    root.closeAllSurfaces()
                }
                // Over the hidden strip's row the catcher stands in for it (edgeHiddenUnderPointer); the pointer's first
                // move tells where it is (Niri sends no enter to a surface that grows under a still pointer).
                hoverEnabled: true
                onPositionChanged: mouse => root.catcherOnEdge(surfaceCatcher.modelData.name, mouse.y < 1)
                onExited: root.catcherOnEdge(surfaceCatcher.modelData.name, false)
                onEnabledChanged: if (!enabled) root.catcherOnEdge(surfaceCatcher.modelData.name, false)
            }
        }
    }
    property string edgeDisarmedScreen: ""
    // The screen whose top row the pointer rests on while its strip is hidden (a surface has the keys): for the Island,
    // that is still the edge, so an Island opened by a press there stays open until the pointer leaves.
    property string catcherEdgeScreen: ""
    // The strip hid under the pointer: it comes back disarmed (the pointer resting there since is no new rest, and
    // Escape on an Island it opened must not open another), and the catcher stands in for its row meanwhile.
    function edgeHiddenUnderPointer(name: string): void {
        edgeDisarmedScreen = name
        if (surfaceCatching) catcherEdgeScreen = name
    }
    function catcherOnEdge(name: string, on: bool): void {
        if (on) catcherEdgeScreen = name
        else if (catcherEdgeScreen === name) catcherEdgeScreen = ""
    }
    // A strip that comes back disarmed but not under the pointer saw no leave: a second after, the disarm lapses.
    Timer { id: edgeDisarmCheck; interval: 1000; onTriggered: if (root.edgeHoveredScreen !== root.edgeDisarmedScreen) root.edgeDisarmedScreen = "" }
    function reveal(item) {
        for (let view = item.parent; view; view = view.parent) {
            if (view.flickableDirection === undefined) continue
            const at = item.mapToItem(view.contentItem, 0, 0)
            if (view.contentHeight > view.height) {
                const top = at.y - focusRoom, bottom = at.y + item.height + focusRoom
                if (top < view.contentY) view.contentY = Math.max(-view.topMargin, top)
                else if (bottom > view.contentY + view.height)
                    view.contentY = Math.min(view.contentHeight + view.bottomMargin - view.height, bottom - view.height)
            }
            if (view.contentWidth > view.width) {
                const left = at.x - focusRoom, right = at.x + item.width + focusRoom
                if (left < view.contentX) view.contentX = Math.max(-view.leftMargin, left)
                else if (right > view.contentX + view.width)
                    view.contentX = Math.min(view.contentWidth + view.rightMargin - view.width, right - view.width)
            }
        }
    }
    component FlowButton: Button {
        id: control
        // secondary: the ordinary control. primary: the one main action of a surface. quiet: a soft tint, for
        // repeated and low-priority actions. danger: a quiet action that removes or closes. plain: no fill at
        // rest, for a control whose container already draws its boundary (a switcher card), or a link-like
        // way on in a quiet row of them (Desk's foot), which hover and focus still reveal. glass: the
        // prototype's Desk field, cards and tiles: a faint wash of the text colour over the backdrop, with a
        // quiet edge that turns to the accent under the pointer. Each one is named by its text or icon.
        property string variant: "secondary"
        // The current choice among siblings (the focused app, the active Layer): a leading dot, the accent's
        // tint (root.selectedFill) inside a 1 px accent edge, a heavier label and "Current" for assistive technology,
        // so it never depends on tint alone. The 2 px focus ring, outside the control, is focus only (ADR-0025 rule 6).
        property bool selected: false
        // The panel this button opens is showing (Desk, search, quick settings): the same fill and edge as a selected
        // button, no dot, and "Open" for assistive technology. It is not a choice among siblings.
        property bool open: false
        property string glyph: ""
        property real radius: 10
        // Where the 2 px focus ring starts, from the control's edge: 3 px outside, concentric.
        property real focusRingInset: -3
        readonly property color labelColor: variant === "primary" ? floeTheme.onAccent : variant === "danger" ? floeTheme.danger
            : selected || variant === "secondary" ? floeTheme.textPrimary : floeTheme.textSecondary
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        // A control that takes focus from the keyboard scrolls into view; a press does not scroll it away.
        onActiveFocusChanged: if (activeFocus && control.focusReason !== Qt.MouseFocusReason) root.reveal(control)
        Keys.onReturnPressed: control.clicked()
        Keys.onEnterPressed: control.clicked()
        implicitHeight: 58
        leftPadding: 16; rightPadding: 16
        opacity: enabled ? 1 : 0.45
        scale: control.down && root.motionQuick ? 0.96 : 1
        Behavior on scale { NumberAnimation { duration: root.motionQuick; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve } }
        Accessible.description: selected ? "Current" : open ? "Open" : ""
        contentItem: Item {
            readonly property real dotRoom: control.selected && !control.glyph ? 12 : 0
            implicitWidth: control.glyph ? 18 : label.implicitWidth + dotRoom; implicitHeight: label.implicitHeight
            Loader {
                // Only glyph buttons pay for a Shape and its multisampled layer.
                active: !!control.glyph; anchors.centerIn: parent
                sourceComponent: Component { FlowIcon { name: control.glyph; color: control.labelColor } }
            }
            Rectangle {
                visible: parent.dotRoom > 0
                x: Math.max(0, (parent.width - parent.implicitWidth) / 2); anchors.verticalCenter: parent.verticalCenter
                width: 6; height: 6; radius: 3; color: control.labelColor
            }
            Text {
                id: label
                visible: !control.glyph
                x: parent.dotRoom ? Math.max(12, (parent.width - parent.implicitWidth) / 2 + 12) : 0
                width: parent.width - x; height: parent.height
                text: control.text; textFormat: Text.PlainText; color: control.labelColor; elide: Text.ElideRight
                font.pixelSize: 14; font.family: floeTheme.interfaceFont
                font.weight: control.selected || control.variant === "primary" ? Font.DemiBold : Font.Medium
                horizontalAlignment: parent.dotRoom ? Text.AlignLeft : Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            }
        }
        background: Item {
            Rectangle {
                anchors.fill: parent; radius: control.radius
                // Quiet and danger buttons rest on a soft tint, so they read as controls on touch screens too,
                // where there is no hover to reveal them.
                color: control.variant === "primary" ? (control.down || control.hovered ? floeTheme.accentStrong : floeTheme.accent)
                    : control.selected || control.open ? root.selectedFill
                    : control.variant === "glass" ? Qt.alpha(floeTheme.textPrimary, control.down || control.hovered ? 0.08 : 0.04)
                    : control.down || control.hovered ? floeTheme.surfaceSelected
                    : control.variant === "secondary" ? floeTheme.surface
                    : control.variant === "danger" ? Qt.alpha(floeTheme.danger, 0.1)
                    : control.variant === "plain" ? "transparent" : Qt.alpha(floeTheme.surfaceSelected, 0.6)
                // Functional borders stay at full strength (3:1 against the surfaces, brand guidelines), except
                // glass, whose controls are named by their text and icons (design/ACCESSIBILITY_AUDIT.md).
                // Selected or open: the fill, and a 1 px edge in the accent's strong colour, which keeps the state 3:1
                // against the surface where the tint alone is fainter; the 2 px focus ring sits outside the control.
                border.width: control.selected || control.open ? 1 : control.variant === "secondary" || control.variant === "glass" ? 1 : 0
                border.color: control.selected || control.open ? floeTheme.borderStrong : control.variant === "glass" ? (control.hovered ? Qt.alpha(floeTheme.accent, 0.6) : Qt.alpha(floeTheme.border, 0.5))
                    : control.hovered ? floeTheme.borderStrong : floeTheme.border
                Behavior on color { ColorAnimation { duration: root.motionQuick } }
                Behavior on border.color { ColorAnimation { duration: root.motionQuick } }
            }
            Rectangle {
                // Keyboard focus: a 2 px ring 3 px outside the control, concentric with it.
                visible: control.activeFocus
                anchors.fill: parent; anchors.margins: control.focusRingInset; radius: control.radius - control.focusRingInset
                color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
        }
    }
    component IslandButton: FlowButton {
        // Inset 4 px in the Island's tab: 44 px to touch (the brand's minimum), 36 px to see, and radius
        // 14 − 4 = 10, concentric with the tab's lower corners.
        id: islandButton
        variant: "quiet"
        leftPadding: 12; rightPadding: 12
        // Inside the 44 px target, around the 36 px pill: the tab leaves no room outside.
        focusRingInset: 1
        readonly property bool capsule: true
        background: Item {
            Rectangle {
                anchors.fill: parent; anchors.margins: 4; radius: 10
                color: islandButton.selected || islandButton.open ? root.selectedFill
                    : islandButton.down || islandButton.hovered ? floeTheme.surfaceSelected : "transparent"
                border.width: islandButton.selected || islandButton.open ? 1 : 0; border.color: floeTheme.borderStrong
                Behavior on color { ColorAnimation { duration: root.motionQuick } }
            }
            Rectangle {
                visible: islandButton.activeFocus
                anchors.fill: parent; anchors.margins: islandButton.focusRingInset; radius: 13
                color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
        }
    }
    // A control in a notched MacBook's band: as tall as the band, on black whatever the theme (the band joins the
    // camera's cutout), a glyph or a word, with a soft tint under the pointer.
    component BandButton: Button {
        id: bandButton
        property string glyph: ""
        property real band: 32
        property bool open: false
        readonly property color ink: open || hovered || down ? floeTheme.bandText : floeTheme.bandMuted
        implicitHeight: band
        implicitWidth: glyph ? Math.max(band, bandIcon.size + 16) : bandLabel.implicitWidth + 18
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        Accessible.description: open ? "Open" : ""
        background: Rectangle {
            anchors.fill: parent; anchors.margins: 2; radius: height / 2
            color: bandButton.open || bandButton.down ? floeTheme.bandPressed : bandButton.hovered ? floeTheme.bandHover : "transparent"
            border.width: bandButton.activeFocus ? 2 : 0; border.color: floeTheme.bandFocus
        }
        contentItem: Item {
            FlowIcon { id: bandIcon; visible: !!bandButton.glyph; anchors.centerIn: parent; name: bandButton.glyph; color: bandButton.ink; size: Math.max(16, Math.round(bandButton.band * 0.55)) }
            Text {
                id: bandLabel
                visible: !bandButton.glyph; anchors.centerIn: parent
                text: bandButton.text; textFormat: Text.PlainText; color: bandButton.ink
                font.pixelSize: Math.max(12, Math.round(bandButton.band * 0.42)); font.weight: Font.DemiBold
                font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
            }
        }
    }
    // The home indicator: a short line, after iOS. Tap it or drag it up: from work to Overview, from
    // Overview to Desk ("again to reveal your desk"), from Desk back to work.
    component HomeIndicator: MouseArea {
        id: homeArea
        hoverEnabled: true
        property real pressY: 0
        property bool dragged: false
        // Drawn as under the pointer or pressed: the line at its full width, in the accent (pointer_target).
        readonly property bool lit: line.width === 65 && Qt.colorEqual(line.color, floeTheme.accent)
        onPressed: mouse => { pressY = mouse.y; dragged = false }
        onPositionChanged: mouse => { if (pressed && pressY - mouse.y > 14 && !dragged) { dragged = true; root.toggleSpacesOverview() } }
        onClicked: if (!dragged) root.toggleSpacesOverview()
        Accessible.role: Accessible.Button
        Accessible.name: root.spacesOverviewOpen ? "Reveal your Desk" : root.deskOpen ? "Return to work" : "Show Overview"
        Rectangle {
            // The halo: the line stands out on light and dark apps alike.
            anchors.centerIn: line
            width: line.width + 6; height: line.height + 6; radius: height / 2
            color: Qt.alpha(floeTheme.canvas, 0.55)
        }
        Rectangle {
            id: line
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 8 }
            width: homeArea.containsMouse || homeArea.pressed ? 65 : 48; height: 4; radius: 2
            color: homeArea.containsMouse || homeArea.pressed ? floeTheme.accent : floeTheme.textSecondary
            Behavior on width { NumberAnimation { duration: root.motionQuick; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve } }
            Behavior on color { ColorAnimation { duration: root.motionQuick } }
        }
    }
    // A row of a system panel, after the prototype's: a label, a value at the right and a chevron when it
    // opens something, over a hairline. A row that only shows a value is a PanelValue.
    component PanelRow: Button {
        id: panelRow
        property string value: ""
        property color valueColor: floeTheme.textMuted
        property bool chevron: true
        property bool last: false
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        Keys.onReturnPressed: panelRow.clicked()
        Keys.onEnterPressed: panelRow.clicked()
        implicitHeight: 48; padding: 0
        Accessible.name: value ? text + ", " + value : text
        contentItem: Item {
            Text {
                id: rowLabel
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, parent.width * 0.6)
                text: panelRow.text; textFormat: Text.PlainText; elide: Text.ElideRight
                color: floeTheme.textPrimary; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
            }
            Text {
                anchors { left: rowLabel.right; leftMargin: 12; right: rowChevron.visible ? rowChevron.left : parent.right
                          rightMargin: rowChevron.visible ? 4 : 0; verticalCenter: parent.verticalCenter }
                text: panelRow.value; textFormat: Text.PlainText; elide: Text.ElideRight; horizontalAlignment: Text.AlignRight
                color: panelRow.valueColor; font.pixelSize: 14; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
            }
            FlowIcon {
                id: rowChevron
                visible: panelRow.chevron
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                name: "right"; size: 16; color: floeTheme.textMuted
            }
        }
        background: Item {
            Rectangle {
                // The tint reaches 10 px past the text, as a list row's does.
                anchors { fill: parent; leftMargin: -10; rightMargin: -10; topMargin: 2; bottomMargin: 2 }
                radius: 10
                color: panelRow.down || panelRow.hovered ? Qt.alpha(floeTheme.textPrimary, 0.06) : "transparent"
                Behavior on color { ColorAnimation { duration: root.motionQuick } }
            }
            Rectangle {
                visible: !panelRow.last
                anchors.bottom: parent.bottom; width: parent.width; height: 1
                color: Qt.alpha(floeTheme.border, 0.3)
            }
            Rectangle {
                visible: panelRow.activeFocus
                anchors { fill: parent; leftMargin: -13; rightMargin: -13; topMargin: -1; bottomMargin: -1 }
                radius: 13; color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
        }
    }
    // A row that only shows a value: the same layout as PanelRow, without a button.
    component PanelValue: Item {
        id: panelValue
        property string text
        property string value
        implicitHeight: 48
        Accessible.role: Accessible.StaticText
        Accessible.name: text + ", " + value
        Text {
            id: valueLabel
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, parent.width * 0.6)
            text: panelValue.text; textFormat: Text.PlainText; elide: Text.ElideRight
            color: floeTheme.textPrimary; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
        }
        Text {
            anchors { left: valueLabel.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter }
            text: panelValue.value; textFormat: Text.PlainText; elide: Text.ElideRight; horizontalAlignment: Text.AlignRight
            color: floeTheme.textMuted; font.pixelSize: 14; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
        }
    }
    // A network in the Wi-Fi picker: its name, what it is to this device (connected, connecting, saved), a lock when it
    // asks for a password, and its signal in four bars. Laid out as a PanelRow, and read as one by the shell's checks.
    component NetworkRow: Button {
        id: networkRow
        property var network: null
        property bool open: false
        readonly property real signal: network ? network.signalStrength : 0
        readonly property int bars: signal > 0.75 ? 4 : signal > 0.5 ? 3 : signal > 0.25 ? 2 : 1
        readonly property bool secure: !!network && network.security !== WifiSecurityType.Open && network.security !== WifiSecurityType.Owe
        readonly property string value: !network ? "" : network.connected ? "Connected"
            : network.state === ConnectionState.Connecting || network === root.wifiPending ? "Connecting…"
            : network.state === ConnectionState.Disconnecting ? "Disconnecting…"
            // A profile a failed join made here is not one the user saved (it goes when the join is given up).
            : network.known && !root.wifiFreshFor(network) ? "Saved" : ""
        readonly property bool chevron: false
        text: network ? network.name : ""
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        Keys.onReturnPressed: networkRow.clicked()
        Keys.onEnterPressed: networkRow.clicked()
        implicitHeight: 48; padding: 0
        Accessible.name: [text, value, secure ? "secure" : "open", "signal " + bars + " of 4"].filter(s => s).join(", ")
        Accessible.expandable: true
        Accessible.expanded: open
        // Held for the keyboard only: a row clicked keeps focus, and the list would never change after a click.
        onActiveFocusChanged: root.wifiRowFocused = activeFocus && focusReason !== Qt.MouseFocusReason
        contentItem: Item {
            Text {
                id: networkName
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, parent.width - networkMarks.width - 12 - (networkValue.text ? 64 : 0))
                text: networkRow.text; textFormat: Text.PlainText; elide: Text.ElideRight
                color: floeTheme.textPrimary; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                font.weight: networkRow.network && networkRow.network.connected ? Font.DemiBold : Font.Medium
            }
            Text {
                id: networkValue
                anchors { left: networkName.right; leftMargin: 12; right: networkMarks.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                text: networkRow.value; textFormat: Text.PlainText; elide: Text.ElideRight; horizontalAlignment: Text.AlignRight
                color: networkRow.network && networkRow.network.connected ? floeTheme.success : floeTheme.textMuted
                font.pixelSize: 14; font.family: floeTheme.interfaceFont
            }
            Row {
                id: networkMarks
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                spacing: 6
                FlowIcon { anchors.verticalCenter: parent.verticalCenter; name: "lock"; size: 16; color: floeTheme.textMuted; opacity: networkRow.secure ? 1 : 0 }
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Repeater {
                        model: 4
                        Rectangle {
                            required property int index
                            anchors.bottom: parent.bottom
                            width: 3; height: 5 + index * 3; radius: 1
                            color: index < networkRow.bars ? floeTheme.textPrimary : Qt.alpha(floeTheme.textMuted, 0.35)
                        }
                    }
                }
            }
        }
        background: Item {
            Rectangle {
                anchors { fill: parent; leftMargin: -10; rightMargin: -10; topMargin: 2; bottomMargin: 2 }
                radius: 10
                color: networkRow.open ? floeTheme.surfaceSelected : networkRow.down || networkRow.hovered ? Qt.alpha(floeTheme.textPrimary, 0.06) : "transparent"
                Behavior on color { ColorAnimation { duration: root.motionQuick } }
            }
            Rectangle {
                visible: !networkRow.open
                anchors.bottom: parent.bottom; width: parent.width; height: 1
                color: Qt.alpha(floeTheme.border, 0.3)
            }
            Rectangle {
                visible: networkRow.activeFocus
                anchors { fill: parent; leftMargin: -13; rightMargin: -13; topMargin: -1; bottomMargin: -1 }
                radius: 13; color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
        }
    }
    // A Bluetooth device on Quick settings' Bluetooth page: its name and what it is to this machine (connected, its
    // battery when BlueZ knows it, connecting, pairing, not connected). Laid out as a NetworkRow, and read as a row by
    // the shell's checks.
    component BluetoothRow: Button {
        id: deviceRow
        property var device: null
        property bool open: false
        readonly property bool asked: !!device && !!root.btPending && root.btPending.device === device
        readonly property string value: !device ? ""
            : device.pairing || (asked && root.btPending.action === "pair") ? "Pairing…"
            : device.state === BluetoothDeviceState.Connecting || (asked && root.btPending.action !== "pair") ? "Connecting…"
            : device.state === BluetoothDeviceState.Disconnecting ? "Disconnecting…"
            : device.connected ? "Connected" + (device.batteryAvailable ? " · " + Math.round(device.battery * 100) + "%" : "")
            : device.paired ? "Not connected" : ""
        readonly property bool chevron: false
        text: device ? root.btName(device) : ""
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        Keys.onReturnPressed: deviceRow.clicked()
        Keys.onEnterPressed: deviceRow.clicked()
        implicitHeight: 48; padding: 0
        Accessible.name: [text, value].filter(s => s).join(", ")
        Accessible.expandable: true
        Accessible.expanded: open
        // Held for the keyboard only, as the Wi-Fi picker's rows.
        onActiveFocusChanged: root.btRowFocused = activeFocus && focusReason !== Qt.MouseFocusReason
        contentItem: Item {
            Text {
                id: deviceName
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, parent.width - (deviceValue.text ? 96 : 0))
                text: deviceRow.text; textFormat: Text.PlainText; elide: Text.ElideRight
                color: floeTheme.textPrimary; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                font.weight: deviceRow.device && deviceRow.device.connected ? Font.DemiBold : Font.Medium
            }
            Text {
                id: deviceValue
                anchors { left: deviceName.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter }
                text: deviceRow.value; textFormat: Text.PlainText; elide: Text.ElideRight; horizontalAlignment: Text.AlignRight
                color: deviceRow.device && deviceRow.device.connected ? floeTheme.success : floeTheme.textMuted
                font.pixelSize: 14; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
            }
        }
        background: Item {
            Rectangle {
                anchors { fill: parent; leftMargin: -10; rightMargin: -10; topMargin: 2; bottomMargin: 2 }
                radius: 10
                color: deviceRow.open ? floeTheme.surfaceSelected : deviceRow.down || deviceRow.hovered ? Qt.alpha(floeTheme.textPrimary, 0.06) : "transparent"
                Behavior on color { ColorAnimation { duration: root.motionQuick } }
            }
            Rectangle {
                visible: !deviceRow.open
                anchors.bottom: parent.bottom; width: parent.width; height: 1
                color: Qt.alpha(floeTheme.border, 0.3)
            }
            Rectangle {
                visible: deviceRow.activeFocus
                anchors { fill: parent; leftMargin: -13; rightMargin: -13; topMargin: -1; bottomMargin: -1 }
                radius: 13; color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
        }
    }
    // A device's row and, open, the actions that fit it, left to right in Tab order with the main one last: a paired
    // device Forget… and Connect or Disconnect; a nearby one Pair, or Cancel while it pairs. Forget… asks first.
    component BluetoothDeviceItem: Column {
        id: deviceItem
        required property var modelData
        readonly property var device: modelData
        readonly property bool expanded: !!device && root.btTarget === device
        readonly property string value: deviceRowButton.value
        readonly property bool pairing: !!device && (device.pairing || (!!root.btPending && root.btPending.device === device && root.btPending.action === "pair"))
        visible: !!device
        // After an action from the keyboard, focus goes back to the device's row before the controls it was on hide.
        function refocus(from) { if (from.activeFocus && from.focusReason !== Qt.MouseFocusReason) deviceRowButton.forceActiveFocus() }
        BluetoothRow {
            id: deviceRowButton
            width: parent.width; device: deviceItem.device; open: deviceItem.expanded
            onClicked: deviceItem.expanded ? root.btClose() : root.btOpen(deviceItem.device)
        }
        Column {
            visible: deviceItem.expanded
            width: parent.width; spacing: 8; topPadding: 8; bottomPadding: 12
            Text {
                visible: root.btAsk === "forget"; width: parent.width; wrapMode: Text.Wrap
                text: "Forget this device? It has to be paired again before it can connect."
                textFormat: Text.PlainText; color: floeTheme.textSecondary; font.pixelSize: 13; font.family: floeTheme.interfaceFont
            }
            Row {
                id: deviceActions
                width: parent.width; spacing: 8
                readonly property var device: deviceItem.device
                readonly property bool asking: root.btAsk === "forget"
                // A connect or pair of this device is under way: forgetting it now would leave that watching nothing.
                readonly property bool busy: !!device && !!root.btPending && root.btPending.device === device
                readonly property bool paired: !!device && device.paired
                readonly property bool connected: !!device && device.connected
                readonly property real buttonWidth: Math.max(44, (width - spacing) / 2)
                readonly property int shown: [deviceCancel, deviceForgetAsk, deviceForget, deviceDisconnect, deviceConnect, devicePair]
                    .filter(button => button.visible).length
                Item { visible: deviceActions.shown === 1; width: deviceActions.buttonWidth; height: 1 }
                FlowButton {
                    id: deviceCancel
                    visible: deviceActions.asking || deviceItem.pairing
                    width: deviceActions.buttonWidth; implicitHeight: 44; variant: "quiet"; text: "Cancel"
                    Accessible.name: deviceActions.asking ? "Cancel" : "Cancel pairing"
                    onClicked: {
                        deviceItem.refocus(deviceCancel)
                        if (deviceActions.asking) root.btClose()
                        else root.btCancelPair(deviceActions.device)
                    }
                }
                FlowButton {
                    id: deviceForgetAsk
                    visible: deviceActions.paired && !deviceActions.asking
                    enabled: !deviceActions.busy
                    width: deviceActions.buttonWidth; implicitHeight: 44; variant: "quiet"; text: "Forget…"
                    Accessible.name: "Forget " + (deviceActions.device ? root.btName(deviceActions.device) : "") + "…"
                    onClicked: {
                        const keyboard = deviceForgetAsk.activeFocus && deviceForgetAsk.focusReason !== Qt.MouseFocusReason
                        root.btAsk = "forget"
                        if (keyboard) deviceForget.forceActiveFocus()
                    }
                }
                FlowButton {
                    id: deviceForget
                    visible: deviceActions.asking
                    enabled: !deviceActions.busy
                    width: deviceActions.buttonWidth; implicitHeight: 44; variant: "danger"; text: "Forget"
                    Accessible.name: "Forget " + (deviceActions.device ? root.btName(deviceActions.device) : "")
                    onClicked: { const device = deviceActions.device; deviceItem.refocus(deviceForget); root.btClose(); device.forget() }
                }
                FlowButton {
                    id: deviceDisconnect
                    visible: deviceActions.connected && !deviceActions.asking
                    width: deviceActions.buttonWidth; implicitHeight: 44; text: "Disconnect"
                    Accessible.name: "Disconnect " + (deviceActions.device ? root.btName(deviceActions.device) : "")
                    enabled: !!deviceActions.device && deviceActions.device.state === BluetoothDeviceState.Connected
                    onClicked: { const device = deviceActions.device; deviceItem.refocus(deviceDisconnect); root.btClose(); device.disconnect() }
                }
                FlowButton {
                    id: deviceConnect
                    visible: deviceActions.paired && !deviceActions.connected && !deviceActions.asking
                    width: deviceActions.buttonWidth; implicitHeight: 44; variant: "primary"; text: "Connect"
                    Accessible.name: "Connect " + (deviceActions.device ? root.btName(deviceActions.device) : "")
                    // One at a time: a second would leave the first unwatched.
                    enabled: !root.btPending && !!deviceActions.device && deviceActions.device.state === BluetoothDeviceState.Disconnected
                    onClicked: { const device = deviceActions.device; deviceItem.refocus(deviceConnect); root.btStart(device, "connect") }
                }
                FlowButton {
                    id: devicePair
                    visible: !deviceActions.paired && !deviceItem.pairing && !deviceActions.asking
                    width: deviceActions.buttonWidth; implicitHeight: 44; variant: "primary"; text: "Pair"
                    Accessible.name: "Pair " + (deviceActions.device ? root.btName(deviceActions.device) : "")
                    enabled: !root.btPending
                    onClicked: { const device = deviceActions.device; deviceItem.refocus(devicePair); root.btStart(device, "pair") }
                }
            }
        }
    }
    // A system panel, after the prototype's: it hangs 12 px below the Island, 370 px wide (less on a
    // narrow screen), radius 19 with 23 px inside, a title, any tools, a close button, then its rows. It
    // drops in over 220 ms, or at once when motion is reduced. The close button asks to close.
    // A FloeSurface (ADR-0025): its keys, Escape, click-away and one-at-a-time are the component's. In Tab order its
    // rows come first, then the title bar's tools and Close (rule 4).
    component SystemPanel: FloeSurface {
        id: systemPanel
        property string title
        property alias tools: panelTools.data
        default property alias content: panelBody.data
        signal closeRequested()
        // Tab can reach a control below the fold (a long list of notifications): scroll it into view.
        readonly property Item focusedItem: panelCard.Window.activeFocusItem
        onFocusedItemChanged: {
            let item = focusedItem
            while (item && item !== panelBody) item = item.parent
            if (!item) return
            const flick = panelScroller.contentItem
            const top = focusedItem.mapToItem(panelBody, 0, 0).y - 8
            const bottom = top + focusedItem.height + 16
            if (top < flick.contentY) flick.contentY = Math.max(0, top)
            else if (bottom > flick.contentY + flick.height) flick.contentY = Math.min(bottom - flick.height, Math.max(0, flick.contentHeight - flick.height))
        }
        visible: open
        // With the Island open, on its screen (it may be another display's); else on the focused display's.
        screen: root.panelScreen
        anchors.top: true
        implicitWidth: Math.max(0, Math.min(370, screen.width - 24))
        // 13 above the header, 44 for it, 6 below it, and 19 under the rows (23 with their padding).
        implicitHeight: Math.min(screen.height - 80, panelBody.implicitHeight + 82)
        // Below the opened Island, or the band, or near the top edge.
        margins.top: root.panelTop
        onVisibleChanged: if (visible && root.motionStandard) panelEnter.restart()
        ParallelAnimation {
            id: panelEnter
            NumberAnimation { target: panelCard; property: "opacity"; from: 0; to: 1; duration: root.motionStandard; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
            NumberAnimation { target: panelCard; property: "y"; from: -8; to: 0; duration: root.motionStandard; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
        }
        Rectangle {
            id: panelCard
            width: parent.width; height: parent.height; radius: 19
            color: floeTheme.surface; border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.5)
            Item {
                id: panelFocus
                anchors.fill: parent
                // The title is read first; the title bar's tools and Close come after the rows (panelHeader).
                Text {
                    x: 23; y: 13; width: Math.max(0, panelHeader.width - panelTools.width - panelClose.width - 8)
                    height: 44; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                    text: systemPanel.title; textFormat: Text.PlainText; color: floeTheme.textPrimary
                    font.pixelSize: 18; font.weight: Font.DemiBold; font.letterSpacing: -0.4; font.family: floeTheme.interfaceFont
                    Accessible.role: Accessible.Heading; Accessible.name: text
                }
                ScrollView {
                    // 13 px between the clip and the rows, so their tints and focus rings stay whole.
                    id: panelScroller
                    // A focus scope, so it holds active focus with the control inside and would be announced
                    // as an unnamed focused panel. Its controls are exposed without it.
                    Accessible.ignored: true
                    // A ScrollView scrolls on the arrow keys itself, so they would never reach the surface: rule 4's arrows
                    // are taken here first (a row's own use of an arrow, a slider's, comes before even this).
                    Keys.onPressed: event => root.arrowFocus(event, panelScroller)
                    anchors { fill: parent; topMargin: 63; leftMargin: 10; rightMargin: 10; bottomMargin: 19 }
                    clip: true
                    contentWidth: availableWidth; contentHeight: panelBody.implicitHeight
                    Column { id: panelBody; x: 13; width: parent.width - 26; topPadding: 4; bottomPadding: 4 }
                }
                // After the rows in Tab order and reading: the first Tab lands on the first row (the newest
                // notification), and the title bar's tools (Clear all) and Close come last. Drawn beside the title.
                Item {
                    id: panelHeader
                    readonly property bool readingTail: true
                    // Its right edge is the rows' right edge, so the close glyph lines up with each dismiss glyph.
                    x: 23; y: 13; width: parent.width - 46; height: 44
                    Row { id: panelTools; anchors.right: panelClose.left; height: 44; spacing: 4 }
                    FlowButton {
                        id: panelClose
                        anchors.right: parent.right
                        width: 44; implicitHeight: 44; radius: 12; variant: "plain"; glyph: "close"; text: "×"
                        Accessible.name: "Close " + systemPanel.title.toLowerCase()
                        onClicked: systemPanel.closeRequested()
                    }
                }
            }
        }
    }
    // The volume, as a slider: drag or tap the track, or use the arrow keys (5% a step). The microphone's level
    // is the same slider on the default source: it names its own node and its setter.
    component VolumeSlider: Slider {
        id: volumeSlider
        property bool microphone: false
        readonly property var node: microphone ? root.audioSource : root.audioSink
        readonly property bool ready: microphone ? root.micAvailable : root.audioAvailable
        from: 0; to: 1; stepSize: 0.05
        enabled: ready
        implicitHeight: 44
        focusPolicy: Qt.StrongFocus
        opacity: enabled ? 1 : 0.45
        Accessible.name: microphone ? "Microphone level" : "Volume"
        onMoved: microphone ? root.setMicVolume(value) : root.setVolume(value)
        // The volume follows changes made elsewhere, except while the slider is pressed, so a drag never
        // jumps back to a PipeWire update that is a step behind. RestoreNone: Qt 6's default would put back
        // the value from when the Binding last took over, and a key press counts as a press.
        Binding on value { value: volumeSlider.ready ? volumeSlider.node.audio.volume : 0; when: !volumeSlider.pressed; restoreMode: Binding.RestoreNone }
        background: Rectangle {
            x: volumeSlider.leftPadding; y: volumeSlider.topPadding + volumeSlider.availableHeight / 2 - height / 2
            width: volumeSlider.availableWidth; height: 6; radius: 3
            color: Qt.alpha(floeTheme.border, 0.45)
            Rectangle { width: volumeSlider.visualPosition * parent.width; height: parent.height; radius: 3; color: floeTheme.accent }
        }
        handle: Rectangle {
            x: volumeSlider.leftPadding + volumeSlider.visualPosition * (volumeSlider.availableWidth - width)
            y: volumeSlider.topPadding + volumeSlider.availableHeight / 2 - height / 2
            width: 22; height: 22; radius: 11
            color: floeTheme.accentStrong; border.width: 2; border.color: floeTheme.accent
            Rectangle {
                visible: volumeSlider.activeFocus
                anchors { fill: parent; margins: -4 }
                radius: 15; color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
        }
    }
    // A capsule bar for position controls: the work indicator.
    component CapsuleBar: Rectangle {
        radius: height / 2; color: floeTheme.canvas
        border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.55)
    }
    SystemClock { id: clock; precision: SystemClock.Minutes }
    // The Island, as in the prototype on a desktop: a tab hanging from the screen's top edge, square at
    // the top and rounded below, the way a camera notch would be. System controls only.
    component SystemIsland: Rectangle {
        // The width of the screen the island is on; an activity chip only takes what is left.
        property real room: 1280
        // Only its controls, drawn on a card of the surface's own (the opened Island on a plain screen).
        property bool flat: false
        // For tests/niri_battery_smoke.py (battery_view): the battery item and the neighbours it must not overlap.
        property alias batteryItem: islandBattery
        property alias chipItem: activityChip
        property alias clockItem: islandClock
        property alias controlsItem: islandControls
        // For tests/niri_device_island_smoke.py (pointer_target island_apps).
        property alias appsItem: islandApps
        // For tests/niri_call_smoke.py (in_use): it draws the glyphs of the devices in use.
        readonly property bool showsInUse: visible && islandInUseBox.visible && islandInUse.width > 0
        // Its chip shows a breathing dot (the shared busy clock moves it), with motion on.
        readonly property bool breathing: activityChip.visible && !activityChip.determinate && !activityChip.compact
            && root.motionQuick > 0
        implicitWidth: islandControls.implicitWidth + 12; implicitHeight: 44
        color: flat ? "transparent" : floeTheme.canvas
        topLeftRadius: 0; topRightRadius: 0; bottomLeftRadius: 14; bottomRightRadius: 14
        border.width: flat ? 0 : 1; border.color: Qt.alpha(floeTheme.border, 0.55)
        Rectangle {
            // The tab is joined to the edge: no line along the top.
            visible: !parent.flat
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 1; rightMargin: 1 }
            height: 1; color: parent.color
        }
        Row {
            id: islandControls
            anchors.centerIn: parent; spacing: 0
            IslandButton {
                id: wordmark
                implicitHeight: 44; text: "floe."
                Accessible.name: root.deskOpen ? "Floe: return to work" : "Open Floe Desk"
                open: root.deskOpen
                contentItem: Text {
                    text: wordmark.text; textFormat: Text.PlainText
                    color: floeTheme.textPrimary; font.pixelSize: 16; font.weight: Font.DemiBold; font.letterSpacing: -0.4
                    font.family: floeTheme.interfaceFont; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
                }
                onClicked: root.toggleDesk()
            }
            IslandButton {
                property bool closeOnRelease: false
                implicitHeight: 44
                id: islandApps
                text: root.searchOpen ? "Close" : "Apps"
                open: root.searchOpen
                Accessible.name: root.searchOpen ? "Close search and apps" : "Open apps"
                onPressed: closeOnRelease = root.searchOpen
                onClicked: { if (closeOnRelease) { root.closeLauncher(); root.closeSearch() } else root.openApps(); closeOnRelease = false }
                onCanceled: closeOnRelease = false
            }
            Item {
                // The newest activity: who it is from, its title and its progress; "+N" when there are more.
                id: activityChip
                property var current: root.activities.length ? root.activities[0] : null
                // The other controls take about 300 px, and the battery item its own width while it shows; on a narrower screen the chip becomes a dot.
                property real budget: Math.min(260, room - 300 - (islandBattery.visible ? islandBattery.width : 0))
                property bool compact: budget < 120
                property bool determinate: !!current && current.progress >= 0
                visible: !!current
                width: (compact ? 36 : Math.min(budget, activityLabel.implicitWidth + 30)) + 8; height: 44
                Rectangle {
                    // Inset like the buttons: radius 10.
                    id: chipBody
                    anchors.fill: parent; anchors.margins: 4
                    radius: 10; color: floeTheme.surface; clip: true
                    Rectangle {
                        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                        width: activityChip.determinate ? parent.width * activityChip.current.progress : 0
                        radius: Math.min(parent.radius, width / 2); color: Qt.alpha(floeTheme.accent, 0.22)
                        Behavior on width { NumberAnimation { duration: root.motionStandard; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve } }
                    }
                    Rectangle {
                        // Busy without a known amount: a dot that breathes with the shared busy clock, and
                        // stays solid when motion is reduced.
                        visible: !activityChip.determinate && !activityChip.compact
                        x: 10; anchors.verticalCenter: parent.verticalCenter; width: 6; height: 6; radius: 3
                        color: floeTheme.accent
                        opacity: root.motionQuick ? 0.675 + 0.325 * Math.cos(root.busyPhase * 2 * Math.PI) : 1
                    }
                    Text {
                        visible: activityChip.compact
                        anchors.centerIn: parent; textFormat: Text.PlainText
                        text: activityChip.determinate ? Math.round(activityChip.current.progress * 100) : "…"
                        color: floeTheme.textPrimary; font.pixelSize: 11; font.weight: Font.DemiBold
                        font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                    }
                    Text {
                        id: activityLabel
                        visible: !activityChip.compact
                        x: activityChip.determinate ? 12 : 22; anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(implicitWidth, Math.max(0, activityChip.budget - 30))
                        elide: Text.ElideRight; textFormat: Text.PlainText
                        text: activityChip.current ? root.activityText(activityChip.current) + (root.activities.length > 1 ? "  +" + (root.activities.length - 1) : "") : ""
                        color: floeTheme.textPrimary; font.pixelSize: 13; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                    }
                }
                Accessible.role: Accessible.ProgressBar
                Accessible.name: activityChip.current ? "Activity from " + activityChip.current.owner + ": " + activityChip.current.title : ""
                Accessible.description: activityChip.current ? (activityChip.current.progress >= 0
                    ? Math.round(activityChip.current.progress * 100) + " percent" : "in progress")
                    + (root.activities.length > 1 ? ", and " + (root.activities.length - 1) + " more in Desk" : "") : ""
            }
            Item {
                // The devices in use (ADR-0023): the same glyphs the capsule shows over apps.
                id: islandInUseBox
                visible: root.inUseKinds.length > 0
                width: islandInUse.width + 16; height: 44
                InUseGlyphs { id: islandInUse; anchors.centerIn: parent; size: 18 }
            }
            Text {
                id: islandClock
                width: 56; height: 44; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                text: Qt.formatTime(clock.date, "hh:mm"); color: floeTheme.textPrimary
                font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
            }
            Text {
                // The battery, only on a laptop: the percentage, "+" before it while charging; warning and danger colours at the
                // Low and Critical levels of the warnings (batteryLevel).
                id: islandBattery
                visible: root.batteryAvailable
                // A fixed width, that of the widest text ("+100%"), so plugging in or 9% to 10% moves nothing and the chip's budget is steady.
                width: batteryWidest.width + 12; height: 44; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                textFormat: Text.PlainText
                text: (root.batteryCharging ? "+" : "") + (root.batteryAvailable ? Math.round(root.battery.percentage * 100) : 0) + "%"
                color: root.batteryLevel === 2 ? floeTheme.danger : root.batteryLevel === 1 ? floeTheme.warning : floeTheme.textPrimary
                // Critical is also heavier: the warning and danger tokens are close in the dark appearance.
                font.pixelSize: 14; font.weight: root.batteryLevel === 2 ? Font.Bold : Font.Medium; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                TextMetrics {
                    id: batteryWidest
                    text: "+100%"; font.pixelSize: 14; font.weight: Font.Bold; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                }
                property string accessibleName: "Battery " + root.batteryStatus.replace("%", " percent").replace(" · ", ", ")
                Accessible.role: Accessible.StaticText
                Accessible.name: accessibleName
            }
            IslandButton {
                width: 44; implicitHeight: 44; glyph: "bell"; open: root.notificationsOpen
                Accessible.name: notificationServer.trackedNotifications.values.length
                    ? "Notifications, " + notificationServer.trackedNotifications.values.length + " waiting" : "Notifications"
                onClicked: root.toggleNotifications()
                Rectangle {
                    // Something is waiting: a dot, and the count in the accessible name.
                    visible: notificationServer.trackedNotifications.values.length > 0
                    x: 26; y: 11; width: 7; height: 7; radius: 3.5
                    color: floeTheme.accent; border.width: 1.5; border.color: floeTheme.canvas
                }
            }
            IslandButton { width: 44; implicitHeight: 44; glyph: "sliders"; open: root.quickSettingsOpen; Accessible.name: "Quick settings"; onClicked: root.toggleQuickSettings() }
        }
    }
    component FlowSwitch: Switch {
        id: toggle
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        // The focus ring surrounds the indicator, 1 px outside it.
        readonly property real focusRingInset: -1
        // Return and Enter flip it like Space and a click, as they activate every button; a held key once.
        function activate() { if (enabled) { toggle.toggle(); toggle.toggled() } }
        Keys.onReturnPressed: event => { if (!event.isAutoRepeat) activate() }
        Keys.onEnterPressed: event => { if (!event.isAutoRepeat) activate() }
        onActiveFocusChanged: if (activeFocus && toggle.focusReason !== Qt.MouseFocusReason) root.reveal(toggle)
        implicitWidth: contentItem.implicitWidth; implicitHeight: 44
        opacity: enabled ? 1 : 0.45
        contentItem: Text {
            text: toggle.text; textFormat: Text.PlainText; color: floeTheme.textPrimary
            font.pixelSize: 14; font.family: floeTheme.interfaceFont
            leftPadding: toggle.indicator.width + 12; verticalAlignment: Text.AlignVCenter
        }
        indicator: Item {
            x: 0; y: (toggle.height - height) / 2
            width: 52; height: 44
            Rectangle {
                anchors.fill: parent; anchors.margins: toggle.focusRingInset; radius: 14
                visible: toggle.activeFocus; color: "transparent"; border.width: 2; border.color: floeTheme.focus
            }
            Rectangle {
                // The track keeps a functional border in both states, so "off" is never just a darker tint.
                anchors.centerIn: parent; width: 44; height: 26; radius: 13
                color: toggle.checked ? floeTheme.accent : toggle.hovered ? floeTheme.surfaceSelected : floeTheme.surface
                border.width: toggle.checked ? 0 : 1; border.color: floeTheme.border
                Behavior on color { ColorAnimation { duration: root.motionQuick } }
                Rectangle {
                    x: toggle.checked ? parent.width - width - 4 : 4; anchors.verticalCenter: parent.verticalCenter
                    width: 18; height: 18; radius: 9
                    color: toggle.checked ? floeTheme.onAccent : floeTheme.textMuted
                    Behavior on x { NumberAnimation { duration: root.motionQuick; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve } }
                }
            }
        }
    }

    // Apps get a systemd scope of their own when the installed shell's unit asks for it
    // (session/launching.py), so restarting the shell never touches them, and only they are in app.slice, which
    // systemd-oomd may empty (ADR-0019). appId, the desktop id, names the scope as launching.py does, so that a notice
    // of its closing can name the app.
    // An app the shell opens runs in app-flow-<desktop id>-<random>.scope, as session/launching.py names Flow's other
    // launches (ADR-0019), so that the notice can name it if systemd-oomd closes it. `unitId` is the desktop id already
    // escaped as systemd-escape does ("-" is "\\x2d"): tests/test_launching.py checks each against launching.unit_escape.
    function scopeSuffix(): string { return Math.floor(Math.random() * 0x100000000).toString(16).padStart(8, "0") }
    function launchApp(command, unitId) {
        const scope = unitId ? ["--unit=app-flow-" + unitId + "-" + scopeSuffix() + ".scope"] : []
        Quickshell.execDetached(Quickshell.env("FLOW_APP_SCOPES") === "1"
            ? ["systemd-run", "--user", "--scope", "--collect", "--quiet"].concat(scope, ["--"], command) : command)
    }
    // A part of the desktop the shell starts (the on-screen keyboard, which is the input method on a touch-only device):
    // in session.slice beside the shell, never in swap and never closed by systemd-oomd.
    function launchDesktopPart(command, name) {
        Quickshell.execDetached(Quickshell.env("FLOW_APP_SCOPES") === "1"
            ? ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--slice=session.slice",
               "--unit=flow-" + name + "-" + scopeSuffix() + ".scope", "--"].concat(command) : command)
    }
    // The installed shell does not live-reload: a NixOS switch restarts its user unit instead.
    // Quickshell cannot reload a configuration that adds an inline component, and its file watching
    // does not reliably notice a switch. A development shell keeps live reload.
    Component.onCompleted: {
        checkBatteryWarning()   // a shell that starts at a low level warns once (the change signals do not fire for a first value)
        writeBands()
        // A new shell starts with no pictures: an earlier session's window ids must never show its screens.
        if (root.snapshotDir) Quickshell.execDetached(["rm", "-rf", "--", root.snapshotDir])
        if (Quickshell.shellDir !== "/etc/flow") return
        Quickshell.watchFiles = false
        root.syncCompositorAppearance()
    }
    // Niri includes ~/.config/flow/niri-appearance.kdl (session/niri.kdl) and reloads it when it changes:
    // the installed shell keeps it pointing at its appearance's Niri colours (session/flow-niri-appearance.sh).
    // A development shell never touches the user's compositor.
    function syncCompositorAppearance() {
        if (Quickshell.shellDir === "/etc/flow") Quickshell.execDetached(["flow-niri-appearance"])
    }
    IpcHandler {
        target: "desk"
        // Read-only, for scripted checks of shell feedback.
        function toast(): string { return root.toast }
        function spaces_error(): string { return root.spacesError }
        // Automatic recovery as the shell holds it, for tests/niri_shell_restart_controller_smoke.py.
        function recovery_state(): string {
            return JSON.stringify({ setting: recoveryPreferences.sessionRecovery, paused: root.autoRecoveryBlocked, lifts: root.autoSaveLifts,
                                    pause_told: root.autoSavePauseTold, saving_paused: root.savingPaused,
                                    working: root.recoveryWorking, saving: root.autoSaveWanted,
                                    message: root.recoveryMessage, pause_reason: root.recoveryPauseReason,
                                    login_notes: root.recoveryLoginNotes,
                                    set_aside: root.recoverySetAside, set_aside_left: root.recoverySetAsideLeft,
                                    connected: controller.connected })
        }
        // Settings' Reopen it, and Settings scrolled to it, for tests/niri_set_aside_reopen_smoke.py.
        function reopen_set_aside(): void { root.reopenSetAside() }
        function dismiss_set_aside(): void { root.dismissSetAside() }
        function show_set_aside(): void {
            if (!root.deskOpen) root.toggleDesk()
            root.settingsOpen = true
            Qt.callLater(function() { root.reveal(reopenAside) })
        }
        // What the shell last read from flow-spaces: pins with their windows, spaces with their Group layout, Layers.
        function spaces_view(): string {
            return JSON.stringify({ pins: root.pins.map(p => ({ id: p.id, kind: p.kind, window_ids: p.window_ids || [], installed: p.installed !== false })),
                                    spaces: root.displaySpaces.map(s => ({ id: s.id, group_id: s.group_id || "", group_layout: s.group_layout || "", active: !!s.active })),
                                    layers: root.layers.map(l => l.id) })
        }
        // Each window of the workspace with the label the shell shows for it, for tests/niri_performance_smoke.py.
        // The shared busy clock, for tests/niri_performance_smoke.py.
        function busy_clock(): string {
            return JSON.stringify({ running: busyClock.running, interval: busyClock.interval, phase: root.busyPhase,
                                    breathing: root.busyBreathing, sweeping: root.busySweeping })
        }
        function open_took(name: string): string { return JSON.stringify(root.openTook[name] || { ms: -1, count: 0 }) }
        function window_labels(): string { return JSON.stringify(root.windows.map(w => [w.id, w.label])) }
        function desk_state(): string { return root.deskOpen ? "open" : "closed" }
        // Read-only, for tests/niri_desk_overview_smoke.py: whether Desk's content is still settling in, and where it is.
        function desk_motion(): string {
            return JSON.stringify({ entering: deskEnter.running, opacity: deskContent.opacity, shift: deskShift.y, shown: deskWindow.visible,
                                    toggled_mid_rise: root.deskTogglesMidRise, again_while_pending: root.overviewAgainWhilePending })
        }
        function overview_state(): string { return root.spacesOverviewOpen ? "open" : "closed" }
        // Back to work without choosing, as Escape does.
        function overview_close(): void { root.closeSpacesOverview() }
        function overview_selected(): string { return root.spacesOverviewOpen && root.overviewSpace ? String(root.overviewSpace.id) : "" }
        function overview_move(step: int): void { if (root.spacesOverviewOpen) root.moveOverview(step) }
        // Which shell surfaces are open, for checks that two never are at once.
        function surfaces(): string {
            return JSON.stringify({desk: root.deskOpen, overview: root.spacesOverviewOpen, pending: root.overviewPending,
                                   search: root.searchOpen, switcher: root.switcherOpen, quick: root.quickSettingsOpen,
                                   notifications: root.notificationsOpen, niri_overview: root.overviewOpen, shortcuts: root.shortcutsOpen,
                                   island: root.islandOpen, island_by: root.islandOpenedBy, appmenu: root.appMenuOpen})
        }
        // ADR-0025 rule 7, for tests/niri_focus_walk_smoke.py: every FloeSurface (its layer namespace, whether it is
        // open, shown and covered, and the keyboard it asks Niri for), which surfaces are open, the one with the keys,
        // whether the catchers are on, and each surface's focused control. The smoke holds Niri's own list of layer surfaces (niri msg layers) to it.
        function surface_registry(): string {
            return JSON.stringify({ surfaces: root.floeSurfaces.map(s => ({ name: s.surfaceName, namespace: s.layerNamespace,
                                                                             open: s.open, visible: s.visible, covered: s.covered,
                                                                             keyboard: s.keyboard,
                                                                             focused: s.focusedControl ? String(s.focusedControl.Accessible.name || s.focusedControl.text || "") : "" })),
                                    open: root.surfaceNames.filter(name => root.surfaceIsOpen(name)),
                                    top: root.topSurface, catching: root.surfaceCatching })
        }
        // For the smoke's one-at-a-time check: open any FloeSurface by its registry name, as its own key or button would.
        function surface_open(name: string): string {
            switch (name) {
            case "desk": if (!root.deskOpen) root.toggleDesk(); break
            case "overview": if (!root.spacesOverviewOpen) root.openSpacesOverview(); break
            case "search": if (!root.searchOpen) root.openSearchPanel(false); break
            case "switcher": if (!root.switcherOpen) root.toggleSwitcher(); break
            case "quick": if (!root.quickSettingsOpen) root.toggleQuickSettings(); break
            case "notifications": if (!root.notificationsOpen) root.toggleNotifications(); break
            case "shortcuts": if (!root.shortcutsOpen) root.toggleShortcuts(); break
            case "island": if (!root.islandOpen) root.toggleIsland(); break
            default: return "unknown"
            }
            return "opened"
        }
        // Super+Shift+/: the keyboard shortcuts sheet, or closes it. flow-shortcuts-ask (modules/flow.nix) shows Niri's
        // hotkey overlay instead when no shell answers "toggled".
        function shortcuts(): string { root.toggleShortcuts(); return "toggled" }
        // What the sheet shows, for scripted checks: the filter, the current row and each row's section, title and keys.
        function shortcuts_view(): string {
            return JSON.stringify({ open: root.shortcutsOpen, query: root.shortcutsQuery, index: root.shortcutsIndex,
                                    filter_focused: shortcutsField.activeFocus, close_focused: closeShortcuts.activeFocus,
                                    scroll: Math.round(shortcutsView.contentY - shortcutsView.originY),
                                    rows: root.shortcutMatches.map(r => ({ section: r.section, title: r.title, keys: r.mods.concat(r.keys) })) })
        }
        function search_state(): string { return root.searchOpen ? (root.searchAppsOnly ? "apps" : "open") : "closed" }
        // What the search panel shows, for scripted checks: its rows, or the message in their place.
        function search_view(): string {
            // armed: the row as drawn asks to be chosen again (a command that asks first).
            return JSON.stringify({ rows: root.searchMatches.map((r, i) => ({ kind: r.kind, title: r.title, icon: r.icon,
                                                                              detail: r.detail, running: !!r.running,
                                                                              armed: !!searchView.itemAtIndex(i)?.armed })),
                                    footer: root.searchFooterText,
                                    message: root.searchMatches.length ? "" : searchEmpty.text,
                                    // The message, as laid out, ends above the footer's rule.
                                    message_clear: searchEmpty.y + Math.max(searchEmpty.height, searchEmpty.contentHeight) <= searchFooter.y - 1 })
        }
        function activity_list(): string { return JSON.stringify(root.activities.map(a => root.activityText(a))) }
        // Read-only, for tests/niri_focus_walk_smoke.py: the visible buttons and switches of every shell surface
        // but the opt-in app menu, with the words each shows, its state, its place in its window and where its
        // focus ring is drawn, so a check over AT-SPI can hold each accessible name to its visible label.
        function controls(): string {
            const found = []
            // The scrolling views a control is in, outermost first, each as drawn in its window: the walk reads a
            // view's controls as one block in the view's place, so its expected order does not depend on the scroll.
            const viewsOf = item => {
                const views = []
                for (let p = item.parent; p; p = p.parent)
                    if (p.flickableDirection !== undefined && p.clip) {
                        const c = p.mapToItem(null, 0, 0)
                        views.unshift([c.x, c.y, p.width, p.height])
                    }
                return views
            }
            // groups: the reading groups a control is in, outermost first (a switcher card, then an app's column in a
            // Group card); each is read, and reached by Tab, as one block. card: the outermost.
            const visit = (item, surface, size, groups, tail) => {
                if (!item || !item.visible) return
                // A panel's title bar is read, and reached by Tab, after its rows (ADR-0025 rule 4).
                if (item.readingTail === true) tail = true
                if (item.readingGroup === true) {
                    const corner = item.mapToItem(null, 0, 0)
                    groups = groups.concat([[corner.x, corner.y, item.width, item.height]])
                }
                const isSwitch = item.checkable === true && item.indicator !== undefined
                // A text field shows what was typed, not a label; its focus ring is its own border.
                if (item.placeholderText !== undefined && item.echoMode !== undefined) {
                    const corner = item.mapToItem(null, 0, 0)
                    found.push({ surface: surface, window: size, kind: "field", text: "", icon: false, words: [],
                                 enabled: item.enabled, tabbable: (item.focusPolicy & Qt.TabFocus) !== 0,
                                 selected: false, open: false, card: groups[0] || null, groups: groups, tail: !!tail,
                                 rect: [corner.x, corner.y, item.width, item.height], views: viewsOf(item),
                                 ring: [corner.x, corner.y, item.width, item.height, 0] })
                    return
                }
                // A system panel's row draws its ring 13 px past its sides and 1 px past its top and bottom; a
                // slider draws it 4 px around its handle. Both are reported as the ring's own rectangle.
                if (item.chevron !== undefined && item.value !== undefined) {
                    const words = []
                    for (const child of item.contentItem.children)
                        if (child.visible && typeof child.text === "string" && child.text !== "") words.push(child.text)
                    const corner = item.mapToItem(null, 0, 0)
                    found.push({ surface: surface, window: size, kind: "row", text: item.text, icon: false, words: words,
                                 enabled: item.enabled, tabbable: (item.focusPolicy & Qt.TabFocus) !== 0,
                                 selected: false, open: false, card: groups[0] || null, groups: groups, tail: !!tail,
                                 rect: [corner.x, corner.y, item.width, item.height], views: viewsOf(item),
                                 ring: [corner.x - 13, corner.y - 1, item.width + 26, item.height + 2, 0] })
                    return
                }
                if (item.stepSize !== undefined && item.handle !== undefined) {
                    const corner = item.mapToItem(null, 0, 0), knob = item.handle.mapToItem(null, 0, 0)
                    found.push({ surface: surface, window: size, kind: "slider", text: "", icon: true, words: [],
                                 enabled: item.enabled, tabbable: (item.focusPolicy & Qt.TabFocus) !== 0,
                                 selected: false, open: false, card: groups[0] || null, groups: groups, tail: !!tail,
                                 rect: [corner.x, corner.y, item.width, item.height], views: viewsOf(item),
                                 ring: [knob.x, knob.y, item.handle.width, item.handle.height, -4] })
                    return
                }
                if (item.glyph !== undefined || isSwitch) {
                    const words = []
                    const read = node => {
                        if (!node || !node.visible) return
                        if (typeof node.text === "string" && node.textFormat !== undefined && node.text !== "")
                            words.push(node.text.replace(/<[^>]*>/g, ""))
                        for (const child of node.children) read(child)
                    }
                    read(item.contentItem)
                    const at = item.mapToItem(null, 0, 0)
                    // The ring surrounds a switch's indicator and a button itself.
                    const host = isSwitch ? item.indicator : item
                    const ring = host.mapToItem(null, 0, 0)
                    found.push({ surface: surface, window: size, kind: isSwitch ? "switch" : item.capsule ? "capsule" : item.glyph ? "glyph" : "button",
                                 text: item.text, icon: !!item.glyph, words: words, enabled: item.enabled,
                                 tabbable: (item.focusPolicy & Qt.TabFocus) !== 0, selected: item.selected === true, open: item.open === true,
                                 rect: [at.x, at.y, item.width, item.height], card: groups[0] || null, groups: groups, tail: !!tail, views: viewsOf(item),
                                 ring: [ring.x, ring.y, host.width, host.height, item.focusRingInset] })
                    return
                }
                for (const child of item.children) visit(child, surface, size, groups, tail)
            }
            for (const [surface, window] of [["desk", deskWindow], ["switcher", switcherWindow],
                                             ["quick", quickSettingsWindow], ["notifications", notificationPanel],
                                             ["overview", spacesOverview], ["search", searchPanel],
                                             ["island", workIsland], ["indicator", workIndicatorWindow], ["shortcuts", shortcutsPanel]])
                if (window.visible) {
                    const first = found.length
                    visit(window.contentItem, surface, [window.width, window.height], [], false)
                    // Where the layer sits on its screen follows from its anchors and margins.
                    const place = { anchors: [window.anchors.top, window.anchors.bottom, window.anchors.left, window.anchors.right],
                                    margins: [window.margins.top, window.margins.bottom, window.margins.left, window.margins.right] }
                    const screen = window.screen ? [window.screen.x, window.screen.y, window.screen.width, window.screen.height] : null
                    for (let i = first; i < found.length; i++) { found[i].place = place; found[i].screen = screen }
                }
            return JSON.stringify(found)
        }
        // Read-only, for tests that point at the shell with tests/pointer.py: where a named item is (its window's
        // size, place and screen, and its rectangle in that window), or "" while it is hidden. "hovered" is what
        // the item shows of the pointer: a home indicator lit, a search row tinted, a banner held (its time
        // stopped), the banner's × in its hover state, a panel row its hover tint. Names: home, overview_home
        // and desk_home (the home indicators), overview_row, search_shade, search_row:N (only while the row is
        // wholly in view), banner, banner_dismiss, quick_network (Quick settings' Network row), quick_mic_mute and quick_mic_slider (the microphone's button and slider), quick_bluetooth_toggle (the Bluetooth button), displays_refresh (Displays & Docks' Refresh), app_button (the App
        // button), app_item:N (the open app menu's row N, only while wholly in view; "hovered": its hover state),
        // quick_row:TEXT (a row of Quick settings by its label: a Wi-Fi network's is its name) and quick_button:TEXT
        // (an enabled button there by its label), and lockpin_field, lockpin_setup, lockpin_remove, lockpin_continue and
        // lockpin_cancel (Settings' Lock screen).
        function pointer_target(name: string): string {
            let row = name.startsWith("search_row:") ? searchView.itemAtIndex(Number(name.slice(11))) : null
            if (row) {
                const top = row.mapToItem(searchView, 0, 0).y
                if (top < 0 || top + row.height > searchView.height) row = null
            }
            let entry = name.startsWith("app_item:") ? appMenuItems.itemAt(Number(name.slice(9))) : null
            if (entry) {
                const top = entry.mapToItem(appMenuFlick, 0, 0).y
                if (top < 0 || top + entry.height > appMenuFlick.height) entry = null
            }
            if (entry) row = null
            const findIn = (item, test) => {
                if (!item || !item.visible) return null
                if (test(item)) return item
                for (const child of item.children) { const hit = findIn(child, test); if (hit) return hit }
                return null
            }
            const quick = name.startsWith("quick_row:")
                ? findIn(quickSettingsWindow.contentItem, i => i.chevron !== undefined && i.value !== undefined && i.text === name.slice(10))
                : name.startsWith("quick_button:")
                ? findIn(quickSettingsWindow.contentItem, i => i.glyph !== undefined && i.enabled && i.text === name.slice(13)) : null
            const power = name.startsWith("quick_power:") ? powerChoices.itemAt(root.powerProfileChoices.findIndex(c => c.name === name.slice(12))) : null
            const note = name.startsWith("notification_row:")
                ? findIn(notificationPanel.contentItem, i => i.objectName === "openNotification:" + name.slice(17))
                : name.startsWith("notification_dismiss:")
                ? findIn(notificationPanel.contentItem, i => i.objectName === "dismissNotification:" + name.slice(21)) : null
            // The appearance and accent choices in Desk's settings (ADR-0024): accent_swatch:<id>, appearance:light|dark.
            const choice = name.startsWith("accent_swatch:") ? accentChoices.itemAt(floeTheme.accentNames.indexOf(name.slice(14)))
                : name === "appearance:dark" ? appearanceChoices.itemAt(0) : name === "appearance:light" ? appearanceChoices.itemAt(1) : null
            if (quick || power || note || choice) { row = null; entry = null }
            const found = ({
                home: () => [homeIndicator, workHome, workHome.lit],
                island: () => [workIsland, islandCard, islandHover.hovered],
                island_overview: () => [workIsland, islandOverview, islandOverview.hovered],
                island_desk: () => [workIsland, islandDesk, islandDesk.hovered],
                island_apps: () => [workIsland, workIslandContent.appsItem, workIslandContent.appsItem.hovered],
                pill: () => [(clockPills.instances.find(w => w.visible) || null), (clockPills.instances.find(w => w.visible) || {}).contentItem, false],
                overview_home: () => [spacesOverview, overviewHome, overviewHome.lit],
                desk_home: () => [deskWindow, deskHome, deskHome.lit],
                overview_row: () => [spacesOverview, overviewRow, false],
                search_shade: () => [searchPanel, searchShade, false],
                banner: () => [notificationBanner, bannerCard, false],
                quick_network: () => [quickSettingsWindow, networkRow, networkRow.hovered],
                quick_mic_mute: () => [quickSettingsWindow, micMuteButton, micMuteButton.hovered],
                quick_mic_slider: () => [quickSettingsWindow, micSlider, false],
                quick_bluetooth_toggle: () => [quickSettingsWindow, bluetoothButton, bluetoothButton.hovered],
                quick_dark: () => [quickSettingsWindow, quickDarkSwitch, quickDarkSwitch.hovered],
                displays_refresh: () => [deskWindow, displaysRefresh, displaysRefresh.hovered],
                lockpin_field: () => [deskWindow, lockPinField, lockPinField.hovered],
                lockpin_setup: () => [deskWindow, lockPinSetUp, lockPinSetUp.hovered],
                lockpin_remove: () => [deskWindow, lockPinRemove, lockPinRemove.hovered],
                lockpin_continue: () => [deskWindow, lockPinContinue, lockPinContinue.hovered],
                lockpin_cancel: () => [deskWindow, lockPinCancelButton, lockPinCancelButton.hovered],
                app_button: () => [appMenuTrigger, appMenuButton, appMenuButton.hovered],
                // Desk's and Overview's ways on to the shortcuts sheet.
                desk_shortcuts: () => { const way = findIn(deskWays, i => i.modelData === "Shortcuts"); return way ? [deskWindow, way, way.hovered] : [null, null, false] },
                overview_shortcuts: () => [spacesOverview, overviewShortcuts, overviewShortcuts.hovered]
            })[name]
            const [window, item, hovered] = found ? found() : row ? [searchPanel, row, row.tinted]
                : entry ? [appMenuSurface, entry, entry.hovered] : note ? [notificationPanel, note, note.hovered] : power ? [quickSettingsWindow, power, power.hovered] : quick ? [quickSettingsWindow, quick, quick.hovered]
                : choice ? [deskWindow, choice, choice.hovered] : [null, null, false]
            if (!window || !window.visible || !item.visible || !window.screen) return ""
            const corner = item.mapToItem(null, 0, 0)
            return JSON.stringify({ window: [window.width, window.height],
                                    screen: [window.screen.x, window.screen.y, window.screen.width, window.screen.height],
                                    place: { anchors: [window.anchors.top, window.anchors.bottom, window.anchors.left, window.anchors.right],
                                             margins: [window.margins.top, window.margins.bottom, window.margins.left, window.margins.right] },
                                    rect: [corner.x, corner.y, item.width, item.height], hovered: hovered === true })
        }
        // Read-only, for tests/niri_wifi_hwsim_smoke.py: the Wi-Fi picker as the shell holds it (Quick settings' page and
        // title, the radios, the networks it lists, the open row, what that asks for and says, and a join still pending).
        function wifi_view(): string {
            return JSON.stringify({ page: root.quickPage, title: quickSettingsWindow.title, enabled: Networking.wifiEnabled,
                                    devices: root.wifiDevices.map(d => d.name),
                                    networks: root.wifiNetworks.filter(n => !!n).map(n => ({ name: n.name, known: n.known, connected: n.connected,
                                        security: WifiSecurityType.toString(n.security) })),
                                    open: root.wifiTarget ? root.wifiTarget.name : "", ask: root.wifiAsk, message: root.wifiMessage,
                                    pending: root.wifiPending ? root.wifiPending.name : "" })
        }
        // Read-only, for tests/niri_ethernet_smoke.py: the wired devices NetworkManager manages as the shell holds them,
        // and the Ethernet rows themselves (whether each is on screen, the words its two labels draw).
        function network_view(): string {
            const rows = []
            for (let i = 0; i < ethernetRows.count; i++) {
                const row = ethernetRows.itemAt(i)
                if (row) rows.push({ visible: row.visible, words: row.children.filter(c => typeof c.text === "string").map(c => c.text) })
            }
            return JSON.stringify({ status: root.networkStatus, rows: rows,
                                    wired: root.wiredDevices.map(d => ({ name: d.name,
                                        connected: d.connected, hasLink: d.hasLink, state: ConnectionState.toString(d.state),
                                        status: root.wiredStatus(d) })) })
        }
        // Read-only, for tests/niri_power_profiles_smoke.py: the Power mode row as the shell holds it.
        function power_profile_view(): string {
            return JSON.stringify({ row_visible: powerRow.visible, answered: root.powerProfilesAnswered, probe_done: root.powerProbeDone, profile: PowerProfile.toString(PowerProfiles.profile),
                                    choices: root.powerProfileChoices.map(c => c.label),
                                    selected: Array.from({ length: powerChoices.count }, (_, i) => powerChoices.itemAt(i)).filter(b => b.selected).map(b => b.text),
                                    accessible: Array.from({ length: powerChoices.count }, (_, i) => powerChoices.itemAt(i).Accessible.name),
                                    focused: Array.from({ length: powerChoices.count }, (_, i) => powerChoices.itemAt(i)).filter(b => b.activeFocus).map(b => b.text),
                                    has_performance: PowerProfiles.hasPerformanceProfile, degraded: root.powerDegradedText })
        }
        // Read-only, for tests/niri_bluetooth_smoke.py: the Bluetooth row and page as the shell holds them (the page's
        // devices in the order it lists them, the open row, what it asks and says, what is pending, the scan, and the
        // focused control's accessible name), and the Sound and Microphone rows' words.
        function bluetooth_view(): string {
            const rows = repeater => Array.from({ length: repeater.count }, (_, i) => repeater.itemAt(i)).filter(r => r && r.visible && r.device)
                .map(r => ({ name: root.btName(r.device), address: r.device.address, paired: r.device.paired, trusted: r.device.trusted,
                             connected: r.device.connected, state: BluetoothDeviceState.toString(r.device.state), value: r.value,
                             open: r.expanded }))
            return JSON.stringify({ status: root.btStatus, available: root.btAvailable, enabled: root.btAvailable && root.btAdapter.enabled,
                                    adapter: root.btAvailable ? root.btAdapter.adapterId : "",
                                    connected: root.btConnected.length, button_enabled: bluetoothButton.enabled, button_text: bluetoothButton.text,
                                    error: root.quickError, page: root.quickPage, title: quickSettingsWindow.title,
                                    paired: rows(bluetoothPaired), nearby: rows(bluetoothNearby),
                                    open: root.btTarget && root.btTarget.address ? root.btName(root.btTarget) : "", ask: root.btAsk, message: root.btMessage,
                                    pending: root.btPending ? { name: root.btPending.name, action: root.btPending.action } : null,
                                    scanning: root.btScanning, discovering: root.btAvailable && root.btAdapter.discovering,
                                    focus: quickSettingsWindow.focusedItem ? String(quickSettingsWindow.focusedItem.Accessible.name) : "",
                                    sound: root.volumeStatus, microphone: root.micStatus,
                                    sink: root.audioSink ? root.audioSink.name : "", source: root.audioSource ? root.audioSource.name : "" })
        }
        // Read-only, for tests/niri_battery_smoke.py: the Battery row as the shell holds it.
        function battery_view(): string {
            return JSON.stringify({ status: root.batteryStatus, available: root.batteryAvailable, row_visible: batteryRow.visible,
                                    percentage: root.battery ? root.battery.percentage : -1, state: root.battery ? UPowerDeviceState.toString(root.battery.state) : "",
                                    ready: !!root.battery && root.battery.ready, level: root.batteryLevel, warned: root.batteryWarned,
                                    low_percent: root.batteryLowPercent, critical_percent: root.batteryCriticalPercent,
                                    island: islandBatteryView(workIslandContent), error: root.quickError })
        }
        // Read-only, for tests/niri_microphone_smoke.py: the microphone row as the shell holds it.
        function microphone_view(): string {
            return JSON.stringify({ status: root.micStatus, available: root.micAvailable, source: root.audioSource ? root.audioSource.name : "",
                                    mute_enabled: micMuteButton.enabled, mute_text: micMuteButton.text,
                                    slider_enabled: micSlider.enabled, slider_value: micSlider.value, error: root.quickError })
        }
        function launcher_state(): string { return root.launcherBusy() ? "open" : "closed" }
        // Read-only, for tests/niri_displays_smoke.py: Displays & Docks as the shell holds it (the reader's last status, the Quick
        // settings row, and the page's display rows, DisplayLink facts and fix as drawn), and the warning's guard.
        function displays_view(): string {
            return JSON.stringify({ status: root.displaysStatus, error: root.displaysError, reading: displaysProcess.running,
                                    monitor: displaysMonitor.running,
                                    row: { visible: displaysRow.visible && quickSettingsWindow.visible, value: displaysRow.value,
                                           warning: String(displaysRow.valueColor) === String(floeTheme.warning) },
                                    page: { shown: root.displaysPageShown && displaysHeading.visible && deskWindow.visible,
                                            // The heading on screen inside Desk's scroller, not only visible somewhere below it.
                                            in_view: deskWindow.visible && displaysHeading.visible
                                                && displaysHeading.mapToItem(deskScroller, 0, 0).y >= 0
                                                && displaysHeading.mapToItem(deskScroller, 0, 0).y + displaysHeading.height <= deskScroller.height,
                                            displays: Array.from(displaysHeading.parent.children).filter(c => c.objectName === "displayRow" && c.visible)
                                                .map(c => c.Accessible.name),
                                            facts: Array.from(displayLinkFacts.children).filter(c => c.value !== undefined).map(c => c.text + ": " + c.value),
                                            problem: displaysFix.visible ? displaysProblem.text : "",
                                            fix: displaysFix.visible ? root.displaysFixSteps.map(step => step.text) : [] },
                                    warned: root.displaysWarnedPlugs })
        }
        function displays_open(): void { root.openDisplaysPage() }
        // For tests/niri_lock_pin_settings_smoke.py: Settings' Lock screen as the shell holds it (never a typed value: only
        // how many characters the field holds), and a way to open it.
        function lock_pin_view(): string {
            // password_held: whether the account password is held for the store (never the password itself).
            return JSON.stringify({ status: root.lockPinStatus, step: root.lockPinStep, action: root.lockPinAction,
                                    password_held: root.lockPinPassword !== "", socket: root.lockPinSocket, state: root.lockPinState, message: root.lockPinMessage,
                                    error: root.lockPinMessageIsError, summary: root.lockPinSummary, typed: lockPinField.text.length,
                                    field_focused: lockPinField.activeFocus, service: root.lockPinService, password_service: root.lockPasswordService,
                                    in_view: deskWindow.visible && lockPinHeading.visible && lockPinHeading.mapToItem(deskScroller, 0, 0).y >= 0
                                        && lockPinFoot.mapToItem(deskScroller, 0, 0).y + lockPinFoot.height <= deskScroller.height,
                                    buttons: [lockPinSetUp, lockPinRemove, lockPinCancelButton, lockPinContinue].filter(b => b.visible).map(b => b.text) })
        }
        function lock_pin_open(): void { root.openLockPinPage() }
        function displays_refresh(): void { root.readDisplays() }
        // The app menu as the shell holds it, for scripted checks: the focused window, its probe, whether the
        // App button shows, the open menu's labels at its current level, and its error.
        function app_menu(): string {
            return JSON.stringify({ enabled: menuPreferences.appMenuEnabled, reader: appMenuReader.running,
                                    window: root.appMenuWindow, probe: root.appMenuProbe, button: appMenuTrigger.visible,
                                    available: root.appMenuAvailable,
                                    open: root.appMenuOpen, menu_window: root.appMenu ? root.appMenu.id : null,
                                    labels: root.appMenuOpen ? root.currentAppItems().map(i => i.label) : [],
                                    error: root.appMenuError, focus_changed: root.appMenuFocusChanged,
                                    waiting: root.appMenuActivateAsked !== 0, probe_ms: root.appMenuProbeTimes,
                                    probes: root.appMenuProbesAnswered })
        }
        function app_menu_enabled(on: bool): void { menuPreferences.appMenuEnabled = on; menuPreferences.sync() }
        // For tests: the appearance and accent as saved and as drawn, and a way to set them (ADR-0024).
        function appearance(): string {
            return JSON.stringify({ light: appearancePreferences.lightMode, accent: accentPreferences.accent, shown: floeTheme.accentShown,
                                    accent_color: floeTheme.accent.toString(), focus: floeTheme.focus.toString(),
                                    canvas: floeTheme.canvas.toString() })
        }
        function set_appearance(light: bool, accent: string): void { root.setLightMode(light); root.setAccent(accent) }
        // Super+M: the focused window's menu, or a toast when it has none.
        function menu(): void {
            if (menuPreferences.appMenuEnabled && !root.deskOpen && !root.overviewOpen && !root.spacesOverviewOpen && !root.searchOpen) {
                if (root.appMenuOpen) root.appMenuOpen = false
                else root.requestAppMenu()
            }
        }
        function quick(): void { root.toggleQuickSettings() }
        function notifications(): void { root.toggleNotifications() }
        // The summary (or app name) the banner is set to show, or "" when it is hidden. This is the shell's
        // state; whether the compositor draws it on top is checked by screenshots.
        function banner(): string {
            return notificationBanner.visible ? root.bannerNotification.summary || root.bannerNotification.appName : ""
        }
        // Read-only, for tests/niri_battery_smoke.py: the inbox's summaries, oldest first.
        function inbox(): string { return JSON.stringify(notificationServer.trackedNotifications.values.map(n => n.summary)) }
        // Read-only, for tests/niri_notify_to_place_smoke.py: each notification as the controller hears of it, and the
        // unread counts as the controller sent them and as each place shows them (a pin, a space, a Group's app).
        function unread_view(): string {
            return JSON.stringify({ notifications: notificationServer.trackedNotifications.values.map(root.notificationSender),
                                    details: notificationServer.trackedNotifications.values.map(n => ({ summary: n.summary,
                                        actions: n.actions.map(a => [a.identifier, a.text]), hints: Object.keys(n.hints || {}),
                                        resident: n.resident })),
                                    windows: root.unreadWindows,
                                    pins: root.pins.map(p => ({ label: p.label, unread: root.unreadCount(p.window_ids) })),
                                    spaces: root.displaySpaces.map(s => ({ label: s.label, unread: root.unreadCount(s.members.map(m => m.id)),
                                                                           members: s.members.map(m => ({ app_id: m.app_id, unread: root.unreadCount([m.id]) })),
                                                                           name: "Return to " + s.label + root.unreadPhrase(s.members) })) })
        }
        function quick_open(): void { if (!root.quickSettingsOpen) root.toggleQuickSettings() }
        function settings(): void {
            if (!root.deskOpen) root.toggleDesk()
            root.settingsOpen = true
            Qt.callLater(function() { root.reveal(menuSwitch) })
        }
        function apps(): void { root.openApps() }
        function search(): void { root.openSearch() }
        // Super+Shift+E: "asked" once Search asks; flow-logout-ask (modules/flow.nix) falls back to Niri's quit without it.
        function logout(): string { root.askLogout(); return "asked" }
        function pin(): void { root.spaceAction("pin") }
        function focus_pin(id: string): void { root.spaceAction("focus", id) }
        function focus_window(id: string): void { root.spaceAction("focus-window", id) }
        // Open an installed app (desktop ID) as a Layer over the current space.
        function open_layer(id: string): void { root.spaceAction("open-layer", id) }
        // Stack ↔ side by side, as the Group's layout button does.
        function group_layout(id: string): void { root.spaceAction("group-layout", id) }
        // Super+number: pinned space on the main display, from any display.
        function focus(index: int): void {
            if (index > 0 && index <= 9) root.spaceAction("focus-number", "0:" + index)
            else { root.spacesError = "No pinned space at that position"; root.deskOpen = true }
        }
        function display_digit(digit: int): void { if (digit > 0 && digit <= 9) root.displayDigit(digit) }
        function toggle(): void { root.toggleDesk() }
        // One step along the row, for the wheel: a notch that arrives while a step is still running or
        // queued is dropped, so a fast spin never queues moves that keep going after the wheel stops.
        function navigate(direction: string): void {
            if (direction !== "left" && direction !== "right") return
            if ((spacesProcess.running && spacesProcess.command[1] === "navigate")
                || root.pendingSpaceActions.some(a => a.action === "navigate")) return
            root.spaceAction("navigate", direction)
        }
        // The resize keys (session/niri.kdl): narrower, wider, shorter or taller. A press that arrives while one is still
        // running or queued is dropped, as the wheel's notches are, so a held key never queues steps that go on after it.
        function resize(direction: string): void {
            if (!["narrower", "wider", "shorter", "taller"].includes(direction)) return
            if ((spacesProcess.running && spacesProcess.command[1] === "resize")
                || root.pendingSpaceActions.some(a => a.action === "resize")) return
            root.spaceAction("resize", direction)
        }
        // Show-only requests (the Platform API's System interface). They never close anything: while
        // any other shell surface is open they do nothing and answer "busy"; otherwise "open" or "opened".
        function desk_open(): string {
            if (root.overviewOpen || root.spacesOverviewOpen || root.overviewPending || root.launcherBusy() || root.otherSurfaceOpen()) return "busy"
            if (root.deskOpen) return "open"
            root.toggleDesk(); return "opened"
        }
        function overview_open(): string {
            if (root.deskOpen || root.overviewOpen || root.launcherBusy() || root.otherSurfaceOpen()) return "busy"
            if (root.spacesOverviewOpen || root.overviewPending) return "open"
            root.openSpacesOverview(); return "opened"
        }
        function apps_open(): string {
            if (root.deskOpen || root.overviewOpen || root.spacesOverviewOpen || root.overviewPending || root.otherSurfaceOpen()) return "busy"
            if (root.launcherBusy()) return "open"
            root.openApps(); return "opened"
        }
        function leave(): void { root.deskOpen = false }
        function switcher(): void { root.toggleSwitcher() }
        // Super+O and the home indicator: Overview, then again for Desk, then back to work.
        function overview(): void { root.toggleSpacesOverview() }
        // The Island (ADR-0014): Super+B opens it on a plain screen, or closes it.
        function island(): void { root.toggleIsland() }
        // Read-only, for tests: the resting chrome on each screen, and the opened Island. asked_at and shown_at are
        // Date.now() when it was asked to open and when its first frame was drawn.
        function island_state(): string {
            const on = variants => variants.instances.filter(w => w.visible).map(w => w.screen ? w.screen.name : "")
            return JSON.stringify({ open: workIsland.visible, asked_open: root.islandOpen, screen: root.islandScreenName, by: root.islandOpenedBy,
                                    asked_at: root.islandAskedAt, shown_at: root.islandShownAt, dwell_ms: root.islandDwell,
                                    edges: on(edgeStrips), pills: on(clockPills), clock_pill: pillPreferences.clockPill,
                                    main: root.mainDisplayName,
                                    bands: bands.instances.filter(w => w.visible).map(w => ({ screen: w.screen ? w.screen.name : "",
                                        height: w.geometry.height, cutout: w.geometry.cutout, panel: w.geometry.panel, simulated: w.geometry.simulated })),
                                    indicator: workIndicatorWindow.visible, moving: root.spacesMoving,
                                    home: homeIndicator.visible, touch: root.touchPresent,
                                    banner: notificationBanner.visible,
                                    panel_screen: root.panelScreen ? root.panelScreen.name : "" })
        }
        // Read-only, for tests/niri_call_smoke.py (ADR-0023): what the controller says is in use, the kinds shown, and
        // each capsule on screen with its screen and size.
        function in_use(): string {
            return JSON.stringify({ state: root.inUse, kinds: root.inUseKinds,
                                    text: root.inUseKinds.map(kind => root.inUseText(kind)),
                                    capsules: inUseCapsules.instances.filter(w => w.visible).map(w => ({ screen: w.screen ? w.screen.name : "",
                                        width: w.implicitWidth, height: w.implicitHeight, top: w.margins.top })),
                                    island_glyphs: workIsland.visible && workIslandContent.showsInUse,
                                    pill_glyphs: clockPills.instances.filter(w => w.showsInUse).map(w => w.screen ? w.screen.name : ""),
                                    band_glyphs: bands.instances.filter(w => w.showsInUse).map(w => w.screen ? w.screen.name : ""),
                                    banner_top: notificationBanner.visible ? notificationBanner.margins.top : null,
                                    desk_glyphs: deskWindow.visible && deskIsland.showsInUse,
                                    overview_glyphs: spacesOverview.visible && overviewIsland.showsInUse })
        }
        // For tests: the clock pill's setting ("off", "main" or "all"), the notch override ("" to match, "none", or a
        // panel's id), and a fresh look for a touch device.
        function clock_pill(mode: string): void {
            if (!["off", "main", "all"].includes(mode)) return
            pillPreferences.clockPill = mode; pillPreferences.sync()
        }
        function notch_panel(id: string): void {
            if (id !== "" && id !== "none" && !root.notchPanels.some(p => p.id === id)) return
            devicePreferences.notchPanel = id; devicePreferences.sync()
        }
        function touch_probe(): void { if (!touchProbe.running) touchProbe.running = true }
    }

    // shortcut: Desk content settles in (220 ms fade and rise) but apps do not move away; add the spatial
    // transition when compositor integration supports it.
    // A FloeSurface (ADR-0025). Search, the sheet, Quick settings and Notifications stack over it: it gives them its
    // keys while they are open, and a click on it closes them.
    FloeSurface {
        id: deskWindow
        surfaceName: "desk"
        open: root.deskOpen
        visible: root.deskOpen || root.deskHeld
        anchors { top: true; bottom: true; left: true; right: true }
        color: floeTheme.canvas
        onVisibleChanged: {
            if (!visible) { root.deskDrawn = false; return }
            if (root.motionQuick) deskEnter.restart()
        }
        Connections {
            target: deskContent.Window.window
            function onFrameSwapped() { if (deskWindow.visible && !root.deskDrawn) root.deskDrawn = true }
        }
        ParallelAnimation {
            id: deskEnter
            NumberAnimation { target: deskContent; property: "opacity"; from: 0; to: 1; duration: 220; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
            NumberAnimation { target: deskShift; property: "y"; from: 12; to: 0; duration: 220; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
        }

        Item {
            // The prototype's ambient light behind Desk: a soft glow above the headline, a fainter one low
            // on the right, and a faint 46 px grid. Decoration only; it takes no input.
            id: deskAmbient
            anchors.fill: parent
            Shape {
                anchors.fill: parent
                ShapePath {
                    strokeColor: "transparent"
                    fillGradient: RadialGradient {
                        centerX: deskAmbient.width * 0.54; centerY: deskAmbient.height * 0.12
                        focalX: centerX; focalY: centerY; centerRadius: Math.max(deskAmbient.width, deskAmbient.height) * 0.5
                        GradientStop { position: 0; color: Qt.alpha(floeTheme.accent, 0.08) }
                        GradientStop { position: 1; color: "transparent" }
                    }
                    PathSvg { path: "M0 0H" + deskAmbient.width + "V" + deskAmbient.height + "H0Z" }
                }
                ShapePath {
                    strokeColor: "transparent"
                    fillGradient: RadialGradient {
                        centerX: deskAmbient.width * 0.85; centerY: deskAmbient.height * 0.95
                        focalX: centerX; focalY: centerY; centerRadius: Math.max(deskAmbient.width, deskAmbient.height) * 0.4
                        GradientStop { position: 0; color: Qt.alpha(floeTheme.surface, 0.7) }
                        GradientStop { position: 1; color: "transparent" }
                    }
                    PathSvg { path: "M0 0H" + deskAmbient.width + "V" + deskAmbient.height + "H0Z" }
                }
            }
            Repeater {
                model: Math.ceil(deskAmbient.width / 46)
                Rectangle { required property int index; x: index * 46; width: 1; height: deskAmbient.height; color: Qt.alpha(floeTheme.textPrimary, 0.022) }
            }
            Repeater {
                model: Math.ceil(deskAmbient.height / 46)
                Rectangle { required property int index; y: index * 46; height: 1; width: deskAmbient.width; color: Qt.alpha(floeTheme.textPrimary, 0.022) }
            }
        }
        Item {
            id: deskFocus
            anchors.fill: parent
            SystemIsland {
                id: deskIsland
                room: parent.width
                anchors.top: parent.top; anchors.horizontalCenter: parent.horizontalCenter
            }
            HomeIndicator {
                id: deskHome
                visible: root.touchPresent
                z: 2; width: 160; height: 44
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
            }
            Flickable {
                id: deskScroller
                // Below the Island's 44 px tab, and above the home indicator's 44 px band: content never
                // scrolls under either, whose input would take its clicks.
                anchors.fill: parent; anchors.topMargin: 44 + 12; anchors.bottomMargin: 44
                contentWidth: width
                contentHeight: Math.max(height, deskContent.implicitHeight + 40)
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                Column {
                    id: deskContent
                    x: (parent.width - width) / 2
                    y: Math.max(20, (parent.height - height) / 2)
                    width: Math.max(200, Math.min(parent.width - 48, 910))
                    spacing: 12
                    transform: Translate { id: deskShift }
                    Row {
                        // The prototype's eyebrow: a small accent light before the section name.
                        spacing: 11
                        Item {
                            width: 8; height: 8; anchors.verticalCenter: parent.verticalCenter
                            Rectangle { anchors.centerIn: parent; width: 18; height: 18; radius: 9; color: Qt.alpha(floeTheme.accent, 0.07) }
                            Rectangle { anchors.centerIn: parent; width: 13; height: 13; radius: 6.5; color: Qt.alpha(floeTheme.accent, 0.14) }
                            Rectangle { anchors.fill: parent; radius: 4; color: floeTheme.accent }
                        }
                        SectionLabel { text: "FLOE  /  YOUR DESK"; color: floeTheme.textSecondary; font.letterSpacing: 2 }
                    }
                    Text {
                        // Display type in the brand face, sized to the screen as in the prototype (7.9% of
                        // its width, at most 116 px, and at most 11% of its height), set tight: −5% of its
                        // size, lines at 0.97. Styled text, not rich text: rich text ignores the line height.
                        readonly property real size: deskScroller.width < 600 ? 44
                            : Math.round(Math.max(40, Math.min(116, deskScroller.width * 0.079, deskScroller.height * 0.11)))
                        topPadding: 10; bottomPadding: 6
                        text: "Everything<br>in its <font color='" + floeTheme.accent + "'>place.</font>"
                        textFormat: Text.StyledText
                        color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.family: floeTheme.brandFont
                        font.pixelSize: size; font.letterSpacing: -size * 0.05
                        // As CSS's line-height: a fixed 0.97 of the size. A proportional one multiplies the
                        // face's own line gap (Noto Sans: about 1.36), which leaves the lines far apart.
                        lineHeightMode: Text.FixedHeight; lineHeight: Math.round(size * 0.97)
                    }
                    Text {
                        // Not while saving is paused: then what is open would not come back.
                        text: root.savingPaused ? "Your tools are here. Saving is paused, so what is open now won’t come back after a log out."
                            : "Your tools are here. Your work is right where you left it."
                        color: floeTheme.textMuted; font.pixelSize: deskScroller.width < 600 ? 15 : 18; font.family: floeTheme.interfaceFont
                        wrapMode: Text.Wrap; width: Math.min(parent.width, 560); lineHeight: 1.3
                        bottomPadding: deskScroller.height < 600 ? 20 : 34
                    }
                    FlowButton {
                        id: searchButton
                        width: Math.min(parent.width, 590); implicitHeight: 59; radius: 15; variant: "glass"
                        leftPadding: 19; rightPadding: 12
                        text: width < 380 ? "Search" : "Search anything, start anywhere…"
                        Accessible.name: "Search anything, start anywhere: apps, spaces, windows and files"
                        contentItem: Item {
                            FlowIcon {
                                id: searchGlyph
                                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                                name: "search"; size: 20; color: floeTheme.textSecondary
                            }
                            Text {
                                anchors.left: searchGlyph.right; anchors.leftMargin: 14
                                anchors.right: searchShortcut.left; anchors.rightMargin: 8
                                anchors.verticalCenter: parent.verticalCenter
                                text: searchButton.text; textFormat: Text.PlainText; elide: Text.ElideRight
                                color: floeTheme.textMuted; font.pixelSize: 15; font.family: floeTheme.interfaceFont
                            }
                            Rectangle {
                                id: searchShortcut
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                width: shortcutLabel.implicitWidth + 14; height: 26; radius: 6
                                color: "transparent"; border.color: Qt.alpha(floeTheme.border, 0.6)
                                Text {
                                    id: shortcutLabel
                                    anchors.centerIn: parent; text: "Super K"; textFormat: Text.PlainText
                                    color: floeTheme.textSecondary; font.pixelSize: 11; font.family: floeTheme.technicalFont
                                }
                            }
                        }
                        onClicked: root.openSearch()
                    }
                    Item { width: 1; height: deskScroller.height < 600 ? 20 : 36 }
                    Item {
                        // Pinned spaces and tools side by side, as in the prototype (1 : 0.72, 37 px apart);
                        // one above the other on a narrow screen.
                        id: deskLower
                        readonly property bool wide: width >= 700
                        width: parent.width
                        height: wide ? Math.max(deskPinsColumn.height, deskToolsColumn.height) : deskPinsColumn.height + 32 + deskToolsColumn.height
                        Column {
                            id: deskPinsColumn
                            // Two cards to a row, as the prototype's pins share it; one on a narrow screen.
                            readonly property real pinCardWidth: width >= 310 ? Math.floor((width - 8) / 2) : width
                            width: deskLower.wide ? Math.floor((parent.width - 37) / 1.72) : parent.width
                            spacing: 12
                            SectionLabel {
                                                        text: "PINNED SPACES" + (root.displayCount > 1 && root.displayName ? "  ·  " + root.displayName.toUpperCase() + (root.displayLabel ? "  ·  " + root.displayLabel.toUpperCase() : "") : "")
                                                        width: parent.width; elide: Text.ElideRight
                            }
                            Text {
                                visible: root.displayCount > 1 && root.displayName !== ""
                                text: root.displayName === "Main" ? "Super 1–9 open these spaces from any display"
                                    : "Hold Super Alt, press " + root.displayName.replace("External ", "") + ", then a space number"
                                textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                            }
                            Text { visible: root.pins.length === 0; text: "Pin the current space to keep its place"; color: floeTheme.textMuted; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                            Flow {
                                width: parent.width
                                spacing: 8
                                Repeater {
                                    model: deskWindow.visible ? root.pins : []  // hidden, it rebuilds nothing
                                    Flow {
                                        required property var modelData
                                        required property int index
                                        width: root.editPins ? parent.width : deskPinsColumn.pinCardWidth
                                        spacing: 3
                                        FlowButton {
                                            id: pinnedSpaceButton
                                            width: root.editPins ? Math.max(120, parent.width - 3 * 47)
                                                : deskPinsColumn.pinCardWidth - (staleUnpinButton.visible ? staleUnpinButton.width + 3 : 0)
                                            implicitHeight: 64; radius: 13; leftPadding: 14; variant: "glass"
                                            text: modelData.label
                                            // Not installed: an app of it is gone (Unpin beside it); a closed Group opens all its apps.
                                            property string detail: !modelData.available ? (modelData.installed === false ? "Not installed"
                                                    : modelData.closed ? "Closed · Open all" : modelData.kind === "group" ? "Unavailable" : "Open")
                                                : modelData.kind === "group" ? modelData.size + " apps in this space" : "Always here"
                                            contentItem: Row {
                                                spacing: 12; leftPadding: 4
                                                Text {
                                                    anchors.verticalCenter: parent.verticalCenter
                                                    text: (index < 9 ? "0" : "") + (index + 1); textFormat: Text.PlainText
                                                    color: floeTheme.accent; font.weight: Font.DemiBold; font.pixelSize: 13
                                                    font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                                                }
                                                Column {
                                                    anchors.verticalCenter: parent.verticalCenter; width: pinnedSpaceButton.width - 62
                                                    Text { width: parent.width; text: pinnedSpaceButton.text; textFormat: Text.PlainText; elide: Text.ElideRight; color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                                                    Text { width: parent.width; text: pinnedSpaceButton.detail; textFormat: Text.PlainText; elide: Text.ElideRight; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont }
                                                }
                                            }
                                            enabled: !root.spacesWorking && modelData.installed !== false
                                            readonly property int unread: root.unreadCount(modelData.window_ids)
                                            Accessible.name: (modelData.available ? "Focus " : modelData.installed === false ? "Not installed: "
                                                    : modelData.closed ? "Open all of Group " : modelData.kind === "group" ? "Unavailable: Group " : "Open ") + modelData.label + ", pinned space " + (index + 1)
                                                + (unread ? ", " + unread + " unread" : "")
                                            onClicked: root.spaceAction("focus", modelData.id)
                                            UnreadDot { x: pinnedSpaceButton.width - width - 8; y: 8; count: pinnedSpaceButton.unread; ring: floeTheme.canvas }
                                        }
                                        FlowButton { id: pinLeftButton; visible: root.editPins; width: 44; implicitHeight: 64; variant: "quiet"; glyph: "left"; text: "‹"; Accessible.name: "Move " + modelData.label + " left"; enabled: !root.spacesWorking; onClicked: root.spaceAction("left", modelData.id) }
                                        FlowButton { id: pinRightButton; visible: root.editPins; width: 44; implicitHeight: 64; variant: "quiet"; glyph: "right"; text: "›"; Accessible.name: "Move " + modelData.label + " right"; enabled: !root.spacesWorking; onClicked: root.spaceAction("right", modelData.id) }
                                        FlowButton {
                                            id: staleUnpinButton
                                            visible: !root.editPins && modelData.installed === false
                                            width: 76; implicitHeight: 64; variant: "quiet"; text: "Unpin"; enabled: !root.spacesWorking
                                            Accessible.name: "Unpin " + modelData.label + ": not installed"
                                            onClicked: root.spaceAction("unpin", modelData.id)
                                        }
                                        FlowButton { id: unpinButton; visible: root.editPins; width: 44; implicitHeight: 64; variant: "danger"; glyph: "close"; text: "×"; enabled: !root.spacesWorking; Accessible.name: "Unpin " + modelData.label; onClicked: root.spaceAction("unpin", modelData.id) }
                                    }
                                }
                            }
                            SectionLabel {
                                visible: root.otherPins.length > 0;                         text: root.displayCount > 1 ? "OTHER DISPLAYS" : "PINNED ON OTHER DISPLAYS"
                            }
                            Flow {
                                visible: root.otherPins.length > 0
                                width: parent.width
                                spacing: 8
                                Repeater {
                                    model: deskWindow.visible ? root.otherPins : []  // hidden, it rebuilds nothing
                                    Flow {
                                        required property var modelData
                                        width: parent.width; spacing: 3
                                        FlowButton {
                                            id: otherPinButton
                                            width: Math.max(120, parent.width - 135); implicitHeight: 64; radius: 13; leftPadding: 14; variant: "glass"; text: modelData.label
                                            property string detail: (modelData.display_name ? modelData.display_name + " · " : "") + modelData.display_label + (modelData.display_state === "connected" ? ""
                                                : modelData.display_state === "unassigned" ? " · not assigned"
                                                : modelData.display_state === "ambiguous" ? " · cannot be told apart" : " · disconnected")
                                            enabled: (modelData.display_state === "connected" || modelData.available) && !root.spacesWorking
                                            contentItem: Column {
                                                topPadding: 12
                                                Text { width: otherPinButton.width - 28; text: otherPinButton.text; textFormat: Text.PlainText; elide: Text.ElideRight; color: otherPinButton.enabled ? floeTheme.textPrimary : floeTheme.textMuted; font.weight: Font.DemiBold; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                                                Text { width: otherPinButton.width - 28; text: otherPinButton.detail; textFormat: Text.PlainText; elide: Text.ElideRight; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont }
                                            }
                                            Accessible.name: (modelData.display_state === "connected" ? "Go to " : "Focus ") + modelData.label + " on " + otherPinButton.detail
                                            onClicked: root.spaceAction("focus", modelData.id)
                                        }
                                        FlowButton {
                                            id: movePinHereButton
                                            width: 132; implicitHeight: 64; variant: "quiet"; text: "Pin here"
                                            Accessible.name: "Pin here: " + modelData.label + ", on this display instead"
                                            enabled: !root.spacesWorking
                                            onClicked: root.spaceAction("move-pin-here", modelData.id)
                                        }
                                    }
                                }
                            }
                            Flow {
                                width: parent.width
                                spacing: 8
                                FlowButton {
                                    id: pinCurrentButton
                                    width: Math.min(parent.width, implicitWidth); implicitHeight: 44; variant: "quiet"; text: "Pin current space · Super P"
                                    contentItem: Text {
                                        text: "Pin current space · <span style=\"font-family:'" + floeTheme.technicalFont + "'\">Super P</span>"
                                        textFormat: Text.RichText; color: floeTheme.textPrimary
                                        font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
                                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                                    }
                                    enabled: !root.spacesWorking
                                    onClicked: root.spaceAction("pin")
                                }
                                FlowButton { id: editPinsButton; visible: root.pins.length > 0; implicitHeight: 44; variant: root.editPins ? "primary" : "quiet"; text: root.editPins ? "Done" : "Edit pins"; onClicked: root.editPins = !root.editPins }
                                FlowButton {
                                    id: makeMainButton
                                    visible: root.displayCount > 1 && root.displayName !== "" && root.displayName !== "Main"
                                    implicitHeight: 44; variant: "quiet"; text: "Make this the main display"
                                    Accessible.name: "Make this the main display: " + root.displayLabel + "; Super and a number will open its pinned spaces"
                                    enabled: !root.spacesWorking
                                    onClicked: root.spaceAction("make-main", (root.displays.find(d => d.current) || {}).key)
                                }
                            }
                            Row {
                                visible: root.spacesError !== ""; width: parent.width; spacing: 8
                                Text { text: root.spacesError; textFormat: Text.PlainText; color: floeTheme.danger; wrapMode: Text.Wrap; width: parent.width - dismissSpacesError.width - 8; height: Math.max(44, implicitHeight); verticalAlignment: Text.AlignVCenter; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                                FlowButton { id: dismissSpacesError; width: 96; implicitHeight: 44; text: "Dismiss"; variant: "quiet"; Accessible.name: "Dismiss spaces error"; onClicked: root.spacesError = "" }
                            }
                        }
                        Column {
                            id: deskToolsColumn
                            x: deskLower.wide ? deskPinsColumn.width + 37 : 0
                            y: deskLower.wide ? 0 : deskPinsColumn.height + 32
                            width: parent.width - x
                            spacing: 12
                            SectionLabel { text: "TOOLS" }
                            Grid {
                                id: toolGrid
                                columns: 4; spacing: 9
                                readonly property real tile: Math.floor((parent.width - 3 * spacing) / 4)
                                Repeater {
                                    model: [{ label: "Search", icon: "search" }, { label: "Apps", icon: "grid" },
                                            { label: "Files", icon: "folder" }, { label: "Settings", icon: "sliders" }]
                                    FlowButton {
                                        id: toolButton
                                        required property var modelData
                                        width: toolGrid.tile; implicitHeight: 80; radius: 13; variant: "glass"
                                        leftPadding: 4; rightPadding: 4
                                        open: modelData.label === "Settings" && root.settingsOpen
                                        text: modelData.label
                                        Accessible.name: modelData.label
                                        contentItem: Item {
                                            Column {
                                                anchors.centerIn: parent; width: parent.width; spacing: 10
                                                FlowIcon { anchors.horizontalCenter: parent.horizontalCenter; name: toolButton.modelData.icon; size: 21; color: floeTheme.textPrimary }
                                                Text {
                                                    width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                                                    text: toolButton.text; textFormat: Text.PlainText
                                                    color: floeTheme.textSecondary; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                                                }
                                            }
                                        }
                                        onClicked: {
                                            const tool = modelData.label
                                            if (tool === "Settings") {
                                                root.settingsOpen = !root.settingsOpen
                                                // From the keyboard, focus stays here (Enter again closes them): this button stays in
                                                // view, with as much of the settings below it as fits.
                                                const keyboard = toolButton.activeFocus && toolButton.focusReason !== Qt.MouseFocusReason
                                                if (root.settingsOpen) Qt.callLater(function() {
                                                    root.reveal(menuSwitch)
                                                    if (keyboard) root.reveal(toolButton)
                                                })
                                            } else if (tool === "Search") root.openSearch()
                                            else if (tool === "Apps") root.openApps()
                                            else { root.deskOpen = false; root.launchApp(["nautilus"], "org.gnome.Nautilus") }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    SectionLabel { visible: root.activities.length > 0; topPadding: 28; bottomPadding: 12; text: "ACTIVITIES" }
                    Flow {
                        visible: root.activities.length > 0
                        width: parent.width; spacing: 8
                        Repeater {
                            model: deskWindow.visible ? root.activities : []  // hidden, it rebuilds nothing
                            Rectangle {
                                id: activityCard
                                required property var modelData
                                property bool determinate: modelData.progress >= 0
                                width: Math.min(parent.width, 300); height: activityColumn.implicitHeight + 24; radius: 14
                                color: floeTheme.surface; border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.45)
                                Column {
                                    id: activityColumn
                                    x: 14; y: 12; width: parent.width - 28; spacing: 4
                                    Row {
                                        width: parent.width; spacing: 8
                                        Text {
                                            width: parent.width - percent.width - 8; elide: Text.ElideRight; textFormat: Text.PlainText
                                            text: activityCard.modelData.title; color: floeTheme.textPrimary
                                            font.pixelSize: 14; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                                        }
                                        Text {
                                            id: percent
                                            text: activityCard.determinate ? Math.round(activityCard.modelData.progress * 100) + "%" : "Working"
                                            textFormat: Text.PlainText; color: floeTheme.textSecondary
                                            font.pixelSize: 13; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                                        }
                                    }
                                    Text {
                                        width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                                        text: activityCard.modelData.owner + (activityCard.modelData.detail ? "  ·  " + activityCard.modelData.detail : "")
                                        color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                                    }
                                    Item { width: 1; height: 4 }
                                    Rectangle {
                                        // Progress track. Without a known amount a short segment sweeps across it,
                                        // driven by the shared busy clock (cards are rebuilt on every update);
                                        // with motion reduced the whole track is dimly filled instead.
                                        id: progressTrack
                                        width: parent.width; height: 4; radius: 2; color: floeTheme.surfaceSelected; clip: true
                                        readonly property bool sweeping: !activityCard.determinate && root.motionQuick > 0
                                        Rectangle {
                                            height: parent.height; radius: 2
                                            color: activityCard.determinate || progressTrack.sweeping ? floeTheme.accent : Qt.alpha(floeTheme.accent, 0.45)
                                            width: activityCard.determinate ? parent.width * activityCard.modelData.progress
                                                : progressTrack.sweeping ? parent.width * 0.3 : parent.width
                                            x: progressTrack.sweeping ? -width + root.busyPhase * (parent.width + width) : 0
                                        }
                                    }
                                }
                                Accessible.role: Accessible.ProgressBar
                                Accessible.name: "Activity from " + modelData.owner + ": " + modelData.title
                                Accessible.description: determinate ? Math.round(modelData.progress * 100) + " percent" : "in progress"
                            }
                        }
                    }
                    Column {
                        visible: root.settingsOpen; width: parent.width; spacing: 12
                        SectionLabel { text: "SETTINGS"; topPadding: 12 }
                        // Appearance and accent (ADR-0024), chosen as the clock pill is: the current one has its border and "Current".
                        Text {
                            text: "Appearance"; color: floeTheme.textPrimary; font.pixelSize: 16; font.weight: Font.Medium
                            font.family: floeTheme.interfaceFont
                        }
                        Row {
                            id: appearanceChoice
                            spacing: 6
                            Repeater {
                                id: appearanceChoices
                                model: [{ light: false, label: "Dark · Polar Night" }, { light: true, label: "Light · Arctic Daylight" }]
                                FlowButton {
                                    required property var modelData
                                    required property int index
                                    implicitHeight: 44; variant: "quiet"
                                    text: modelData.label
                                    selected: appearancePreferences.lightMode === modelData.light
                                    Accessible.name: "Appearance: " + modelData.label
                                    onClicked: root.setLightMode(modelData.light)
                                    Keys.onLeftPressed: { const n = appearanceChoices.itemAt(index - 1); if (n) n.forceActiveFocus(Qt.BacktabFocusReason) }
                                    Keys.onRightPressed: { const n = appearanceChoices.itemAt(index + 1); if (n) n.forceActiveFocus(Qt.TabFocusReason) }
                                }
                            }
                        }
                        Text {
                            text: "Accent colour"; color: floeTheme.textPrimary; font.pixelSize: 16; font.weight: Font.Medium
                            font.family: floeTheme.interfaceFont; topPadding: 4
                        }
                        Flow {
                            id: accentChoice
                            width: parent.width; spacing: 6
                            Repeater {
                                id: accentChoices
                                model: floeTheme.accentNames
                                FlowButton {
                                    id: swatchButton
                                    required property string modelData
                                    required property int index
                                    readonly property bool current: floeTheme.accentShown === modelData
                                    width: 44; implicitHeight: 44; radius: 22; variant: "plain"
                                    selected: current
                                    Accessible.name: "Accent colour: " + floeTheme.accentSwatchLabel(modelData)
                                    onClicked: root.setAccent(modelData)
                                    Keys.onLeftPressed: { const n = accentChoices.itemAt(index - 1); if (n) n.forceActiveFocus(Qt.BacktabFocusReason) }
                                    Keys.onRightPressed: { const n = accentChoices.itemAt(index + 1); if (n) n.forceActiveFocus(Qt.TabFocusReason) }
                                    // The swatch in the current appearance; the chosen one also has a dot of the accent's own
                                    // label colour, so the choice never rests on the ring's tint alone.
                                    Rectangle {
                                        anchors.centerIn: parent; width: 28; height: 28; radius: 14
                                        color: floeTheme.accentSwatchColor(swatchButton.modelData)
                                        border.width: 1; border.color: floeTheme.border
                                        Rectangle {
                                            visible: swatchButton.current
                                            anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: floeTheme.onAccent
                                        }
                                    }
                                }
                            }
                        }
                        Text {
                            id: accentNote
                            text: floeTheme.accentSwatchLabel(floeTheme.accentShown) + ". Buttons, switches, focus rings and the selected card take it, in Floe and in apps that follow the system's accent."
                            color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        FlowSwitch {
                            id: reduceMotionSwitch
                            text: "Reduce motion"
                            checked: motionPreferences.reduceMotion
                            Accessible.name: "Reduce motion: buttons and progress change instantly"
                            onToggled: root.saveAppearance(motionPreferences, "reduceMotion", checked)
                        }
                        // The clock pill (ADR-0014): plain screens show nothing at rest unless it is on.
                        Text {
                            text: "Clock pill"; color: floeTheme.textPrimary; font.pixelSize: 16; font.weight: Font.Medium
                            font.family: floeTheme.interfaceFont; topPadding: 4
                        }
                        Row {
                            id: clockPillChoice
                            spacing: 6
                            Repeater {
                                model: [{ value: "off", label: "Off" }, { value: "main", label: "Main screen" }, { value: "all", label: "All screens" }]
                                FlowButton {
                                    required property var modelData
                                    implicitHeight: 44; variant: "quiet"
                                    text: modelData.label
                                    // The current one: its dot, border and "Current", as other choices among siblings.
                                    selected: pillPreferences.clockPill === modelData.value
                                    Accessible.name: "Clock pill: " + modelData.label
                                    onClicked: { pillPreferences.clockPill = modelData.value; pillPreferences.sync() }
                                }
                            }
                        }
                        Text {
                            text: "A small clock at the top of the screen. A click on it opens the Island, as pushing the pointer against the top edge or Super+B does. On a MacBook with a notch the clock is in the band beside the camera, so the pill is not shown there."
                            color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        FlowSwitch {
                            id: menuSwitch
                            text: "Experimental application menu"
                            checked: menuPreferences.appMenuEnabled
                            Accessible.name: text
                            Accessible.description: menuSwitchNote.text
                            onToggled: { menuPreferences.appMenuEnabled = checked; menuPreferences.sync(); root.appMenuOpen = false }
                        }
                        // What turning it on changes (coverage report, findings 6 and 9): at-spi keeps the switch
                        // for the user, Qt 5 reads it only at start, and apps of a session started before at-spi2-core
                        // was installed have accessibility switched off in their environment.
                        Text {
                            id: menuSwitchNote
                            text: "Shows an App button when the focused app has a menu Flow can read, such as Kate, Mousepad or LibreOffice. Turning it on switches accessibility on for your user, and it stays on in later sessions. Qt 5 apps that are already running need a restart, and apps started in a session from before accessibility support was installed need a new login. Turning it off switches accessibility off again, if Flow switched it on and no screen reader is using it."
                            color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        // The lock screen's PIN (ADR-0017): set after the password, kept by flow-lock-pin.
                        SectionLabel { id: lockPinHeading; text: "LOCK SCREEN"; topPadding: 12 }
                        Text {
                            id: lockPinSummaryText
                            text: root.lockPinSummary; textFormat: Text.PlainText
                            color: floeTheme.textPrimary; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 15; font.family: floeTheme.interfaceFont
                        }
                        Text {
                            text: "A PIN of 4 to 12 digits unlocks the lock screen only, never a login or an administrator’s prompt. After 5 wrong PINs in a row only your password unlocks it, until it has once."
                            textFormat: Text.PlainText
                            color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        Column {
                            id: lockPinForm
                            visible: root.lockPinStep !== ""
                            width: parent.width; spacing: 8
                            Text {
                                text: root.lockPinStep === "password" ? (root.lockPinAction === "remove" ? "To remove the PIN, first your password" : "First, your password")
                                    : root.lockPinStep === "pin" ? "The new PIN, 4 to 12 digits"
                                    : root.lockPinStep === "confirm" ? "The new PIN again"
                                    : root.lockPinAction === "remove" ? "Removing the PIN" : "Saving the PIN"
                                textFormat: Text.PlainText
                                color: floeTheme.textSecondary; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                            }
                            TextField {
                                id: lockPinField
                                width: Math.min(parent.width, 320); height: 44; maximumLength: root.lockPinStep === "password" ? 512 : 12
                                leftPadding: 10; rightPadding: 10
                                enabled: root.lockPinStep !== "saving" && !lockPinPam.active
                                echoMode: TextInput.Password
                                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                                    | (root.lockPinStep === "password" ? 0 : Qt.ImhDigitsOnly)
                                validator: root.lockPinStep === "password" ? null : lockPinDigits
                                RegularExpressionValidator { id: lockPinDigits; regularExpression: /[0-9]{0,12}/ }
                                placeholderText: root.lockPinStep === "password" ? "Password" : "PIN"
                                color: floeTheme.textPrimary; placeholderTextColor: floeTheme.textMuted
                                selectionColor: floeTheme.accent; selectedTextColor: floeTheme.onAccent
                                font.pixelSize: 14; font.family: floeTheme.interfaceFont
                                Accessible.name: root.lockPinStep === "password" ? (root.lockPinAction === "remove" ? "Your password, to remove the PIN" : "Your password, to set a PIN") : root.lockPinStep === "confirm" ? "The new PIN again" : "New PIN"
                                background: Rectangle {
                                    radius: 10; color: floeTheme.surface
                                    border.width: lockPinField.activeFocus ? 2 : 1
                                    border.color: lockPinField.activeFocus ? floeTheme.focus : floeTheme.border
                                }
                                // Nothing typed outlives its step.
                                Connections {
                                    target: root
                                    function onLockPinStepChanged() { lockPinField.clear(); if (root.lockPinStep !== "" && root.lockPinStep !== "saving") lockPinField.forceActiveFocus() }
                                }
                                onVisibleChanged: if (!visible) clear()
                                Keys.onReturnPressed: event => { if (!event.isAutoRepeat) lockPinContinue.clicked() }
                                Keys.onEnterPressed: event => { if (!event.isAutoRepeat) lockPinContinue.clicked() }
                            }
                        }
                        Text {
                            id: lockPinStatusMessage
                            visible: root.lockPinMessage !== ""
                            text: root.lockPinMessage; textFormat: Text.PlainText
                            color: root.lockPinMessageIsError ? floeTheme.danger : floeTheme.accent; width: parent.width; wrapMode: Text.Wrap
                            font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        Flow {
                            id: lockPinFoot
                            width: parent.width; spacing: 8
                            FlowButton {
                                id: lockPinSetUp
                                visible: root.lockPinStep === "" && !!root.lockPinStatus && root.lockPinStatus.service !== false
                                implicitHeight: 44
                                text: root.lockPinStatus && root.lockPinStatus.set ? "Change PIN" : "Set up PIN"
                                onClicked: root.lockPinBegin("set")
                            }
                            FlowButton {
                                id: lockPinRemove
                                visible: root.lockPinStep === "" && !!root.lockPinStatus && root.lockPinStatus.set
                                implicitHeight: 44; variant: "danger"; text: "Remove PIN"
                                enabled: !lockPinClearProcess.running
                                onClicked: root.lockPinBegin("remove")
                            }
                            FlowButton {
                                id: lockPinCancelButton
                                visible: root.lockPinStep !== "" && root.lockPinStep !== "saving"
                                implicitHeight: 44; variant: "quiet"; text: "Cancel"
                                onClicked: { root.lockPinCancel(); root.lockPinSay("", false) }
                            }
                            FlowButton {
                                id: lockPinContinue
                                visible: root.lockPinStep !== "" && root.lockPinStep !== "saving"
                                enabled: !lockPinPam.active
                                implicitHeight: 44; variant: "primary"
                                text: root.lockPinStep === "confirm" ? "Save PIN" : root.lockPinAction === "remove" ? "Remove PIN" : "Continue"
                                onClicked: root.lockPinNext(lockPinField.text)
                            }
                        }
                        SectionLabel { text: "SESSION RECOVERY"; topPadding: 12 }
                        FlowSwitch {
                            id: autoRecoverySwitch
                            text: "Automatically save and restore session"
                            checked: recoveryPreferences.sessionRecovery
                            enabled: !root.recoveryWorking && !root.spacesWorking
                            Accessible.name: text
                            onToggled: {
                                // Enabled through automatic recovery so focus stays, but a change waits for it:
                                // the run's result would otherwise undo the pause below.
                                if (recoveryProcess.running) {
                                    checked = Qt.binding(() => recoveryPreferences.sessionRecovery)
                                    root.recoveryMessage = "Wait for automatic recovery to finish"
                                    return
                                }
                                recoveryPreferences.sessionRecovery = checked; recoveryPreferences.sync()
                                root.autoRecoveryBlocked = true
                                root.autoSaveLifts = false  // until Save session
                                root.recoveryPauseReason = ""  // a reason from before the switch no longer holds
                                if (checked) { recoveryProcess.command = ["flow-recovery", "auto-pause"]; recoveryProcess.running = true }
                            }
                        }
                        Text { text: "Save your documents, then save the current window list before restarting. Recovery reopens the windows; what is in them comes back only where the app reopens it itself."; color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                        Flow {
                            width: parent.width; spacing: 8
                            FlowButton { id: saveSession; implicitHeight: 44; text: "Save session"; enabled: !root.recoveryWorking && !root.spacesWorking; onClicked: root.startSaveSession(false) }
                            FlowButton { id: restoreSession; implicitHeight: 44; variant: "quiet"; text: "Restore session"; enabled: !root.recoveryWorking && !root.spacesWorking; onClicked: { if (recoveryProcess.running) { root.recoveryMessage = "Wait for automatic recovery to finish"; return } root.recoveryMessage = "Restoring applications…"; recoveryProcess.command = ["flow-recovery", "restore"]; recoveryProcess.running = true } }
                        }
                        Text { id: recoveryPause; visible: recoveryPreferences.sessionRecovery && root.autoRecoveryBlocked && root.recoveryPauseReason !== "" && root.recoveryPauseReason !== root.recoveryMessage; text: root.recoveryPauseReason; textFormat: Text.PlainText; color: floeTheme.accent; width: parent.width; wrapMode: Text.Wrap }
                        Text { id: recoveryAside; visible: root.recoverySetAside !== ""; text: root.recoverySetAsideLeft ? root.recoverySetAsideLeft : "Automatic recovery did not reopen a saved session; it is kept as " + root.recoverySetAside + "."; textFormat: Text.PlainText; color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                        Flow {
                            width: parent.width; spacing: 8; visible: root.recoverySetAside !== ""
                            FlowButton { id: reopenAside; visible: root.recoverySetAside !== "" && root.recoverySetAsideLeft === ""; implicitHeight: 44; variant: "quiet"; text: "Reopen it"; enabled: !root.recoveryWorking && !root.spacesWorking; onClicked: root.reopenSetAside() }
                            FlowButton { id: dismissAside; visible: root.recoverySetAside !== ""; implicitHeight: 44; variant: "quiet"; text: "Dismiss"; enabled: !root.recoveryWorking && !root.spacesWorking; onClicked: root.dismissSetAside() }
                        }
                        Text { id: recoveryLoginNotesText; visible: root.recoveryLoginNotes !== ""; text: "At login: " + root.recoveryLoginNotes + "."; textFormat: Text.PlainText; color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                        Text { id: recoveryStatus; visible: root.recoveryMessage !== ""; text: root.recoveryMessage; textFormat: Text.PlainText; color: floeTheme.accent; width: parent.width; wrapMode: Text.Wrap }
                        // Displays & Docks (spec §10.2): what each display is and what drives it, and DisplayLink's driver with
                        // a fix in plain words when a dock does not work. Status only: resolution, scale and arrangement are
                        // phase 2 (spec §10.1).
                        SectionLabel { id: displaysHeading; text: "DISPLAYS & DOCKS"; topPadding: 12 }
                        Repeater {
                            model: deskWindow.visible ? root.displaysOutputs : []  // hidden, it rebuilds nothing
                            Column {
                                required property var modelData
                                objectName: "displayRow"
                                width: parent.width; spacing: 2
                                Accessible.role: Accessible.StaticText
                                Accessible.name: displayTitle.text + ", " + displayInfo.text
                                Text {
                                    id: displayTitle
                                    width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                                    text: root.displayFlowName(modelData) + "  ·  " + ([modelData.make, modelData.model].filter(p => p && p !== "Unknown").join(" ") || "Unknown display")
                                    color: modelData.enabled ? floeTheme.textPrimary : floeTheme.textMuted
                                    font.pixelSize: 14; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                                }
                                Text {
                                    id: displayInfo
                                    width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText
                                    text: root.displayDetail(modelData) + (modelData.enabled || root.displayFlowName(modelData) === "Off" ? "" : "  ·  off")
                                    color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                                }
                            }
                        }
                        Text {
                            visible: !!root.displaysStatus && root.displaysStatus.niri_error !== ""
                            text: root.displaysStatus ? root.displaysStatus.niri_error : ""; textFormat: Text.PlainText
                            color: floeTheme.danger; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        Text {
                            text: "DisplayLink"; color: floeTheme.textPrimary; font.pixelSize: 16; font.weight: Font.Medium
                            font.family: floeTheme.interfaceFont; topPadding: 4
                        }
                        Column {
                            id: displayLinkFacts
                            width: Math.min(parent.width, 560)
                            readonly property var dl: root.displayLink
                            PanelValue {
                                width: parent.width; text: "Flow's DisplayLink switch"
                                value: !displayLinkFacts.dl ? "…" : displayLinkFacts.dl.switch === true ? "On" : displayLinkFacts.dl.switch === false ? "Off" : "Unknown"
                            }
                            PanelValue {
                                width: parent.width; text: "Driver"
                                value: !displayLinkFacts.dl ? "…" : !displayLinkFacts.dl.service.known ? "Unknown" : displayLinkFacts.dl.service.installed ? "Installed" : "Not installed"
                            }
                            PanelValue {
                                width: parent.width; text: "EVDI kernel module"
                                value: !displayLinkFacts.dl ? "…" : displayLinkFacts.dl.evdi.loaded
                                    ? "EVDI loaded" + (displayLinkFacts.dl.evdi.version ? " · " + displayLinkFacts.dl.evdi.version : "") : "Not loaded"
                            }
                            PanelValue {
                                width: parent.width; text: "EVDI cards"
                                value: !displayLinkFacts.dl ? "…" : displayLinkFacts.dl.cards.length ? displayLinkFacts.dl.cards.join(", ") : "None"
                            }
                            PanelValue {
                                width: parent.width; text: "Service"
                                value: !displayLinkFacts.dl ? "…" : !displayLinkFacts.dl.service.installed ? "Not installed"
                                    : displayLinkFacts.dl.service.active ? "Running" : displayLinkFacts.dl.docks.length ? "Not running" : "Starts when a dock is plugged in"
                            }
                            PanelValue {
                                width: parent.width; text: "Docks"
                                value: !displayLinkFacts.dl ? "…" : displayLinkFacts.dl.docks.length === 0 ? "None detected"
                                    : displayLinkFacts.dl.docks.map(d => (d.product || "DisplayLink device " + d.product_id) + (d.speed ? " (" + d.speed + ")" : "")).join(", ")
                            }
                        }
                        // What to do, for the problem the reader found. The commands can be selected and copied.
                        Column {
                            id: displaysFix
                            visible: root.displaysProblemText !== ""
                            width: parent.width; spacing: 6
                            Text {
                                id: displaysProblem
                                width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: root.displaysProblemText
                                color: floeTheme.warning; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
                            }
                            Repeater {
                                model: root.displaysFixSteps
                                TextEdit {
                                    required property var modelData
                                    width: parent.width; readOnly: true; selectByMouse: true; activeFocusOnTab: !!modelData.command
                                    onActiveFocusChanged: if (activeFocus) root.reveal(this)
                                    wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; text: modelData.text
                                    leftPadding: modelData.command ? 12 : 0
                                    color: modelData.command ? floeTheme.textPrimary : floeTheme.textSecondary
                                    selectionColor: Qt.alpha(floeTheme.accent, 0.35); selectedTextColor: floeTheme.textPrimary
                                    font.pixelSize: modelData.command ? 13 : 14
                                    font.family: modelData.command ? floeTheme.technicalFont : floeTheme.interfaceFont
                                }
                            }
                        }
                        Text {
                            visible: root.displaysError !== ""; text: root.displaysError; textFormat: Text.PlainText
                            color: floeTheme.danger; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        Text {
                            text: "Flow promises DisplayLink only on docks tested by name. Resolution, scale and arrangement are set in Niri's configuration for now."
                            color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                        }
                        FlowButton {
                            id: displaysRefresh
                            implicitHeight: 44; variant: "quiet"; text: "Refresh"
                            Accessible.name: "Refresh displays and docks"
                            onClicked: root.readDisplays()
                        }
                    }
                    Item {
                        // The prototype's foot: what is on this display, and the ways on from here, with Niri's
                        // list of keys among them. On a narrow screen the summary takes a line of its own.
                        id: deskFoot
                        readonly property bool stacked: width < 560
                        width: parent.width; height: 32 + (stacked ? 24 : 0) + 44
                        Text {
                            anchors.left: parent.left
                            y: deskFoot.stacked ? 32 : deskFoot.height - 44
                            width: deskFoot.stacked ? parent.width : parent.width - deskWays.width - 12
                            height: deskFoot.stacked ? 24 : 44; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                            textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                            font.features: { "tnum": 1 }
                            text: {
                                const spaces = root.displaySpaces.length, groups = root.displaySpaces.filter(space => !!space.group_id).length
                                return spaces + (spaces === 1 ? " space" : " spaces") + "  ·  " + root.pins.length + " pinned"
                                    + (groups ? "  ·  " + groups + (groups === 1 ? " Group" : " Groups") : "")
                            }
                        }
                        Row {
                            id: deskWays
                            x: deskFoot.stacked ? -8 : parent.width - width; anchors.bottom: parent.bottom
                            spacing: 2
                            Repeater {
                                model: ["Overview", "Spaces", "Shortcuts", "Return to work"]
                                FlowButton {
                                    id: deskWay
                                    required property string modelData
                                    variant: "plain"; implicitHeight: 44
                                    leftPadding: deskFoot.stacked ? 8 : 12; rightPadding: deskFoot.stacked ? 8 : 12
                                    text: modelData
                                    contentItem: Text {
                                        text: (deskWay.modelData === "Shortcuts" ? "?  " : "") + deskWay.text
                                            + (deskWay.modelData === "Return to work" && !deskFoot.stacked ? "  ↓" : ""); textFormat: Text.PlainText
                                        color: deskWay.hovered || deskWay.activeFocus ? floeTheme.textPrimary : floeTheme.textMuted
                                        font.pixelSize: 12; font.family: floeTheme.interfaceFont
                                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                    }
                                    Accessible.name: modelData === "Shortcuts" ? "Show keyboard shortcuts" : modelData
                                    onClicked: {
                                        if (modelData === "Overview") root.openSpacesOverview()
                                        else if (modelData === "Spaces") root.toggleSwitcher()
                                        else if (modelData === "Shortcuts") root.toggleShortcuts()   // over Desk, as Search is
                                        else root.deskOpen = false
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    PanelWindow {
        // The home indicator (the prototype's, after iOS): a short line. Tap it, or drag it up, for
        // Overview; again for Desk. Only the bottom 126 × 24 takes input, so it covers little of the app
        // beneath (Flow's columns reach the screen's edge).
        id: homeIndicator
        screen: root.workScreen
        // Desk and Overview carry their own (a surface opened later stacks above this one).
        // Only with a touch device (ADR-0014): without one, Super+O and the Island reach Overview.
        visible: root.touchPresent && !root.workCovered && !root.switcherOpen && !root.appMenuOpen && !root.searchOpen
        anchors.bottom: true
        implicitWidth: 126; implicitHeight: 24
        color: "transparent"; exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        HomeIndicator { id: workHome; anchors.fill: parent }
    }
    PanelWindow {
        // Work indicator: the space's place in this display's Flow (and a Group's focused app), for a moment while
        // moving between spaces (ADR-0014). It takes no clicks, so it shows no buttons: the opened Island has the
        // position and its arrows, a Group's apps and a Layer's actions.
        id: workIndicatorWindow
        screen: root.workScreen
        visible: !root.workCovered && !root.switcherOpen && !root.appMenuOpen && !root.searchOpen && !root.overviewOpen
            && !!root.activeSpace && !root.activeLayer && root.spacesMoving
        mask: Region {}
        anchors { bottom: true; right: true }
        margins { bottom: 8; right: 12 }
        implicitWidth: workIndicator.implicitWidth + 32; implicitHeight: 36
        color: "transparent"; exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        CapsuleBar {
            anchors.fill: parent
            Row {
                id: workIndicator
                anchors.centerIn: parent; spacing: 10
                Text {
                    // A Group's focused app, on screens of 800 px and wider.
                    readonly property var member: root.activeSpace && root.activeSpace.group_id
                        ? root.activeSpace.members.find(m => m.active) || null : null
                    visible: !!member && !!workIndicatorWindow.screen && workIndicatorWindow.screen.width >= 800
                    anchors.verticalCenter: parent.verticalCenter
                    text: member ? (member.app_name || member.label).slice(0, 24) : ""
                    textFormat: Text.PlainText; color: floeTheme.textSecondary; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: (root.activeSpaceIndex < 9 ? "0" : "") + (root.activeSpaceIndex + 1) + "  /  " + (root.displaySpaces.length < 10 ? "0" : "") + root.displaySpaces.length
                    textFormat: Text.PlainText; color: floeTheme.textPrimary; font.pixelSize: 13; font.letterSpacing: 0.5
                    font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                    Accessible.name: "Space " + (root.activeSpaceIndex + 1) + " of " + root.displaySpaces.length
                }
            }
        }
    }
    FloeSurface {
        // Flow's Overview: this display's spaces in one row, the selected one centred, each with its last
        // snapshot (openSpacesOverview). Left/Right or the wheel choose, Enter or a click returns to it,
        // Up or the home indicator goes on to Desk, Escape returns to work unchanged.
        id: spacesOverview
        surfaceName: "overview"
        open: root.spacesOverviewOpen
        // Its own arrows: Left and Right choose, Up goes on to Desk. Its sink is in its own key scope, so they reach it.
        arrows: false
        entry: overviewKeys
        visible: root.spacesOverviewOpen || root.overviewHeld
        anchors { top: true; bottom: true; left: true; right: true }
        color: floeTheme.canvas
        readonly property real edge: Math.max(20, Math.min(52, width * 0.03))
        readonly property real cardWidth: Math.max(220, Math.min(480, width * 0.3))
        // A snapshot without the shell's bands: the Island's 44 px tab (and the app-menu trigger on its row)
        // above, and the home indicator below (44).
        readonly property real bandTop: 44
        readonly property real bandBottom: 44
        readonly property real cardHeight: cardWidth * Math.max(0.3, (height - bandTop - bandBottom) / Math.max(1, width))
        // Overview opens with its own keys (the arrows, Enter on the selected card), not a control's (entry).
        onVisibleChanged: {
            if (!visible) { root.overviewDrawn = false; return }
            overviewRow.positionViewAtIndex(root.overviewIndex, ListView.Center)
        }
        FocusScope {
            id: overviewFocus
            anchors.fill: parent; focus: true
            KeySink { id: overviewKeys }
            // For open_took: the first frame shown with every card, each card on screen with its snapshot.
            Connections {
                target: overviewFocus.Window.window
                function onFrameSwapped() {
                    if (spacesOverview.visible && !root.overviewDrawn) root.overviewDrawn = true
                    if (!root.openStarted.overview || !spacesOverview.visible || overviewRow.count !== root.displaySpaces.length) return
                    for (let i = 0; i < overviewRow.count; i++) {
                        const card = overviewRow.itemAtIndex(i)
                        if (card && !card.pictured) return
                    }
                    root.openEnds("overview")
                }
            }
            Keys.onLeftPressed: root.moveOverview(-1)
            Keys.onRightPressed: root.moveOverview(1)
            Keys.onUpPressed: root.revealDeskFromOverview()
            Keys.onReturnPressed: root.chooseOverviewSpace(root.overviewIndex)
            Keys.onEnterPressed: root.chooseOverviewSpace(root.overviewIndex)
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Home) { root.selectOverview(0); event.accepted = true }
                else if (event.key === Qt.Key_End) { root.selectOverview(root.displaySpaces.length - 1); event.accepted = true }
            }
            SystemIsland {
                id: overviewIsland
                room: parent.width; z: 3
                anchors { top: parent.top; horizontalCenter: parent.horizontalCenter }
            }
            Column {
                x: spacesOverview.edge; y: 72; spacing: 12
                Row {
                    spacing: 11
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4; color: floeTheme.accent }
                    SectionLabel {
                        text: "YOUR WORK  /  " + (root.displayName ? root.displayName.toUpperCase() + " DISPLAY" : "THIS DISPLAY")
                        color: floeTheme.textSecondary; font.letterSpacing: 2
                    }
                }
                Text {
                    text: "Overview<font color='" + floeTheme.accent + "'>.</font>"
                    textFormat: Text.RichText; color: floeTheme.textPrimary
                    font.pixelSize: spacesOverview.width >= 720 ? 52 : 32; font.weight: Font.DemiBold
                    font.letterSpacing: -(spacesOverview.width >= 720 ? 52 : 32) * 0.05; font.family: floeTheme.interfaceFont
                }
                Text {
                    text: root.displaySpaces.length ? "Every space in its place. Select one to return." : "No open spaces yet. Open an app from Desk or search."
                    textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                }
            }
            ListView {
                id: overviewRow
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; verticalCenterOffset: 24 }
                height: spacesOverview.cardHeight + 52
                orientation: ListView.Horizontal
                spacing: 32
                // Hidden, it rebuilds nothing; the cards are built while Overview takes its snapshot.
                model: spacesOverview.visible || root.overviewPending ? root.displaySpaces : []
                // Assigning a new model resets currentIndex to 0, so it is set from the selection, which is
                // a space id (root.overviewIndex), whenever either changes; only a drag writes it back.
                function follow() { if (currentIndex !== root.overviewIndex) currentIndex = root.overviewIndex }
                Connections { target: root; function onOverviewIndexChanged() { overviewRow.follow() } }
                onCountChanged: { follow(); if (count) positionViewAtIndex(currentIndex, ListView.Center) }
                onModelChanged: Qt.callLater(follow)
                onCurrentIndexChanged: if (moving && currentIndex >= 0) root.selectOverview(currentIndex)
                highlightRangeMode: ListView.StrictlyEnforceRange
                preferredHighlightBegin: width / 2 - spacesOverview.cardWidth / 2
                preferredHighlightEnd: width / 2 + spacesOverview.cardWidth / 2
                highlightMoveDuration: root.motionStandard
                boundsBehavior: Flickable.StopAtBounds
                WheelHandler {
                    // One space per notch, either direction.
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    property real carry: 0
                    onWheel: event => {
                        carry += (event.angleDelta.y || event.angleDelta.x)
                        while (Math.abs(carry) >= 120) { root.moveOverview(carry > 0 ? -1 : 1); carry -= carry > 0 ? 120 : -120 }
                    }
                }
                delegate: Item {
                    id: spaceCard
                    required property var modelData
                    required property int index
                    readonly property bool selected: index === root.overviewIndex
                    readonly property string snapshot: root.snapshotUrl(modelData)
                    // Its snapshot is drawn (or it has none, or it could not be read).
                    readonly property bool pictured: !snapshot || snapshotImage.status === Image.Ready || snapshotImage.status === Image.Error
                    readonly property var pin: root.pinOfSpace(modelData)
                    width: spacesOverview.cardWidth; height: overviewRow.height
                    Rectangle {
                        // The selection: a plate in the accent's tint behind the card and its title, 8 px all round
                        // (ADR-0025 rule 6). A ring in the focus colour would read as keyboard focus.
                        visible: spaceCard.selected
                        x: -8; y: -8; width: parent.width + 16; height: parent.height + 16; radius: card.radius + 8
                        color: Qt.alpha(floeTheme.accent, root.selectedTint)
                    }
                    Rectangle {
                        id: card
                        width: parent.width; height: spacesOverview.cardHeight; radius: 14
                        color: floeTheme.surfaceRaised; clip: true
                        border.width: 1; border.color: spaceCard.selected ? floeTheme.borderStrong : Qt.alpha(floeTheme.border, 0.6)
                        Item {
                            // The snapshot, below the Island's band and above the home indicator's, covering the
                            // card and centred in it, in the picture's own proportions (a space can have been
                            // snapshot on another display).
                            id: snapshotFrame
                            anchors.fill: parent; anchors.margins: 1; clip: true
                            visible: !!spaceCard.snapshot
                            readonly property real shotWidth: spacesOverview.width
                            readonly property real shotHeight: snapshotImage.implicitWidth > 0
                                ? shotWidth * snapshotImage.implicitHeight / snapshotImage.implicitWidth : spacesOverview.height
                            readonly property real shown: Math.max(1, shotHeight - spacesOverview.bandTop - spacesOverview.bandBottom)
                            readonly property real zoom: Math.max(width / Math.max(1, shotWidth), height / shown)
                            Image {
                                id: snapshotImage
                                width: snapshotFrame.shotWidth * snapshotFrame.zoom; height: snapshotFrame.shotHeight * snapshotFrame.zoom
                                x: (snapshotFrame.width - width) / 2
                                y: snapshotFrame.height / 2 - (spacesOverview.bandTop + snapshotFrame.shown / 2) * snapshotFrame.zoom
                                source: spaceCard.snapshot
                                // The snapshot has the display's resolution (snapshotActiveSpace); decoded at the
                                // card's width (Qt adds the display's scale), which JPEG does while decoding.
                                sourceSize.width: Math.ceil(card.width)
                                // Each new snapshot is a new URL (its version), so caching never shows a stale one.
                                fillMode: Image.Stretch; smooth: true; asynchronous: true
                            }
                        }
                        Column {
                            // Before its first snapshot a space shows its app and title.
                            visible: !spaceCard.snapshot
                            anchors.centerIn: parent; width: parent.width - 48; spacing: 6
                            Text {
                                width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                                text: spaceCard.modelData.members.map(m => m.app_name || m.app_id).join("  +  ")
                                textFormat: Text.PlainText; color: floeTheme.textPrimary
                                font.pixelSize: 18; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                            }
                            Text {
                                width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                                text: spaceCard.modelData.label; textFormat: Text.PlainText
                                color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                            }
                        }
                        MouseArea {
                            anchors.fill: parent; hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: spaceCard.selected ? root.chooseOverviewSpace(spaceCard.index) : root.selectOverview(spaceCard.index)
                            onDoubleClicked: root.chooseOverviewSpace(spaceCard.index)
                        }
                        UnreadDot { x: card.width - width - 10; y: 10; count: root.unreadCount(spaceCard.modelData.members.map(m => m.id)) }
                        Accessible.role: Accessible.Button
                        Accessible.name: "Return to " + spaceCard.modelData.label + root.unreadPhrase(spaceCard.modelData.members)
                        Accessible.description: spaceCard.selected ? "Current" : ""
                    }
                    Row {
                        // The caption: its pin number (or a dot), its name, what it is.
                        anchors { top: card.bottom; topMargin: 14; left: parent.left; right: parent.right }
                        spacing: 10
                        Rectangle {
                            width: Math.max(26, number.implicitWidth + 12); height: 22; radius: 6
                            color: "transparent"; border.width: 1; border.color: Qt.alpha(floeTheme.accent, 0.5)
                            Text {
                                id: number; anchors.centerIn: parent; textFormat: Text.PlainText
                                text: spaceCard.pin ? ((root.pins.indexOf(spaceCard.pin) < 9 ? "0" : "") + (root.pins.indexOf(spaceCard.pin) + 1)) : "·"
                                color: floeTheme.accent; font.pixelSize: 11; font.weight: Font.DemiBold
                                font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                            }
                        }
                        Text {
                            width: parent.width - 36 - 10 - kind.implicitWidth - 10; elide: Text.ElideRight
                            anchors.verticalCenter: parent.verticalCenter
                            text: spaceCard.modelData.group_id || spaceCard.modelData.members.length === 1 ? spaceCard.modelData.label
                                : spaceCard.modelData.members.map(m => m.app_name || m.label).join(" + ")
                            textFormat: Text.PlainText; color: floeTheme.textPrimary
                            font.pixelSize: 14; font.weight: spaceCard.selected ? Font.DemiBold : Font.Medium; font.family: floeTheme.interfaceFont
                        }
                        SectionLabel {
                            id: kind; anchors.verticalCenter: parent.verticalCenter
                            text: spaceCard.pin ? "PINNED" : spaceCard.modelData.group_id ? "GROUP" : "SPACE"
                        }
                    }
                }
            }
            FlowButton {
                // The rails: half pills at the screen's edges, as in the prototype.
                id: railPrevious
                anchors { left: parent.left; leftMargin: -14; verticalCenter: overviewRow.verticalCenter; verticalCenterOffset: -26 }
                width: 58; implicitHeight: 64; radius: 14; glyph: "left"; text: "‹"; leftPadding: 18
                // For a pointer or a finger. Half off the screen, they could not show a whole focus ring, and the
                // keyboard has the arrow keys and the tools' ← →; screen readers have those tools too.
                focusPolicy: Qt.NoFocus
                Accessible.ignored: true
                enabled: root.overviewIndex > 0
                Accessible.name: "Previous space"
                onClicked: root.moveOverview(-1)
            }
            FlowButton {
                id: railNext
                anchors { right: parent.right; rightMargin: -14; verticalCenter: overviewRow.verticalCenter; verticalCenterOffset: -26 }
                width: 58; implicitHeight: 64; radius: 14; glyph: "right"; text: "›"; rightPadding: 18
                focusPolicy: Qt.NoFocus
                Accessible.ignored: true
                enabled: root.overviewIndex < root.displaySpaces.length - 1
                Accessible.name: "Next space"
                onClicked: root.moveOverview(1)
            }
            Rectangle {
                // The tools: Open selected · Pin · ← → · Your desk.
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 56 }
                width: overviewTools.implicitWidth + 14; height: 58; radius: 15
                color: floeTheme.surface; border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.6)
                Row {
                    id: overviewTools
                    anchors.centerIn: parent; spacing: 4
                    FlowButton {
                        variant: "quiet"; focusPolicy: Qt.TabFocus; implicitHeight: 44; radius: 8; text: "↗  Open selected"
                        enabled: !!root.overviewSpace
                        Accessible.name: root.overviewSpace ? "Open selected: " + root.overviewSpace.label : "Open selected"
                        onClicked: root.chooseOverviewSpace(root.overviewIndex)
                    }
                    Rectangle { width: 1; height: 24; anchors.verticalCenter: parent.verticalCenter; color: Qt.alpha(floeTheme.border, 0.5) }
                    FlowButton {
                        readonly property var pin: root.pinOfSpace(root.overviewSpace)
                        variant: "quiet"; focusPolicy: Qt.TabFocus; implicitHeight: 44; radius: 8
                        // Pinning acts on the focused space, so it is offered for that one; any pin can be removed.
                        text: pin ? "Unpin" : "Pin space"
                        visible: !!root.overviewSpace && (!!pin || root.overviewSpace.active)
                        Accessible.name: (pin ? "Unpin " : "Pin space: ") + (root.overviewSpace ? root.overviewSpace.label : "")
                        onClicked: pin ? root.spaceAction("unpin", pin.id) : root.spaceAction(root.overviewSpace.group_id ? "pin-group" : "pin", root.overviewSpace.group_id || undefined)
                    }
                    FlowButton { variant: "quiet"; focusPolicy: Qt.TabFocus; implicitHeight: 44; width: 44; radius: 8; glyph: "left"; text: "←"; Accessible.name: "Previous space"; enabled: root.overviewIndex > 0; onClicked: root.moveOverview(-1) }
                    FlowButton { variant: "quiet"; focusPolicy: Qt.TabFocus; implicitHeight: 44; width: 44; radius: 8; glyph: "right"; text: "→"; Accessible.name: "Next space"; enabled: root.overviewIndex < root.displaySpaces.length - 1; onClicked: root.moveOverview(1) }
                    Rectangle { width: 1; height: 24; anchors.verticalCenter: parent.verticalCenter; color: Qt.alpha(floeTheme.border, 0.5) }
                    FlowButton { variant: "primary"; focusPolicy: Qt.TabFocus; implicitHeight: 44; radius: 8; text: "↓  Your desk"; onClicked: root.revealDeskFromOverview() }
                }
            }
            FlowButton {
                id: overviewShortcuts
                anchors { right: parent.right; bottom: parent.bottom; rightMargin: spacesOverview.edge; bottomMargin: 62 }
                variant: "quiet"; focusPolicy: Qt.TabFocus; implicitHeight: 44; radius: 22; text: "?  Shortcuts"
                Accessible.name: "Show keyboard shortcuts"
                onClicked: root.toggleShortcuts()   // closes Overview
            }
            Text {
                visible: spacesOverview.width >= 720
                anchors { left: parent.left; bottom: parent.bottom; leftMargin: spacesOverview.edge; bottomMargin: 22 }
                text: "↑  Again to reveal your desk  ·  ← →  choose  ·  Enter  return  ·  Esc  close"
                textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
            }
            HomeIndicator {
                id: overviewHome
                visible: root.touchPresent
                z: 2; width: 160; height: 44
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
            }
        }
    }
    FloeSurface {
        // Flow's search, as in the prototype: a shade over everything and one palette. Typing filters,
        // Up/Down choose, Enter opens, Escape or a click outside the palette closes (ADR-0025).
        id: searchPanel
        surfaceName: "search"
        open: root.searchOpen
        entry: searchField
        arrows: false
        visible: root.searchOpen
        screen: root.panelScreen
        anchors { top: true; bottom: true; left: true; right: true }
        // Only the palette takes input: a click on the shade goes to what is under it, the catcher (or the Desk
        // or Island it was opened from), which closes Search.
        mask: Region { item: palette }
        Item {
        anchors.fill: parent
        Rectangle {
            id: searchShade
            anchors.fill: parent; color: Qt.alpha(floeTheme.canvas, 0.72)
        }
        Rectangle {
            id: palette
            x: (parent.width - width) / 2; y: Math.max(64, Math.min(190, parent.height * 0.17))
            width: Math.min(620, parent.width - 28)
            // The results area; with no rows it keeps room for its message, which never meets the footer.
            readonly property real resultsHeight: root.searchMatches.length ? Math.min(searchView.contentHeight + 20, 7 * 58 + 20) : 76
            height: searchHeader.height + 1 + resultsHeight + 1 + searchFooter.height
            radius: 18; color: floeTheme.surface; border.width: 1; border.color: floeTheme.border
            clip: true
            Item {
                id: searchHeader
                width: parent.width; height: 64
                FlowIcon { x: 20; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 20; color: floeTheme.accent }
                TextField {
                    id: searchField
                    x: 54; width: parent.width - 54 - 56; anchors.verticalCenter: parent.verticalCenter; height: 44
                    text: root.searchQuery; onTextEdited: root.searchQuery = text
                    placeholderText: root.searchAppsOnly ? "Search apps…" : "Search apps, spaces, windows and files…"
                    placeholderTextColor: floeTheme.textMuted; color: floeTheme.textPrimary
                    selectionColor: floeTheme.accent; selectedTextColor: floeTheme.onAccent
                    font.pixelSize: 18; font.family: floeTheme.interfaceFont
                    // No box at rest: the palette is the field. Focus draws the 2 px ring at its edge, as the
                    // Group name field does, since a blinking caret alone is easy to lose.
                    background: Rectangle {
                        radius: 10; color: "transparent"
                        border.width: searchField.activeFocus ? 2 : 0; border.color: floeTheme.focus
                    }
                    Accessible.name: root.searchAppsOnly ? "Search apps" : "Search apps, spaces, windows and files"
                    Keys.onDownPressed: root.searchIndex = Math.max(0, Math.min(root.searchMatches.length - 1, root.searchIndex + 1))
                    Keys.onUpPressed: root.searchIndex = Math.max(0, root.searchIndex - 1)
                    // A held key repeats: only its first press chooses.
                    // Shift+Enter opens a new window of an app that has one open; Enter goes to that window.
                    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.runSearchResult(root.searchMatches[root.searchIndex], (event.modifiers & Qt.ShiftModifier) !== 0) }
                    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) root.runSearchResult(root.searchMatches[root.searchIndex], (event.modifiers & Qt.ShiftModifier) !== 0) }
                }
                FlowButton {
                    anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    width: 44; implicitHeight: 44; radius: 10; variant: "plain"; glyph: "close"; text: "×"
                    Accessible.name: "Close search"
                    onClicked: root.closeSearch()
                }
            }
            Rectangle { anchors.top: searchHeader.bottom; width: parent.width; height: 1; color: Qt.alpha(floeTheme.border, 0.5) }
            ListView {
                id: searchView
                anchors { top: searchHeader.bottom; topMargin: 11; left: parent.left; right: parent.right; margins: 10 }
                height: Math.min(contentHeight, 7 * 58)
                clip: true; boundsBehavior: Flickable.StopAtBounds
                model: root.searchMatches
                currentIndex: root.searchIndex
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Rectangle {
                    id: resultRow
                    required property var modelData
                    required property int index
                    readonly property bool chosen: index === root.searchIndex && !root.searchChoiceWaits
                    readonly property bool armed: !!modelData.confirm && root.searchArmed === modelData.value
                    // Drawn as under the pointer: tinted without being the chosen row (pointer_target).
                    readonly property bool tinted: !chosen && Qt.colorEqual(color, floeTheme.surfaceSelected)
                    width: searchView.width; height: 58; radius: 10
                    color: chosen || rowArea.containsMouse ? floeTheme.surfaceSelected : "transparent"
                    // The chosen row also gets the focus colour's edge, never tint alone.
                    border.width: chosen ? 2 : 0; border.color: floeTheme.focus
                    Rectangle {
                        id: resultIcon
                        x: 13; anchors.verticalCenter: parent.verticalCenter; width: 32; height: 32; radius: 9
                        color: floeTheme.surfaceSelected
                        Image {
                            id: appIcon
                            anchors.centerIn: parent; width: 22; height: 22; sourceSize: Qt.size(44, 44)
                            visible: status === Image.Ready
                            source: resultRow.modelData.icon ? Quickshell.iconPath(resultRow.modelData.icon, true) : ""
                        }
                        FlowIcon {
                            visible: !appIcon.visible; anchors.centerIn: parent; size: 16; color: floeTheme.accent
                            name: ({ "pin": "pin", "window": "window", "file": "file", "settings": "sliders", "layer": "layer", "app": "app",
                                     "action": "grid", "command": "power" })[resultRow.modelData.kind] || "search"
                        }
                    }
                    Column {
                        anchors { left: resultIcon.right; leftMargin: 13; right: jump.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        spacing: 3
                        Text {
                            width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                            text: resultRow.modelData.title; color: floeTheme.textPrimary
                            font.pixelSize: 14; font.weight: resultRow.chosen ? Font.DemiBold : Font.Medium; font.family: floeTheme.interfaceFont
                        }
                        Text {
                            width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                            text: resultRow.armed ? "Press Enter or click again to " + resultRow.modelData.title.toLowerCase()
                                : resultRow.modelData.detail
                            color: resultRow.armed ? floeTheme.textPrimary : floeTheme.textMuted
                            font.pixelSize: 12; font.family: floeTheme.interfaceFont
                        }
                    }
                    Text {
                        id: jump
                        anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                        text: "↗"; textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 14
                    }
                    MouseArea {
                        id: rowArea
                        anchors.fill: parent; hoverEnabled: true
                        onClicked: mouse => root.runSearchResult(resultRow.modelData, (mouse.modifiers & Qt.ShiftModifier) !== 0)
                    }
                    Accessible.role: Accessible.Button
                    Accessible.name: resultRow.modelData.title + ", " + (resultRow.armed
                        ? "press Enter or click again to " + resultRow.modelData.title.toLowerCase() : resultRow.modelData.detail)
                    Accessible.description: chosen ? "Current" : ""
                }
            }
            Text {
                id: searchEmpty
                visible: root.searchMatches.length === 0
                anchors { top: searchHeader.bottom; topMargin: 1; left: parent.left; right: parent.right; margins: 20 }
                height: palette.resultsHeight
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                text: root.searchListing || root.searchWalk ? "Looking…"
                    : root.searchFailed ? "Search couldn’t list anything. Close it and try again."
                    : root.searchQuery.trim() ? "Nothing matches “" + root.searchQuery.trim() + "”"
                    : "Nothing to show"
                textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                Accessible.role: Accessible.StaticText; Accessible.name: text
            }
            Rectangle { anchors.bottom: searchFooter.top; width: parent.width; height: 1; color: Qt.alpha(floeTheme.border, 0.5) }
            Item {
                id: searchFooter
                anchors.bottom: parent.bottom; width: parent.width; height: 44
                Text {
                    x: 20; anchors.verticalCenter: parent.verticalCenter
                    text: root.searchFooterText
                    textFormat: Text.PlainText; color: root.searchEndsSession ? floeTheme.warning : floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                }
            }
        }
        }
    }
    FloeSurface {
        // The keyboard shortcuts sheet (Super+Shift+/): a shade over everything and one card, as Search is. The filter
        // has the keys from the start; Up/Down and Page Up/Down move through the rows, Tab goes to Close and back.
        // A FloeSurface (ADR-0025): only its card takes input, so a click on the shade reaches the catcher or the Desk.
        id: shortcutsPanel
        surfaceName: "shortcuts"
        open: root.shortcutsOpen
        entry: shortcutsField
        arrows: false
        visible: root.shortcutsOpen
        screen: root.panelScreen
        anchors { top: true; bottom: true; left: true; right: true }
        mask: Region { item: shortcutsCard }
        onVisibleChanged: if (visible) shortcutsView.positionViewAtBeginning()
        Rectangle {
            anchors.fill: parent; color: Qt.alpha(floeTheme.canvas, 0.72)
        }
        Rectangle {
            id: shortcutsCard
            x: (parent.width - width) / 2; y: Math.max(24, Math.min(140, parent.height * 0.12))
            width: Math.min(680, parent.width - 28)
            // The list grows with its rows up to the room left on screen; with none it keeps room for its message.
            readonly property real chrome: shortcutsHeader.height + shortcutsFilter.height + 1 + 1 + shortcutsFooter.height
            readonly property real listHeight: root.shortcutMatches.length
                ? Math.max(52, Math.min(shortcutsView.contentHeight + 16, parent.height - y - 24 - chrome)) : 76
            height: chrome + listHeight
            radius: 18; color: floeTheme.surface; border.width: 1; border.color: floeTheme.border
            clip: true
            Item {
                id: shortcutsHeader
                width: parent.width; height: 60
                Row {
                    x: 20; anchors.verticalCenter: parent.verticalCenter; spacing: 12
                    Text {
                        text: "Keyboard shortcuts"; textFormat: Text.PlainText; color: floeTheme.textPrimary
                        font.pixelSize: 18; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                        Accessible.role: Accessible.Heading; Accessible.name: text
                    }
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: shortcutsCount.implicitWidth + 16; height: 22; radius: 11; color: floeTheme.surfaceSelected
                        Text {
                            id: shortcutsCount; anchors.centerIn: parent; textFormat: Text.PlainText
                            text: root.shortcutsQuery.trim() ? root.shortcutMatches.length + " of " + root.shortcutRows.length : root.shortcutRows.length
                            color: floeTheme.textSecondary; font.pixelSize: 12; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                        }
                        Accessible.role: Accessible.StaticText
                        Accessible.name: root.shortcutsQuery.trim() ? root.shortcutMatches.length + " of " + root.shortcutRows.length + " shortcuts match"
                            : root.shortcutRows.length + " shortcuts"
                    }
                }
                FlowButton {
                    id: closeShortcuts
                    anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    width: 44; implicitHeight: 44; radius: 10; variant: "plain"; glyph: "close"; text: "×"
                    Accessible.name: "Close keyboard shortcuts"
                    KeyNavigation.tab: shortcutsField; KeyNavigation.backtab: shortcutsField
                    onClicked: root.shortcutsOpen = false
                }
            }
            Item {
                id: shortcutsFilter
                anchors.top: shortcutsHeader.bottom; width: parent.width; height: 60
                TextField {
                    id: shortcutsField
                    x: 16; width: parent.width - 32; anchors.top: parent.top; height: 44
                    leftPadding: 42; rightPadding: 12
                    text: root.shortcutsQuery; onTextEdited: root.shortcutsQuery = text
                    placeholderText: "Filter by name or key…"
                    placeholderTextColor: floeTheme.textMuted; color: floeTheme.textPrimary
                    selectionColor: floeTheme.accent; selectedTextColor: floeTheme.onAccent
                    font.pixelSize: 15; font.family: floeTheme.interfaceFont
                    background: Rectangle {
                        radius: 10; color: floeTheme.surfaceRaised
                        border.width: shortcutsField.activeFocus ? 2 : 1
                        border.color: shortcutsField.activeFocus ? floeTheme.focus : Qt.alpha(floeTheme.border, 0.6)
                    }
                    FlowIcon { x: 14; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 18; color: floeTheme.accent }
                    Accessible.name: "Filter keyboard shortcuts"
                    KeyNavigation.tab: closeShortcuts; KeyNavigation.backtab: closeShortcuts
                    readonly property int page: Math.max(1, Math.floor(shortcutsView.height / 52) - 1)
                    function move(step) {
                        root.shortcutsIndex = Math.max(0, Math.min(root.shortcutMatches.length - 1, root.shortcutsIndex + step))
                    }
                    Keys.onDownPressed: move(1)
                    Keys.onUpPressed: move(-1)
                    Keys.onPressed: event => {
                        if (event.key === Qt.Key_PageDown) { move(page); event.accepted = true }
                        else if (event.key === Qt.Key_PageUp) { move(-page); event.accepted = true }
                    }
                }
            }
            Rectangle { anchors.top: shortcutsFilter.bottom; width: parent.width; height: 1; color: Qt.alpha(floeTheme.border, 0.5) }
            ListView {
                id: shortcutsView
                anchors { top: shortcutsFilter.bottom; topMargin: 9; left: parent.left; right: parent.right; margins: 10 }
                height: shortcutsCard.listHeight - 16
                clip: true; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                model: root.shortcutMatches
                currentIndex: root.shortcutsIndex
                // The first row of a section carries its heading, so the heading scrolls into view with it.
                onCurrentIndexChanged: if (currentIndex <= 0) positionViewAtBeginning(); else positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Item {
                    id: shortcutRow
                    required property var modelData
                    required property int index
                    readonly property bool opensSection: index === 0 || root.shortcutMatches[index - 1].section !== modelData.section
                    readonly property bool current: index === root.shortcutsIndex
                    width: shortcutsView.width - 12; height: (opensSection ? (index === 0 ? 30 : 42) : 0) + 52
                    SectionLabel {
                        visible: shortcutRow.opensSection
                        x: 14; y: shortcutRow.index === 0 ? 6 : 18
                        text: shortcutRow.modelData.section.toUpperCase()
                        Accessible.role: Accessible.Heading; Accessible.name: shortcutRow.modelData.section
                    }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: 52; radius: 10
                        color: shortcutRow.current ? floeTheme.surfaceSelected : "transparent"
                        // The current row also gets the focus colour's edge, never tint alone.
                        border.width: shortcutRow.current ? 2 : 0; border.color: floeTheme.focus
                        Column {
                            anchors { left: parent.left; leftMargin: 14; right: shortcutKeycaps.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                            spacing: 2
                            Text {
                                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: shortcutRow.modelData.title; color: floeTheme.textPrimary
                                font.pixelSize: 14; font.weight: shortcutRow.current ? Font.DemiBold : Font.Medium; font.family: floeTheme.interfaceFont
                            }
                            Text {
                                visible: text !== ""
                                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: shortcutRow.modelData.detail; color: floeTheme.textMuted
                                font.pixelSize: 12; font.family: floeTheme.interfaceFont
                            }
                        }
                        Row {
                            id: shortcutKeycaps
                            anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                            spacing: 4
                            Repeater { model: shortcutRow.modelData.mods; delegate: Keycap { required property string modelData; label: modelData } }
                            Repeater {
                                model: shortcutRow.modelData.keys
                                delegate: Row {
                                    id: keyAlternative
                                    required property string modelData
                                    required property int index
                                    spacing: 4
                                    Text {
                                        visible: keyAlternative.index > 0; anchors.verticalCenter: parent.verticalCenter
                                        text: "/"; textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 12
                                    }
                                    Keycap { label: keyAlternative.modelData }
                                }
                            }
                        }
                    }
                    MouseArea { anchors.fill: parent; onClicked: root.shortcutsIndex = shortcutRow.index }
                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.title + ", " + modelData.spoken + (modelData.detail ? ". " + modelData.detail : "")
                    Accessible.description: current ? "Current" : ""
                }
            }
            Text {
                visible: root.shortcutMatches.length === 0
                anchors { top: shortcutsFilter.bottom; topMargin: 1; left: parent.left; right: parent.right; margins: 20 }
                height: shortcutsCard.listHeight
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                text: root.shortcutRows.length === 0 ? "Floe couldn’t read its list of shortcuts."
                    : "No shortcut matches “" + root.shortcutsQuery.trim() + "”"
                textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                Accessible.role: Accessible.StaticText; Accessible.name: text
            }
            Rectangle { anchors.bottom: shortcutsFooter.top; width: parent.width; height: 1; color: Qt.alpha(floeTheme.border, 0.5) }
            Item {
                id: shortcutsFooter
                anchors.bottom: parent.bottom; width: parent.width; height: 44
                Text {
                    x: 20; anchors.verticalCenter: parent.verticalCenter
                    text: "Type to filter  ·  ↑ ↓ to move  ·  Esc to close"
                    textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                }
            }
        }
    }
    // shortcut: window titles stand in for live previews until compositor capture is available.
    // A FloeSurface (ADR-0025) with its own arrow model, whose sink is in its key scope.
    FloeSurface {
        id: switcherWindow
        surfaceName: "switcher"
        open: root.switcherOpen
        arrows: false
        entry: switcherKeys
        visible: root.switcherOpen
        anchors { bottom: true; left: true; right: true }
        implicitHeight: Math.min(screen.height - 16, Math.max(300, switcherContent.implicitHeight + 40))
        onVisibleChanged: if (visible) Qt.callLater(switcherScope.restoreFocus)
        Rectangle {
            // A bottom sheet: radius 20 on top, square where it meets the screen edge.
            anchors.fill: parent; anchors.bottomMargin: -20; radius: 20
            color: floeTheme.surface; border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.5)
        }
        FocusScope {
            id: switcherScope
            anchors.fill: parent; focus: true
            KeySink { id: switcherKeys }
            // The arrow keys move between the cards, and in a card between its apps: Left and Right along the row,
            // Down from a card to its first app, Up back to the card. Home and End go to the first and last card.
            // From anywhere else (the tools, a Layer, nothing focused) they go to the cards: the current one, or
            // the first.
            function focusCard(index: int): void {
                const card = switcherCards.itemAt(Math.max(0, Math.min(switcherCards.count - 1, index)))
                if (card) card.focusSpace(Qt.TabFocusReason)
            }
            Keys.onPressed: event => {
                if (![Qt.Key_Left, Qt.Key_Right, Qt.Key_Down, Qt.Key_Home, Qt.Key_End].includes(event.key)) return
                if ((event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier || !switcherCards.count) return
                let at = 0
                for (let i = 0; i < switcherCards.count; i++) { const card = switcherCards.itemAt(i); if (card && card.modelData.active) at = i }
                focusCard(event.key === Qt.Key_Home ? 0 : event.key === Qt.Key_End ? switcherCards.count - 1 : at)
                event.accepted = true
            }
            // Where focus goes back to after a refresh rebuilds the cards (switcherFocusKey) follows the person's
            // moves only: Tab, a click, an arrow. Focus the switcher gives itself (OtherFocusReason) or that comes
            // with the window taking the keyboard does not move it. A control in a card, an app or a Layer row gives
            // the key of what it is in (switcherKey), so focus comes back there after its own action rebuilds it
            // (Save, Pin Group, a move); a tool above the cards gives none, and a rebuild leaves it alone.
            readonly property Item focusedItem: switcherScope.Window.activeFocusItem
            onFocusedItemChanged: {
                const item = focusedItem
                if (!item || !root.switcherOpen || item === switcherScope || item === switcherKeys) return
                if (item.focusReason === Qt.OtherFocusReason || item.focusReason === Qt.ActiveWindowFocusReason) return
                let key = ""
                for (let at = item; at && at !== switcherScope; at = at.parent)
                    if (at.switcherKey !== undefined) { key = at.switcherKey; break }
                root.switcherFocusKey = key
            }
            // The Row may place a card after it has taken focus (at x 0, off screen): into view again when it does.
            function revealFocus(): void {
                const item = switcherScope.Window.activeFocusItem
                if (root.switcherOpen && item && item !== switcherScope && item !== switcherKeys) root.reveal(item)
            }
            Connections { target: windowRow; function onWidthChanged() { Qt.callLater(switcherScope.revealFocus) } }
            // On opening and after every rebuild of the cards or Layers, a turn of the event loop after the Repeater
            // has made them: the card, app or Layer the key names, else (the key "current", or what it named gone:
            // its window closed, or a stack's card renamed because another of its apps was selected) the current
            // card, else the active Layer. Not when the key is "": a tool has focus, or the row was scrolled by hand.
            function restoreFocus(): void {
                const key = root.switcherFocusKey
                if (!root.switcherOpen || key === "") return
                let currentCard = null, selectedLayer = null
                for (let i = 0; i < switcherCards.count; i++) {
                    const card = switcherCards.itemAt(i)
                    if (!card) continue
                    if (key === card.switcherKey) { card.focusSpace(Qt.OtherFocusReason); return }
                    const app = card.apps ? card.modelData.members.findIndex(m => key === "member:" + m.id) : -1
                    if (app >= 0) { card.focusApp(app, Qt.OtherFocusReason); return }
                    if (!currentCard && card.modelData.active) currentCard = card
                }
                for (let i = 0; i < switcherLayers.count; i++) {
                    const layer = switcherLayers.itemAt(i)
                    if (!layer) continue
                    if (key === layer.switcherKey) { layer.focusLayer(); return }
                    if (!selectedLayer && layer.modelData.active) selectedLayer = layer
                }
                if (currentCard) currentCard.focusSpace(Qt.OtherFocusReason)
                else if (selectedLayer) selectedLayer.focusLayer()
            }
            Flickable {
                id: switcherScroller
                // 4 px of the margin is inside the clip, so focus rings on the outer controls stay visible.
                anchors.fill: parent; anchors.margins: 16; anchors.topMargin: 20; clip: true
                leftMargin: 4; rightMargin: 4; topMargin: 4
                contentWidth: width; contentHeight: switcherContent.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            Column {
                id: switcherContent
                width: switcherScroller.width - 8; spacing: 12
                Flow {
                    width: parent.width; spacing: 12
                    Text {
                        height: 28; verticalAlignment: Text.AlignVCenter
                        text: "Spaces"; textFormat: Text.PlainText; color: floeTheme.textPrimary
                        font.pixelSize: 18; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                    }
                    Item {
                        width: spaceCountChip.width; height: 28
                        Rectangle {
                            id: spaceCountChip
                            anchors.verticalCenter: parent.verticalCenter
                            width: spaceCount.implicitWidth + 16; height: 22; radius: 11; color: floeTheme.surfaceSelected
                            Text {
                                id: spaceCount; anchors.centerIn: parent; text: root.displaySpaces.length; textFormat: Text.PlainText
                                color: floeTheme.textSecondary; font.pixelSize: 12; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                            }
                        }
                        Accessible.name: root.displaySpaces.length + " open spaces"
                    }
                    Text {
                        height: 28; verticalAlignment: Text.AlignVCenter
                        text: "Select a space or app · <span style=\"font-family:'" + floeTheme.technicalFont + "'\">Esc</span> to close"
                        textFormat: Text.RichText; color: floeTheme.textMuted; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                    }
                }
                Flow {
                    width: parent.width; spacing: 8
                    FlowButton { id: stackButton; variant: "quiet"; implicitHeight: 44; text: "Stack with next"; onClicked: root.spaceAction("stack") }
                    FlowButton { id: unstackButton; variant: "quiet"; implicitHeight: 44; text: "Separate stack"; onClicked: root.spaceAction("unstack") }
                    FlowButton { id: overviewButton; variant: "quiet"; implicitHeight: 44; text: "Live overview"; onClicked: root.showOverview() }
                    FlowButton {
                        id: makeLayerButton
                        variant: "quiet"; implicitHeight: 44; text: "Make Layer"
                        visible: !root.activeLayer
                        Accessible.name: "Make Layer: float the focused app over its neighbors"
                        enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                        onClicked: root.spaceAction("make-layer")
                    }
                    FlowButton { id: closeSwitcher; variant: "quiet"; implicitHeight: 44; text: "Close"; Accessible.name: "Close Spaces switcher"; onClicked: root.switcherOpen = false }
                    Row {
                        visible: spaceScroller.contentWidth > spaceScroller.width
                        spacing: 6
                        FlowButton {
                            id: previousSpaces
                            width: 44; implicitHeight: 44; variant: "quiet"; glyph: "left"; text: "‹"; Accessible.name: "Show earlier spaces"
                            enabled: spaceScroller.contentX > 0
                            onClicked: spaceScroller.contentX = Math.max(0, spaceScroller.contentX - spaceScroller.width * 0.8)
                        }
                        FlowButton {
                            id: nextSpaces
                            width: 44; implicitHeight: 44; variant: "quiet"; glyph: "right"; text: "›"; Accessible.name: "Show later spaces"
                            enabled: spaceScroller.contentX < spaceScroller.contentWidth - spaceScroller.width
                            onClicked: spaceScroller.contentX = Math.min(spaceScroller.contentWidth - spaceScroller.width, spaceScroller.contentX + spaceScroller.width * 0.8)
                        }
                    }
                    Row {
                        id: switcherSpacesError
                        visible: root.spacesError !== ""; width: parent.width; spacing: 8
                        Text { text: root.spacesError; textFormat: Text.PlainText; color: floeTheme.danger; wrapMode: Text.Wrap; width: parent.width - dismissSwitcherSpacesError.width - 8; height: Math.max(44, implicitHeight); verticalAlignment: Text.AlignVCenter; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                        FlowButton { id: dismissSwitcherSpacesError; width: 96; implicitHeight: 44; text: "Dismiss"; variant: "quiet"; Accessible.name: "Dismiss spaces error"; onClicked: root.spacesError = "" }
                    }
                }
                Flow {
                    visible: root.layers.length > 0
                    width: parent.width; spacing: 8
                    SectionLabel { width: 72; height: 44; verticalAlignment: Text.AlignVCenter; text: "LAYERS" }
                    Repeater {
                        id: switcherLayers
                        model: switcherWindow.visible ? root.layers : []  // hidden, it rebuilds nothing
                        onItemAdded: Qt.callLater(switcherScope.restoreFocus)
                        Flow {
                            required property var modelData
                            readonly property string switcherKey: "layer:" + modelData.id
                            function focusLayer(): void { layerButton.forceActiveFocus(Qt.OtherFocusReason) }
                            // Room for one Layer's four controls; narrower screens wrap them.
                            width: Math.min(parent.width, 540); spacing: 4
                            FlowButton {
                                id: layerButton
                                width: 180; implicitHeight: 44; selected: modelData.active
                                text: (modelData.app_name || modelData.label).slice(0, 24)
                                Accessible.name: "Focus Layer " + (modelData.app_name || modelData.label)
                                onClicked: root.spaceAction("focus-window", String(modelData.id))
                            }
                            FlowButton {
                                id: layerSpaceButton
                                variant: "quiet"; implicitHeight: 44; text: "Make space"
                                Accessible.name: "Make space: Layer " + (modelData.app_name || modelData.label) + " becomes a space of its own"
                                enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                onClicked: root.spaceAction("layer-to-space", String(modelData.id))
                            }
                            FlowButton {
                                id: layerGroupButton
                                variant: "quiet"; implicitHeight: 44; text: "Add to Group"
                                Accessible.name: "Add to Group: Layer " + (modelData.app_name || modelData.label) + " joins the Group beneath it"
                                enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                onClicked: root.spaceAction("layer-to-group", String(modelData.id))
                            }
                            FlowButton {
                                id: layerCloseButton
                                variant: "danger"; implicitHeight: 44; text: "Close"
                                Accessible.name: "Close Layer " + (modelData.app_name || modelData.label) + "; the app is asked to close"
                                enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                onClicked: root.spaceAction("close-layer", String(modelData.id))
                            }
                        }
                    }
                }
                Text { visible: root.displaySpaces.length === 0; text: "No open spaces"; color: floeTheme.textMuted; font.pixelSize: 14; font.family: floeTheme.interfaceFont }
                Flickable {
                    id: spaceScroller
                    width: parent.width; height: Math.max(180, windowRow.implicitHeight + 8); contentWidth: windowRow.width + 8; contentHeight: height
                    leftMargin: 4; topMargin: 4
                    boundsBehavior: Flickable.StopAtBounds; clip: true
                    // Scrolled by hand (a drag, the wheel): a rebuild does not pull the row back to the focused card.
                    onMovementStarted: root.switcherFocusKey = ""
                    Row {
                        id: windowRow; spacing: 12
                        Repeater {
                            id: switcherCards
                            model: switcherWindow.visible ? root.displaySpaces : []  // hidden, it rebuilds nothing
                            onItemAdded: Qt.callLater(switcherScope.restoreFocus)
                            Rectangle {
                                id: spaceCard
                                required property var modelData
                                required property int index
                                readonly property int apps: modelData.members.length > 1 ? modelData.members.length : 0
                                readonly property string switcherKey: "space:" + modelData.id
                                onXChanged: Qt.callLater(switcherScope.revealFocus)  // placed by the Row
                                function focusSpace(reason): void { spaceButton.forceActiveFocus(reason) }
                                function focusApp(i: int, reason): void {
                                    const app = memberApps.itemAt(i)
                                    if (!app) { focusSpace(reason); return }
                                    app.focusApp(reason)
                                }
                                // Moving along the row from this card: an app at the end of its card goes on to the next card,
                                // and at the end of the row stays. app: an app's index, -1 the card itself, -2 another of its
                                // controls (Rename, the move and remove buttons), from which Left and Right go to the cards
                                // beside. Only the card goes Down into its apps: the other controls are below them.
                                function arrowKeys(event, app: int): void {
                                    if ((event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier) return
                                    if (event.key === Qt.Key_Left) {
                                        if (app > 0) focusApp(app - 1, Qt.TabFocusReason)
                                        else if (index > 0) switcherScope.focusCard(index - 1)
                                    } else if (event.key === Qt.Key_Right) {
                                        if (app >= 0 && app < apps - 1) focusApp(app + 1, Qt.TabFocusReason)
                                        else if (index < switcherCards.count - 1) switcherScope.focusCard(index + 1)
                                    } else if (event.key === Qt.Key_Down) { if (app === -1 && apps) focusApp(0, Qt.TabFocusReason) }
                                    else if (event.key === Qt.Key_Up && app >= 0) focusSpace(Qt.TabFocusReason)
                                    else if (event.key === Qt.Key_Home) switcherScope.focusCard(0)
                                    else if (event.key === Qt.Key_End) switcherScope.focusCard(switcherCards.count - 1)
                                    else return
                                    event.accepted = true
                                }
                                property var groupPin: root.pins.find(p => p.kind === "group" && p.group_id === modelData.group_id) || null
                                // Its controls are read, and reached by Tab, as one block: the card, then the next.
                                readonly property bool readingGroup: true
                                // Card radius 20 with 10 px padding: the controls inside use radius 10.
                                width: cardColumn.width + 20; height: cardColumn.implicitHeight + 20; radius: 20
                                color: floeTheme.surfaceRaised
                                // The card is the boundary of its focus button, so it keeps the functional border: 1 px,
                                // borderStrong when current, with the accent's tint over the card (below). ADR-0025
                                // rule 6: selected is a fill; a 2 px border read as the focus ring.
                                border.width: 1
                                border.color: modelData.active ? floeTheme.borderStrong : floeTheme.border
                                Rectangle {
                                    visible: spaceCard.modelData.active
                                    anchors.fill: parent; radius: parent.radius
                                    color: Qt.alpha(floeTheme.accent, root.selectedTint / 2)
                                }
                                Column {
                                    id: cardColumn
                                    Keys.onPressed: event => spaceCard.arrowKeys(event, -2)
                                    x: 10; y: 10
                                    width: spaceCard.modelData.members.length > 1 ? spaceCard.modelData.members.length * 152 - 12 : 200
                                    spacing: 6
                                    FlowButton {
                                        id: spaceButton
                                        width: parent.width; height: modelData.members.length > 1 ? 52 : 84; radius: 10
                                        variant: "plain"; leftPadding: 10; rightPadding: 10
                                        text: modelData.label
                                        // The card shows "Current" in its meta line; assistive technology hears it too.
                                        Accessible.description: modelData.active ? "Current" : ""
                                        readonly property string meta: [modelData.active ? "Current" : "",
                                            modelData.group_id ? "Group" : modelData.members.length > 1 ? "Stack" : "",
                                            spaceCard.groupPin ? "Pinned" : "", modelData.members.length > 1 ? modelData.members.length + " apps" : ""]
                                            .filter(x => x).join("  ·  ")
                                        contentItem: Item {
                                            implicitHeight: spaceMeta.implicitHeight
                                            Column {
                                                id: spaceMeta
                                                anchors.verticalCenter: parent.verticalCenter; width: parent.width; spacing: 2
                                                Text {
                                                    width: parent.width; text: spaceButton.text; textFormat: Text.PlainText; elide: Text.ElideRight
                                                    color: floeTheme.textPrimary; font.pixelSize: 16; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                                                }
                                                Text {
                                                    visible: spaceButton.meta !== ""
                                                    width: parent.width; text: spaceButton.meta; textFormat: Text.PlainText; elide: Text.ElideRight
                                                    color: modelData.active ? floeTheme.accent : floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                                                }
                                            }
                                        }
                                        Accessible.name: "Switch to " + modelData.label + (spaceCard.groupPin ? ", pinned Group" : "")
                                            + root.unreadPhrase(modelData.members)
                                        onClicked: root.spaceAction("focus-window", String(modelData.id))
                                        Keys.onPressed: event => spaceCard.arrowKeys(event, -1)
                                        UnreadDot { x: spaceButton.width - width - 6; y: 6; count: root.unreadCount(spaceCard.modelData.members.map(m => m.id)) }
                                    }
                                    // 12 px between the apps' columns, three times the 4 px inside one: each app's ↑ ↓ ×
                                    // read as its own, under it.
                                    Row {
                                        id: memberRow
                                        visible: modelData.members.length > 1; spacing: 12
                                        Repeater {
                                            id: memberApps
                                            model: spaceCard.modelData.members
                                            Column {
                                                id: memberColumn
                                                required property var modelData
                                                required property int index
                                                property var space: spaceCard.modelData
                                                property bool grouped: !!space.group_id
                                                readonly property string switcherKey: "member:" + modelData.id
                                                // In a Group, Tab goes down this column (the app, then its own ↑ ↓ ×), then
                                                // on to the next app's (WCAG 2.4.3): readingGroup tells the focus-walk
                                                // smoke so. A Stack's column is its app alone, read along the card's row.
                                                readonly property bool readingGroup: grouped
                                                spacing: 2
                                                function focusApp(reason): void { memberButton.forceActiveFocus(reason) }
                                                FlowButton {
                                                    id: memberButton
                                                    width: 140; implicitHeight: 44; radius: 10; selected: memberColumn.modelData.active
                                                    text: memberColumn.modelData.label.slice(0, 14)
                                                    Accessible.name: "Focus " + memberColumn.modelData.label + " in group" + root.unreadPhrase([memberColumn.modelData])
                                                    onClicked: root.spaceAction("focus-window", String(memberColumn.modelData.id))
                                                    Keys.onPressed: event => spaceCard.arrowKeys(event, memberColumn.index)
                                                    UnreadDot { x: memberButton.width - width - 4; y: 4; count: root.unreadCount([memberColumn.modelData.id]) }
                                                }
                                                Row {
                                                    visible: memberColumn.grouped; spacing: 4
                                                    FlowButton {
                                                        id: memberLeftButton
                                                        width: 44; implicitHeight: 44; radius: 10; variant: "quiet"; glyph: memberColumn.space.group_layout === "side-by-side" ? "left" : "up"; text: memberColumn.space.group_layout === "side-by-side" ? "‹" : "↑"
                                                        enabled: memberColumn.index > 0 && !memberColumn.space.order_changed && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                                        Accessible.name: "Move " + memberColumn.modelData.label + " earlier in Group " + memberColumn.space.label
                                                        onClicked: root.spaceAction("member-left", String(memberColumn.modelData.id))
                                                    }
                                                    FlowButton {
                                                        id: memberRightButton
                                                        width: 44; implicitHeight: 44; radius: 10; variant: "quiet"; glyph: memberColumn.space.group_layout === "side-by-side" ? "right" : "down"; text: memberColumn.space.group_layout === "side-by-side" ? "›" : "↓"
                                                        enabled: memberColumn.index < memberColumn.space.members.length - 1 && !memberColumn.space.order_changed && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                                        Accessible.name: "Move " + memberColumn.modelData.label + " later in Group " + memberColumn.space.label
                                                        onClicked: root.spaceAction("member-right", String(memberColumn.modelData.id))
                                                    }
                                                    FlowButton {
                                                        id: memberRemoveButton
                                                        width: 44; implicitHeight: 44; radius: 10; variant: "danger"; glyph: "close"; text: "×"
                                                        visible: !!memberColumn.space.can_remove
                                                        enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                                        Accessible.name: "Remove " + memberColumn.modelData.label + " from Group " + memberColumn.space.label + "; the app stays open"
                                                        onClicked: root.spaceAction("remove-from-group", String(memberColumn.modelData.id))
                                                    }
                                                }
                                            }
                                        }
                                    }
                                    FlowButton {
                                        id: createGroupButton
                                        visible: spaceCard.modelData.members.length >= 2 && spaceCard.modelData.members.length <= 4 && !spaceCard.modelData.group_id
                                        width: parent.width; implicitHeight: 44; radius: 10; text: "Create Group"
                                        Accessible.name: "Create Group from " + spaceCard.modelData.label
                                        enabled: spaceCard.modelData.active && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                        onClicked: root.spaceAction("create-group")
                                    }
                                    FlowButton {
                                        id: addMemberButton
                                        visible: !!spaceCard.modelData.can_add
                                        width: parent.width; implicitHeight: 44; radius: 10; text: "Add " + (spaceCard.modelData.add_label || "next app") + " to Group"
                                        Accessible.name: "Add " + (spaceCard.modelData.add_label || "next app") + " to Group " + spaceCard.modelData.label
                                        enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                        onClicked: root.spaceAction("add-to-group", spaceCard.modelData.group_id)
                                    }
                                    FlowButton {
                                        id: keepOrderButton
                                        visible: !!spaceCard.modelData.order_changed
                                        width: parent.width; implicitHeight: 44; radius: 10; text: "Keep new app order"
                                        Accessible.name: "Keep new app order for Group " + spaceCard.modelData.label
                                        enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                        onClicked: root.spaceAction("adopt-group-order", spaceCard.modelData.group_id)
                                    }
                                    Grid {
                                        visible: !!spaceCard.modelData.group_id
                                        columns: 2; spacing: 4
                                        FlowButton {
                                            id: renameButton
                                            width: (cardColumn.width - 4) / 2; implicitHeight: 44; radius: 10; leftPadding: 6; rightPadding: 6; variant: "quiet"; text: "Rename"
                                            Accessible.name: "Rename Group " + spaceCard.modelData.label
                                            enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            onClicked: { groupName.text = spaceCard.modelData.label; root.renameGroupId = spaceCard.modelData.group_id; groupName.forceActiveFocus() }
                                        }
                                        FlowButton {
                                            id: groupViewButton
                                            width: (cardColumn.width - 4) / 2; implicitHeight: 44; radius: 10; leftPadding: 6; rightPadding: 6; variant: "quiet"; text: "Tabs / stack"
                                            visible: spaceCard.modelData.group_layout !== "side-by-side"
                                            enabled: spaceCard.modelData.active && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            Accessible.name: "Tabs / stack: switch the view of " + spaceCard.modelData.label
                                            onClicked: root.spaceAction("group-view", spaceCard.modelData.group_id)
                                        }
                                        FlowButton {
                                            id: groupLayoutButton
                                            visible: !!spaceCard.modelData.group_id
                                            width: (cardColumn.width - 4) / 2; implicitHeight: 44; radius: 10; leftPadding: 6; rightPadding: 6; variant: "quiet"
                                            text: spaceCard.modelData.group_layout === "side-by-side" ? "Stack" : "Side by side"
                                            Accessible.name: text + " Group " + spaceCard.modelData.label
                                            enabled: spaceCard.modelData.active && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            onClicked: root.spaceAction("group-layout", spaceCard.modelData.group_id)
                                        }
                                        FlowButton {
                                            id: autoLayoutButton
                                            visible: !!spaceCard.modelData.group_id
                                            width: (cardColumn.width - 4) / 2; implicitHeight: 44; radius: 10; leftPadding: 6; rightPadding: 6; variant: "quiet"
                                            text: spaceCard.modelData.auto_layout ? "Auto layout: on" : "Auto layout: off"
                                            Accessible.name: text + " for " + spaceCard.modelData.label
                                            enabled: spaceCard.modelData.active && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            onClicked: root.spaceAction("toggle-auto-layout", spaceCard.modelData.group_id)
                                        }
                                        FlowButton {
                                            id: groupPinButton
                                            visible: !!spaceCard.modelData.group_id
                                            width: (cardColumn.width - 4) / 2; implicitHeight: 44; radius: 10; leftPadding: 6; rightPadding: 6; variant: "quiet"
                                            text: spaceCard.groupPin ? "Unpin Group" : spaceCard.modelData.group_layout === "side-by-side" ? "Stack to pin" : "Pin Group"
                                            Accessible.name: text + " " + spaceCard.modelData.label
                                            enabled: (spaceCard.groupPin || spaceCard.modelData.group_layout !== "side-by-side") && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            onClicked: root.spaceAction(spaceCard.groupPin ? "unpin" : "pin-group", spaceCard.groupPin ? spaceCard.groupPin.id : spaceCard.modelData.group_id)
                                        }
                                        FlowButton {
                                            id: dissolveGroupButton
                                            visible: !!spaceCard.modelData.group_id
                                            width: (cardColumn.width - 4) / 2; implicitHeight: 44; radius: 10; leftPadding: 6; rightPadding: 6; variant: "danger"
                                            text: spaceCard.groupPin ? "Unpin first" : "Dissolve"
                                            Accessible.name: (spaceCard.groupPin ? "Unpin first to dissolve Group " : "Dissolve Group ") + spaceCard.modelData.label
                                            enabled: spaceCard.modelData.active && !spaceCard.groupPin && !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            onClicked: root.spaceAction("dissolve-group", spaceCard.modelData.group_id)
                                        }
                                    }
                                    Repeater {
                                        // Moving acts on the active space, so the choice appears on that card only.
                                        model: spaceCard.modelData.active ? root.displays.filter(d => !d.current) : []
                                        FlowButton {
                                            id: moveDisplayButton
                                            required property var modelData
                                            width: cardColumn.width; implicitHeight: 44; radius: 10; variant: "quiet"
                                            text: "Move to " + modelData.label.slice(0, 22)
                                            Accessible.name: "Move to " + modelData.label + ": " + spaceCard.modelData.label + (spaceCard.modelData.group_id ? ", the whole Group" : "")
                                            enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                            onClicked: root.spaceAction("move-to-display", modelData.key)
                                        }
                                    }
                                    Row {
                                        visible: !!spaceCard.modelData.group_id && root.renameGroupId === spaceCard.modelData.group_id
                                        width: parent.width; spacing: 4
                                        // Escape cancels the rename: claimed before the surface's own Escape (ADR-0025).
                                        Keys.onShortcutOverride: event => { if (event.key === Qt.Key_Escape) event.accepted = true }
                                        Keys.onEscapePressed: { root.renameGroupId = ""; renameButton.forceActiveFocus() }
                                        // The name field keeps its arrows: at the ends of its text it would hand them on, and
                                        // Right at the end would leave it for the next card in the middle of a rename.
                                        Keys.onPressed: event => {
                                            if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End].includes(event.key))
                                                event.accepted = true
                                        }
                                        TextField {
                                            id: groupName
                                            onActiveFocusChanged: if (activeFocus && groupName.focusReason !== Qt.MouseFocusReason) root.reveal(groupName)
                                            width: parent.width - 136; height: 44; maximumLength: 80
                                            leftPadding: 10; rightPadding: 10
                                            color: floeTheme.textPrimary; placeholderTextColor: floeTheme.textMuted
                                            selectionColor: floeTheme.accent; selectedTextColor: floeTheme.onAccent
                                            font.pixelSize: 14; font.family: floeTheme.interfaceFont
                                            background: Rectangle {
                                                radius: 10; color: floeTheme.surface
                                                border.width: groupName.activeFocus ? 2 : 1
                                                border.color: groupName.activeFocus ? floeTheme.focus : floeTheme.border
                                            }
                                            text: spaceCard.modelData.label
                                            placeholderText: "Group name"
                                            Accessible.name: "Group name"
                                            onAccepted: root.renameGroup(spaceCard.modelData.group_id, text)
                                        }
                                        FlowButton { id: saveGroupName; width: 64; implicitHeight: 44; radius: 10; variant: "primary"; text: "Save"; Accessible.name: "Save name for Group " + spaceCard.modelData.label; enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length; onClicked: root.renameGroup(spaceCard.modelData.group_id, groupName.text) }
                                        FlowButton { id: cancelGroupName; width: 64; implicitHeight: 44; radius: 10; variant: "quiet"; text: "Cancel"; Accessible.name: "Cancel rename for Group " + spaceCard.modelData.label; onClicked: { root.renameGroupId = ""; renameButton.forceActiveFocus() } }
                                    }
                                }
                            }
                        }
                    }
                }
                Column {
                    visible: root.incompleteGroups.length > 0
                    width: parent.width; spacing: 8
                    SectionLabel { text: "GROUPS NEEDING ATTENTION"; topPadding: 4 }
                    Repeater {
                        model: switcherWindow.visible ? root.incompleteGroups : []  // hidden, it rebuilds nothing
                        Rectangle {
                            id: attentionCard
                            required property var modelData
                            width: Math.min(parent.width, 720); height: attentionColumn.implicitHeight + 24; radius: 20
                            color: floeTheme.surfaceRaised; border.width: 1; border.color: Qt.alpha(floeTheme.warning, 0.55)
                            Column {
                                id: attentionColumn
                                x: 12; y: 12; width: parent.width - 24; spacing: 6
                                Text {
                                    width: parent.width; text: modelData.label; textFormat: Text.PlainText
                                    color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.pixelSize: 16; font.family: floeTheme.interfaceFont
                                    wrapMode: Text.WrapAnywhere
                                }
                                Text {
                                    width: parent.width; text: modelData.status; textFormat: Text.PlainText
                                    color: floeTheme.textMuted; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                                    wrapMode: Text.WrapAnywhere
                                }
                                Repeater {
                                    // Several windows of a member app: the user picks the one in the Group.
                                    model: modelData.choices || []
                                    Column {
                                        id: memberChoice
                                        required property var modelData
                                        property string groupId: attentionCard.modelData.id
                                        width: parent.width; spacing: 4
                                        Text {
                                            width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText
                                            text: "Which " + memberChoice.modelData.app_name + " window belongs to this Group?"
                                            color: floeTheme.textSecondary; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                                        }
                                        Flow {
                                            width: parent.width; spacing: 4
                                            Repeater {
                                                model: memberChoice.modelData.windows
                                                FlowButton {
                                                    id: chooseWindowButton
                                                    required property var modelData
                                                    width: Math.min(memberChoice.width, 220); implicitHeight: 44; radius: 10
                                                    text: modelData.label.slice(0, 28)
                                                    Accessible.name: "Use " + modelData.label + " as the Group's " + memberChoice.modelData.app_name + " window"
                                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                                    onClicked: root.spaceAction("choose-member", memberChoice.groupId + ":" + modelData.id)
                                                }
                                            }
                                        }
                                    }
                                }
                                FlowButton {
                                    id: forgetGroupChoice
                                    visible: !!modelData.can_forget_choice
                                    width: Math.min(parent.width, 200); implicitHeight: 44; radius: 10; variant: "quiet"; text: "Choose again"
                                    Accessible.name: "Forget the windows chosen for " + modelData.label + " and choose again"
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("forget-choice", modelData.id)
                                }
                                FlowButton {
                                    id: openGroupAll
                                    visible: !!modelData.can_open_all
                                    width: Math.min(parent.width, 200); implicitHeight: 44; radius: 10; text: "Open all"
                                    Accessible.name: "Open all apps of " + modelData.label
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.openGroup(modelData.id, "")
                                }
                                FlowButton {
                                    id: forgetGroup
                                    visible: !!modelData.can_forget_group
                                    width: Math.min(parent.width, 200); implicitHeight: 44; radius: 10; variant: "danger"; text: "Forget Group"
                                    Accessible.name: "Forget Group " + modelData.label + " and its pin; no app opens"
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("forget-group", modelData.id)
                                }
                                FlowButton {
                                    id: openGroupMember
                                    visible: modelData.can_open && !modelData.can_open_all
                                    width: Math.min(parent.width, 200); implicitHeight: 44; radius: 10; text: "Open missing app"
                                    Accessible.name: "Open missing app for " + modelData.label
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("open-group-member", modelData.id)
                                }
                                FlowButton {
                                    id: rejoinGroup
                                    visible: modelData.can_rejoin
                                    width: Math.min(parent.width, 200); implicitHeight: 44; radius: 10; text: "Rejoin Group"
                                    Accessible.name: "Rejoin Group for " + modelData.label
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("rejoin-group", modelData.id)
                                }
                                FlowButton {
                                    id: resumeGroupLayout
                                    visible: modelData.can_resume_layout
                                    width: Math.min(parent.width, 220); implicitHeight: 44; radius: 10; text: "Finish layout change"
                                    Accessible.name: "Finish layout change for Group " + modelData.label
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("resume-group-layout", modelData.id)
                                }
                                FlowButton {
                                    id: adoptGroupOrder
                                    visible: modelData.can_adopt_order
                                    width: Math.min(parent.width, 220); implicitHeight: 44; radius: 10; text: "Keep current order"
                                    Accessible.name: "Keep current order for Group " + modelData.label
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("adopt-group-order", modelData.id)
                                }
                                FlowButton {
                                    id: repairGroupLayout
                                    visible: modelData.can_repair
                                    width: Math.min(parent.width, 220); implicitHeight: 44; radius: 10; text: "Repair Group layout"
                                    Accessible.name: "Repair Group layout for " + modelData.label
                                    enabled: !root.spacesWorking && !root.recoveryWorking && !root.pendingSpaceActions.length
                                    onClicked: root.spaceAction("repair-side-group", modelData.id)
                                }
                            }
                        }
                    }
                }
            }
            }
        }
    }
    // shortcut: only published accessibility menus are shown; add toolkit-specific bridges when verified.
    PanelWindow {
        id: appMenuTrigger
        screen: root.islandOpen && root.islandScreen ? root.islandScreen : root.workScreen
        readonly property var band: root.bandFor(screen)
        // In a notched screen's band, at its left (§8.1); on a plain screen only with the opened Island (ADR-0014).
        visible: root.appMenuAvailable && !root.workCovered && !root.overviewOpen && !root.appMenuOpen
            && (!!band || (root.islandOpen && workIsland.visible))
        anchors { top: true; left: true }
        implicitWidth: 220; implicitHeight: band ? band.height : 44
        // On the opened Island's row, 8px right of the card: the button shows only for apps with a menu bar, and
        // Qt's and GTK's menu bars start at the left, so the left of the row would cover the app's own File and
        // Edit menus. Below the card on a narrow screen, where panels hang too.
        readonly property bool narrow: !band && (!screen || screen.width < islandCard.width + 472)
        margins.left: band || narrow ? 8 : Math.round((screen.width + islandCard.width) / 2) + 8
        margins.top: band ? 0 : narrow ? islandCard.height + 12 : 6
        color: "transparent"; exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        FlowButton {
            id: appMenuButton
            anchors.fill: parent
            text: (root.appMenuProbe ? root.appMenuProbe.name : "Application") + "  ▾"
            onClicked: root.requestAppMenu()
        }
    }
    // A FloeSurface (ADR-0025): only the menu takes input, so a click beside it reaches the catcher, which closes it.
    FloeSurface {
        id: appMenuSurface
        surfaceName: "appmenu"
        open: root.appMenuOpen
        // Escape in a submenu goes back to its parent, as Back does.
        hasPage: root.appMenuPath.length > 0
        onStepBackRequested: root.appMenuPath = root.appMenuPath.slice(0, -1)
        visible: menuPreferences.appMenuEnabled && root.appMenuOpen && !root.deskOpen && !root.overviewOpen
        screen: appMenuTrigger.screen
        anchors { top: true; bottom: true; left: true; right: true }
        mask: Region { item: appMenuCard }
        Item {
            id: appMenuFocus
            anchors.fill: parent
            Rectangle {
                id: appMenuCard
                x: Math.max(8, Math.min(appMenuTrigger.margins.left, parent.width - width - 8))
                y: appMenuTrigger.margins.top + appMenuTrigger.implicitHeight + 8
                width: Math.min(390, parent.width - 16); height: Math.min(menuColumn.implicitHeight + 32, parent.height - y - 8)
                radius: 16; color: floeTheme.surface; border.color: floeTheme.border
                Flickable {
                    id: appMenuFlick
                    anchors.fill: parent; anchors.margins: 16
                    contentWidth: width; contentHeight: menuColumn.implicitHeight; clip: true
                    Column {
                        id: menuColumn; width: parent.width; spacing: 8
                        Text { text: root.appMenu ? root.appMenu.name : "Application"; textFormat: Text.PlainText; color: floeTheme.textPrimary; font.bold: true; font.pixelSize: 18 }
                        Text { visible: root.appMenuError !== ""; text: root.appMenuError; textFormat: Text.PlainText; color: floeTheme.danger; width: parent.width; wrapMode: Text.Wrap }
                        Text { visible: root.appMenuFocusChanged; text: "Application focus changed. Close this menu to update it."; color: floeTheme.danger; width: parent.width; wrapMode: Text.Wrap }
                        Text {
                            visible: !root.appMenu || root.currentAppItems().length === 0
                            text: "No exposed app commands. Use the application's own menu."
                            color: floeTheme.textMuted; width: parent.width; wrapMode: Text.Wrap
                        }
                        FlowButton {
                            visible: root.appMenuPath.length > 0
                            width: menuColumn.width; text: "‹ Back"
                            onClicked: root.appMenuPath = root.appMenuPath.slice(0, -1)
                        }
                        Repeater {
                            id: appMenuItems
                            model: root.currentAppItems()
                            FlowButton {
                                required property var modelData
                                required property int index
                                width: menuColumn.width
                                text: modelData.label + (modelData.children ? "   ›" : "")
                                enabled: modelData.enabled && !root.appMenuActivateAsked && !root.appMenuFocusChanged
                                onClicked: {
                                    if (modelData.children) root.appMenuPath = root.appMenuPath.concat([index])
                                    else root.activateAppMenuItem(modelData)
                                }
                            }
                        }
                        FlowButton { width: menuColumn.width; text: "Close menu"; onClicked: root.appMenuOpen = false }
                    }
                }
            }
        }
    }
    SystemPanel {
        id: quickSettingsWindow
        surfaceName: "quick"
        open: root.quickSettingsOpen
        // Escape on the Wi-Fi or Bluetooth page goes back to the rows, as its Back button does.
        hasPage: root.quickPage !== ""
        onStepBackRequested: (root.quickPage === "wifi" ? wifiBack : bluetoothBack).clicked()
        title: root.quickPage === "wifi" ? "Wi-Fi" : root.quickPage === "bluetooth" ? "Bluetooth" : "Quick settings"
        onCloseRequested: root.quickSettingsOpen = false
        Column {
            visible: root.quickPage === ""
            width: parent.width
            Column {
                // Paused saving, at the top: why, and the way to turn it back on.
                id: savingPausedRow
                visible: root.savingPaused
                width: parent.width; spacing: 6; bottomPadding: 10
                Text {
                    width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: root.savingPausedText; color: floeTheme.warning
                    font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
                }
                Row {
                    spacing: 8
                    FlowButton {
                        id: quickSaveSession
                        implicitHeight: 44; text: "Save session"
                        Accessible.name: "Save session: turns automatic saving back on"
                        enabled: !root.recoveryWorking && !root.spacesWorking
                        onClicked: root.startSaveSession(true)
                    }
                    FlowButton {
                        id: quickSavingWhy
                        implicitHeight: 44; variant: "quiet"; text: "Why"
                        Accessible.name: "Why automatic saving is paused: opens Settings"
                        onClicked: root.showSavingPause()
                    }
                }
            }
            PanelRow {
                id: networkRow
                width: parent.width; text: "Network"; value: root.networkStatus
                valueColor: root.networkStatus === "Connected" ? floeTheme.success : floeTheme.textMuted
                Accessible.description: "Choose a Wi-Fi network"
                onClicked: {
                    const keyboard = networkRow.focusReason !== Qt.MouseFocusReason
                    root.quickPage = "wifi"
                    if (keyboard) wifiBack.forceActiveFocus()
                }
            }
            Repeater {
                id: ethernetRows
                model: root.wiredDevices
                PanelValue {
                    required property var modelData
                    width: parent.width
                    text: "Ethernet · " + modelData.name
                    value: root.wiredStatus(modelData)
                }
            }
            PanelRow {
                width: parent.width; text: "Edit connections"
                onClicked: { root.quickSettingsOpen = false; root.launchApp(["flow-connection-editor"], "nm\\x2dconnection\\x2deditor") }
            }
            PanelRow {
                width: parent.width; text: "On-screen keyboard"; value: "Show or hide"; valueColor: floeTheme.accent; chevron: false
                onClicked: { root.launchDesktopPart(["flow-keyboard"], "keyboard"); root.quickSettingsOpen = false }
            }
            FlowSwitch {
                id: quickDarkSwitch
                width: parent.width; text: "Dark mode"
                checked: !appearancePreferences.lightMode
                Accessible.name: "Dark mode: Polar Night. Off is Arctic Daylight"
                onToggled: root.setLightMode(!checked)
            }
            PanelRow {
                id: displaysRow
                width: parent.width; text: "Displays"; value: root.displaysRowValue
                valueColor: root.displaysDockTrouble ? floeTheme.warning : floeTheme.textMuted
                Accessible.description: "Open Displays & Docks in Settings"
                onClicked: root.openDisplaysPage()
            }
            PanelValue { width: parent.width; text: "Sound"; value: root.volumeStatus }
            Row {
                width: parent.width; spacing: 12
                VolumeSlider { width: parent.width - muteButton.width - parent.spacing }
                FlowButton {
                    id: muteButton
                    width: 96; implicitHeight: 44; variant: "quiet"; enabled: root.audioAvailable
                    text: root.audioAvailable && root.audioSink.audio.muted ? "Unmute" : "Mute"
                    onClicked: root.toggleMute()
                }
            }
            PanelValue { width: parent.width; text: "Microphone"; value: root.micStatus }
            Row {
                width: parent.width; spacing: 12
                VolumeSlider { id: micSlider; width: parent.width - micMuteButton.width - parent.spacing; microphone: true }
                FlowButton {
                    id: micMuteButton
                    width: 96; implicitHeight: 44; variant: "quiet"; enabled: root.micAvailable
                    text: root.micAvailable && root.audioSource.audio.muted ? "Unmute" : "Mute"
                    Accessible.name: text + " microphone"
                    onClicked: root.toggleMicMute()
                }
            }
            Row {
                // 16 apart: the row's focus ring reaches 13 px past its side.
                width: parent.width; spacing: 16
                PanelRow {
                    id: bluetoothRow
                    width: parent.width - bluetoothButton.width - parent.spacing; text: "Bluetooth"; value: root.btStatus
                    valueColor: root.btConnected.length > 0 ? floeTheme.success : floeTheme.textMuted
                    Accessible.description: "Bluetooth devices"
                    onClicked: {
                        const keyboard = bluetoothRow.focusReason !== Qt.MouseFocusReason
                        root.quickPage = "bluetooth"
                        if (keyboard) bluetoothBack.forceActiveFocus()
                    }
                }
                FlowButton {
                    id: bluetoothButton
                    width: 96; implicitHeight: 44; variant: "quiet"; enabled: root.btAvailable
                    text: root.btAvailable && root.btAdapter.enabled ? "Off" : "On"
                    Accessible.name: "Turn Bluetooth " + text.toLowerCase()
                    onClicked: root.toggleBluetooth()
                }
            }
            PanelValue { id: batteryRow; visible: root.batteryAvailable; width: parent.width; text: "Battery"; value: root.batteryStatus }
            Column {
                id: powerRow
                visible: root.powerProfilesAnswered
                width: parent.width; spacing: 6; bottomPadding: 8
                Text {
                    text: "Power mode"; color: floeTheme.textPrimary; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
                }
                Row {
                    id: powerChoice
                    spacing: 6
                    Repeater {
                        id: powerChoices
                        model: root.powerProfileChoices
                        FlowButton {
                            required property var modelData
                            required property int index
                            width: Math.max(44, (powerRow.width - (powerChoices.count - 1) * powerChoice.spacing) / powerChoices.count)
                            implicitHeight: 44; variant: "quiet"; radius: 8; leftPadding: 6; rightPadding: 6
                            text: modelData.label
                            selected: PowerProfiles.profile === modelData.profile
                            Accessible.name: "Power mode: " + modelData.label
                            onClicked: PowerProfiles.profile = modelData.profile
                            // Arrow keys move among the choices, as Tab does between controls.
                            Keys.onLeftPressed: { const n = powerChoices.itemAt(index - 1); if (n) n.forceActiveFocus(Qt.BacktabFocusReason) }
                            Keys.onRightPressed: { const n = powerChoices.itemAt(index + 1); if (n) n.forceActiveFocus(Qt.TabFocusReason) }
                        }
                    }
                }
                Text {
                    visible: root.powerDegradedText !== ""
                    width: parent.width; wrapMode: Text.Wrap; text: root.powerDegradedText
                    color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
                }
            }
            Row {
                visible: !!root.mediaPlayer
                width: parent.width; spacing: 8; topPadding: 8
                Column {
                    width: parent.width - mediaToggle.width - parent.spacing; spacing: 2
                    Text {
                        width: parent.width; maximumLineCount: 1; wrapMode: Text.NoWrap; elide: Text.ElideRight
                        text: root.mediaPlayer ? (root.mediaPlayer.trackTitle || root.mediaPlayer.identity || "Media player").slice(0, 160) : ""
                        textFormat: Text.PlainText; color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                    }
                    Text {
                        visible: !!(root.mediaPlayer && root.mediaPlayer.trackArtist)
                        width: parent.width; maximumLineCount: 1; wrapMode: Text.NoWrap; elide: Text.ElideRight
                        text: root.mediaPlayer ? root.mediaPlayer.trackArtist.slice(0, 160) : ""
                        textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 12
                    }
                }
                FlowButton {
                    id: mediaToggle; width: 76; implicitHeight: 44
                    text: root.mediaPlayer && root.mediaPlayer.isPlaying ? "Pause" : "Play"
                    Accessible.name: root.mediaPlayer && root.mediaPlayer.isPlaying ? "Pause media" : "Play media"
                    enabled: !!(root.mediaPlayer && root.mediaPlayer.canTogglePlaying)
                    onClicked: if (root.mediaPlayer && root.mediaPlayer.canTogglePlaying) root.mediaPlayer.togglePlaying()
                }
            }
            Text {
                visible: root.quickError !== ""; topPadding: 8
                text: root.quickError; color: floeTheme.danger; font.pixelSize: 12; font.family: floeTheme.interfaceFont; width: parent.width; wrapMode: Text.Wrap
            }
        }
        Column {
            visible: root.quickPage === "wifi"
            width: parent.width
            FlowButton {
                id: wifiBack
                width: parent.width; implicitHeight: 44; variant: "plain"; text: "‹ Quick settings"
                Accessible.name: "Back to quick settings"
                onClicked: {
                    const keyboard = wifiBack.focusReason !== Qt.MouseFocusReason
                    root.quickPage = ""
                    root.wifiClose()
                    if (keyboard) networkRow.forceActiveFocus()
                }
            }
            Item {
                width: parent.width; implicitHeight: 48
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Wi-Fi"; textFormat: Text.PlainText
                    color: floeTheme.textPrimary; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
                }
                FlowSwitch {
                    id: wifiSwitch
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    enabled: Networking.backend === NetworkBackendType.NetworkManager && Networking.wifiHardwareEnabled
                    Accessible.name: "Wi-Fi"
                    onToggled: Networking.wifiEnabled = checked
                    Binding on checked { value: Networking.wifiEnabled; when: !wifiSwitch.pressed; restoreMode: Binding.RestoreNone }
                }
            }
            Text {
                readonly property string reason: Networking.backend !== NetworkBackendType.NetworkManager ? "Wi-Fi needs NetworkManager."
                    : root.wifiDevices.length === 0 ? "No Wi-Fi adapter."
                    : !Networking.wifiHardwareEnabled ? "Wi-Fi is off by a hardware switch or airplane mode."
                    : !Networking.wifiEnabled ? "Wi-Fi is off."
                    : root.wifiNetworks.length === 0 ? "Looking for networks…" : ""
                visible: reason !== ""; width: parent.width; topPadding: 8; bottomPadding: 12; wrapMode: Text.Wrap
                text: reason; textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 13; font.family: floeTheme.interfaceFont
            }
            SectionLabel {
                visible: Networking.wifiEnabled && root.wifiNetworks.length > 0; topPadding: 10; bottomPadding: 2
                text: "NETWORKS"; Accessible.role: Accessible.Heading; Accessible.name: "Networks"
            }
            Repeater {
                model: root.wifiShown && Networking.wifiEnabled ? root.wifiNetworks : []
                delegate: Column {
                    id: wifiItem
                    required property var modelData
                    readonly property bool expanded: !!modelData && root.wifiTarget === modelData
                    readonly property bool asksPassword: expanded && root.wifiAsk === "password"
                    visible: !!modelData
                    width: parent.width
                    // After an action from the keyboard, focus goes back to the network's row before the controls it
                    // was on hide, so the keyboard stays in the list.
                    // (No item: a key in the password field did it.)
                    function refocus(from) { if (!from || (from.activeFocus && from.focusReason !== Qt.MouseFocusReason)) wifiRowButton.forceActiveFocus() }
                    NetworkRow {
                        id: wifiRowButton
                        width: parent.width; network: wifiItem.modelData; open: wifiItem.expanded
                        onClicked: wifiItem.expanded ? root.wifiClose() : root.wifiOpen(wifiItem.modelData)
                    }
                    Column {
                        visible: wifiItem.expanded
                        width: parent.width; spacing: 8; topPadding: 8; bottomPadding: 12
                        Text {
                            visible: root.wifiMessage !== ""; width: parent.width; wrapMode: Text.Wrap
                            text: root.wifiMessage; textFormat: Text.PlainText
                            color: floeTheme.danger; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                            Accessible.role: Accessible.AlertMessage; Accessible.name: text
                        }
                        Text {
                            visible: !!wifiItem.modelData && !wifiItem.modelData.connected && !root.wifiSupported(wifiItem.modelData)
                            width: parent.width; wrapMode: Text.Wrap
                            text: !wifiItem.modelData ? ""
                                : wifiItem.modelData.known ? "Its saved password is kept for one user, or asked for each time, which Flow can't do yet. Wi-Fi settings can join it."
                                : "Flow can't join this kind of network yet (" + WifiSecurityType.toString(wifiItem.modelData.security) + "). Wi-Fi settings can."
                            textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                        }
                        Text {
                            visible: root.wifiAsk === "forget"; width: parent.width; wrapMode: Text.Wrap
                            text: "Forget this network? Its saved password goes, and this device stops joining it on its own."
                            textFormat: Text.PlainText; color: floeTheme.textSecondary; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                        }
                        Row {
                            visible: wifiItem.asksPassword
                            width: parent.width; spacing: 8
                            TextField {
                                id: wifiPassword
                                property bool reveal: false
                                width: parent.width - wifiReveal.width - parent.spacing; height: 44; maximumLength: 128
                                leftPadding: 10; rightPadding: 10
                                echoMode: reveal ? TextInput.Normal : TextInput.Password
                                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                                placeholderText: "Password"
                                color: floeTheme.textPrimary; placeholderTextColor: floeTheme.textMuted
                                selectionColor: floeTheme.accent; selectedTextColor: floeTheme.onAccent
                                font.pixelSize: 14; font.family: floeTheme.interfaceFont
                                Accessible.name: "Password for " + (wifiItem.modelData ? wifiItem.modelData.name : "")
                                background: Rectangle {
                                    radius: 10; color: floeTheme.surface
                                    border.width: wifiPassword.activeFocus ? 2 : 1
                                    border.color: wifiPassword.activeFocus ? floeTheme.focus : floeTheme.border
                                }
                                // Nothing typed outlives the question: a closed row, or a join, empties the field.
                                onVisibleChanged: { if (visible) forceActiveFocus(); else { clear(); reveal = false } }
                                Keys.onReturnPressed: event => { if (!event.isAutoRepeat) wifiJoinButton.join(null) }
                                Keys.onEnterPressed: event => { if (!event.isAutoRepeat) wifiJoinButton.join(null) }
                            }
                            FlowButton {
                                id: wifiReveal
                                width: 72; implicitHeight: 44; leftPadding: 10; rightPadding: 10; variant: "quiet"
                                text: wifiPassword.reveal ? "Hide" : "Show"
                                Accessible.name: wifiPassword.reveal ? "Hide password" : "Show password"
                                onClicked: wifiPassword.reveal = !wifiPassword.reveal
                            }
                        }
                        Row {
                            id: wifiActions
                            width: parent.width; spacing: 8
                            readonly property var network: wifiItem.modelData
                            readonly property bool connected: !!network && network.connected
                            readonly property real buttonWidth: Math.max(44, (width - spacing) / 2)
                            readonly property int shown: [wifiCancel, wifiForgetAsk, wifiSettingsButton, wifiForget, wifiDisconnect, wifiJoinButton]
                                .filter(button => button.visible).length
                            // Left to right, as Tab goes: the main action (join, disconnect, forget, or GNOME's panel)
                            // last, at the right; alone, it stays there.
                            Item { visible: wifiActions.shown === 1; width: wifiActions.buttonWidth; height: 1 }
                            FlowButton {
                                id: wifiCancel
                                visible: wifiItem.asksPassword || root.wifiAsk === "forget"
                                width: wifiActions.buttonWidth; implicitHeight: 44; variant: "quiet"; text: "Cancel"
                                onClicked: { wifiItem.refocus(wifiCancel); root.wifiClose() }
                            }
                            FlowButton {
                                id: wifiForgetAsk
                                visible: !!parent.network && parent.network.known && root.wifiAsk === ""
                                width: wifiActions.buttonWidth; implicitHeight: 44; variant: "quiet"; text: "Forget…"
                                Accessible.name: "Forget " + (parent.network ? parent.network.name : "") + "…"
                                onClicked: {
                                    const keyboard = wifiForgetAsk.activeFocus && wifiForgetAsk.focusReason !== Qt.MouseFocusReason
                                    root.wifiAsk = "forget"
                                    if (keyboard) wifiForget.forceActiveFocus()
                                }
                            }
                            FlowButton {
                                id: wifiSettingsButton
                                // Not for a connected network: Disconnect takes its place.
                                visible: !!parent.network && !parent.connected && !root.wifiSupported(parent.network) && root.wifiAsk !== "forget"
                                width: wifiActions.buttonWidth; implicitHeight: 44; variant: "primary"; text: "Wi-Fi settings"
                                onClicked: { root.quickSettingsOpen = false; root.launchApp(["flow-wifi-settings"], "gnome\\x2dwifi\\x2dpanel") }
                            }
                            FlowButton {
                                id: wifiForget
                                visible: root.wifiAsk === "forget"
                                width: wifiActions.buttonWidth; implicitHeight: 44; variant: "danger"; text: "Forget"
                                Accessible.name: "Forget " + (parent.network ? parent.network.name : "")
                                onClicked: { const network = parent.network; wifiItem.refocus(wifiForget); root.wifiClose(); network.forget() }
                            }
                            FlowButton {
                                id: wifiDisconnect
                                visible: parent.connected && root.wifiAsk !== "forget"
                                width: wifiActions.buttonWidth; implicitHeight: 44; text: "Disconnect"
                                Accessible.name: "Disconnect from " + (parent.network ? parent.network.name : "")
                                onClicked: { const network = parent.network; wifiItem.refocus(wifiDisconnect); root.wifiClose(); network.disconnect() }
                            }
                            FlowButton {
                                id: wifiJoinButton
                                visible: !!parent.network && root.wifiAsk !== "forget" && !parent.connected && root.wifiSupported(parent.network)
                                width: wifiActions.buttonWidth; implicitHeight: 44; variant: "primary"; text: "Join"
                                Accessible.name: "Join " + (parent.network ? parent.network.name : "")
                                // One join at a time: a second would leave the first's profile unwatched.
                                enabled: !!parent.network && !parent.network.stateChanging && !root.wifiPending
                                    && (!wifiItem.asksPassword || root.wifiPasswordFits(parent.network, wifiPassword.text))
                                function join(from) {
                                    if (!visible || !enabled) return
                                    const network = wifiActions.network
                                    const password = wifiItem.asksPassword ? wifiPassword.text : undefined
                                    wifiPassword.clear()
                                    wifiItem.refocus(from)
                                    root.wifiJoin(network, password)
                                }
                                onClicked: join(wifiJoinButton)
                            }
                        }
                    }
                }
            }
            PanelRow {
                // Hidden networks, and work networks that ask for a user name.
                width: parent.width; text: "Other Wi-Fi settings"; last: true
                onClicked: { root.quickSettingsOpen = false; root.launchApp(["flow-wifi-settings"], "gnome\\x2dwifi\\x2dpanel") }
            }
        }
        Column {
            visible: root.quickPage === "bluetooth"
            width: parent.width
            FlowButton {
                id: bluetoothBack
                width: parent.width; implicitHeight: 44; variant: "plain"; text: "‹ Quick settings"
                Accessible.name: "Back to quick settings"
                onClicked: {
                    const keyboard = bluetoothBack.focusReason !== Qt.MouseFocusReason
                    root.quickPage = ""
                    if (keyboard) bluetoothRow.forceActiveFocus()
                }
            }
            Item {
                width: parent.width; implicitHeight: 48
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Bluetooth"; textFormat: Text.PlainText
                    color: floeTheme.textPrimary; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
                }
                FlowSwitch {
                    id: bluetoothSwitch
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    enabled: root.btAvailable && root.btAdapter.state !== BluetoothAdapterState.Blocked
                    Accessible.name: "Bluetooth"
                    onToggled: if (root.btAvailable) root.btAdapter.enabled = checked
                    Binding on checked { value: root.btAvailable && root.btAdapter.enabled; when: !bluetoothSwitch.pressed; restoreMode: Binding.RestoreNone }
                }
            }
            Text {
                readonly property string reason: !root.btAvailable ? "No Bluetooth adapter."
                    : root.btAdapter.state === BluetoothAdapterState.Blocked ? "Bluetooth is off by a hardware switch or airplane mode."
                    : !root.btAdapter.enabled ? "Bluetooth is off."
                    : ""
                visible: reason !== ""; width: parent.width; topPadding: 8; bottomPadding: 12; wrapMode: Text.Wrap
                text: reason; textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 13; font.family: floeTheme.interfaceFont
            }
            SectionLabel {
                visible: bluetoothPaired.count > 0; topPadding: 10; bottomPadding: 2
                text: "MY DEVICES"; Accessible.role: Accessible.Heading; Accessible.name: "My devices"
            }
            Repeater {
                id: bluetoothPaired
                model: root.btShown && root.btAvailable && root.btAdapter.enabled ? root.btDevices.filter(d => !!d && d.paired) : []
                delegate: BluetoothDeviceItem { width: parent.width }
            }
            Item {
                visible: root.btAvailable && root.btAdapter.enabled
                width: parent.width; implicitHeight: 52
                SectionLabel {
                    anchors { left: parent.left; verticalCenter: bluetoothScan.verticalCenter }
                    text: "NEARBY"; Accessible.role: Accessible.Heading; Accessible.name: "Nearby devices"
                }
                FlowButton {
                    id: bluetoothScan
                    anchors { right: parent.right; bottom: parent.bottom }
                    width: 96; implicitHeight: 44; variant: "quiet"
                    text: root.btScanning ? "Stop" : "Scan"
                    Accessible.name: root.btScanning ? "Stop scanning for devices" : "Scan for devices"
                    onClicked: root.btScanning ? root.btScanStop() : root.btScan()
                }
            }
            Text {
                visible: root.btAvailable && root.btAdapter.enabled && bluetoothNearby.count === 0
                width: parent.width; topPadding: 8; bottomPadding: 8; wrapMode: Text.Wrap
                text: root.btAdapter && root.btAdapter.discovering ? "Looking for devices…" : "Scan to find a device in pairing mode."
                textFormat: Text.PlainText; color: floeTheme.textMuted; font.pixelSize: 13; font.family: floeTheme.interfaceFont
            }
            Repeater {
                id: bluetoothNearby
                model: root.btShown && root.btAvailable && root.btAdapter.enabled ? root.btDevices.filter(d => !!d && !d.paired) : []
                delegate: BluetoothDeviceItem { width: parent.width }
            }
            Text {
                visible: root.btMessage !== ""; width: parent.width; topPadding: 12; bottomPadding: 4; wrapMode: Text.Wrap
                text: root.btMessage; textFormat: Text.PlainText
                color: floeTheme.danger; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                Accessible.role: Accessible.AlertMessage; Accessible.name: text
            }
            PanelRow {
                // Devices that show or ask for a code, and everything else GNOME's panel does.
                width: parent.width; text: "Bluetooth settings"; last: true
                onClicked: root.openBluetoothSettings()
            }
        }
    }
    SystemPanel {
        id: notificationPanel
        surfaceName: "notifications"
        open: root.notificationsOpen; title: "Notifications"
        onCloseRequested: root.notificationsOpen = false
        tools: FlowButton {
            visible: notificationServer.trackedNotifications.values.length > 0
            // On a narrow screen the short label leaves the title room.
            implicitHeight: 44; leftPadding: 12; rightPadding: 12; variant: "plain"; text: notificationPanel.implicitWidth < 360 ? "Clear" : "Clear all"
            Accessible.name: "Clear all notifications"
            onClicked: [...notificationServer.trackedNotifications.values].forEach(n => n.dismiss())
        }
        Column {
            visible: notificationServer.trackedNotifications.values.length === 0
            width: parent.width; topPadding: 16; bottomPadding: 20; spacing: 8
            FlowIcon { anchors.horizontalCenter: parent.horizontalCenter; name: "bell"; size: 22; color: floeTheme.textMuted }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: "No notifications"; color: floeTheme.textSecondary; font.pixelSize: 14; font.weight: Font.Medium; font.family: floeTheme.interfaceFont
            }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                text: "They gather here, above every space."; color: floeTheme.textMuted; font.pixelSize: 12; font.family: floeTheme.interfaceFont
            }
        }
        // Focus survives a rebuild (ADR-0025 rule 5): the list is rebuilt on each change, so the control the keyboard
        // was on is found again by its notification (notificationFocusKey), and a dismissed row hands focus to the next
        // (the one before, when it was the last). A control outside the list that has focus (Clear all, Close) keeps it.
        function restoreNotificationFocus(): void {
            const key = root.notificationFocusKey
            if (!root.notificationsOpen || key === "") return
            const focused = notificationPanel.focusedControl
            if (focused && focused.activeFocusOnTab && !notificationList.holds(focused)) return
            for (let i = 0; i < notificationList.count; i++) {
                const row = notificationList.itemAt(i)
                if (!row) continue
                if (key === "open:" + row.modelData.id) { row.openButton.forceActiveFocus(Qt.TabFocusReason); return }
                if (key === "dismiss:" + row.modelData.id) { row.dismissButton.forceActiveFocus(Qt.TabFocusReason); return }
            }
        }
        Repeater {
            id: notificationList
            // Newest first, so reading and Tab order match what is on screen. The reversed copy rebuilds the
            // list on each change (at most 20 items, by the trim above); restoreNotificationFocus puts focus back.
            model: notificationPanel.visible ? [...notificationServer.trackedNotifications.values].reverse() : []  // hidden, it rebuilds nothing
            function holds(item: Item): bool {
                for (let at = item; at; at = at.parent) if (at.notificationRow === true) return true
                return false
            }
            onItemAdded: Qt.callLater(notificationPanel.restoreNotificationFocus)
            delegate: Item {
                required property var modelData
                required property int index
                readonly property bool notificationRow: true
                readonly property Item openButton: openNotificationButton
                readonly property Item dismissButton: dismiss
                width: parent.width; implicitHeight: notificationItem.implicitHeight + 20
                Column {
                    id: notificationItem
                    y: 10; width: parent.width; spacing: 2
                    Row {
                        width: parent.width; spacing: 8
                        FlowButton {
                            // The notification itself: a click opens it (root.openNotification).
                            id: openNotificationButton
                            objectName: "openNotification:" + modelData.summary  // pointer_target notification_row:<summary>
                            width: parent.width - dismiss.width - parent.spacing
                            implicitHeight: Math.max(44, notificationText.implicitHeight + 12); radius: 12
                            variant: "plain"; leftPadding: 8; rightPadding: 8; topPadding: 6; bottomPadding: 6
                            text: modelData.summary
                            Accessible.name: "Open " + (modelData.appName ? modelData.appName + ": " : "") + modelData.summary
                            Accessible.description: modelData.body
                            onActiveFocusChanged: if (activeFocus) root.notificationFocusKey = "open:" + modelData.id
                            onClicked: root.openNotification(modelData)
                            contentItem: Column {
                                id: notificationText
                                spacing: 2
                                SectionLabel {
                                    visible: modelData.appName !== ""; width: parent.width; elide: Text.ElideRight
                                    text: modelData.appName.toUpperCase()
                                }
                                Text {
                                    width: parent.width; text: modelData.summary; textFormat: Text.PlainText; wrapMode: Text.Wrap
                                    maximumLineCount: 3; elide: Text.ElideRight
                                    color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                                }
                                Text {
                                    visible: modelData.body !== ""; width: parent.width
                                    text: modelData.body; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 6; elide: Text.ElideRight
                                    color: floeTheme.textSecondary; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                                }
                            }
                        }
                        FlowButton {
                            id: dismiss; width: 44; implicitHeight: 44; radius: 12; variant: "plain"; glyph: "close"; text: "×"
                            objectName: "dismissNotification:" + modelData.summary  // pointer_target notification_dismiss:<summary>
                            anchors.top: parent.top
                            Accessible.name: "Dismiss notification"
                            onActiveFocusChanged: if (activeFocus) root.notificationFocusKey = "dismiss:" + modelData.id
                            onClicked: {
                                // From the keyboard, focus goes on to the next notification, or the one before when this
                                // was the last. A click leaves no focus, so no ring shows after it.
                                const list = notificationList.model
                                const next = dismiss.focusReason !== Qt.MouseFocusReason && (list[index + 1] || list[index - 1])
                                root.notificationFocusKey = next ? "open:" + next.id : ""
                                modelData.dismiss()
                            }
                        }
                    }
                    Flow {
                        visible: modelData.actions.some(action => action.text !== "" && action.identifier !== "default")
                        width: parent.width; spacing: 6; topPadding: 6
                        Repeater {
                            model: modelData.actions
                            delegate: FlowButton {
                                required property var modelData
                                // An action without a label would be a blank, nameless button; the default action is the
                                // notification's own click.
                                visible: modelData.text !== "" && modelData.identifier !== "default"
                                width: Math.max(44, Math.min(200, implicitWidth)); implicitHeight: 44
                                text: modelData.text; Accessible.name: modelData.text
                                onClicked: modelData.invoke()
                            }
                        }
                    }
                }
                Rectangle {
                    visible: index < notificationList.count - 1
                    anchors.bottom: parent.bottom; width: parent.width; height: 1
                    color: Qt.alpha(floeTheme.border, 0.3)
                }
            }
        }
    }
    // A banner for a notification that arrives while the panel is closed, as a phone shows one: the
    // newest, near the top edge (below the band on a notched screen), for 5 s of being seen, and a critical one
    // until the notifications are opened. It takes no clicks and never the keyboard (ADR-0014): it sits over an app,
    // so a click there is the app's. To act on a notification, open the Island and its bell, or Super+N.
    PanelWindow {
        id: notificationBanner
        readonly property var notification: root.bannerNotification
        // Only in the plain work view (workViewOnly): Desk, Overview and the switcher would cover it (the
        // surface mapped later is on top), and the panels, search and the app menu sit where it does.
        // A notification the app closes is destroyed, which empties the property, so the banner leaves.
        visible: !!notification && root.workViewOnly
        anchors.top: true
        implicitWidth: Math.max(0, Math.min(370, screen.width - 24))
        implicitHeight: Math.max(bannerText.implicitHeight, 44) + 24
        margins.top: root.topInset(screen)
        mask: Region {}
        color: "transparent"; exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        onVisibleChanged: if (visible && root.motionStandard) bannerEnter.restart()
        ParallelAnimation {
            id: bannerEnter
            NumberAnimation { target: bannerCard; property: "opacity"; from: 0; to: 1; duration: root.motionStandard; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
            NumberAnimation { target: bannerCard; property: "y"; from: -8; to: 0; duration: root.motionStandard; easing.type: Easing.BezierSpline; easing.bezierCurve: root.standardCurve }
        }
        Rectangle {
            id: bannerCard
            width: parent.width; height: parent.height; radius: 19
            color: floeTheme.surface; border.width: 1
            border.color: Qt.alpha(floeTheme.border, 0.5)
            Accessible.role: Accessible.AlertMessage
            Accessible.name: notificationBanner.notification ? notificationBanner.notification.appName + ": "
                + notificationBanner.notification.summary : ""
            Accessible.description: notificationBanner.notification ? notificationBanner.notification.body : ""
            Column {
                id: bannerText
                x: 23; y: 12; width: parent.width - 46; spacing: 2
                SectionLabel {
                    visible: !!notificationBanner.notification && notificationBanner.notification.appName !== ""
                    width: parent.width; elide: Text.ElideRight
                    text: notificationBanner.notification ? notificationBanner.notification.appName.toUpperCase() : ""
                }
                Text {
                    width: parent.width; maximumLineCount: 2; wrapMode: Text.Wrap; elide: Text.ElideRight
                    text: notificationBanner.notification ? notificationBanner.notification.summary : ""; textFormat: Text.PlainText
                    color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                }
                Text {
                    visible: text !== ""
                    width: parent.width; maximumLineCount: 2; wrapMode: Text.Wrap; elide: Text.ElideRight
                    text: notificationBanner.notification ? notificationBanner.notification.body : ""; textFormat: Text.PlainText
                    color: floeTheme.textSecondary; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                }
            }
        }
    }
    // The edge strip of each plain screen (ADR-0014): one row of pixels along the top edge, drawn as nothing. The
    // pointer pushed against the edge rests there, and after 150 ms the Island opens on that screen; a press there
    // opens it at once. Row 1 and below are the app's. A screen with a band has none: the band is the shell's.
    property string edgeHoveredScreen: ""
    property string pillHoveredScreen: ""
    Variants {
        id: edgeStrips
        model: Quickshell.screens
        PanelWindow {
            id: edgeStrip
            required property var modelData
            readonly property bool hovered: edgeArea.containsMouse
            screen: modelData
            // Not while a surface is open (ADR-0025 rule 2): the strip is mapped again after the screen's catcher each
            // time it shows, so it is above it, and a rest or a press there would open the Island over the surface
            // instead of the press closing it.
            visible: !root.bandFor(modelData) && !root.workCovered && !root.switcherOpen && !root.searchOpen && !root.overviewOpen
                && !root.surfaceCatching
            onVisibleChanged: {
                if (!visible && root.edgeHoveredScreen === modelData.name) {
                    root.edgeHiddenUnderPointer(modelData.name)
                    root.edgeHoveredScreen = ""
                }
                if (visible && root.edgeDisarmedScreen === modelData.name) edgeDisarmCheck.restart()
            }
            anchors { top: true; left: true; right: true }
            implicitHeight: 1
            color: "transparent"; exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "flow-edge"
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            MouseArea {
                id: edgeArea
                anchors.fill: parent; hoverEnabled: true
                onContainsMouseChanged: {
                    if (containsMouse) {
                        root.edgeHoveredScreen = edgeStrip.modelData.name
                        if (root.edgeDisarmedScreen !== edgeStrip.modelData.name) edgeDwell.restart()
                    } else {
                        edgeDwell.stop()
                        if (root.edgeHoveredScreen === edgeStrip.modelData.name) root.edgeHoveredScreen = ""
                        // A leave because the strip hid under the pointer (Qt sends one as the window hides), as
                        // onVisibleChanged sees when it runs first; a real leave ends the disarm.
                        if (!edgeStrip.visible) root.edgeHiddenUnderPointer(edgeStrip.modelData.name)
                        else if (root.edgeDisarmedScreen === edgeStrip.modelData.name) root.edgeDisarmedScreen = ""
                    }
                }
                // A press is a click: the Island takes the keyboard (ADR-0025), also when the edge had opened it already.
                onPressed: {
                    if (!(root.islandOpen && root.islandScreenName === edgeStrip.modelData.name)) root.openIsland(edgeStrip.modelData.name, "press")
                    else if (root.islandOpenedBy === "edge") root.islandOpenedBy = "press"
                }
            }
            Timer {
                id: edgeDwell; interval: root.islandDwell
                onTriggered: if (edgeArea.containsMouse && !(root.islandOpen && root.islandScreenName === edgeStrip.modelData.name))
                    root.openIsland(edgeStrip.modelData.name, "edge")
            }
        }
    }
    // The opened Island on a plain screen: a card floating 6 px below the top edge, round on every corner, so it never
    // fakes a camera notch (§7.4). Its surface starts at the edge, so the way down from the strip stays on it. It
    // closes 500 ms after the pointer has left it (and the strip, the pill and the App button), once whatever it
    // opened has closed; 1.5 s if the pointer has not yet been on it, for the way across from a push far to one side.
    // A FloeSurface (ADR-0025). Opened by Super+B, a press on the strip or the clock pill, it takes the keyboard (Escape
    // closes it, the arrows move along and between its rows) and a click anywhere else closes it and goes no further:
    // the keyboard is never left with an Island the user has stopped looking at. Opened by the pointer resting at the
    // edge it asks for no keys, so brushing the edge never takes typing from the app, until a press on it: that is a
    // click, and it takes the keyboard as above. (Not Niri's on-demand keyboard: Niri gives that to a layer as it maps.)
    property double islandShownAt: 0
    FloeSurface {
        id: workIsland
        surfaceName: "island"
        open: root.islandOpen
        asksKeys: root.islandOpenedBy !== "edge"
        // Its buttons open the panels, Search and the app menu over it; a click on them switches directly.
        catchWhenCovered: false
        screen: root.islandScreen || root.workScreen
        visible: root.islandOpen && !!root.islandScreen && !root.workCovered
        anchors.top: true
        implicitWidth: islandCard.width
        implicitHeight: islandCard.height + 6
        onVisibleChanged: {
            root.islandShownAt = 0
            // Super+B's Island waits for the pointer to come to it; the others were opened where the pointer is.
            islandAway.entered = root.islandOpenedBy !== "shortcut"
            islandAway.reached = false
        }
        Connections {
            target: islandCard.Window.window
            function onFrameSwapped() { if (workIsland.visible && !root.islandShownAt) root.islandShownAt = Date.now() }
        }
        Item {
            // The whole surface, from the top edge down: a pointer resting on rows 0 to 5, above the card, is on it.
            // Only there, though: the card is above this item, not inside it, and its buttons take the hover, so
            // over a button this handler sees nothing. islandAway counts the card's own handler too (their ancestor).
            anchors.fill: parent
            HoverHandler { id: islandSurfaceHover }
            // Pointer handlers see a press before the items under it do, its buttons' included, and this one takes no
            // grab: the press still reaches the button.
            PointHandler { onActiveChanged: if (active && root.islandOpenedBy === "edge") root.islandOpenedBy = "press" }
        }
        Rectangle {
            id: islandCard
            x: Math.round((parent.width - width) / 2)
            y: 6
            width: Math.min(implicitWidth, (workIsland.screen ? workIsland.screen.width : 1280) - 16); height: implicitHeight
            HoverHandler { id: islandHover }
            implicitWidth: islandColumn.implicitWidth + 12; implicitHeight: islandColumn.implicitHeight
            radius: 22; color: floeTheme.canvas
            border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.55)
            Item {
                id: islandFocus
                anchors.fill: parent
                Column {
                    id: islandColumn
                    anchors.horizontalCenter: parent.horizontalCenter
                    // Its system controls (as Desk's and Overview's islands), then the work: Overview and Desk,
                    // the space's place and the way along it, a Group's apps or a Layer's actions.
                    SystemIsland { id: workIslandContent; flat: true; anchors.horizontalCenter: parent.horizontalCenter; room: workIsland.screen ? workIsland.screen.width - 40 : 1240 }
                    Rectangle { width: parent.width - 24; height: 1; anchors.horizontalCenter: parent.horizontalCenter; color: Qt.alpha(floeTheme.border, 0.35) }
                    Item {
                        id: islandWork
                        anchors.horizontalCenter: parent.horizontalCenter
                        implicitWidth: islandWorkRow.implicitWidth; implicitHeight: islandWorkRow.implicitHeight
                        width: implicitWidth; height: implicitHeight
                        Row {
                            id: islandWorkRow
                            IslandButton {
                                // Paused saving, kept in view: a click opens Quick settings' row (Save session, Why).
                                id: islandSavingPaused
                                visible: root.savingPaused
                                implicitHeight: 44; text: "Saving paused"
                                Accessible.name: "Automatic saving is paused: show why and Save session"
                                contentItem: Text {
                                    text: islandSavingPaused.text; textFormat: Text.PlainText; color: floeTheme.warning
                                    font.pixelSize: 13; font.weight: Font.DemiBold; font.family: floeTheme.interfaceFont
                                    verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
                                }
                                onClicked: root.quickSettingsOpen = true
                            }
                            Rectangle { visible: islandSavingPaused.visible; width: 1; height: 20; anchors.verticalCenter: parent.verticalCenter; color: Qt.alpha(floeTheme.border, 0.5) }
                            IslandButton {
                                id: islandOverview
                                implicitHeight: 44; text: "Overview"
                                Accessible.name: "Show Overview"
                                onClicked: root.toggleSpacesOverview()
                            }
                            IslandButton {
                                id: islandDesk
                                implicitHeight: 44; text: "Desk"
                                Accessible.name: "Open Floe Desk"
                                onClicked: root.toggleDesk()
                            }
                            Rectangle { visible: islandPosition.visible; width: 1; height: 20; anchors.verticalCenter: parent.verticalCenter; color: Qt.alpha(floeTheme.border, 0.5) }
                            Row {
                                // The space's place in this display's Flow, and the way along it.
                                id: islandPosition
                                visible: !!root.activeSpace && !root.activeLayer
                                IslandButton {
                                    width: 44; implicitHeight: 44; glyph: "left"; text: "‹"
                                    enabled: root.activeSpaceIndex > 0
                                    Accessible.name: "Previous space"
                                    onClicked: root.spaceAction("navigate", "left")
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: (root.activeSpaceIndex < 9 ? "0" : "") + (root.activeSpaceIndex + 1) + " / " + (root.displaySpaces.length < 10 ? "0" : "") + root.displaySpaces.length
                                    textFormat: Text.PlainText; color: floeTheme.textPrimary; font.pixelSize: 13; font.letterSpacing: 0.5
                                    font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                                    Accessible.name: "Space " + (root.activeSpaceIndex + 1) + " of " + root.displaySpaces.length
                                }
                                IslandButton {
                                    width: 44; implicitHeight: 44; glyph: "right"; text: "›"
                                    enabled: root.activeSpaceIndex >= 0 && root.activeSpaceIndex < root.displaySpaces.length - 1
                                    Accessible.name: "Next space"
                                    onClicked: root.spaceAction("navigate", "right")
                                }
                            }
                            Rectangle { visible: islandGroup.visible || islandLayer.visible; width: 1; height: 20; anchors.verticalCenter: parent.verticalCenter; color: Qt.alpha(floeTheme.border, 0.5) }
                            Row {
                                // A Group's apps: the focused one selected, a click focuses another.
                                id: islandGroup
                                visible: !root.activeLayer && !!(root.activeSpace && root.activeSpace.group_id)
                                spacing: 2
                                SectionLabel { anchors.verticalCenter: parent.verticalCenter; leftPadding: 10; rightPadding: 4; text: "GROUP" }
                                Repeater {
                                    model: workIsland.visible && islandGroup.visible ? root.activeSpace.members : []
                                    IslandButton {
                                        required property var modelData
                                        width: Math.min(148, Math.max(64, implicitWidth)); implicitHeight: 44
                                        selected: modelData.active
                                        text: (modelData.app_name || modelData.label).slice(0, 16)
                                        Accessible.name: (modelData.active ? "Focused: " : "Focus ") + (modelData.app_name || modelData.label) + " in Group " + root.activeSpace.label
                                        onClicked: if (!modelData.active) root.spaceAction("focus-window", String(modelData.id))
                                    }
                                }
                            }
                            Row {
                                // A Layer's actions.
                                id: islandLayer
                                visible: !!root.activeLayer
                                spacing: 4
                                SectionLabel { anchors.verticalCenter: parent.verticalCenter; leftPadding: 10; rightPadding: 4; text: "LAYER" }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter; rightPadding: 6
                                    width: Math.min(implicitWidth, 160); elide: Text.ElideRight
                                    text: root.activeLayer ? (root.activeLayer.app_name || root.activeLayer.label).slice(0, 24) : ""
                                    textFormat: Text.PlainText; color: floeTheme.textPrimary; font.weight: Font.DemiBold; font.pixelSize: 13; font.family: floeTheme.interfaceFont
                                }
                                IslandButton {
                                    implicitHeight: 44; text: "Make space"
                                    Accessible.name: "Make space: this Layer becomes a space of its own"
                                    onClicked: root.spaceAction("layer-to-space", String(root.activeLayer.id))
                                }
                                IslandButton {
                                    implicitHeight: 44; variant: "danger"; text: "Close"
                                    Accessible.name: "Close this Layer; the app is asked to close and the space under it stays as it is"
                                    onClicked: root.spaceAction("close-layer", String(root.activeLayer.id))
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    Timer {
        id: islandAway; interval: 100; repeat: true
        running: root.islandOpen && !root.islandHeld
        property int away: 0
        property bool entered: true
        // Whether the pointer has been on the Island itself since it opened. Until then it may be on its way from
        // the strip, which spans the screen's width, to the card in the middle: pushed at the edge far to one side,
        // that is a few hundred pixels off both surfaces, so it gets 1.5 s rather than 500 ms.
        property bool reached: false
        onRunningChanged: away = 0
        onTriggered: {
            // The card counts as well as the surface: over the card's buttons only the card's handler sees the pointer.
            const onIsland = islandHover.hovered || islandSurfaceHover.hovered
            const here = onIsland || appMenuButton.hovered
                || (!!root.islandScreenName && [root.edgeHoveredScreen, root.catcherEdgeScreen, root.pillHoveredScreen].includes(root.islandScreenName))
            if (onIsland) reached = true
            if (here) { away = 0; entered = true; return }
            if (!entered) return
            if (++away >= (reached ? 5 : 15)) root.closeIsland()
        }
    }
    // The in-use capsule (ADR-0023, amending ADR-0014): while an app uses the camera, the microphone or the screen, a
    // small capsule of their glyphs rests at the top centre of each plain screen, 3 px below the edge, over apps and
    // fullscreen ones, and takes no clicks (an empty input region: a click there is the app's). The Island, which opens
    // right there, says which app; it hides the capsule on its screen. Desk and Overview show the glyphs in their own
    // top row, the clock pill and a notched screen's band in theirs. A banner hangs below it (topInset).
    Variants {
        id: inUseCapsules
        model: Quickshell.screens
        PanelWindow {
            id: inUseCapsule
            required property var modelData
            screen: modelData
            visible: root.inUseCapsuleOn(modelData)
            anchors.top: true
            margins.top: 3
            implicitWidth: capsuleGlyphs.width + 20; implicitHeight: 18
            mask: Region {}
            color: "transparent"; exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "flow-in-use"
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            Rectangle {
                anchors.fill: parent; radius: height / 2
                color: Qt.alpha(floeTheme.canvas, 0.92); border.width: 1; border.color: Qt.alpha(floeTheme.border, 0.6)
                InUseGlyphs { id: capsuleGlyphs; anchors.centerIn: parent; size: 12 }
            }
        }
    }
    // The clock pill (Settings: off by default, the main display only, or every display): small, 4 px below the top
    // edge of a plain screen, taking clicks only on itself, which open the Island there. A screen with a band shows
    // the clock in it instead.
    Variants {
        id: clockPills
        model: Quickshell.screens
        PanelWindow {
            id: clockPill
            required property var modelData
            screen: modelData
            visible: root.pillShown(modelData)
            // For tests/niri_call_smoke.py (in_use): it carries the glyphs of the devices in use.
            readonly property bool showsInUse: visible && pillInUse.visible
            anchors.top: true
            margins.top: 4
            implicitWidth: pillLabel.width + 20 + (pillInUse.visible ? pillInUse.width + 6 : 0); implicitHeight: 22
            color: "transparent"; exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "flow-clock-pill"
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            Rectangle {
                anchors.fill: parent; radius: height / 2
                color: Qt.alpha(floeTheme.canvas, 0.9); border.width: 1
                border.color: pillArea.containsMouse ? Qt.alpha(floeTheme.accent, 0.7) : Qt.alpha(floeTheme.border, 0.5)
                InUseGlyphs {
                    // The devices in use (ADR-0023): the pill carries them where it shows, instead of the capsule.
                    id: pillInUse
                    anchors { left: parent.left; leftMargin: 9; verticalCenter: parent.verticalCenter }
                    size: 12
                }
                Text {
                    // The time, and the newest activity's owner and progress while one runs.
                    id: pillLabel
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: pillInUse.visible ? (pillInUse.width + 6) / 2 : 0
                    readonly property var activity: root.activities.length ? root.activities[0] : null
                    width: Math.min(implicitWidth, 220); elide: Text.ElideRight
                    text: Qt.formatTime(clock.date, "hh:mm") + (activity ? "  ·  " + activity.owner
                        + (activity.progress >= 0 ? " " + Math.round(activity.progress * 100) + "%" : " …") : "")
                    textFormat: Text.PlainText; color: floeTheme.textPrimary
                    font.pixelSize: 12; font.weight: Font.Medium; font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                }
            }
            MouseArea {
                id: pillArea
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: {
                    if (containsMouse) root.pillHoveredScreen = clockPill.modelData.name
                    else if (root.pillHoveredScreen === clockPill.modelData.name) root.pillHoveredScreen = ""
                }
                onClicked: root.openIsland(clockPill.modelData.name, "pill")
                Accessible.role: Accessible.Button
                Accessible.name: pillLabel.text + ": open the Island"
            }
        }
    }
    // The band of a notched MacBook (ADR-0014, spec §7.3): the rows beside the camera, black like the cutout, kept from
    // windows by an exclusive zone, so apps get the rectangle Asahi gives them by default. The Island lives here: Desk
    // and Apps at the left (after the App button, when it shows), the space's place and an activity left of the
    // camera, the clock, notifications and quick settings right of it. In the guest there is no hole, so a simulated
    // band draws the cutout's outline and lens.
    Variants {
        id: bands
        model: Quickshell.screens
        PanelWindow {
            id: band
            required property var modelData
            readonly property var geometry: root.bandFor(modelData)
            readonly property real h: geometry ? geometry.height : 1
            // For tests/niri_call_smoke.py (in_use): it carries the glyphs of the devices in use.
            readonly property bool showsInUse: visible && bandInUse.visible
            readonly property real side: geometry ? geometry.cutout / 2 + 10 : 0
            screen: modelData
            visible: !!geometry
            anchors { top: true; left: true; right: true }
            implicitHeight: h
            exclusiveZone: geometry ? geometry.height : 0
            color: floeTheme.bandFill
            WlrLayershell.layer: WlrLayer.Top
            WlrLayershell.namespace: "flow-band"
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            Item {
                // The simulated cutout: square at the panel's edge, rounded below.
                visible: !!band.geometry && band.geometry.simulated
                anchors.horizontalCenter: parent.horizontalCenter
                width: band.geometry ? band.geometry.cutout : 0; height: band.h
                Rectangle {
                    anchors.fill: parent; color: floeTheme.bandFill
                    topLeftRadius: 0; topRightRadius: 0
                    bottomLeftRadius: band.geometry ? band.geometry.radius : 0; bottomRightRadius: band.geometry ? band.geometry.radius : 0
                    border.width: 1; border.color: floeTheme.bandCutoutEdge
                }
                Rectangle {
                    anchors.centerIn: parent
                    width: Math.max(6, Math.round(band.h * 0.22)); height: width; radius: width / 2
                    color: floeTheme.bandLens; border.width: 1; border.color: floeTheme.bandLensEdge
                }
            }
            Row {
                anchors { left: parent.left; leftMargin: appMenuTrigger.visible && appMenuTrigger.screen === band.modelData ? appMenuTrigger.implicitWidth + 16 : 6 }
                height: band.h
                BandButton {
                    band: band.h; text: "floe."; open: root.deskOpen
                    Accessible.name: root.deskOpen ? "Floe: return to work" : "Open Floe Desk"
                    onClicked: root.toggleDesk()
                }
                BandButton {
                    band: band.h; text: root.searchOpen ? "Close" : "Apps"; open: root.searchOpen
                    Accessible.name: root.searchOpen ? "Close search and apps" : "Open apps"
                    onClicked: { if (root.searchOpen) { root.closeLauncher(); root.closeSearch() } else root.openApps() }
                }
                BandButton {
                    band: band.h; text: "Overview"; open: root.spacesOverviewOpen
                    Accessible.name: "Show Overview"
                    onClicked: root.toggleSpacesOverview()
                }
            }
            Row {
                anchors { right: parent.horizontalCenter; rightMargin: band.side }
                height: band.h; spacing: 4
                Repeater {
                    // A Group's apps, the focused one marked; a Layer's actions.
                    model: band.visible && !root.activeLayer && root.activeSpace && root.activeSpace.group_id ? root.activeSpace.members : []
                    BandButton {
                        required property var modelData
                        band: band.h; open: modelData.active
                        text: (modelData.app_name || modelData.label).slice(0, 14)
                        Accessible.name: (modelData.active ? "Focused: " : "Focus ") + (modelData.app_name || modelData.label) + " in Group " + root.activeSpace.label
                        onClicked: if (!modelData.active) root.spaceAction("focus-window", String(modelData.id))
                    }
                }
                BandButton {
                    visible: !!root.activeLayer; band: band.h; text: "Make space"
                    Accessible.name: "Make space: this Layer becomes a space of its own"
                    onClicked: root.spaceAction("layer-to-space", String(root.activeLayer.id))
                }
                BandButton {
                    visible: !!root.activeLayer; band: band.h; text: "Close"
                    Accessible.name: "Close this Layer; the app is asked to close and the space under it stays as it is"
                    onClicked: root.spaceAction("close-layer", String(root.activeLayer.id))
                }
                Text {
                    // The newest activity, short: who it is from and its progress.
                    visible: root.activities.length > 0
                    anchors.verticalCenter: parent.verticalCenter; rightPadding: 6
                    width: Math.min(implicitWidth, Math.max(0, band.width / 2 - band.side - 180)); elide: Text.ElideRight
                    text: root.activities.length ? root.activityText(root.activities[0]) : ""; textFormat: Text.PlainText
                    color: floeTheme.bandText; font.pixelSize: Math.max(12, Math.round(band.h * 0.38)); font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                }
                BandButton {
                    visible: !!root.activeSpace && !root.activeLayer; band: band.h; glyph: "left"; text: "‹"
                    enabled: root.activeSpaceIndex > 0; Accessible.name: "Previous space"
                    onClicked: root.spaceAction("navigate", "left")
                }
                Text {
                    visible: !!root.activeSpace && !root.activeLayer
                    anchors.verticalCenter: parent.verticalCenter
                    text: (root.activeSpaceIndex < 9 ? "0" : "") + (root.activeSpaceIndex + 1) + " / " + (root.displaySpaces.length < 10 ? "0" : "") + root.displaySpaces.length
                    textFormat: Text.PlainText; color: floeTheme.bandMuted; font.pixelSize: Math.max(12, Math.round(band.h * 0.38))
                    font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                    Accessible.name: "Space " + (root.activeSpaceIndex + 1) + " of " + root.displaySpaces.length
                }
                BandButton {
                    visible: !!root.activeSpace && !root.activeLayer; band: band.h; glyph: "right"; text: "›"
                    enabled: root.activeSpaceIndex >= 0 && root.activeSpaceIndex < root.displaySpaces.length - 1
                    Accessible.name: "Next space"
                    onClicked: root.spaceAction("navigate", "right")
                }
            }
            Row {
                anchors { left: parent.horizontalCenter; leftMargin: band.side }
                height: band.h; spacing: 2
                InUseGlyphs {
                    // The devices in use (ADR-0023): beside the camera, as the band holds the rest of the Island.
                    id: bandInUse
                    anchors.verticalCenter: parent.verticalCenter; rightPadding: 6
                    size: Math.max(14, Math.round(band.h * 0.42))
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter; rightPadding: 6
                    text: Qt.formatTime(clock.date, "hh:mm"); textFormat: Text.PlainText; color: floeTheme.bandText
                    font.pixelSize: Math.max(12, Math.round(band.h * 0.42)); font.weight: Font.Medium
                    font.family: floeTheme.interfaceFont; font.features: { "tnum": 1 }
                }
                BandButton {
                    id: bandBell
                    band: band.h; glyph: "bell"; open: root.notificationsOpen
                    Accessible.name: notificationServer.trackedNotifications.values.length
                        ? "Notifications, " + notificationServer.trackedNotifications.values.length + " waiting" : "Notifications"
                    onClicked: root.toggleNotifications()
                    Rectangle {
                        visible: notificationServer.trackedNotifications.values.length > 0
                        x: parent.width / 2 + 3; y: Math.max(2, band.h * 0.18); width: 7; height: 7; radius: 3.5
                        color: floeTheme.bandFocus; border.width: 1.5; border.color: floeTheme.bandFill
                    }
                }
                BandButton {
                    band: band.h; glyph: "sliders"; open: root.quickSettingsOpen; Accessible.name: "Quick settings"
                    onClicked: root.toggleQuickSettings()
                }
            }
        }
    }
    // Panels and the app menu go where the opened Island is, else where Niri's focus is.
    readonly property var panelScreen: islandOpen && islandScreen ? islandScreen : workScreen
    readonly property real panelTop: !bandFor(panelScreen) && islandOpen ? islandCard.height + 12 : topInset(panelScreen)
    // Below the band on a notched screen, else near the top: where panels and the banner hang.
    function topInset(screen) {
        const geometry = bandFor(screen)
        return geometry ? geometry.height + 8 : inUseCapsuleOn(screen) ? 3 + 18 + 6 : 8
    }
    PanelWindow {
        // Temporary feedback for shortcuts and Group focus changes; it never takes keyboard focus.
        visible: root.toast !== ""
        anchors.bottom: true
        // Above the bottom controls (52 + 8), and above the raised work indicator on narrow screens.
        margins.bottom: screen && screen.width < 560 ? 128 : 68
        implicitWidth: toastText.implicitWidth + 36; implicitHeight: 44
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        Rectangle {
            // The capsule belongs to the island and its bars; feedback is a panel.
            anchors.fill: parent; radius: 14
            color: floeTheme.surfaceRaised; border.width: 1; border.color: floeTheme.borderStrong
            Text {
                id: toastText
                anchors.centerIn: parent
                text: root.toast; textFormat: Text.PlainText
                color: floeTheme.textPrimary; font.pixelSize: 14; font.family: floeTheme.interfaceFont
                Accessible.role: Accessible.AlertMessage; Accessible.name: text
            }
        }
    }
}
