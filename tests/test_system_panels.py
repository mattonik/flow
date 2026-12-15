"""The Island's system panels (quick settings and notifications), read from the shell's source.

This harness cannot render QML or send input, so these are checks of the source text, scoped to
the component or panel each claim is about. They pin the wiring a refactor could silently drop:
- Both panels are SystemPanels: 12 px below the Island, capped to the screen and scrolling beyond
  it, holding the keyboard while shown, and closing on Escape and on their close button, each
  clearing its own flag (not the other panel's).
- Quick settings' rows open what they name and take focus; the Sound row is not a button; the
  volume slider steps 5%, sets the volume, and follows changes made elsewhere without restoring a
  stale value when pressed (Qt 6's default restore mode would).
- Every control in the panels is at least 44 px, the brand's touch minimum.
How the panels look and respond is checked by screenshots in the guest (docs/IMPLEMENTATION_STATUS.md).
"""
import os
from pathlib import Path
import subprocess
import tempfile
import re
import unittest

SHELL = (Path(__file__).parents[1] / "session/shell.qml").read_text()


def block_at(start):
    """The QML object whose opening brace is the first one at or after ``start``."""
    depth = 0
    for i in range(SHELL.index("{", start), len(SHELL)):
        depth += {"{": 1, "}": -1}.get(SHELL[i], 0)
        if depth == 0:
            return SHELL[start:i + 1]
    raise AssertionError("unbalanced braces")


def own(block):
    """The object's own text: its lines without any child object's (or JS block's) body."""
    out, depth = [], 0
    for ch in block[block.index("{") + 1:-1]:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def component(name):
    return block_at(SHELL.index(f"    component {name}: "))


def panel(flag):
    return block_at(SHELL.rindex("    SystemPanel {", 0, SHELL.index(f"        open: root.{flag}")))


def objects(block, type_name):
    """Every ``type_name`` object inside ``block``."""
    base = SHELL.index(block)
    return [block_at(base + m.start()) for m in re.finditer(rf"\b{type_name} \{{", block)]


def function_body(name):
    return block_at(SHELL.index(f"    function {name}("))


class SystemPanelTest(unittest.TestCase):
    def test_a_panel_hangs_below_the_island_and_fits_the_screen(self):
        # Below the opened Island's card (6 px under it), else below a notched screen's band, or the in-use capsule
        # (ADR-0023: 3 px down, 18 px tall), or near the top edge.
        system_panel = own(component("SystemPanel"))
        self.assertIn("margins.top: root.panelTop", system_panel)
        self.assertIn("readonly property real panelTop: !bandFor(panelScreen) && islandOpen ? islandCard.height + 12 : topInset(panelScreen)", SHELL)
        self.assertIn("screen: root.panelScreen", system_panel)
        self.assertIn("return geometry ? geometry.height + 8 : inUseCapsuleOn(screen) ? 3 + 18 + 6 : 8", SHELL)
        self.assertIn("implicitHeight: Math.min(screen.height - 80, panelBody.implicitHeight", system_panel)
        scroller = block_at(SHELL.rindex("ScrollView {", 0, SHELL.index("id: panelScroller")))
        self.assertIn("contentHeight: panelBody.implicitHeight", own(scroller))

    def test_a_shown_panel_holds_the_keyboard_and_escape_or_close_ask_to_close(self):
        # A panel is a FloeSurface (ADR-0025): it is shown while open, holds the keyboard unless a surface is stacked
        # over it, and Escape closes it, or steps back a page in Quick settings.
        system_panel = component("SystemPanel")
        self.assertIn("component SystemPanel: FloeSurface {", system_panel)
        self.assertIn("visible: open", own(system_panel))
        for flag, name in (("quickSettingsOpen", "quick"), ("notificationsOpen", "notifications")):
            self.assertIn(f'surfaceName: "{name}"', own(panel(flag)))
        self.assertIn('hasPage: root.quickPage !== ""', own(panel("quickSettingsOpen")))
        close = block_at(SHELL.rindex("FlowButton {", 0, SHELL.index("id: panelClose")))
        self.assertIn("onClicked: systemPanel.closeRequested()", own(close))
        # Desk, under a panel, Search or the shortcuts sheet, lets it have the keys: it is covered.
        self.assertEqual(SHELL.count("desk: [\"search\", \"shortcuts\", \"quick\", \"notifications\"]"), 1)

    def test_each_panel_closes_itself(self):
        for flag in ("quickSettingsOpen", "notificationsOpen"):
            self.assertIn(f"onCloseRequested: root.{flag} = false", own(panel(flag)))


