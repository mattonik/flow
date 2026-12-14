{ config, lib, pkgs, options, ... }:
let
  cfg = config.services.flow;
  # Flow's Python, compiled once into the store. Each helper runs its module with `python3 -P -m`, which loads
  # the compiled bytecode (a script named by its path is compiled again on every run, and the shell runs
  # flow-spaces after Niri events) and, with -P, never imports from the caller's working directory.
  # flow-spaces and flow-recovery need only the standard library, so -S skips the site module.
  # docs/performance.md has the measurements.
  sessionPython = pkgs.runCommand "flow-session-python" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    mkdir $out
    cp ${../session}/*.py $out/
    python3 -m compileall -q --invalidation-mode unchecked-hash $out
  '';
  # The PIN store's own Python (ADR-0018): only lock_pin_store, so that root imports nothing else of the session's.
  lockPinStorePython = pkgs.runCommand "flow-lock-pin-store-python" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    mkdir $out
    cp ${../session/lock_pin_store.py} $out/lock_pin_store.py
    python3 -m compileall -q --invalidation-mode unchecked-hash $out
  '';
  # Where Flow's helpers find apps' desktop entries: the session's, then the Nix profiles'. flow-recovery too, so
  # that the automatic save (in the controller) and the restore after it look in the same folders.
  dataDirs = ''
    user_name="''${USER:-$(${pkgs.coreutils}/bin/id -un)}"
    export XDG_DATA_DIRS="''${XDG_DATA_DIRS:+$XDG_DATA_DIRS:}$HOME/.nix-profile/share:$HOME/.local/state/nix/profile/share:/etc/profiles/per-user/$user_name/share:/nix/var/nix/profiles/default/share:/run/current-system/sw/share:/usr/local/share:/usr/share"
  '';
  # ADR-0020's daily log (session/trial_log.py): Flow's helpers record its events only where this is set
  # (services.flow.trialLog.enable).
  trialFlag = lib.optionalString cfg.trialLog.enable "export FLOW_TRIAL_LOG=1";
  spaces = pkgs.writeShellScriptBin "flow-spaces" ''
    export PYTHONPATH="${sessionPython}"
    ${trialFlag}
    ${dataDirs}
    export PATH="${pkgs.glib}/bin:$PATH"
    exec ${pkgs.python3}/bin/python3 -S -P -m spaces "$@"
  '';
  # The resident controller (session/flow_controller.py, ADR-0011): the shell starts it. It runs Flow's refresh
  # in-process, so it needs what flow-spaces needs.
  # It also reads the touchpads' swipes (session/swipe.py, ADR-0021), through libinput and libudev, and asks logind
  # (libsystemd) whether its session is the active one. pw-dump tells it what uses the camera and the microphone
  # (session/in_use.py, ADR-0023).
  controller = pkgs.writeShellScriptBin "flow-controller" ''
    export PYTHONPATH="${sessionPython}"
    ${trialFlag}
    ${dataDirs}
    export PATH="${pkgs.glib}/bin:${config.services.pipewire.package}/bin:$PATH"
    export FLOW_LIBINPUT="${lib.getLib pkgs.libinput}/lib/libinput.so.10"
    export FLOW_LIBUDEV="${lib.getLib config.systemd.package}/lib/libudev.so.1"
    export FLOW_LIBSYSTEMD="${lib.getLib config.systemd.package}/lib/libsystemd.so.0"
    exec ${pkgs.python3}/bin/python3 -S -P -m flow_controller "$@"
  '';
  recovery = pkgs.writeShellScriptBin "flow-recovery" ''
    export PYTHONPATH="${sessionPython}"
    ${trialFlag}
    ${dataDirs}
    export PATH="${pkgs.glib}/bin:$PATH"
    exec ${pkgs.python3}/bin/python3 -S -P -m restore "$@"
  '';
  appmenu = pkgs.writeShellScriptBin "flow-appmenu" ''
    export PYTHONPATH="${sessionPython}"
    ${dataDirs}
    export GI_TYPELIB_PATH="${pkgs.at-spi2-core}/lib/girepository-1.0:${pkgs.glib}/lib/girepository-1.0:${pkgs.gobject-introspection}/lib/girepository-1.0''${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
    exec ${pkgs.python3.withPackages (p: [ p.pyatspi p.pygobject3 ])}/bin/python3 -P -m appmenu "$@"
  '';
  search = pkgs.writeShellScriptBin "flow-search" ''
    ${dataDirs}
    export GI_TYPELIB_PATH="${pkgs.glib}/lib/girepository-1.0:${pkgs.gobject-introspection}/lib/girepository-1.0''${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
    export PYTHONPATH="${sessionPython}"
    # gio opens the chosen app or file (--open): the shell's own PATH, the session's, has no gio.
    export PATH="${pkgs.glib}/bin:$PATH"
    exec ${pkgs.python3.withPackages (p: [ p.pygobject3 ])}/bin/python3 -P -m search "$@"
  '';
  # Displays & Docks' status reader (session/displays.py; ADR-0016): one JSON object per run, read by Settings and Quick
  # settings. FLOW_DISPLAYLINK is services.flow.displaylink.enable, which a running shell learns from its next run.
  displaysReader = pkgs.writeShellScriptBin "flow-displays" ''
    export PYTHONPATH="${sessionPython}"
    export FLOW_DISPLAYLINK=${if cfg.displaylink.enable then "1" else "0"}
    export PATH="${lib.makeBinPath [ config.programs.niri.package pkgs.systemd ]}:$PATH"
    exec ${pkgs.python3}/bin/python3 -S -P -m displays "$@"
  '';
  # The shell's files, as one store directory: /etc/flow, and the restart trigger of the shell's unit.
  # Niri's appearance files are here because the shell copies the active one for Niri to include.
  shellFiles = pkgs.linkFarm "flow-shell" ([
    { name = "shell.qml"; path = ../session/shell.qml; }
    { name = "FloeTheme.qml"; path = ../session/FloeTheme.qml; }
    # The keyboard shortcuts sheet's list (Super+Shift+/), which tests/test_shortcuts.py holds to niri.kdl's binds.
    { name = "shortcuts.json"; path = ../session/shortcuts.json; }
    { name = "niri-dark.kdl"; path = ../design/generated/niri-dark.kdl; }
    { name = "niri-light.kdl"; path = ../design/generated/niri-light.kdl; }
    { name = "niri-still.kdl"; path = ../session/niri-still.kdl; }
    { name = "niri-moving.kdl"; path = ../session/niri-moving.kdl; }
    # The accents (ADR-0024): their ids and GNOME names, and each other swatch's Niri colours, named from the tokens.
    { name = "accents.tsv"; path = ../design/generated/accents.tsv; }
  ] ++ lib.concatMap (accent: map (mode: { name = "niri-${mode}-${accent}.kdl"; path = ../design/generated + "/niri-${mode}-${accent}.kdl"; })
    [ "dark" "light" ]) otherAccents);
  floeTokens = builtins.fromJSON (builtins.readFile ../design/tokens/floe.tokens.json);
  otherAccents = builtins.filter (key: builtins.isAttrs floeTokens.accent.${key} && key != floeTokens.accent.default)
    (builtins.attrNames floeTokens.accent);
  # Keeps ~/.config/flow/niri-appearance.kdl pointing at the current appearance's Niri colours.
  niriAppearanceSync = pkgs.writeShellScriptBin "flow-niri-appearance" ''
    export PATH="${lib.makeBinPath [ pkgs.coreutils pkgs.gnugrep pkgs.util-linux pkgs.dconf ]}:$PATH"
    exec ${pkgs.bash}/bin/sh ${../session/flow-niri-appearance.sh} "$@"
  '';
  # Flow's lock screen (docs/engineering/ADR-0015-flow-lock.md): lock.qml, a Quickshell program of its own, beside the
  # design tokens and nothing of the shell. flow-lock (session/flow_lock.py) runs it by this store path, so a switch while
  # locked never changes the files under a running lock; it starts it again if it exits without unlocking and falls back to
  # swaylock in Flow's colours (swaylock-*.conf, from the tokens) if it cannot start. The lock asks Niri for the keyboard
  # layouts, getent for the user's name, and sh and cat for the Caps Lock LED; the supervisor asks loginctl whether an unlock
  # happened.
  lockFiles = pkgs.linkFarm "flow-lock-files" [
    { name = "lock.qml"; path = ../session/lock.qml; }
    { name = "FloeTheme.qml"; path = ../session/FloeTheme.qml; }
  ];
  # The lock screen's PIN (session/lock_pin.py; ADR-0017, ADR-0018): Settings sets it, the lock asks whether one is set, and the
  # flow-lock-pin PAM service checks it with pam_exec. pam_exec runs its program with an empty environment, as the user. All of
  # them talk to the root-owned store (lockPinStore, below) on /run/flow-lock-pin.sock.
  lockPin = pkgs.writeShellScriptBin "flow-lock-pin" ''
    export PYTHONPATH="${sessionPython}"
    exec ${pkgs.python3}/bin/python3 -S -P -m lock_pin "$@"
  '';
  lockPinCheck = pkgs.writeShellScript "flow-lock-pin-check" ''
    export PYTHONPATH="${sessionPython}"
    exec ${pkgs.python3}/bin/python3 -S -P -m lock_pin check
  '';
  # The PIN's store (session/lock_pin_store.py; ADR-0018), run as root, one process per connection: the hash and the count
  # in /var/lib/flow-lock-pin, the account password checked by PAM (libpam through ctypes) before any change.
  lockPinStore = "${pkgs.python3}/bin/python3 -S -P -m lock_pin_store --libpam ${pkgs.pam}/lib/libpam.so.0";
  flowLock = pkgs.writeShellScriptBin "flow-lock" ''
    export PATH="${lib.makeBinPath [ config.programs.niri.package config.systemd.package pkgs.getent pkgs.coreutils pkgs.bash lockPin ]}:$PATH"
    export PYTHONPATH="${sessionPython}"
    ${trialFlag}
    ${dataDirs}
    # The lock's battery warns at UPower's own thresholds, as the shell does (shellLauncher).
    export FLOW_BATTERY_LOW=${toString config.services.upower.percentageLow}
    export FLOW_BATTERY_CRITICAL=${toString config.services.upower.percentageCritical}
    exec ${pkgs.python3}/bin/python3 -S -P -m flow_lock --quickshell ${lib.getExe pkgs.quickshell} --qml ${lockFiles}/lock.qml \
      --swaylock ${lib.getExe pkgs.swaylock} --themes ${../design/generated} -- "$@"
  '';
  # flow-trial-log (session/trial_log.py): ADR-0020's daily log. The user runs today, add and export; niri.service,
  # flow-shell, the shell, the controller and the lock run the rest. journalctl finds a crashed app's core dump.
  trialLog = pkgs.writeShellScriptBin "flow-trial-log" ''
    export PYTHONPATH="${sessionPython}"
    export FLOW_TRIAL_LOG=1
    ${dataDirs}
    export PATH="${lib.makeBinPath [ config.systemd.package ]}:$PATH"
    exec ${pkgs.python3}/bin/python3 -S -P -m trial_log "$@"
  '';
  shellLauncher = pkgs.writeShellScriptBin "flow-shell" ''
    # A NixOS unit gets its own PATH; the shell and the apps it opens need the login session's, which
    # Niri imported into the user manager.
    session_path="$(${pkgs.systemd}/bin/systemctl --user show-environment | ${pkgs.gnused}/bin/sed -n 's/^PATH=//p')"
    export PATH="''${session_path:-/run/wrappers/bin:/etc/profiles/per-user/$(${pkgs.coreutils}/bin/id -un)/bin:/run/current-system/sw/bin}"
    # Apps the shell opens get app scopes of their own (session/launching.py).
    export FLOW_APP_SCOPES=1
    # The battery warnings and the Island's battery colour use UPower's own thresholds (session/shell.qml reads these two,
    # and falls back to 20 and 5 for a value that is not a number, outside 0 to 100, or a critical not below low). They are the
    # percentage options whatever usePercentageForPolicy says: with it false UPower decides by time left, which Quickshell
    # does not expose, so the shell keeps warning by percentage.
    export FLOW_BATTERY_LOW=${toString config.services.upower.percentageLow}
    export FLOW_BATTERY_CRITICAL=${toString config.services.upower.percentageCritical}
    # One installed shell per user. This also ends a shell Niri started before the shell was a unit.
    shell_line='(/[^ ]*/)?quickshell -p /etc/flow/shell\.qml'
    if ${pkgs.procps}/bin/pkill -u "$(${pkgs.coreutils}/bin/id -u)" -f -x "$shell_line"; then
      for _ in $(${pkgs.coreutils}/bin/seq 50); do
        ${pkgs.procps}/bin/pgrep -u "$(${pkgs.coreutils}/bin/id -u)" -f -x "$shell_line" >/dev/null || break
        ${pkgs.coreutils}/bin/sleep 0.1
      done
    fi
    exec ${lib.getExe pkgs.quickshell} -p /etc/flow/shell.qml
  '';
  # Flow Platform API (docs/engineering/ADR-0009-platform-api-v1.md): a session D-Bus service and its CLI.
  apiPython = pkgs.python3.withPackages (p: [ p.pygobject3 ]);
  apiTypelibs = "${pkgs.glib}/lib/girepository-1.0:${pkgs.gobject-introspection}/lib/girepository-1.0";
  flowApi = pkgs.writeShellScriptBin "flow-api" ''
    export PYTHONPATH="${sessionPython}"
    export GI_TYPELIB_PATH="${apiTypelibs}"
    export PATH="${spaces}/bin:${config.programs.niri.package}/bin:${pkgs.quickshell}/bin:${pkgs.util-linux}/bin:$PATH"
    export FLOW_SHELL_CONFIG=/etc/flow/shell.qml
    exec ${apiPython}/bin/python3 -P -m flow_api
  '';
  # Firefox takes systemd's SIGTERM (a scope's stop at a log out, or the stop of every unit at a restart) as a crash: it
  # writes no session, and the second time in a row opens on its Restore Session page. Chromium records the exit as a
  # session's end, or dumped core and recorded a crash (docs/engineering/ADR-0022-trial-apps.md). So before a log out,
  # restart or power off their windows close, through Niri, as their close buttons do; each quits when its last window
  # closes, and up to 10 s are given for them to exit (Firefox with one window took 0.3 s, with two 5 s). Known by their
  # executables: other apps aren't asked, as one that runs on without windows (a tray app, or xwayland-satellite for an
  # X11 window) would hold every log out 10 s. Closed one after another, a Firefox that reopens its last session (by
  # Flow's default, below) gets back one window of several: in the probe, the one opened first, whichever closed last. A
  # window that asks first (a page's leave prompt) keeps its browser running, and systemd's stop then ends it.
  closeBrowsers = pkgs.writeShellScript "flow-close-browsers" ''
    export PATH="${lib.makeBinPath [ config.programs.niri.package pkgs.coreutils pkgs.jq ]}:$PATH"
    browsers=
    for window in $(niri msg -j windows | jq -r '.[] | select(.pid != null) | "\(.id):\(.pid)"'); do
      pid=''${window#*:}
      case $(readlink "/proc/$pid/exe") in
        */firefox|*/.firefox-wrapped|*/firefox-bin|*/chromium|*/chrome)
          niri msg action close-window --id "''${window%:*}"
          browsers="$browsers $pid" ;;
      esac
    done
    for _ in $(seq 100); do
      running=
      for pid in $browsers; do [ -e "/proc/$pid" ] && running=1; done
      [ -n "$running" ] || break
      sleep 0.1
    done
  '';
  # Log out (ADR-0022): the apps Flow opened close before Niri goes, so an app does not crash when its display does
  # (Firefox did, and its crash reporter opened in the next session). The shell stops first, so no automatic save
  # records the apps closing; then the browsers' windows close; then the apps' scopes stop, up to 10 s; then Niri, which
  # ends the session. An app Flow opens has an app-*.scope (session/launching.py), as do Niri's spawns and Chromium's
  # own; one D-Bus starts (Files) is a D-Bus service instead, and still ends with Niri. Not all of app.slice: systemd
  # puts dbus.socket there too, and the next login failed without it. A failed scope stays listed, so only those still
  # running are waited for.
  # Run as a unit of its own in session.slice: it may be started from an app's scope, which it stops.
  logoutNow = pkgs.writeShellScript "flow-logout-now" ''
    export PATH="${lib.makeBinPath [ config.programs.niri.package pkgs.systemd pkgs.coreutils ]}:$PATH"
    systemctl --user stop flow-shell
    ${closeBrowsers}
    systemctl --user stop --no-block 'app-*.scope'
    for _ in $(seq 100); do
      [ -n "$(systemctl --user list-units --plain --no-legend --state=active,activating,deactivating 'app-*.scope')" ] || break
      sleep 0.1
    done
    exec niri msg action quit --skip-confirmation
  '';
  flowLogout = pkgs.writeShellScriptBin "flow-logout" ''
    exec ${pkgs.systemd}/bin/systemd-run --user --quiet --collect --slice=session.slice --unit="flow-logout-$$" ${logoutNow}
  '';
  # Restart and Power off (Search's, session/search.py): as a log out, the shell stops first, so no automatic save
  # records the apps closing and recovery brings them back after the restart; then the browsers' windows close; then
  # systemd stops everything else. From a unit of its own in session.slice, as the shell, which it stops, starts it.
  # Only when logind would go ahead without asking (polkit lets a unit of the active session's user restart, but not
  # while another user is logged in, nor past an inhibitor): otherwise systemctl runs at once, as before, so a refused
  # restart leaves the shell and the browsers as they were.
  powerNow = pkgs.writeShellScript "flow-power-now" ''
    ${pkgs.systemd}/bin/systemctl --user stop flow-shell
    ${closeBrowsers}
    ${pkgs.systemd}/bin/systemctl "$1" || exec ${pkgs.systemd}/bin/systemctl --user start flow-shell
  '';
  flowPower = pkgs.writeShellScriptBin "flow-power" ''
    case "$1" in
      reboot) can=CanReboot ;;
      poweroff) can=CanPowerOff ;;
      *) echo "usage: flow-power reboot|poweroff" >&2; exit 2 ;;
    esac
    answer=$(${pkgs.systemd}/bin/busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager $can)
    [ "$answer" = 's "yes"' ] || exec ${pkgs.systemd}/bin/systemctl "$1"
    exec ${pkgs.systemd}/bin/systemd-run --user --quiet --collect --slice=session.slice --unit="flow-power-$$" ${powerNow} "$1"
  '';
  # Super+Shift+E (session/niri.kdl): Search's Log out, chosen and armed, so Enter runs flow-logout (ADR-0022). The shell
  # answers "asked"; a shell that is not running, or one started before it knew the call, does not, and Niri asks
  # instead, with its own quit: the session can always end, though then with the apps running.
  logoutAsk = pkgs.writeShellScript "flow-logout-ask" ''
    asked=$(${pkgs.coreutils}/bin/timeout 2 ${lib.getExe pkgs.quickshell} ipc -p /etc/flow/shell.qml call desk logout 2>/dev/null)
    [ "$asked" = asked ] || exec ${lib.getExe config.programs.niri.package} msg action quit
  '';
  # Super+Shift+/ (session/niri.kdl): Floe's shortcuts sheet. The shell answers "toggled"; a shell that is not running, or
  # one started before it knew the call (Niri reloads its binds before a switch restarts the shell), does not, and Niri's
  # hotkey overlay shows instead, so the keys can always be looked up.
  shortcutsAsk = pkgs.writeShellScript "flow-shortcuts-ask" ''
    shown=$(${pkgs.coreutils}/bin/timeout 2 ${lib.getExe pkgs.quickshell} ipc -p /etc/flow/shell.qml call desk shortcuts 2>/dev/null)
    [ "$shown" = toggled ] || exec ${lib.getExe config.programs.niri.package} msg action show-hotkey-overlay
  '';
  flowCli = pkgs.writeShellScriptBin "flow" ''
    export PYTHONPATH="${sessionPython}"
    export GI_TYPELIB_PATH="${apiTypelibs}"
    exec ${apiPython}/bin/python3 -P -m flow_cli "$@"
  '';
  flowApiActivation = pkgs.writeTextDir "share/dbus-1/services/io.github.mattonik.Flow1.service" ''
    [D-BUS Service]
    Name=io.github.mattonik.Flow1
    Exec=${flowApi}/bin/flow-api
    SystemdService=flow-api.service
  '';
  # Flow's Screenshot portal backend (session/screenshot_portal.py, ADR-0005): GNOME's answers an interactive
  # request with a call Niri does not implement. D-Bus starts it when the portal broker first asks.
  screenshotPortal = pkgs.writeShellScriptBin "flow-screenshot-portal" ''
    export PYTHONPATH="${sessionPython}"
    export GI_TYPELIB_PATH="${apiTypelibs}"
    export PATH="${pkgs.grim}/bin:$PATH"
    exec ${apiPython}/bin/python3 -P -m screenshot_portal
  '';
  screenshotPortalFiles = pkgs.runCommand "flow-screenshot-portal-files" { } ''
    mkdir -p $out/share/xdg-desktop-portal/portals $out/share/dbus-1/services
    cat > $out/share/xdg-desktop-portal/portals/flow.portal <<EOF
    [portal]
    DBusName=org.freedesktop.impl.portal.desktop.flow
    Interfaces=org.freedesktop.impl.portal.Screenshot;
    UseIn=niri
    EOF
    cat > $out/share/dbus-1/services/org.freedesktop.impl.portal.desktop.flow.service <<EOF
    [D-BUS Service]
    Name=org.freedesktop.impl.portal.desktop.flow
    Exec=${screenshotPortal}/bin/flow-screenshot-portal
    SystemdService=flow-screenshot-portal.service
    EOF
  '';
  # NetworkManager asks a secret agent for a password it lacks. Outside GNOME Shell, GNOME's Settings panels and the
  # connection editor rely on nm-applet for that, so it runs while one of them does, and only then. Quick settings'
  # Wi-Fi picker gives NetworkManager the password itself: an agent running beside it would be asked too, after a
  # wrong one, and answer with a dialog of its own. Its package is not installed, so neither is its login autostart
  # entry, which ran it all session (21 MiB of memory that stays, in a 1 GiB guest).
  # The wrappers share one nm-applet: each one open is a file in users/, the first starts the agent and the last stops
  # it, under a lock. So a second GNOME panel (which hands its request to the running one and exits) or the editor
  # closing first leaves the agent to the window still open. A file holds its wrapper's start time, so a wrapper
  # killed outright leaves a file the next one removes, even once its pid is used again.
  withSecretAgent = name: command: pkgs.writeShellScriptBin name ''
    dir="''${XDG_RUNTIME_DIR:?}/flow-secret-agent"
    mkdir -p "$dir/users"
    started() { sed 's/.*) //' "/proc/$1/stat" 2>/dev/null | cut -d' ' -f20; }
    applet() { case $(cat "/proc/$1/comm" 2>/dev/null) in *nm-applet*) return 0 ;; esac; return 1; }
    settle() {
      for user in "$dir"/users/*; do
        [ -e "$user" ] && [ "$(cat "$user")" != "$(started "''${user##*/}")" ] && rm -f "$user"
      done
      agent=$(cat "$dir/agent" 2>/dev/null)
      applet "$agent" || agent=
      if [ -n "$(ls -A "$dir/users")" ]; then
        if [ -z "$agent" ]; then
          ${pkgs.networkmanagerapplet}/bin/nm-applet >/dev/null 2>&1 9>&- &
          echo $! > "$dir/agent"
          # Until the forked shell has become nm-applet, the next wrapper would not know it for the agent.
          for _ in {1..20}; do applet $! && break; sleep 0.1; done
        fi
      else
        [ -z "$agent" ] || kill "$agent" 2>/dev/null
        rm -f "$dir/agent"
      fi
    }
    exec 9>"$dir/lock"
    ${pkgs.util-linux}/bin/flock 9; started $$ > "$dir/users/$$"; settle; ${pkgs.util-linux}/bin/flock -u 9
    trap '${pkgs.util-linux}/bin/flock 9; rm -f "$dir/users/$$"; settle' EXIT
    trap 'exit 143' TERM HUP INT
    {
    ${command}
    } 9>&-
  '';
  # GNOME Settings with the agent and what it needs outside GNOME, however it starts: by name (docs/hardware-testing.md
  # opens its Bluetooth panel so), from Quick settings, or over D-Bus. Its desktop entry is D-Bus-activatable, so Flow's
  # `gio launch` (a pin, session recovery) starts it through its D-Bus service; this one, of higher priority than the
  # package's, runs the wrapper.
  gnomeSettingsBin = withSecretAgent "gnome-control-center" ''
    export XDG_CURRENT_DESKTOP=GNOME
    export XDG_DATA_DIRS="${pkgs.gnome-control-center}/share:''${XDG_DATA_DIRS:-/run/current-system/sw/share:/usr/share}"
    export PATH="${lib.makeBinPath [ pkgs.gnome-control-center ]}:$PATH"
    ${lib.getExe pkgs.gnome-control-center} "$@"
  '';
  # GNOME's Bluetooth panel learns whether there is Bluetooth at all from gnome-settings-daemon's rfkill service
  # (org.gnome.SettingsDaemon.Rfkill, its BluetoothHasAirplaneMode): without it, it shows "No Bluetooth Found" whatever
  # BlueZ says. GNOME starts that service with its session; here the panel's request starts it, over D-Bus, and it then
  # stays for the session. It needs nothing of GNOME's session (it warns once that there is no session manager).
  gnomeSettings = pkgs.runCommand "gnome-control-center-flow" { } ''
    mkdir -p $out/bin $out/share/dbus-1/services
    ln -s ${gnomeSettingsBin}/bin/gnome-control-center $out/bin/gnome-control-center
    cat > $out/share/dbus-1/services/org.gnome.Settings.service <<EOF
    [D-BUS Service]
    Name=org.gnome.Settings
    Exec=${gnomeSettingsBin}/bin/gnome-control-center --gapplication-service
    EOF
    cat > $out/share/dbus-1/services/org.gnome.SettingsDaemon.Rfkill.service <<EOF
    [D-BUS Service]
    Name=org.gnome.SettingsDaemon.Rfkill
    Exec=${pkgs.gnome-settings-daemon}/libexec/gsd-rfkill
    EOF
  '';
  wifiSettings = pkgs.writeShellScriptBin "flow-wifi-settings" ''
    exec ${gnomeSettingsBin}/bin/gnome-control-center wifi
  '';
  # Quick settings' Bluetooth settings: GNOME's panel pairs a device that shows or asks for a code (its agent runs while
  # it is open), which the Bluetooth page cannot.
  # gsd-rfkill takes its bus name about 75 ms before it exports its object (measured in the guest). A panel that starts
  # in that window reads no properties and stays on "No Bluetooth Found", so the first read here starts the service and
  # the loop waits, at most 3 s, until the property answers. Once it has started this read answers at once.
  bluetoothSettings = pkgs.writeShellScriptBin "flow-bluetooth-settings" ''
    for _ in $(seq 30); do
      ${pkgs.systemd}/bin/busctl --user get-property org.gnome.SettingsDaemon.Rfkill /org/gnome/SettingsDaemon/Rfkill \
        org.gnome.SettingsDaemon.Rfkill BluetoothHasAirplaneMode >/dev/null 2>&1 && break
      sleep 0.1
    done
    exec ${gnomeSettingsBin}/bin/gnome-control-center bluetooth
  '';
  connectionEditor = withSecretAgent "flow-connection-editor" ''
    ${pkgs.networkmanagerapplet}/bin/nm-connection-editor "$@"
  '';
  kdeSettings = pkgs.writeShellScriptBin "systemsettings" ''
    export QML2_IMPORT_PATH="${lib.makeSearchPath "lib/qt-6/qml" [ pkgs.qt6.qtpositioning pkgs.qt6.qtlocation pkgs.kdePackages.kirigami-addons pkgs.kdePackages.kdeclarative ]}''${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"
    exec ${lib.getExe pkgs.kdePackages.systemsettings} "$@"
  '';
  # Super+Shift+K and Quick settings' On-screen keyboard row (session/flow-keyboard.sh).
  keyboard = pkgs.writeShellScriptBin "flow-keyboard" ''
    export PATH="${lib.makeBinPath [ pkgs.coreutils pkgs.util-linux pkgs.procps pkgs.wvkbd ]}:$PATH"
    exec ${pkgs.bash}/bin/sh ${../session/flow-keyboard.sh} "$@"
  '';
  niriConfig = pkgs.replaceVars ../session/niri.kdl {
    # Polar Night until the shell writes the user's appearance (~/.config/flow/niri-appearance.kdl).
    niriAppearance = ../design/generated/niri-dark.kdl;
    terminal = lib.getExe pkgs.foot;
    lock = lib.getExe flowLock;
    idle = lib.getExe pkgs.swayidle;
    shell = lib.getExe pkgs.quickshell;
    shellConfig = "/etc/flow/shell.qml";
    spaces = lib.getExe spaces;
    keyboard = lib.getExe keyboard;
    inherit logoutAsk shortcutsAsk;
  };
  # The trial's Chromium reads the camera through the camera portal and PipeWire (WebRtcPipeWireCamera), so the in-use
  # capsule sees it (ADR-0023); the portal asks once, for every unsandboxed app. The flag is the wrapper's, so every
  # launch has it: Chromium runs one process per profile, and the first launch's flags hold for every window of it,
  # the browser's own entry's included. It goes after the wrapper's own --enable-features (WaylandWindowDecorations,
  # with NIXOS_OZONE_WL) and names both, so it holds whether Chromium keeps the last of them or merges them (not
  # checked).
  chromium = pkgs.chromium.override {
    commandLineArgs = "--enable-features=WaylandWindowDecorations,WebRtcPipeWireCamera";
  };
  # ADR-0020's apps (docs/engineering/ADR-0022-trial-apps.md). Flow knows an app by its Wayland app ID and opens it from
  # the desktop entry of that name. A Chromium --app window's ID is chrome-<host>_<path>-Default, and only on Wayland:
  # through XWayland every one is Chromium-browser.
  webApp = name: url: let
    # As Chromium names an --app window: host, "_", path, with every "/" an "_" (https://chatgpt.com/ is
    # chrome-chatgpt.com__-Default).
    rest = lib.removePrefix "https://" url;
    host = builtins.head (lib.splitString "/" rest);
    id = "chrome-${host}_${builtins.replaceStrings [ "/" ] [ "_" ] (lib.removePrefix host rest)}-Default";
  in pkgs.writeTextFile {
    name = "trial-app-${lib.toLower name}";
    destination = "/share/applications/${id}.desktop";
    text = ''
      [Desktop Entry]
      Type=Application
      Name=${name}
      Comment=${name} in Chromium, as an app
      Exec=${lib.getExe chromium} --ozone-platform=wayland --app=${url}
      Icon=internet-chat
      Categories=Network;Chat;
      StartupWMClass=${id}
    '';
  };
  # Figma in a Firefox profile of its own, so it is an app of its own (flow-figma) beside the browser (firefox). Each
  # start writes the profile's user.js, Flow's preferences for it, which Firefox applies at every start: its tabs open
  # again at each start, without Firefox's welcome page. The first start, which makes the profile, also opens Figma;
  # later starts open nothing, and Firefox brings the tabs back.
  # With services.flow.figmaFonts.enable, the profile lets www.figma.com's pages reach this machine without Firefox's
  # local network access prompt (ADR-0022, *Figma's fonts*); without it, the line says so too, as Firefox keeps in
  # prefs.js what an earlier user.js set.
  figmaPrefs = [
    ''"browser.startup.page", 3''
    ''"browser.aboutwelcome.enabled", false''
    ''"trailhead.firstrun.didSeeAboutWelcome", true''
    ''"browser.startup.homepage_override.mstone", "ignore"''
    ''"browser.shell.checkDefaultBrowser", false''
    ''"datareporting.policy.firstRunURL", ""''
    ''"network.lna.skip-domains", "${lib.optionalString cfg.figmaFonts.enable "www.figma.com"}"''
  ];
  figma = pkgs.writeTextFile {
    name = "trial-app-figma";
    destination = "/bin/flow-figma";
    executable = true;
    text = ''
      #!${pkgs.runtimeShell}
      profile="''${XDG_DATA_HOME:-$HOME/.local/share}/flow/figma-firefox"
      first=
      [ -e "$profile/user.js" ] || first=1
      mkdir -p "$profile"
      printf '%s\n' ${lib.concatMapStringsSep " " (pref: lib.escapeShellArg "user_pref(${pref});") figmaPrefs} \
        > "$profile/user.js.new"
      mv "$profile/user.js.new" "$profile/user.js"
      [ -z "$first" ] || set -- "$@" https://www.figma.com/
      exec ${lib.getExe pkgs.firefox} --name flow-figma --profile "$profile" "$@"
    '';
  };
  figmaEntry = pkgs.writeTextFile {
    name = "trial-app-figma-entry";
    destination = "/share/applications/flow-figma.desktop";
    text = ''
      [Desktop Entry]
      Type=Application
      Name=Figma
      Comment=Figma in a Firefox profile of its own
      Exec=${figma}/bin/flow-figma %U
      Icon=applications-graphics
      Categories=Graphics;
      StartupWMClass=flow-figma
    '';
  };
  firefoxStartPage = { Value = 3; Status = "default"; };
  # Figma's font helper (services.flow.figmaFonts.enable). nixpkgs' figma-agent fails to build in the nixpkgs this flake
  # pins (f4a03c0, 7 November 2026; its zstd-sys looks for zstd through pkg-config), so it gets nixpkgs' own fix
  # (dfb1a9f, 9 November) here, which no binary cache has: the machine compiles it. Once the pin has the fix, the
  # package's own buildInputs aren't empty, this takes nixpkgs' package from the cache, and the override can go.
  figmaAgent = if pkgs.figma-agent.buildInputs or [ ] != [ ] then pkgs.figma-agent
    else pkgs.figma-agent.overrideAttrs (old: {
      nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ pkgs.pkg-config ];
      buildInputs = [ pkgs.zstd ];
    });
  trialApps = [
    chromium figma figmaEntry
    (webApp "Teams" "https://teams.microsoft.com/")
    (webApp "ChatGPT" "https://chatgpt.com/")
    (webApp "Messages" "https://messages.google.com/web/")
  ];
