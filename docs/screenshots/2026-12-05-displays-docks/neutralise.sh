#!/bin/sh
# Runs the Displays & Docks smoke once per neutralised behaviour, each on its own copy of the tree, under one hold of the
# screen lock. The copies keep every symbol: only what the behaviour does is undone. Each must fail at its own check, with a
# message holding the expected words; "SURVIVED" or "WRONG FAILURE" is a check that proves nothing.
W=/home/floe/work-displays-docks-20261205
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then exec 9>/tmp/floe-screen.lock; flock -w 3600 9 || exit 3; fi
echo "system: $(readlink /run/current-system)"
eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
was=$(systemctl --user is-active flow-shell)
[ "$was" = active ] && systemctl --user stop flow-shell; sleep 2
trap '[ "$was" = active ] && systemctl --user start flow-shell; echo "evdi devices after: $(cat /sys/devices/evdi/count)"' EXIT
# mut NAME CHECK FILE OLD NEW EXPECTED
mut() {
  rm -rf $W/m-$1; cp -r $W/flow $W/m-$1; find $W/m-$1 -name __pycache__ -exec rm -rf {} + 2>/dev/null
  python3 - "$W/m-$1/session/$3" "$4" "$5" <<'PY' || { echo "NO MATCH       $1: the text to change is not in $3 once"; return; }
import sys
p, old, new = sys.argv[1:]
s = open(p).read(); assert s.count(old) == 1, (s.count(old), old); open(p, "w").write(s.replace(old, new))
PY
  out=$(cd $W/m-$1 && FLOW_SCREEN_LOCK_HELD=1 FLOW_SHELL=$W/m-$1/session/shell.qml timeout 600 sh tests/run_displays_smoke.sh --only $2 2>&1)
  last=$(printf '%s\n' "$out" | grep -E '^(FAIL|PASS)' | tail -1 | cut -c1-300)
  case "$last" in
    PASS*) echo "SURVIVED       $1 [$2]: $last" ;;
    *"$6"*) echo "killed         $1 [$2]: $last" ;;
    *) echo "WRONG FAILURE  $1 [$2] (expected '$6'): $last" ;;
  esac
  rm -rf $W/m-$1
}
mut row-count row shell.qml 'filter(o => o.enabled).length : Quickshell.screens.length' 'filter(o => o.enabled).length + 1 : Quickshell.screens.length' 'the Displays row to say'
mut row-click row shell.qml 'onClicked: root.openDisplaysPage()' 'onClicked: { }' 'after a click on the Displays row'
mut backend page displays.py 'return "virtual" if driver in VIRTUAL_DRIVERS else "native"' 'return "native"' 'page: no row for'
mut evdi-version page displays.py 'version = _read(sysfs / "devices" / "evdi" / "version") or ' 'version = ' 'page: the DisplayLink facts'
mut udev-trigger evdi shell.qml 'if (line.startsWith("UDEV  [")) displaysSettle.restart()' 'if (false) displaysSettle.restart()' 'EVDI cards: card'
mut evdi-driver evdi displays.py 'if driver == "evdi":' 'if driver == "evdi-x":' 'EVDI cards: card'
mut diagnose dock-off displays.py '        return "driver-off"' '        return ""' 'a problem with the fake dock'
mut fix-command dock-off shell.qml '\nnix-prefetch-url file://$PWD/displaylink-630.zip"' '"' 'dock-off: the fix lacks'
mut row-colour dock-off shell.qml 'valueColor: root.displaysDockTrouble ? floeTheme.warning : floeTheme.textMuted' 'valueColor: floeTheme.textMuted' 'not in the warning colour'
mut once dock-off shell.qml 'const fresh = plugs.filter(plug => !displaysWarnedPlugs.includes(plug))' 'const fresh = plugs' 'warned more than once for one plug-in'
mut plug dock-off displays.py '"plug": f"{busnum}:{devnum}" if' '"plug": entry.name if' 'a second warning for the second plug-in'
mut take-back dock-off shell.qml 'if (n.appName === displaysWarningApp) n.dismiss()' 'if (false) n.dismiss()' 'the warnings taken back'
mut service service displays.py 'if dock_list and service_state["installed"] and not service_state["active"]:' 'if dock_list and service_state["installed"] and False:' 'a problem with the fake dock and the real service'
mut reveal row shell.qml 'if (deskDrawn && displaysRevealPending) Qt.callLater(revealDisplaysPage)' 'if (false) Qt.callLater(revealDisplaysPage)' 'on screen after a click on the Displays row'
mut quick-read reads shell.qml 'function onQuickSettingsOpenChanged() { if (root.quickSettingsOpen) root.readDisplays() }' 'function onQuickSettingsOpenChanged() { if (false) root.readDisplays() }' 'Quick settings opening to read scale'
mut page-read reads shell.qml 'onDisplaysPageShownChanged: if (displaysPageShown) readDisplays()' 'onDisplaysPageShownChanged: if (false) readDisplays()' 'the page opening to read scale'
mut restart dock-off shell.qml 'if (Array.isArray(saved)) displaysWarnedPlugs =' 'if (false) displaysWarnedPlugs =' 'warned again for the same plug-in'
echo done