class QuickSettingsTest(unittest.TestCase):
    def test_rows_open_what_they_name_and_take_focus(self):
        quick = panel("quickSettingsOpen")
        rows = {re.search(r'text: "([^"]+)"', row).group(1): row for row in objects(quick, "PanelRow")}
        self.assertEqual(list(rows), ["Network", "Edit connections", "On-screen keyboard", "Displays", "Bluetooth", "Other Wi-Fi settings",
                                      "Bluetooth settings"])
        self.assertIn("onClicked: root.openDisplaysPage()", rows["Displays"])
        self.assertIn('root.quickPage = "wifi"', rows["Network"])
        self.assertIn('root.quickSettingsOpen = false; root.launchApp(["flow-connection-editor"], "nm\\\\x2dconnection\\\\x2deditor")', rows["Edit connections"])
        self.assertIn('root.quickSettingsOpen = false; root.launchApp(["flow-wifi-settings"], "gnome\\\\x2dwifi\\\\x2dpanel")', rows["Other Wi-Fi settings"])
        self.assertIn('root.launchDesktopPart(["flow-keyboard"], "keyboard"); root.quickSettingsOpen = false', rows["On-screen keyboard"])
        self.assertIn('root.quickPage = "bluetooth"', rows["Bluetooth"])
        self.assertIn("if (keyboard) bluetoothBack.forceActiveFocus()", rows["Bluetooth"])
        self.assertIn("onClicked: root.openBluetoothSettings()", rows["Bluetooth settings"])
        opener = function_body("openBluetoothSettings")
        self.assertIn('launchApp(["flow-bluetooth-settings"], "gnome\\\\x2dbluetooth\\\\x2dpanel")', opener)
        self.assertLess(opener.index("quickSettingsOpen = false"), opener.index("launchApp("))
        row = own(component("PanelRow"))
        self.assertIn("focusPolicy: Qt.StrongFocus", row)
        self.assertIn("Keys.onReturnPressed: panelRow.clicked()", row)
        self.assertIn('PanelValue { width: parent.width; text: "Sound"', quick)
        self.assertTrue(component("PanelValue").startswith("    component PanelValue: Item {"))

    def test_the_volume_slider_steps_sets_and_follows_the_volume(self):
        slider = own(component("VolumeSlider"))
        self.assertIn("from: 0; to: 1; stepSize: 0.05", slider)
        self.assertIn("focusPolicy: Qt.StrongFocus", slider)
        self.assertIn("onMoved: microphone ? root.setMicVolume(value) : root.setVolume(value)", slider)
        binding = re.search(r"Binding on value \{([^}]*)\}", component("VolumeSlider")).group(1)
        self.assertIn("value: volumeSlider.ready ? volumeSlider.node.audio.volume : 0", binding)
        self.assertIn("readonly property var node: microphone ? root.audioSource : root.audioSink", slider)
        self.assertIn("readonly property bool ready: microphone ? root.micAvailable : root.audioAvailable", slider)
        self.assertIn("when: !volumeSlider.pressed", binding)
        self.assertIn("restoreMode: Binding.RestoreNone", binding)
        self.assertIn("audioSink.audio.volume = Math.max(0, Math.min(1, level))", function_body("setVolume"))
        self.assertIn("audioSink.audio.muted = !audioSink.audio.muted", function_body("toggleMute"))
        quick = panel("quickSettingsOpen")
        self.assertIn("VolumeSlider {", quick)
        self.assertIn("onClicked: root.toggleMute()", quick)

    def test_the_microphone_row_is_the_volume_row_on_the_default_source(self):
        self.assertIn("readonly property var audioSource: Pipewire.ready ? Pipewire.defaultAudioSource : null", SHELL)
        self.assertIn("readonly property bool micAvailable: !!(audioSource && audioSource.audio)", SHELL)
        status = re.search(r"readonly property string micStatus: ([^\n]+\n[^\n]+)", SHELL).group(1)
        self.assertIn('!Pipewire.ready ? "Checking audio…" : !micAvailable ? "No microphone"', status)
        self.assertIn('Math.round(audioSource.audio.volume * 100) + "%" + (audioSource.audio.muted ? " · muted" : "")', status)
        self.assertIn('(btAudioName(audioSource) ? " · " + btAudioName(audioSource) : "")', status)
        # One tracker keeps both nodes bound, or their volume and mute are never read.
        self.assertIn("PwObjectTracker { objects: [root.audioSink, root.audioSource].filter(node => !!node) }", SHELL)
        self.assertEqual(SHELL.count("PwObjectTracker {"), 1)
        self.assertIn("audioSource.audio.volume = Math.max(0, Math.min(1, level))", function_body("setMicVolume"))
        self.assertIn("audioSource.audio.muted = !audioSource.audio.muted", function_body("toggleMicMute"))
        for name in ("setMicVolume", "toggleMicMute"):  # no source: say so, write nothing
            self.assertLess(function_body(name).index("!micAvailable"), function_body(name).index("audioSource.audio"))
        quick = panel("quickSettingsOpen")
        self.assertIn('PanelValue { width: parent.width; text: "Microphone"; value: root.micStatus }', quick)
        slider = next(b for b in objects(quick, "VolumeSlider") if "id: micSlider" in b)
        self.assertIn("microphone: true", own(slider))
        button = next(b for b in objects(quick, "FlowButton") if "id: micMuteButton" in b)
        self.assertIn("enabled: root.micAvailable", button)
        self.assertIn('text: root.micAvailable && root.audioSource.audio.muted ? "Unmute" : "Mute"', button)
        self.assertIn("onClicked: root.toggleMicMute()", button)
        self.assertIn('Accessible.name: microphone ? "Microphone level" : "Volume"', own(component("VolumeSlider")))
        self.assertIn('Accessible.name: text + " microphone"', button)

    def test_the_bluetooth_row_reads_and_writes_the_default_adapter(self):
        self.assertIn("import Quickshell.Bluetooth\n", SHELL)
        self.assertIn("readonly property var btAdapter: Bluetooth.defaultAdapter", SHELL)
        self.assertIn("readonly property bool btAvailable: !!btAdapter", SHELL)
        self.assertIn("btAdapter.devices.values.filter(device => device.connected)", SHELL)
        status = re.search(r"readonly property string btStatus: ([^\n]+\n[^\n]+)", SHELL).group(1)
        self.assertIn('!btAvailable ? "No Bluetooth" : !btAdapter.enabled ? "Off" : btConnected.length === 0 ? "On" :', status)
        self.assertIn('btConnected.length === 1 ? "On · " + (btConnected[0].name', status)
        self.assertIn('"On · " + btConnected.length + " connected"', status)
        self.assertIn("btAdapter.enabled = !btAdapter.enabled", function_body("toggleBluetooth"))
        body = function_body("toggleBluetooth")  # no adapter: say so, write nothing
        self.assertLess(body.index("!btAvailable"), body.index("btAdapter.enabled ="))
        quick = panel("quickSettingsOpen")
        row = next(r for r in objects(quick, "PanelRow") if "id: bluetoothRow" in r)
        self.assertIn('width: parent.width - bluetoothButton.width - parent.spacing; text: "Bluetooth"; value: root.btStatus', row)
        button = next(b for b in objects(quick, "FlowButton") if "id: bluetoothButton" in b)
        self.assertIn("enabled: root.btAvailable", button)
        self.assertIn('text: root.btAvailable && root.btAdapter.enabled ? "Off" : "On"', button)
        self.assertIn("onClicked: root.toggleBluetooth()", button)
        self.assertIn('Accessible.name: "Turn Bluetooth " + text.toLowerCase()', button)
        self.assertIn("function bluetooth_view(): string", SHELL)

    def test_the_battery_row_reads_upowers_display_device_and_hides_without_a_laptop_battery(self):
        self.assertIn("import Quickshell.Services.UPower\n", SHELL)
        self.assertIn("readonly property var battery: UPower.displayDevice", SHELL)
        self.assertIn("readonly property bool batteryAvailable: !!battery && battery.isLaptopBattery", SHELL)
        status = re.search(r"readonly property string batteryStatus: ([^\n]+\n[^\n]+\n[^\n]+)", SHELL).group(1)
        self.assertIn('!batteryAvailable ? "" : Math.round(battery.percentage * 100) + "%"', status)  # 0-1 in Quickshell 0.3.2
        self.assertIn('battery.state === UPowerDeviceState.Charging ? " · charging"', status)
        self.assertIn('battery.state === UPowerDeviceState.FullyCharged ? " · full"', status)
        self.assertIn('battery.state === UPowerDeviceState.Discharging && Math.round(battery.timeToEmpty / 60) > 0 ? " · " + batteryTime(battery.timeToEmpty) + " left"', status)
        time = function_body("batteryTime")
        self.assertIn("Math.round(seconds / 60)", time)
        self.assertIn('Math.floor(minutes / 60) + " h" + (minutes % 60 ? " " + minutes % 60 + " min" : "")', time)
        quick = panel("quickSettingsOpen")
        row = next(line for line in quick.splitlines() if "id: batteryRow" in line)
        self.assertIn('visible: root.batteryAvailable', row)
        self.assertIn('text: "Battery"; value: root.batteryStatus', row)
        self.assertNotIn("FlowButton", row)  # a value, not a button
        self.assertLess(quick.index("id: bluetoothButton"), quick.index("id: batteryRow"))
        self.assertIn("function battery_view(): string", SHELL)

    def test_a_low_battery_warns_once_per_level_and_charging_resets_and_takes_it_back(self):
        # Quickshell 0.3.2's UPowerDevice has no WarningLevel: the level is the percentage against UPower's thresholds
        # (test_the_battery_thresholds_come_from_upowers_options).
        self.assertIn("readonly property real batteryLowPercent: batteryThresholds.low", SHELL)
        self.assertIn("readonly property real batteryCriticalPercent: batteryThresholds.critical", SHELL)
        level = re.search(r"readonly property int batteryLevel: ([^\n]+\n[^\n]+)", SHELL).group(1)
        self.assertIn("!batteryAvailable || !battery.ready || battery.state !== UPowerDeviceState.Discharging ? 0", level)
        self.assertIn("battery.percentage * 100 <= batteryCriticalPercent ? 2 : battery.percentage * 100 <= batteryLowPercent ? 1 : 0", level)
        self.assertIn("battery.state === UPowerDeviceState.Charging || battery.state === UPowerDeviceState.FullyCharged", SHELL)
        check = function_body("checkBatteryWarning")
        self.assertIn("if (batteryCharging) {\n            batteryWarned = 0", check)  # plugging in resets
        self.assertIn("n.appName === batteryWarningApp) n.dismiss()", check)  # and takes the warning back
        self.assertIn("if (batteryLevel <= batteryWarned) return\n        batteryWarned = batteryLevel", check)  # once per level
        self.assertIn("const critical = batteryLevel === 2", check)
        self.assertIn('"urgency", "y", critical ? "2" : "1"', check)  # critical stays until seen
        self.assertIn("The computer will soon sleep or turn off", check)
        self.assertIn('process.command = ["busctl", "--user", "--", "call", "org.freedesktop.Notifications"', check)  # the shell's own server; "--" so the -1 timeout is not an option
        self.assertIn("if (code !== 0) { console.warn(\"battery warning: busctl exited \" + code); if (root.batteryWarned === 2) root.batteryWarned = 1 }", SHELL)  # a failed call does not use up the level
        self.assertIn("onBatteryLevelChanged: checkBatteryWarning()", SHELL)
        self.assertIn("onBatteryChargingChanged: checkBatteryWarning()", SHELL)
        completed = re.search(r"    Component.onCompleted: \{\n([^\n]+)", SHELL).group(1)
        self.assertIn("checkBatteryWarning()", completed)  # a restart at a low level warns again
        self.assertIn("function inbox(): string", SHELL)

    def test_the_battery_thresholds_come_from_upowers_options(self):
        module = (Path(__file__).parents[1] / "modules/flow.nix").read_text()
        launcher = module.split('shellLauncher = pkgs.writeShellScriptBin "flow-shell"')[1].split("exec ${lib.getExe pkgs.quickshell}")[0]
        self.assertIn("export FLOW_BATTERY_LOW=${toString config.services.upower.percentageLow}\n", launcher)
        self.assertIn("export FLOW_BATTERY_CRITICAL=${toString config.services.upower.percentageCritical}\n", launcher)
        thresholds = re.search(r"readonly property var batteryThresholds: \{\n(.*?)\n    \}\n", SHELL, re.S).group(1)
        self.assertIn('const defaults = { low: 20, critical: 5 }', thresholds)  # a shell without the launcher
        self.assertIn('Quickshell.env(name)', thresholds)
        self.assertIn('read("FLOW_BATTERY_LOW")', thresholds)
        self.assertIn('read("FLOW_BATTERY_CRITICAL")', thresholds)
        self.assertIn("/^[0-9]+(\\.[0-9]+)?$/.test(text) && Number(text) <= 100) return Number(text)", thresholds)  # not a number, or out of 0-100
        self.assertIn("if (low === null || critical === null) {", thresholds)  # one set, the other not: the defaults
        self.assertIn("if (critical >= low) {", thresholds)  # critical must be below low
        self.assertIn("if (low === null && critical === null) return defaults", thresholds)  # unset: silently the defaults
        # Every rejection is logged where the value is read, in a binding with no inputs: once, never per frame.
        self.assertEqual(thresholds.count("console.warn("), 3)
        self.assertIn("low_percent: root.batteryLowPercent, critical_percent: root.batteryCriticalPercent", function_body("battery_view"))

    def test_the_module_enables_upower(self):
        module = (Path(__file__).parents[1] / "modules/flow.nix").read_text()
        self.assertIn("services.upower.enable = lib.mkDefault true;", module)

    def test_the_module_enables_bluez(self):
        module = (Path(__file__).parents[1] / "modules/flow.nix").read_text()
        self.assertIn("hardware.bluetooth.enable = lib.mkDefault true;", module)
        self.assertNotIn("powerOnBoot", module)  # NixOS default (on): headphones reconnect after boot