in {
  options.services.flow.enable = lib.mkEnableOption "the experimental Flow session";
  options.services.flow.niriResizeEdges.enable = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = ''
      Whether to install Niri with Flow's patch (patches/niri-resize-edges.patch), which makes Niri's IPC say which
      edges a resize drag holds. With it, a drag of a Group app's left or top edge moves the app on that side, and a
      drag is settled once Niri says it has ended. Without it, the app after the dragged one gives the difference
      (the one before it, for the last), whichever edge was dragged, and the input going still says when a drag has
      ended.

      No binary cache has the patched Niri, so turning this on compiles Niri from source on this machine, and again
      on each nixpkgs update that changes Niri or what it is built from: 454 s and about 6 GB of disk on a 4-core
      test VM with 7 GB of memory, untried on a device with 1 GB. The patch is for Niri 26.04; with another Niri
      this installs it unpatched. A machine's own programs.niri.package wins over it.
    '';
  };
  options.services.flow.displaylink.enable = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = ''
      Whether to support DisplayLink docks and adapters (USB graphics, vendor 17e9): the EVDI kernel module and
      DisplayLink's service, dlm.service, which udev starts when a dock arrives. Flow turns on nixpkgs' own DisplayLink
      support, which is keyed on services.xserver.videoDrivers; that list is all Flow sets, and it starts no X server.

      DisplayLink's driver is unfree, and nixpkgs builds it only from a file you download yourself, so two steps are
      yours. Allow the package in your own configuration (Flow does not):
      `nixpkgs.config.allowUnfreePackages = [ "displaylink" ];`
      (a list that merges with your other modules' and with allowUnfreePredicate; a nixpkgs older than that option needs
      `allowUnfreePredicate` instead, which replaces any predicate you already have)
      and download the driver once from https://www.synaptics.com/products/displaylink-usb-graphics-software-ubuntu-63,
      then add it to the Nix store as the build's error message says:
      `mv "DisplayLink USB Graphics Software for Ubuntu6.3-EXE.zip" displaylink-630.zip`
      `nix-prefetch-url file://$PWD/displaylink-630.zip`

      Settings, Displays & Docks shows whether the driver, EVDI and the service work. Flow promises support only for
      docks tested by name (docs/IMPLEMENTATION_STATUS.md, F-019).
    '';
  };
  options.services.flow.trialLog.enable = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = ''
      Whether Floe records the counts of the Floe or Omarchy trial's daily log
      (docs/engineering/ADR-0020-floe-or-omarchy-trial.md, *3. The daily log*): the build, rearrangements, lost places and
      crashes, in ~/.local/state/flow/trial/, for `flow-trial-log today` to print and `flow-trial-log export` to write
      out. Place names (apps' names), app IDs, signals and times only: no titles, message content or documents. On while
      the trial runs.
    '';
  };
  options.services.flow.revision = lib.mkOption {
    type = lib.types.str;
    default = "unknown";
    description = "Floe's commit, for the daily log's build; this flake's nixosModules set it.";
  };
  options.services.flow.trialApps.enable = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = ''
      Whether to install the apps of the Floe or Omarchy trial (docs/engineering/ADR-0020-floe-or-omarchy-trial.md,
      ADR-0022-trial-apps.md): Chromium, with Teams, ChatGPT and Google Messages as web apps, each with an app ID and a
      desktop entry of its own, and Figma (`flow-figma`), Firefox in a profile of its own. Firefox reopens its last
      windows and tabs by default (`browser.startup.page` 3, as a policy's default, which the user's own setting
      overrides), so the browser comes back with its tabs after a log out (of several windows, only one). On
      while the trial runs.

      The web apps keep their sign-in in Chromium's default profile, whose cookie key is in the login keyring: with a
      password login PAM unlocks it; with automatic login, Chromium asks for it at every login.
    '';
  };
  options.services.flow.figmaFonts.enable = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = ''
      Whether Figma in a browser can use the fonts installed on this machine (ADR-0020's check 7; ADR-0022, *Figma's
      fonts*). figma.com finds them through a font helper on 127.0.0.1:44950; this runs nixpkgs' figma-agent
      (figma-agent-linux, MIT), a user service started with Niri's session. It lists the fonts in fontconfig's
      folders, ~/.local/share/fonts included, and reads them again at each request, so a font added there shows without
      a restart; it answers only https://www.figma.com's pages (CORS), and serves only font files it found. Figma's own
      place (`flow-figma`, with services.flow.trialApps.enable) then lets www.figma.com reach it without Firefox's
      local network prompt. Figma connects once the user, signed in, chooses Connect under Preferences, Permissions and
      helpers, Apps on device. nixosModules.intel-mac turns it on.
    '';
  };
  config = lib.mkIf cfg.enable {
    # The seat's user may open touchpads, and no other input device, so that the controller can land a swipe on a
    # place (session/swipe.py, ADR-0021). logind's ACL is read and write: any process of the user could also write
    # touchpad events or grab the device (ADR-0021, Exposure). Before 73-seat-late.rules, which turns the uaccess tag
    # into the ACL; ID_INPUT_TOUCHPAD is set by 60-input-id.rules.
    services.udev.packages = [
      (pkgs.writeTextFile {
        name = "flow-touchpad-udev-rules";
        destination = "/lib/udev/rules.d/70-flow-touchpad.rules";
        text = ''
          ACTION!="remove", SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_TOUCHPAD}=="1", TAG+="uaccess"
        '';
      })
    ];
    # DisplayLink (above). After the machine's own list, so an X server that some other module runs keeps its drivers
    # first; "modesetting" is there for a machine that defines none, whose default list this definition replaces.
    services.xserver.videoDrivers = lib.mkIf cfg.displaylink.enable (lib.mkAfter [ "modesetting" "displaylink" ]);
    programs.niri.enable = true;
    # Flow's Niri patch, opt-in (services.flow.niriResizeEdges.enable): Niri says which edges a resize drag moves, so a
    # drag of a Group app's left or top edge moves the app on that side (docs/engineering/niri-resize-edges.md, with
    # the draft upstream issue and pull request; not upstream). Off, Niri's module keeps its own package. Once
    # nixpkgs' Niri has the field, drop this line, the option, its warnings below, and in flake.nix the test system's
    # setting, the module check's test of the field and the DisplayLink check's Niri assert. Flow reads the field when Niri
    # sends it; without it the next app gives (the previous one, for the last). The patch is for Niri 26.04 only, so
    # another Niri is installed unpatched rather than failing the build (the flake's module check fails then, for
    # Flow's own pin). A machine's own programs.niri.package wins over it.
    programs.niri.package = lib.mkIf cfg.niriResizeEdges.enable (lib.mkDefault (if pkgs.niri.version == "26.04" then pkgs.niri.overrideAttrs (old: { patches = (old.patches or [ ]) ++ [ ../patches/niri-resize-edges.patch ]; }) else pkgs.niri));
    # Screenshot: Flow's own backend, above; the rest stays as Niri's module chose it. The broker reads this when
    # it starts: after the first switch to it, Screenshot reaches Flow's backend from the next login.
    xdg.portal.extraPortals = [ screenshotPortalFiles ];
    # flow-niri-appearance writes GNOME's color-scheme and accent-color for the portal (ADR-0024): dconf's service.
    programs.dconf.enable = lib.mkDefault true;
    xdg.portal.config.niri."org.freedesktop.impl.portal.Screenshot" = "flow";
    # Flow adds one key to Niri's portal configuration; without Niri's own keys (if Niri's module ever ships its
    # niri-portals.conf as a package again, which this configuration would shadow) there would be no default and no
    # Access backend, and the broker would offer no Screenshot, FileChooser or ScreenCast.
    assertions = [{
      assertion = let niri = config.xdg.portal.config.niri; in niri ? default && niri ? "org.freedesktop.impl.portal.Access";
      message = "Flow sets xdg.portal.config.niri's Screenshot key: Niri's default and Access keys must be set beside it.";
    }];
    systemd.user.services.flow-screenshot-portal = {
      description = "Flow's Screenshot portal backend";
      partOf = [ "graphical-session.target" ];
      after = [ "graphical-session.target" ];
      serviceConfig = {
        Type = "dbus";
        BusName = "org.freedesktop.impl.portal.desktop.flow";
        ExecStart = "${screenshotPortal}/bin/flow-screenshot-portal";
        Restart = "on-failure";
        # Part of the desktop, not an app (ADR-0019).
        Slice = "session.slice";
      };
    };
    # Compressed swap in memory, twice its size up to 4 GiB; nothing is written to storage. Without swap, 1 GiB does
    # not hold one Firefox tab; zram half the memory's size was full at one tab, twice it had room left at four
    # (docs/performance.md, "One gigabyte of memory"). zstd is nixpkgs' default; it is named because it was measured.
    zramSwap = {
      enable = lib.mkDefault true;
      algorithm = lib.mkDefault "zstd";
      memoryPercent = lib.mkDefault 200;
      memoryMax = lib.mkDefault (4 * 1024 * 1024 * 1024);
    };
    # Memory pressure (docs/engineering/ADR-0019-memory-pressure.md). The user manager's session.slice holds the
    # desktop itself: Niri (its own unit says so), D-Bus, PipeWire, the portal broker, and Flow's shell, controller and
    # daemons (Slice= below). Apps are in app.slice: Flow's launches, Niri's spawns and D-Bus-started apps each get a
    # unit of their own there (session/launching.py; flow-api's too, below). Flow's lock moves itself here, and the shell
    # starts the on-screen keyboard here. Under pressure the kernel takes swap and CPU from apps first, and
    # when memory runs out systemd-oomd closes apps, never the desktop; the shell says which (session/oom_notice.py).
    systemd.oomd.enable = lib.mkDefault true;
    systemd.user.slices.session.sliceConfig = {
      # The desktop's memory never goes to swap: a frame or a key never waits for zram. In the guest an app filling memory
      # put 175 MiB of session.slice in zram without this, none with it. No MemoryLow: 400 MiB on the whole chain kept
      # neither the desktop's file pages nor its answers any better there (ADR-0019).
      MemorySwapMax = 0;
      # Five times app.slice's share of CPU (all apps together) when both want it: a burst of desktop work beside twice as many busy apps as CPUs
      # took 2.15 times as long as alone at the default weight, about 1.5 times at this one.
      CPUWeight = 500;
    };
    systemd.user.slices.app.sliceConfig = {
      # Memory running out: memory and swap both past systemd-oomd's SwapUsedLimit (90%), the app using the most swap
      # goes. With zram this is what fires: an app thrashing on zram is busy decompressing, which counts little as
      # pressure, and without it the kernel's own killer acts once swap is full, saying nothing.
      ManagedOOMSwap = "kill";
      # An app thrashing: app.slice stalled on memory over 60% of the time (a ten-second average) for 10 s; the app
      # reclaiming the most goes (not always the app causing it), and again 10 s later while it stays over. 60% is
      # systemd's default, which no zram run of a real app reached (the 1 GiB runs' worst was 40% for the whole system);
      # 10 s rather than its default 30 s: a thrashing app is closed after a third as long frozen.
      ManagedOOMMemoryPressure = "kill";
      ManagedOOMMemoryPressureLimit = "60%";
      ManagedOOMMemoryPressureDurationSec = "10s";
    };
    # oomd watching every user's whole slice, or the root slice, would put the desktop among its candidates.
    warnings = lib.optional (config.systemd.oomd.enableUserSlices || config.systemd.oomd.enableRootSlice)
      "systemd.oomd.enableUserSlices and enableRootSlice let systemd-oomd close Flow's desktop (Niri, the shell) under memory pressure; Flow's own policy on app.slice closes only apps (ADR-0019)."
      # services.flow.niriResizeEdges.enable on, and Niri without the patch all the same: say why the next app gives.
      ++ lib.optional (cfg.niriResizeEdges.enable && pkgs.niri.version != "26.04")
        "services.flow.niriResizeEdges.enable: Niri ${pkgs.niri.version} is installed without Flow's patch, which is for Niri 26.04; a drag of a Group app's edge moves the next app."
      ++ lib.optional (cfg.niriResizeEdges.enable && options.programs.niri.package.highestPrio < 1000)
        "services.flow.niriResizeEdges.enable: this machine sets its own programs.niri.package, which is installed instead of Flow's patched Niri.";
    # PipeWire's X11 bell module connects to the X display when PipeWire starts, so Niri started Xwayland at every
    # login, for no X app. Without it Xwayland starts when the first X app connects.
    services.pipewire.extraConfig.pipewire."90-flow-no-x11-bell"."context.properties"."module.x11.bell" = false;
    # Flow's lock authenticates through its own service; swaylock's stays for the fallback and for a user's own swaylock configuration.
    security.pam.services.flow-lock = {};
    security.pam.services.swaylock = {};
    # The lock screen's PIN (ADR-0017): a service of its own that only Flow's lock uses, so a PIN opens nothing else. pam_exec
    # gives the PIN to flow-lock-pin check, which asks the root-owned store (ADR-0018) to count the try and compare it;
    # every other answer is a refusal, delayed about a second (libpam randomises it to 0.5-1.5 s). The account is checked as for
    # the password.
    security.pam.services.flow-lock-pin.text = ''
      auth optional ${pkgs.pam}/lib/security/pam_faildelay.so delay=1000000
      auth [success=done default=ignore] ${pkgs.pam}/lib/security/pam_exec.so expose_authtok quiet ${lockPinCheck}
      auth required ${pkgs.pam}/lib/security/pam_deny.so
      account required ${pkgs.pam}/lib/security/pam_unix.so
    '';
    # The PIN's store (ADR-0018). Any local user may connect, and is answered about their own PIN only: the store takes the
    # caller's uid from the kernel (SO_PEERCRED). Each connection starts one flow-lock-pin@ process, which reads one request,
    # answers and exits: 8 at once at most, 5 s for the request, 30 s for the whole. Root, sandboxed: no capabilities, no network,
    # nothing writable but its state folder (700). Setting, changing or removing the PIN, or forgetting wrong tries, needs the
    # account password, checked with flow-lock-pin-password; the store itself makes a refused password take 2 s, one at a time
    # for each user.
    systemd.sockets.flow-lock-pin = {
      description = "Flow's lock screen PIN store";
      wantedBy = [ "sockets.target" ];
      socketConfig = {
        ListenStream = "/run/flow-lock-pin.sock";
        SocketMode = "0666";
        Accept = true;
        MaxConnections = 8;
        # For AF_UNIX the source is the caller's uid: one user can't take every connection from another.
        MaxConnectionsPerSource = 4;
      };
    };
    systemd.services."flow-lock-pin@" = {
      description = "Flow's lock screen PIN store (one request)";
      environment.PYTHONPATH = "${lockPinStorePython}";
      serviceConfig = {
        ExecStart = lockPinStore;
        StandardInput = "socket";
        StandardOutput = "socket";
        StandardError = "journal";
        StateDirectory = "flow-lock-pin";
        StateDirectoryMode = "0700";
        UMask = "0077";
        RuntimeMaxSec = 30;
        CapabilityBoundingSet = "";
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateTmp = true;
        PrivateDevices = true;
        PrivateNetwork = true;
        RestrictAddressFamilies = "AF_UNIX";
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectKernelLogs = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        ProtectHostname = true;
        RestrictNamespaces = true;
        RestrictRealtime = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
        SystemCallArchitectures = "native";
        SystemCallFilter = [ "@system-service" ];
      };
    };
    # The store's password check: the account password, as at a login (and the account still valid).
    security.pam.services.flow-lock-pin-password.text = ''
      auth required ${pkgs.pam}/lib/security/pam_unix.so
      account required ${pkgs.pam}/lib/security/pam_unix.so
    '';
    # swayidle's before-sleep holds the sleep with a logind delay lock until flow-lock -f returns (locked, or after 15 s);
    # logind's default 5 s would suspend before a lock that needs its fallback (5 s to give up on Flow's lock, then swaylock).
    services.logind.settings.Login.InhibitDelayMaxSec = lib.mkDefault 20;
    hardware.graphics.enable = true;
    # BlueZ, for Quick settings' Bluetooth row, which reads and writes its default adapter. mkDefault: a machine may say otherwise.
    hardware.bluetooth.enable = lib.mkDefault true;
    # UPower, for Quick settings' Battery row (shown only on a laptop battery). mkDefault: a machine may say otherwise.
    services.upower.enable = lib.mkDefault true;
    # power-profiles-daemon, for Quick settings' Power mode row (Power saver, Balanced, Performance where the hardware has one).
    # The pinned nixpkgs asserts it against services.tlp and services.auto-cpufreq: a machine that uses either sets this to false.
    services.power-profiles-daemon.enable = lib.mkDefault true;
    fonts.packages = with pkgs; [
      noto-fonts
      noto-fonts-cjk-sans
      noto-fonts-color-emoji
    ];
    fonts.fontconfig.defaultFonts = {
      sansSerif = [ "Noto Sans" ];
      monospace = [ "Noto Sans Mono" ];
      emoji = [ "Noto Color Emoji" ];
    };
    security.polkit.enable = true;
    # Screen readers reach the shell and apps over AT-SPI, and so does the opt-in app menu (flow-appmenu).
    # Without it the session bus cannot start the accessibility bus and nothing is exposed.
    services.gnome.at-spi2-core.enable = true;
    # The accessibility bus starts at-spi's registry as a transient unit of its own, outside the bus's unit, and the
    # registry does not exit when its bus goes. Without this every bus stop (the graphical session ends) leaves one
    # more registry running in a user manager that outlives the session. at-spi2-core's own unit comes from
    # systemd.packages, so this is a drop-in on it.
    systemd.user.services.at-spi-dbus-bus.serviceConfig.ExecStopPost =
      "-${pkgs.systemd}/bin/systemctl --user stop 'dbus-*-org.a11y.atspi.Registry@*.service'";
    environment.systemPackages = (with pkgs; [
      foot quickshell swaylock firefox nautilus gnome-control-center (lib.hiPrio gnomeSettings) connectionEditor spaces appmenu keyboard wvkbd wifiSettings bluetoothSettings niriAppearanceSync grim
      # Search's Lock screen runs it as Super+L does.
      flowLock lockPin
      # Search's Log out, Restart and Power off.
      flowLogout
      flowPower
      xwayland-satellite mesa-demos wayland-utils recovery search wireplumber networkmanager flowCli controller
      displaysReader
    ]) ++ lib.optionals cfg.trialLog.enable [ trialLog ] ++ lib.optionals config.services.desktopManager.plasma6.enable [ (lib.hiPrio kdeSettings) ]
      ++ lib.optionals cfg.trialApps.enable trialApps;
    services.dbus.packages = [ flowApiActivation ];
    # Started on first use by D-Bus activation; it reads Flow state through flow-spaces.
    systemd.user.services.flow-api = {
      description = "Flow Platform API";
      # Bound to the graphical session, so a user manager that outlives a login never keeps a stale Niri socket.
      partOf = [ "graphical-session.target" ];
      after = [ "graphical-session.target" ];
      serviceConfig = {
        Type = "dbus";
        BusName = "io.github.mattonik.Flow1";
        ExecStart = "${flowApi}/bin/flow-api";
        # FocusSpace opens a closed pinned app: in an app scope of its own in app.slice, not in this unit, which is in the
        # desktop's slice (session/launching.py).
        Environment = "FLOW_APP_SCOPES=1";
        # Also after a crash: the shell must not keep showing activities nobody owns.
        ExecStopPost = "${pkgs.coreutils}/bin/rm -f %t/flow-activities.json";
        Restart = "on-failure";
        Slice = "session.slice";
      };
    };
    # Figma's font helper (services.flow.figmaFonts.enable): started with Niri's session and stopped with it. Not
    # graphical-session.target, which a user manager that outlives a log out (another login of the user's, an ssh one in
    # the guest) keeps active, so the next login wouldn't start it; and bound to Niri, not part of it: Niri ending by
    # itself, as a log out ends it, stops a unit bound to it, while PartOf= passes on only systemd's own stops. In
    # app.slice, systemd's default for a user service: it serves an app, it isn't the desktop (ADR-0019). A switch
    # doesn't start it; the next login does.
    systemd.user.services.flow-figma-agent = lib.mkIf cfg.figmaFonts.enable {
      description = "Figma's font helper, for this machine's fonts in Figma";
      wantedBy = [ "niri.service" ];
      bindsTo = [ "niri.service" ];
      after = [ "niri.service" ];
      serviceConfig = {
        # It reads its font folders once, at its start, and leaves out any that doesn't exist yet: ~/.local/share/fonts
        # (fontconfig's folder for the user's own fonts) must, or a font installed there later never shows.
        ExecStartPre = "${pkgs.coreutils}/bin/mkdir -p %h/.local/share/fonts";
        ExecStart = lib.getExe figmaAgent;
        Restart = "on-failure";
      };
    };
    # The shell is a user unit of the Niri session. A switch restarts it when its files or Quickshell
    # change, as it does any changed user unit: Quickshell's own live reload cannot load a
    # configuration that adds an inline component, and does not reliably notice a switch.
    # A switch restarts a changed unit but does not start a new one wanted by niri.service, so the
    # first switch to this module would leave a shell Niri spawned before; start the unit while Niri
    # runs (a no-op when it is running). Its launcher replaces the older shell.
    # Only a unit that has never run in this user manager: a user who stopped it to run a development
    # shell keeps it stopped.
    system.userActivationScripts.flow-shell = ''
      if ${pkgs.systemd}/bin/systemctl --user is-active --quiet niri.service \
        && [ "$(${pkgs.systemd}/bin/systemctl --user show flow-shell.service -p ActiveEnterTimestampMonotonic --value)" = 0 ]; then
        ${pkgs.systemd}/bin/systemctl --user start flow-shell.service || true
      fi
    '';
    systemd.user.services.flow-shell = {
      description = "Flow shell";
      wantedBy = [ "niri.service" ];
      partOf = [ "niri.service" ];
      after = [ "niri.service" ];
      # The controller the shell starts runs Flow's Python: a switch that changes it restarts the shell, so a
      # controller never keeps running code older than the flow-spaces actions beside it.
      restartTriggers = [ shellFiles pkgs.quickshell controller ];
      # A shell that keeps failing stops trying after five starts in a minute, two seconds apart.
      unitConfig = { StartLimitIntervalSec = 60; StartLimitBurst = 5; };
      serviceConfig = {
        ExecStart = "${shellLauncher}/bin/flow-shell";
        Restart = "on-failure";
        RestartSec = 2;
        # The daily log (session/trial_log.py): each start, and a stop systemd calls a failure (its $SERVICE_RESULT), for
        # Crashes. A "-": the log never fails the shell.
        ExecStartPost = lib.mkIf cfg.trialLog.enable "-${trialLog}/bin/flow-trial-log unit-start flow-shell";
        ExecStopPost = lib.mkIf cfg.trialLog.enable "-${trialLog}/bin/flow-trial-log unit-stop flow-shell";
        # The desktop's slice, beside Niri: never in swap, CPU first, never closed by systemd-oomd (ADR-0019). The
        # controller and the shell's other helpers run in this unit too.
        Slice = "session.slice";
        # Apps get scopes of their own; this is the safeguard for any launch path that missed one, so
        # that stopping or restarting the shell never ends an app.
        KillMode = "process";
      };
    };
    # The daily log's session: its start, with the build, and how it ended (Niri's unit's $SERVICE_RESULT). A drop-in on
    # Niri's own unit, which a switch never restarts (X-RestartIfChanged=false).
    systemd.user.services.niri.serviceConfig = lib.mkIf cfg.trialLog.enable {
      ExecStartPost = "-${trialLog}/bin/flow-trial-log session-start";
      ExecStopPost = "-${trialLog}/bin/flow-trial-log session-end";
    };
    environment.etc."flow-revision".text = cfg.revision + "\n";
    environment.etc."niri/config.kdl".source = niriConfig;
    environment.etc."flow".source = shellFiles;
    # The browser place (ADR-0022) comes back with its tabs: a log out quits Firefox as its close buttons do, and
    # Firefox's own default (browser.startup.page=1) then opens its home page. A policy's "default" sets the default
    # only, so the user's own choice in Firefox's settings wins. Through programs.firefox when a configuration uses
    # it, as its policies are that same file; otherwise the file itself.
    programs.firefox.policies.Preferences = lib.mkIf cfg.trialApps.enable { "browser.startup.page" = firefoxStartPage; };
    environment.etc."firefox/policies/policies.json" = lib.mkIf (cfg.trialApps.enable && !config.programs.firefox.enable) {
      text = builtins.toJSON { policies.Preferences."browser.startup.page" = firefoxStartPage; };
    };
    environment.sessionVariables.NIXOS_OZONE_WL = "1";
  };
}
