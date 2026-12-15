// Flow's lock screen (docs/engineering/ADR-0015-flow-lock.md): Wayland's session lock and PAM, in Flow's theme, with the time,
// the battery and the network. A program of its own, run and supervised by flow-lock (session/flow_lock.py), never by the shell;
// it imports nothing of the shell. Its folder holds only this file and FloeTheme.qml.
//
// Exit status, which the supervisor reads: 0 only after PAM accepted the password and the lock was released; 3 when the
// compositor refused or ended the lock without this program releasing it. Anything else (a crash, a kill, a load error) is a
// lock that may still be held, and the supervisor starts a lock again. The session stays locked when this process dies: only
// unlock() releases it.
//
// It shows nothing of the session: no notifications, window titles, app names or documents. It reads no Niri event stream
// (which carries window titles), only the keyboard layouts.
//
// With a PIN set in Settings (docs/engineering/ADR-0017-lock-pin.md) it asks for the PIN first, with a number pad for touch,
// through the flow-lock-pin PAM service; "Use password instead" is always there, and after five wrong PINs only the password
// works until it has unlocked once. Root keeps the PIN and its count (ADR-0018): forgetting wrong tries needs the password, so a
// password unlock hands it to flow-lock-pin reset on its standard input.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Networking
import Quickshell.Services.Pam
import Quickshell.Services.UPower
import Quickshell.Wayland