class BluetoothPageTest(unittest.TestCase):
    """Source checks of Quick settings' Bluetooth page. tests/niri_bluetooth_smoke.py drives it in the guest against two
    emulated controllers (btvirt): the list, a scan, pairing, connecting, disconnecting, forgetting, a failed pair and the
    settings row. These pin what that run cannot reach: a pair or connect BlueZ never answers, and the pieces of the
    module only an installed build has."""

    def test_the_list_is_paired_devices_then_named_ones_nearby_held_while_a_row_is_used(self):
        live = re.search(r"readonly property var btDevicesLive: ([^\n]+\n[^\n]+\n[^\n]+\n[^\n]+)", SHELL).group(1)
        self.assertIn("btAdapter.devices.values", live)
        self.assertIn(".filter(d => d.paired || d.deviceName !== \"\")", live)
        self.assertIn("(b.paired - a.paired) || (b.connected - a.connected) || btName(a).localeCompare(btName(b))", live)
        refresh = function_body("btRefresh")
        self.assertIn("if (btTarget || btRowFocused) return", refresh)
        self.assertIn("onBtShownChanged: { if (btShown) btRefresh(); else { btScanStop(); btClose(); btMessage = \"\" } }", SHELL)

    def test_one_action_at_a_time_and_a_pair_trusts_then_connects(self):
        start = function_body("btStart")
        self.assertIn("if (btPending || !device) return", start)
        self.assertLess(start.index("btScanStop()"), start.index("device.pair()"))  # a scan slows pairing
        self.assertIn("btWatchdog.restart()", start)
        paired = function_body("btPaired")
        self.assertLess(paired.index("btPairableRestore()"), paired.index("device.trusted = true"))
        self.assertLess(paired.index("device.trusted = true"), paired.index('btStart(device, "connect")'))
        # The pair leaves a link up, which Quickshell's connect() skips: BlueZ's own Connect adds the missing profiles,
        # with no disconnect first (that would drop the ones a headset opened itself).
        self.assertNotIn("disconnect()", paired)
        self.assertIn('"org.bluez", device.dbusPath, "org.bluez.Device1", "Connect"]\n        btProfiles.running = true', paired)
        profiles = block_at(SHELL.index("Process {\n        id: btProfiles"))
        self.assertIn("if (code === 0 || pending.device.connected) { root.btPending = null;", profiles)
        # With no agent the adapter is not pairable, and a pair keeps no key: pairable for the pair's time, with
        # BlueZ's own timeout set first, so the window closes even if the shell dies in it.
        self.assertIn("btAdapter.pairableTimeout = btPairableSeconds\n                btAdapter.pairable = true", start)
        self.assertIn("readonly property int btPairableSeconds: 90", SHELL)
        restore = function_body("btPairableRestore")
        self.assertIn("adapter.pairable = false\n        adapter.pairableTimeout = btPairableTimeoutWas", restore)
        for name in ("btPaired", "btFailed", "btCancelPair"):
            self.assertIn("btPairableRestore()", function_body(name), name)
        for button in ("deviceConnect", "devicePair"):
            block = block_at(SHELL.rindex("FlowButton {", 0, SHELL.index(f"id: {button}\n")))
            self.assertIn("!root.btPending", block, button)
        # Forgetting a device whose connect is under way would leave that watching a removed device.
        self.assertIn("readonly property bool busy: !!device && !!root.btPending && root.btPending.device === device", SHELL)
        for button in ("deviceForgetAsk", "deviceForget"):
            block = block_at(SHELL.rindex("FlowButton {", 0, SHELL.index(f"id: {button}\n")))
            self.assertIn("enabled: !deviceActions.busy", block, button)

    def test_a_failed_pair_says_so_on_the_page_above_bluetooth_settings(self):
        failed = function_body("btFailed")
        self.assertIn("if (!btShown) return", failed)
        self.assertIn("pair it in Bluetooth settings", failed)
        # The page's, not the row's: BlueZ removes a device it never paired when its pair fails, and the row goes with it.
        page = SHELL[SHELL.index('visible: root.quickPage === "bluetooth"'):]
        self.assertLess(page.index("text: root.btMessage"), page.index('text: "Bluetooth settings"'))
        self.assertNotIn("root.btMessage", component("BluetoothDeviceItem"))
        self.assertIn("if (btTarget && !live.includes(btTarget)) { btTarget = null; btAsk = \"\" }", function_body("btRefresh"))
        # BlueZ never answering: the watchdog cancels a pair and fails it.
        watchdog = block_at(SHELL.rindex("Timer {", 0, SHELL.index("id: btWatchdog")))
        self.assertIn("interval: 60000", watchdog)
        self.assertIn("\n            if (pending.device && pending.device.pairing) pending.device.cancelPair()\n", watchdog)
        self.assertIn("root.btFailed()", watchdog)

    def test_a_scan_ends_after_a_minute_and_only_stops_its_own(self):
        self.assertIn("Timer { id: btScanTimer; interval: 60000; onTriggered: root.btScanStop() }", SHELL)
        stop = function_body("btScanStop")
        self.assertIn("if (btScanning && btAdapter && btAdapter.discovering) btAdapter.discovering = false", stop)

    def test_the_sound_and_microphone_rows_name_a_bluetooth_default(self):
        name = function_body("btAudioName")
        self.assertIn('p["device.api"] === "bluez5" || p["bluez5.loopback"] === "true" || node.name.startsWith("bluez_")', name)
        status = re.search(r"readonly property string volumeStatus: ([^\n]+\n[^\n]+)", SHELL).group(1)
        self.assertIn('(btAudioName(audioSink) ? " · " + btAudioName(audioSink) : "")', status)

    def test_the_module_ships_the_settings_wrapper_and_rfkill_for_gnomes_panel(self):
        module = (Path(__file__).parents[1] / "modules/flow.nix").read_text()
        self.assertIn('bluetoothSettings = pkgs.writeShellScriptBin "flow-bluetooth-settings"', module)
        self.assertIn("exec ${gnomeSettingsBin}/bin/gnome-control-center bluetooth", module)
        self.assertRegex(module, r"environment\.systemPackages = \(with pkgs; \[[^]]*\bbluetoothSettings\b")
        # GNOME's panel shows "No Bluetooth Found" unless gnome-settings-daemon's rfkill service answers.
        self.assertIn("Name=org.gnome.SettingsDaemon.Rfkill\n    Exec=${pkgs.gnome-settings-daemon}/libexec/gsd-rfkill", module)

    def test_bluetooth_settings_waits_for_gsd_rfkill_then_opens_the_panel(self):
        """Runs the wrapper's script from modules/flow.nix with stand-ins for busctl (failing twice, as gsd-rfkill does
        while it owns its name but has not exported its object) and for GNOME Settings."""
        module = (Path(__file__).parents[1] / "modules/flow.nix").read_text()
        start = module.index('bluetoothSettings = pkgs.writeShellScriptBin "flow-bluetooth-settings" \'\'\n')
        script = module[module.index("\n", start) + 1:module.index("\n  \'\';", start)]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "busctl").write_text('#!/bin/sh\necho call >> "$T/calls"\n[ $(wc -l < "$T/calls") -gt 2 ]\n')
            (tmp / "gcc").write_text('#!/bin/sh\necho "$@" > "$T/opened"\n')
            for name in ("busctl", "gcc"):
                (tmp / name).chmod(0o755)
            script = (script.replace("${pkgs.systemd}/bin/busctl", str(tmp / "busctl"))
                      .replace("${gnomeSettingsBin}/bin/gnome-control-center", str(tmp / "gcc")))
            self.assertNotIn("${", script)
            subprocess.run(["bash", "-c", script], env={**os.environ, "T": str(tmp)}, check=True, timeout=10)
            self.assertEqual((tmp / "calls").read_text().count("call"), 3)   # two failures, then the answer
            self.assertEqual((tmp / "opened").read_text().strip(), "bluetooth")


class WifiPickerTest(unittest.TestCase):
    """Source checks of the picker's password field and scanning. They read the shell's text, not what it does: the
    simulated Wi-Fi smoke (tests/niri_wifi_hwsim_smoke.py) covers joining, failing, disconnecting and forgetting, and
    looks for the passwords it typed in the shell's logs."""

    def test_the_password_field_hides_its_text_and_clears_it(self):
        field = own(block_at(SHELL.rindex("TextField {", 0, SHELL.index("id: wifiPassword"))))
        self.assertIn("echoMode: reveal ? TextInput.Normal : TextInput.Password", field)
        self.assertIn("property bool reveal: false", field)
        self.assertIn("Qt.ImhSensitiveData", field)
        self.assertIn("onVisibleChanged: { if (visible) forceActiveFocus(); else { clear(); reveal = false } }", SHELL)
        join = block_at(SHELL.rindex("FlowButton {", 0, SHELL.index("id: wifiJoinButton")))
        self.assertIn("wifiPassword.clear()", join)

    def test_no_console_line_names_a_password(self):
        for line in SHELL.splitlines():
            if "console." in line:
                self.assertNotRegex(line.lower(), r"password|psk", line)

    def test_the_scanner_binding_holds_only_while_the_picker_shows(self):
        self.assertIn("readonly property bool wifiShown: quickSettingsOpen && quickPage === \"wifi\"", SHELL)
        binding = block_at(SHELL.index("        Binding {", SHELL.index("model: root.wifiDevices")))
        self.assertIn('property: "scannerEnabled"; value: true', binding)
        self.assertIn("when: root.wifiShown", binding)
        # Leaving the page resets it.
        self.assertIn('onQuickSettingsOpenChanged: if (!quickSettingsOpen) { quickPage = ""; wifiClose(); btClose() }', SHELL)