ShellRoot {
    id: root
    // A lock's files are a store path that never changes; and a reload in the middle of a lock is never wanted.
    Component.onCompleted: Quickshell.watchFiles = false

    FloeTheme { id: theme; light: Quickshell.env("FLOW_LOCK_APPEARANCE") === "light"; accentName: Quickshell.env("FLOW_LOCK_ACCENT") || "" }
    readonly property bool reduceMotion: Quickshell.env("FLOW_LOCK_REDUCE_MOTION") === "1"
    // Every size follows the font's, so a larger font scales the whole layout.
    FontMetrics { id: fontMetrics; font.family: theme.interfaceFont }
    readonly property real unit: Math.max(14, fontMetrics.height)

    // ---- Authentication -------------------------------------------------------------------------------------------------
    // Tests set FLOW_LOCK_TEST_PAM_SERVICE to a service of their own, installed in the test guest only; only a name starting
    // with flow-lock-test is taken, and only from /etc/pam.d. Nothing Flow ships sets it.
    readonly property string testService: Quickshell.env("FLOW_LOCK_TEST_PAM_SERVICE") || ""
    readonly property string pamService: /^flow-lock-test[a-z0-9-]*$/.test(testService) ? testService : "flow-lock"
    // The typed text, shared by every output's field: keys go to the lock surface under the pointer.
    property string password: ""
    // The password of the attempt under way, until PAM asks for it.
    property var pending: null
    // A further question from PAM (a one-time code, say), shown in place of "Password".
    property string prompt: ""
    // The last message PAM sent in this attempt (a faillock delay, say), and what the lock says under the field.
    property string pamSaid: ""
    property string message: ""
    property bool messageIsError: false
    property int failures: 0
    property bool checking: false
    property bool unlocking: false
    property int shakes: 0

    function submit() {
        if (unlocking || checking) return
        if (pam.active) {
            // PAM asked a further question: the field answers it.
            if (pam.responseRequired && password !== "") {
                const answer = password
                password = ""
                prompt = ""
                checking = true
                pam.respond(answer)
            }
            return
        }
        if (password === "") return
        if (pinMode && password.length < 4) {
            messageIsError = true
            message = "A PIN has 4 to 12 digits"
            return
        }
        attemptWasPin = pinMode
        // Only a password unlock that has wrong PINs to forget hands the password on (to flow-lock-pin reset, ADR-0018).
        resetPassword = !pinMode && pinStatus && pinStatus.set && pinStatus.failures > 0 ? password : ""
        pending = password
        password = ""
        pamSaid = ""
        message = ""
        checking = true
        if (!pam.start()) {
            pending = null
            resetPassword = ""
            checking = false
            messageIsError = true
            message = attemptWasPin ? "Couldn’t check the PIN" : "Couldn’t check the password"
        }
    }

    // ---- The PIN (ADR-0017) ---------------------------------------------------------------------------------------------
    // flow-lock-pin says whether a PIN is set, how many wrong ones came in a row, and whether its PAM service is installed.
    // Tests name a PIN service, a store's socket and a state folder of their own, taken only with a name starting with
    // flow-lock-test.
    readonly property string testPinService: Quickshell.env("FLOW_LOCK_TEST_PIN_SERVICE") || ""
    readonly property bool testPin: /^flow-lock-test[a-z0-9-]*$/.test(testPinService)
    readonly property string pinService: testPin ? testPinService : "flow-lock-pin"
    readonly property string pinState: testPin ? (Quickshell.env("FLOW_LOCK_TEST_PIN_STATE") || "") : ""
    readonly property string pinSocket: testPin ? (Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET") || "") : ""
    property var pinStatus: null
    readonly property bool pinAvailable: !!pinStatus && pinStatus.set === true && pinStatus.service === true
        && pinStatus.locked_out === false
    property bool usePassword: false  // "Use password instead"
    readonly property bool pinMode: pinAvailable && !usePassword
    property bool attemptWasPin: false
    property bool pinWrongPending: false  // a wrong PIN, whose message waits for the count
    function pinCommand(args) {
        return ["flow-lock-pin"].concat(pinSocket !== "" ? ["--socket", pinSocket] : []).concat(pinState !== "" ? ["--state", pinState] : [])
            .concat(args)
    }
    Process {
        id: pinStatusProcess
        running: true
        command: root.pinCommand(["status", "--service", root.pinService])
        stdout: StdioCollector { onStreamFinished: {
            let found = null
            try { found = JSON.parse(this.text) } catch (error) { found = null }
            // Typing began before the first answer: that is the password, and it stays the password.
            if (root.pinStatus === null && found && root.password !== "") root.usePassword = true
            root.pinStatus = found
            if (!root.pinWrongPending) return
            root.pinWrongPending = false
            root.messageIsError = true
            if (!found || found.locked_out)
                root.message = "PIN turned off after " + (found ? found.limit : 5) + " wrong tries. Unlock with your password to turn it on again."
            else {
                const left = found.limit - found.failures
                root.message = "Wrong PIN · " + left + (left === 1 ? " try left" : " tries left")
            }
        } }
        // An answer that never came (no flow-lock-pin): the password is the way in, and a wrong PIN still says so.
        onExited: (code, status) => {
            if (code !== 0) root.pinStatus = null
            if (code !== 0 && root.pinWrongPending) {
                root.pinWrongPending = false
                root.messageIsError = true
                root.message = "Wrong PIN"
            }
        }
    }
    // A password unlock forgets the wrong PINs (and turns a PIN refused after five on again). Root checks the password again
    // before it does (ADR-0018), so it goes to flow-lock-pin on its standard input, never in its arguments, and is dropped at
    // once. The unlock waits for it, 3 seconds at most.
    property string resetPassword: ""
    Process {
        id: pinResetProcess
        command: root.pinCommand(["reset"])
        stdinEnabled: true
        onStarted: { write(root.resetPassword + "\n"); root.resetPassword = "" }
        onExited: root.release()
    }
    Timer { id: pinResetLimit; interval: 3000; onTriggered: root.release() }
    function choosePassword(password) {
        usePassword = password
        root.password = ""
        message = ""
    }

    PamContext {
        id: pam
        config: root.attemptWasPin ? root.pinService : root.pamService
        configDirectory: "/etc/pam.d"
        onPamMessage: {
            if (responseRequired) {
                if (root.pending !== null) {
                    const answer = root.pending
                    root.pending = null
                    respond(answer)
                } else {
                    root.checking = false
                    root.prompt = message
                }
            } else if (message !== "") {
                root.pamSaid = message
                root.messageIsError = messageIsError
                root.message = message
            }
        }
        onCompleted: result => {
            root.checking = false
            root.pending = null
            root.prompt = ""
            if (result === PamResult.Success) {
                if (!root.attemptWasPin && root.resetPassword !== "") {
                    root.unlocking = true
                    pinResetProcess.running = true
                    pinResetLimit.start()
                } else {
                    root.release()
                }
                return
            }
            root.resetPassword = ""
            root.messageIsError = true
            if (root.attemptWasPin) {
                // The count decides what to say: tries left, or the PIN turned off.
                root.message = "Checking…"
                root.pinWrongPending = true
                pinStatusProcess.running = true
                root.shakes += 1
                return
            }
            root.failures += 1  // password attempts only: the PIN's are counted by flow-lock-pin
            const said = result === PamResult.MaxTries ? "Too many attempts"
                : result === PamResult.Error ? "Couldn’t check the password" : (root.pamSaid || "Wrong password")
            root.message = said + (root.failures > 1 ? " (" + root.failures + " attempts)" : "")
            root.shakes += 1
        }
        // PAM could not run the check: the field must take a new attempt, whether or not completed follows.
        onError: error => {
            console.warn("flow-lock: PAM: " + PamError.toString(error))
            if (active) abort()
            root.checking = false
            root.pending = null
            root.resetPassword = ""
            root.prompt = ""
            root.messageIsError = true
            root.message = root.attemptWasPin ? "Couldn’t check the PIN" : "Couldn’t check the password"
        }
    }

    function release() {
        if (exitTimer.running) return
        unlocking = true
        password = ""
        lock.locked = false
        // Let the unlock request reach the compositor before the process ends.
        exitTimer.start()
    }
    Timer { id: exitTimer; interval: 300; onTriggered: Qt.exit(0) }

    // ---- The lock -------------------------------------------------------------------------------------------------------
    // Tells flow-lock that the compositor has locked (secure), through the file it named.
    FileView { id: readyFile; path: Quickshell.env("FLOW_LOCK_READY") || ""; preload: false; blockWrites: true; printErrors: false }
    property var surfaces: []

    WlSessionLock {
        id: lock
        locked: true
        onSecureChanged: if (secure && readyFile.path !== "") readyFile.setText("locked\n")
        // Refused (another client is locking) or ended by the compositor: the supervisor starts a lock again.
        onLockedChanged: if (!locked && !root.unlocking) {
            console.error("flow-lock: the compositor refused or ended the lock")
            Qt.exit(3)
        }

        WlSessionLockSurface {
            id: surface
            color: theme.canvas
            Component.onCompleted: root.surfaces = root.surfaces.concat([surface])
            Component.onDestruction: root.surfaces = root.surfaces.filter(s => s !== surface)
            readonly property alias view: view

            Item {
                id: view
                anchors.fill: parent

                MouseArea { anchors.fill: parent; onPressed: field.forceActiveFocus() }

                Column {
                    id: middle
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 2 * root.unit, root.unit * 24)
                    spacing: root.unit * 0.6

                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        textFormat: Text.PlainText
                        text: root.now.toLocaleTimeString(Qt.locale(), Locale.ShortFormat)
                        color: theme.textPrimary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 4.5; font.weight: Font.Light
                        font.features: { "tnum": 1 }
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        text: root.now.toLocaleDateString(Qt.locale(), "dddd d MMMM")
                        color: theme.textSecondary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 1.2
                    }
                    Item { width: 1; height: root.unit * 1.6 }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        text: root.userName
                        color: theme.textPrimary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 1.15; font.weight: Font.DemiBold
                    }
                    Rectangle {
                        id: fieldBox
                        width: parent.width
                        height: root.unit * 2.6
                        radius: height / 2
                        color: theme.surface
                        border.width: field.activeFocus ? 2 : 1
                        border.color: root.messageIsError && root.message !== "" ? theme.danger : field.activeFocus ? theme.focus : theme.border
                        // The failure shake; none with Reduce motion.
                        transform: Translate { id: shake }
                        Connections {
                            target: root
                            function onShakesChanged() { if (!root.reduceMotion) shakeAnimation.restart() }
                        }
                        SequentialAnimation {
                            id: shakeAnimation
                            NumberAnimation { target: shake; property: "x"; to: -root.unit * 0.6; duration: 50 }
                            NumberAnimation { target: shake; property: "x"; to: root.unit * 0.6; duration: 80 }
                            NumberAnimation { target: shake; property: "x"; to: -root.unit * 0.3; duration: 70 }
                            NumberAnimation { target: shake; property: "x"; to: 0; duration: 60 }
                        }
                        TextInput {
                            id: field
                            anchors.fill: parent
                            anchors.leftMargin: root.unit; anchors.rightMargin: root.unit
                            verticalAlignment: TextInput.AlignVCenter
                            horizontalAlignment: TextInput.AlignHCenter
                            focus: true
                            // In the Tab order, so Tab from "Use PIN" or "Use password instead" comes back to the field.
                            // A TextInput takes no Tab focus by default (usability audit F30).
                            activeFocusOnTab: true
                            clip: true
                            echoMode: TextInput.Password
                            passwordCharacter: "•"
                            passwordMaskDelay: 0
                            // No caret: the field's border shows focus, and a caret would sit in the middle of the placeholder.
                            cursorDelegate: Item {}
                            inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                                | (root.pinMode ? Qt.ImhDigitsOnly : 0)
                            validator: root.pinMode ? pinDigits : null
                            RegularExpressionValidator { id: pinDigits; regularExpression: /[0-9]{0,12}/ }
                            color: theme.textPrimary
                            selectionColor: theme.surfaceSelected
                            font.family: theme.interfaceFont; font.pixelSize: root.unit * 1.15
                            Accessible.name: (root.prompt || (root.pinMode ? "PIN" : "Password")) + " for " + root.userName
                            text: root.password
                            onTextEdited: root.password = text
                            Connections {
                                target: root
                                function onPasswordChanged() { if (field.text !== root.password) field.text = root.password }
                            }
                            Keys.onPressed: event => {
                                if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                    root.submit()
                                    event.accepted = true
                                } else if (event.key === Qt.Key_Escape) {
                                    root.password = ""
                                    event.accepted = true
                                } else if (root.pinMode && event.text.length === 1 && event.text.charCodeAt(0) >= 32
                                           && !(event.text >= "0" && event.text <= "9")) {
                                    // A letter in PIN mode is a password typed from habit: it switches to the password and
                                    // keeps what was typed, so no digits of it go to the PIN's check as a wrong PIN.
                                    const typed = root.password + event.text
                                    root.noteKey(event)
                                    root.choosePassword(true)
                                    root.password = typed
                                    event.accepted = true
                                } else {
                                    root.noteKey(event)
                                }
                            }
                            Text {
                                anchors.fill: parent
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: Text.AlignHCenter
                                visible: field.text === ""
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                                text: root.checking ? "Checking…" : root.prompt || (root.pinMode ? "PIN" : "Password")
                                color: theme.textMuted
                                font: field.font
                            }
                        }
                    }
                    // Caps Lock and the keyboard layout.
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: root.capsLock
                        textFormat: Text.PlainText
                        text: "Caps Lock is on"
                        color: theme.warning
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 0.85; font.weight: Font.DemiBold
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: root.layoutName !== ""
                        textFormat: Text.PlainText
                        text: "Keyboard: " + root.layoutName
                        color: theme.textMuted
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 0.85
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: root.message !== ""
                        textFormat: Text.PlainText
                        text: root.message
                        color: root.messageIsError ? theme.danger : theme.textSecondary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 0.95
                    }
                    // The number pad, for touch: each key a target of at least 48 pixels.
                    Grid {
                        id: keypad
                        visible: root.pinMode
                        anchors.horizontalCenter: parent.horizontalCenter
                        columns: 3
                        spacing: root.unit * 0.7
                        Repeater {
                            model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"]
                            Rectangle {
                                id: key
                                required property string modelData
                                objectName: "key:" + modelData
                                width: Math.max(48, root.unit * 3.4); height: width; radius: width / 2
                                color: keyArea.pressed ? theme.surfaceSelected : theme.surface
                                border.width: 1
                                border.color: modelData === "OK" ? theme.focus : theme.border
                                Text {
                                    anchors.centerIn: parent
                                    textFormat: Text.PlainText
                                    text: key.modelData
                                    color: theme.textPrimary
                                    font.family: theme.interfaceFont
                                    font.pixelSize: root.unit * (key.modelData === "OK" ? 1.0 : 1.4)
                                    font.weight: key.modelData === "OK" ? Font.DemiBold : Font.Normal
                                }
                                MouseArea {
                                    id: keyArea
                                    anchors.fill: parent
                                    onClicked: {
                                        if (key.modelData === "⌫") root.password = root.password.slice(0, -1)
                                        else if (key.modelData === "OK") root.submit()
                                        else if (root.password.length < 12 && !root.checking) root.password += key.modelData
                                        field.forceActiveFocus()
                                    }
                                }
                                Accessible.role: Accessible.Button
                                Accessible.name: modelData === "⌫" ? "Delete a digit" : modelData === "OK" ? "Unlock" : modelData
                            }
                        }
                    }
                    // The other way in: always the password; the PIN while it is set and not turned off.
                    Text {
                        id: switchWay
                        objectName: "switch"
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: root.pinMode || root.pinAvailable
                        textFormat: Text.PlainText
                        text: root.pinMode ? "Use password instead" : "Use PIN"
                        color: switchArea.containsMouse || switchWay.activeFocus ? theme.textPrimary : theme.textSecondary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 0.95; font.underline: true
                        topPadding: root.unit * 0.3; bottomPadding: root.unit * 0.3
                        activeFocusOnTab: true
                        Keys.onPressed: event => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                root.choosePassword(root.pinMode)
                                field.forceActiveFocus()
                                event.accepted = true
                            }
                        }
                        MouseArea {
                            id: switchArea
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: { root.choosePassword(root.pinMode); field.forceActiveFocus() }
                        }
                        Accessible.role: Accessible.Button
                        Accessible.name: text
                    }
                }

                // The network and the battery, along the bottom.
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: root.unit * 1.6
                    spacing: root.unit * 1.5
                    Text {
                        visible: root.networkText !== ""
                        textFormat: Text.PlainText
                        text: root.networkText
                        color: theme.textSecondary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 0.9
                    }
                    Text {
                        visible: root.batteryShown
                        textFormat: Text.PlainText
                        text: root.batteryText
                        color: root.batteryLevel === 2 ? theme.danger : root.batteryLevel === 1 ? theme.warning : theme.textSecondary
                        font.family: theme.interfaceFont; font.pixelSize: root.unit * 0.9
                        font.weight: root.batteryLevel > 0 ? Font.DemiBold : Font.Normal
                        font.features: { "tnum": 1 }
                    }
                }
            }
        }
    }

    // ---- What it shows --------------------------------------------------------------------------------------------------
    property date now: new Date()
    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.now = new Date() }

    readonly property string login: Quickshell.env("USER") || ""
    property string fullName: ""
    readonly property string userName: fullName || login
    Process {
        running: root.login !== ""
        command: ["getent", "passwd", root.login]
        stdout: StdioCollector { onStreamFinished: root.fullName = (this.text.split(":")[4] || "").split(",")[0].trim() }
    }

    // The battery as the shell's Battery row reads it: UPower's display device, shown only when it is a laptop battery; Low and
    // Critical while discharging at UPower's own thresholds, which flow-lock's wrapper exports from services.upower.percentageLow
    // and percentageCritical as FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL, read by the same rule as the shell's (NixOS's 20 and
    // 5 when missing or invalid; Quickshell 0.3.2 does not expose UPower's WarningLevel).
    readonly property var batteryThresholds: {
        const defaults = { low: 20, critical: 5 }
        const read = name => {
            const text = Quickshell.env(name)
            if (text === undefined || text === null || text === "") return null
            return /^[0-9]+(\.[0-9]+)?$/.test(text) && Number(text) <= 100 ? Number(text) : NaN
        }
        const low = read("FLOW_BATTERY_LOW"), critical = read("FLOW_BATTERY_CRITICAL")
        if (low === null || critical === null || isNaN(low) || isNaN(critical) || critical >= low) {
            if (low !== null || critical !== null)
                console.warn("flow-lock: FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL are not a valid pair; using 20 and 5")
            return defaults
        }
        return { low: low, critical: critical }
    }
    readonly property var battery: UPower.displayDevice
    readonly property bool batteryShown: !!battery && battery.isLaptopBattery
    readonly property int batteryLevel: !batteryShown || !battery.ready || battery.state !== UPowerDeviceState.Discharging ? 0
        : battery.percentage * 100 <= batteryThresholds.critical ? 2 : battery.percentage * 100 <= batteryThresholds.low ? 1 : 0
    readonly property string batteryText: !batteryShown ? "" : "Battery " + Math.round(battery.percentage * 100) + "%"
        + (battery.state === UPowerDeviceState.Charging ? " · charging" : battery.state === UPowerDeviceState.FullyCharged ? " · full"
        : batteryLevel === 2 ? " · critically low" : batteryLevel === 1 ? " · low" : "")

    // The network, from Quickshell's NetworkManager client: Ethernet, Wi-Fi and its network's name, or Offline.
    readonly property var netDevices: Networking.devices.values
    readonly property var wiredUp: netDevices.find(d => d.type === DeviceType.Wired && d.connected) || null
    readonly property var wifiUp: netDevices.find(d => d.type === DeviceType.Wifi && d.connected) || null
    readonly property string wifiName: wifiUp ? ((wifiUp.networks.values.find(n => n.connected) || { name: "" }).name) : ""
    readonly property string networkReach: Networking.connectivity === NetworkConnectivity.Portal ? " · sign-in needed"
        : Networking.connectivity === NetworkConnectivity.Limited ? " · limited"
        : Networking.connectivity === NetworkConnectivity.None ? " · no internet" : ""
    readonly property string networkText: Networking.backend !== NetworkBackendType.NetworkManager ? ""
        : wiredUp ? "Ethernet" + networkReach : wifiUp ? (wifiName ? "Wi-Fi · " + wifiName : "Wi-Fi") + networkReach : "Offline"

    // Caps Lock: Niri sets the keyboards' LEDs from its own Caps Lock state, so the LED is read after key presses. With no such
    // LED, the case of the last letter typed against Shift is the guess.
    property bool capsLock: false
    property bool capsFromLed: false
    function noteKey(event) {
        const letter = event.text
        if (!capsFromLed && letter.length === 1 && letter.toUpperCase() !== letter.toLowerCase())
            capsLock = (letter === letter.toUpperCase()) !== ((event.modifiers & Qt.ShiftModifier) !== 0)
        keyProbe.restart()
    }
    Timer { id: keyProbe; interval: 150; onTriggered: { capsProcess.running = true; layoutProcess.running = true } }
    Process {
        id: capsProcess
        running: true
        command: ["sh", "-c", "cat /sys/class/leds/*::capslock/brightness 2>/dev/null"]
        stdout: StdioCollector { onStreamFinished: {
            const values = this.text.split("\n").filter(line => line.trim() !== "")
            root.capsFromLed = values.length > 0
            if (root.capsFromLed) root.capsLock = values.some(value => value.trim() !== "0")
        } }
    }
    // The keyboard layout, from Niri (no window data in this answer).
    property string layoutName: ""
    Process {
        id: layoutProcess
        running: true
        command: ["niri", "msg", "-j", "keyboard-layouts"]
        stdout: StdioCollector { onStreamFinished: {
            try {
                const layouts = JSON.parse(this.text)
                root.layoutName = layouts.names[layouts.current_idx] || ""
            } catch (error) {
                root.layoutName = ""
            }
        } }
    }

    // ---- For tests and diagnosis: what the lock shows, read-only (quickshell ipc -p <lock.qml> call lock state) ------------
    function textsOf(item) {
        if (!item || !item.visible || item.opacity === 0) return []
        let found = []
        if (item.echoMode === undefined && typeof item.text === "string" && item.textFormat !== undefined && item.text !== "")
            found.push({ text: item.text, color: String(item.color) })
        for (let i = 0; i < item.children.length; i++) found = found.concat(textsOf(item.children[i]))
        return found
    }
    IpcHandler {
        target: "lock"
        // Read-only, for tests/niri_flow_lock_smoke.py, which presses the number pad with a pointer: where an item of the first
        // surface is in Niri's layout, [x, y, width, height], by its objectName ("key:0" to "key:9", "key:⌫", "key:OK", or
        // "switch", the link between PIN and password); "" while it is hidden.
        function target(name: string): string {
            const surface = root.surfaces[0]
            const find = item => {
                if (!item || !item.visible) return null
                if (item.objectName === name) return item
                for (let i = 0; i < item.children.length; i++) { const hit = find(item.children[i]); if (hit) return hit }
                return null
            }
            const item = surface && surface.screen ? find(surface.view) : null
            if (!item) return ""
            const at = item.mapToItem(surface.view, 0, 0)
            return JSON.stringify([surface.screen.x + at.x, surface.screen.y + at.y, item.width, item.height])
        }
        function state(): string {
            return JSON.stringify({
                locked: lock.locked, secure: lock.secure, pam_service: root.pamService, failures: root.failures,
                pin: { mode: root.pinMode, available: root.pinAvailable, service: root.pinService, socket: root.pinSocket, state: root.pinState, status: root.pinStatus,
                       typed: root.password.length },
                message: root.message, checking: root.checking, caps_lock: root.capsLock, layout: root.layoutName,
                light: theme.light, reduce_motion: root.reduceMotion, network: root.networkText, battery: root.batteryText,
                battery_level: root.batteryLevel,
                colors: { warning: String(theme.warning), danger: String(theme.danger), canvas: String(theme.canvas) },
                surfaces: root.surfaces.map(s => ({ screen: s.screen ? s.screen.name : "", width: s.width, height: s.height,
                                                     texts: root.textsOf(s.view) }))
            })
        }
    }
}