class TouchTargetTest(unittest.TestCase):
    def assert_size(self, block, name):
        props = own(block)
        heights = re.findall(r"\bimplicitHeight: ([^;\n]+)", props)
        self.assertTrue(heights, f"{name} has no height")
        for value in heights:
            # A notification grows with its text, never below 44 px.
            self.assertTrue((value.isdigit() and int(value) >= 44) or value.startswith("Math.max(44,"),
                            f"{name}: implicitHeight {value}")
        for value in re.findall(r"(?<![\w.])width: ([^;\n]+)", props):
            plain = value.isdigit() and int(value) >= 44
            if value.endswith(".buttonWidth"):  # a Row's shared button width
                row = block_at(SHELL.rindex("Row {", 0, SHELL.index(f"id: {value.split('.')[0]}\n")))
                value = re.search(r"property real buttonWidth: ([^;\n]+)", row)[1]
            self.assertTrue(plain or value.startswith(("Math.max(44,", "parent.width")), f"{name}: width {value}")

    def test_every_panel_control_is_a_full_touch_target(self):
        for name in ("PanelRow", "PanelValue", "VolumeSlider", "NetworkRow", "BluetoothRow"):  # the microphone row is a PanelValue, a VolumeSlider and a FlowButton
            self.assert_size(component(name), name)
        blocks = [component("SystemPanel"), panel("quickSettingsOpen"), panel("notificationsOpen"), component("BluetoothDeviceItem")]
        buttons = [b for block in blocks for b in objects(block, "FlowButton")]
        self.assertGreaterEqual(len(buttons), 8)  # close, mute, mic mute, Bluetooth, play, clear all, dismiss, actions
        self.assertEqual(sum("id: micMuteButton" in b for b in buttons), 1)
        self.assertEqual(sum("id: bluetoothButton" in b for b in buttons), 1)
        for button in buttons:
            self.assert_size(button, button.split("\n", 2)[1].strip())


if __name__ == "__main__":
    unittest.main()
