{
  description = "Flow: a multiplatform Linux session";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  # Asahi Linux's kernel, boot chain and firmware for an Apple Silicon MacBook (nixosModules.macbook, ADR-0020). Its own
  # nixpkgs is replaced by Flow's, so the MacBook gets the same Niri, Quickshell and apps as the test system; no binary
  # cache has its kernel, so a MacBook compiles it (docs/macbook-install.md).
  inputs.apple-silicon = {
    url = "github:nix-community/nixos-apple-silicon";
    inputs.nixpkgs.follows = "nixpkgs";
  };
  # Per-model settings for the Intel MacBook Airs (nixosModules.intel-mac's machines import one; its check uses them),
  # with Flow's nixpkgs, so a machine fetches one nixpkgs.
  inputs.nixos-hardware = {
    url = "github:NixOS/nixos-hardware";
    inputs.nixpkgs.follows = "nixpkgs";
  };
  outputs = { self, nixpkgs, apple-silicon, nixos-hardware, ... }: let
    revision = { services.flow.revision = self.shortRev or self.dirtyShortRev or "unknown"; };
  in {
    checks.aarch64-linux.spaces = let pkgs = nixpkgs.legacyPackages.aarch64-linux; in
      pkgs.runCommand "flow-spaces-tests" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        cd ${./.}
        python -B -m unittest discover -s tests -v
        touch $out
      '';
    # Flow's own pieces of the test system, without the rest of it: the rendered Niri config, which Niri
    # must accept, and the wrappers. Building one runs its shell syntax check; a placeholder that
    # replaceVars cannot fill fails the Niri config. CI builds this (.github/workflows/floe-tests.yml).
    # Wrappers are found by name, flow*, so one named otherwise is left out: systemsettings, which is
    # installed only with Plasma, is not checked. Screen readers, and the opt-in app menu, need the
    # accessibility bus: the evaluated setting must be on, whichever module sets it.
    # The installed flow-search runs for real: the shell's search panel needs `--json` to answer with
    # results, `--files` to find a file by name in a user folder, and `--open` to find gio (opening a missing
    # file fails in gio, never for want of it).
    checks.aarch64-linux.module = let
      inherit (self.nixosConfigurations.test) config pkgs;
      inherit (nixpkgs) lib;
      niriConfig = config.environment.etc."niri/config.kdl".source;
      wrappers = builtins.filter (p: lib.hasPrefix "flow" (lib.getName p)) config.environment.systemPackages
        ++ [ config.systemd.user.services.flow-shell.serviceConfig.ExecStart
             config.systemd.user.services.flow-api.serviceConfig.ExecStart
             config.systemd.user.services.flow-screenshot-portal.serviceConfig.ExecStart ];
      search = lib.findFirst (p: lib.getName p == "flow-search") (throw "no flow-search") config.environment.systemPackages;
      flowLock = lib.findFirst (p: lib.getName p == "flow-lock") (throw "no flow-lock") config.environment.systemPackages;
      # The portal backends Flow intends (ADR-0005, F-012), as the broker will read them: GNOME's (Nautilus's file
      # chooser, screen casting through Niri) before GTK's; screen casting needs PipeWire (NixOS's
      # graphical-desktop module, which Niri's session enables, turns it on by default; Quick Settings' volume needs
      # WirePlumber too).
      portals = config.environment.etc."xdg/xdg-desktop-portal/niri-portals.conf".text;
      portalNames = map (p: lib.getName p) config.xdg.portal.extraPortals;
      # The shell's battery thresholds are UPower's own: the launcher exports them from services.upower.percentage*, and a
      # machine that changes the options must change what it exports (session/shell.qml reads the two variables).
      launcher = config.systemd.user.services.flow-shell.serviceConfig.ExecStart;
      customConfig = (self.nixosConfigurations.test.extendModules { modules = [ {
        services.upower.percentageLow = 30;
        services.upower.percentageCritical = 10;
      } ]; }).config;
      customLauncher = customConfig.systemd.user.services.flow-shell.serviceConfig.ExecStart;
      # The lock exports the same thresholds (ADR-0015): checked at the defaults and at the custom ones, so a fixed number fails.
      customLock = lib.findFirst (p: lib.getName p == "flow-lock") (throw "no flow-lock") customConfig.environment.systemPackages;
      # The lock screen's PIN (ADR-0017): its own PAM service, pam_exec giving the PIN to flow-lock-pin check on the user's own
      # state folder (never one named by an argument or a test variable), a second's delay on a refusal, and the account checked.
      pinPam = config.security.pam.services.flow-lock-pin.text;
      pinPamFile = pkgs.writeText "flow-lock-pin-pam" pinPam;
      # The PIN's root-owned store (ADR-0018): a socket any local user may reach, one root process per connection, its own state
      # folder (700), no capabilities, the account password checked by a PAM service of its own, and no test option in what ships.
      pinSocket = config.systemd.sockets.flow-lock-pin;
      pinStore = config.systemd.services."flow-lock-pin@".serviceConfig;
      pinStoreExec = pinStore.ExecStart;
      pinPasswordPam = config.security.pam.services.flow-lock-pin-password.text;
      # Memory pressure (ADR-0019): the desktop's units in session.slice, which never swaps and gets CPU first; systemd-oomd
      # closes only apps, in app.slice, when memory runs out or an app thrashes.
      userUnit = name: config.systemd.user.units.${name}.text;
      # The trial's apps (ADR-0022): each web app native on Wayland, where its window gets an app ID of its own (through
      # XWayland every one is Chromium-browser); Figma a Firefox of its own name, whose profile reopens its tabs.
      trialApp = name: (lib.findFirst (p: lib.getName p == "trial-app-${name}") (throw "no trial-app-${name}")
        config.environment.systemPackages).text;
      webApps = map trialApp [ "teams" "chatgpt" "chat" ];
      logout = lib.findFirst (p: lib.getName p == "flow-logout") (throw "no flow-logout") config.environment.systemPackages;
      power = lib.findFirst (p: lib.getName p == "flow-power") (throw "no flow-power") config.environment.systemPackages;
      # Switched off, the option takes them all away, Chromium too.
      withoutTrialAppsConfig = (self.nixosConfigurations.test.extendModules { modules = [ {
        services.flow.trialApps.enable = false;
      } ]; }).config;
      withoutTrialApps = map lib.getName withoutTrialAppsConfig.environment.systemPackages;
      # Figma's fonts (ADR-0022): off by default, no helper, and Figma's profile skipping no site's local network prompt
      # (an earlier setting undone); on, figma-agent as a user service started and stopped with Niri, its fonts folder
      # made first, and Figma's profile letting www.figma.com's pages reach it.
      figmaFontsConfig = (self.nixosConfigurations.test.extendModules { modules = [ {
        services.flow.figmaFonts.enable = true;
      } ]; }).config;
      figmaAgent = figmaFontsConfig.systemd.user.services.flow-figma-agent;
      figmaWithFonts = (lib.findFirst (p: lib.getName p == "trial-app-figma") (throw "no trial-app-figma")
        figmaFontsConfig.environment.systemPackages).text;
    in assert wrappers != [ ];
      assert builtins.all (text: lib.hasInfix "/bin/chromium --ozone-platform=wayland --app=https://" text) webApps;
      # The talk place's third app is Google Chat, whose window ID the Groups, pins and notifications go by (ADR-0022); not
      # Google Messages for web, which pairs only with an Android phone.
      assert lib.hasInfix "--app=https://chat.google.com/" (trialApp "chat")
        && lib.hasInfix "StartupWMClass=chrome-chat.google.com__-Default" (trialApp "chat");
      assert !(lib.any (text: lib.hasInfix "messages.google.com" text) webApps);
      assert lib.hasInfix "/bin/firefox --name flow-figma --profile \"$profile\"" (trialApp "figma");
      assert lib.hasInfix "user_pref(\"browser.startup.page\", 3);" (trialApp "figma");
      # The browser place's Firefox reopens its tabs by default, a default the user's own setting overrides.
      assert (builtins.fromJSON config.environment.etc."firefox/policies/policies.json".text).policies.Preferences
        ."browser.startup.page" == { Value = 3; Status = "default"; };
      assert lib.hasInfix "-trial-app-figma/bin/flow-figma %U\n" (trialApp "figma-entry");
      assert !config.services.flow.figmaFonts.enable && !(config.systemd.user.services ? flow-figma-agent);
      assert lib.hasInfix "user_pref(\"network.lna.skip-domains\", \"\");" (trialApp "figma");
      assert figmaAgent.wantedBy == [ "niri.service" ] && figmaAgent.bindsTo == [ "niri.service" ]
        && figmaAgent.after == [ "niri.service" ];
      assert lib.hasInfix "-figma-agent-" figmaAgent.serviceConfig.ExecStart
        && lib.hasInfix "/bin/mkdir -p %h/.local/share/fonts" figmaAgent.serviceConfig.ExecStartPre;
      assert lib.hasInfix "user_pref(\"network.lna.skip-domains\", \"www.figma.com\");" figmaWithFonts
        && !(lib.hasInfix "useragent" figmaWithFonts);
      assert !(builtins.any (n: lib.hasPrefix "trial-app-" n || n == "chromium") withoutTrialApps);
      assert !(withoutTrialAppsConfig.environment.etc ? "firefox/policies/policies.json");
      assert config.services.gnome.at-spi2-core.enable;
      assert config.systemd.oomd.enable && !config.systemd.oomd.enableUserSlices && !config.systemd.oomd.enableRootSlice;
      assert builtins.all (u: config.systemd.user.services.${u}.serviceConfig.Slice == "session.slice")
        [ "flow-shell" "flow-api" "flow-screenshot-portal" ];
      assert lib.hasInfix "MemorySwapMax=0\n" (userUnit "session.slice") && lib.hasInfix "CPUWeight=" (userUnit "session.slice");
      assert lib.hasInfix "ManagedOOMSwap=kill\n" (userUnit "app.slice") && lib.hasInfix "ManagedOOMMemoryPressure=kill\n" (userUnit "app.slice");
      assert !(lib.hasInfix "ManagedOOM" (userUnit "session.slice"));
      # flow-api is in session.slice: the apps it opens must get scopes of their own in app.slice.
      assert lib.hasInfix "Environment=FLOW_APP_SCOPES=1\n" (userUnit "flow-api.service");
      assert lib.hasInfix "default=gnome;gtk\n" portals && !(lib.hasInfix "FileChooser=" portals);
      assert lib.hasInfix "org.freedesktop.impl.portal.Screenshot=flow\n" portals;
      assert builtins.elem "flow-screenshot-portal-files" portalNames;
      assert builtins.elem "xdg-desktop-portal-gnome" portalNames && builtins.elem "xdg-desktop-portal-gtk" portalNames;
      assert config.services.pipewire.enable && config.services.pipewire.wireplumber.enable;
      # Small devices (docs/performance.md, "One gigabyte of memory"): zram twice the memory, and no X11 bell in
      # PipeWire, whose X connection made Niri start Xwayland at every login (checked below in the files PipeWire reads).
      assert config.zramSwap.enable && config.zramSwap.memoryPercent == 200 && config.zramSwap.memoryMax == 4 * 1024 * 1024 * 1024;
      # nm-applet runs only beside GNOME's panels (modules/flow.nix, withSecretAgent): installed, its autostart entry would
      # run it all session, and it would answer the Wi-Fi picker's wrong passwords with a dialog of its own.
      assert !config.programs.nm-applet.enable
        && !(builtins.any (p: lib.getName p == "network-manager-applet") config.environment.systemPackages);
      # Flow's lock (ADR-0015): a PAM service of its own, swaylock's kept for the fallback and a user's own swaylock
      # configuration, and no test-only service (the guest smoke adds one in /etc/pam.d itself, and deletes it). swaylock's
      # is checked as the system has it: Niri's NixOS module defines it too, so this fails only when neither module does, or
      # its text no longer checks the password.
      assert lib.hasInfix "pam_unix.so" config.security.pam.services.flow-lock.text;
      assert lib.hasInfix "pam_unix.so" config.security.pam.services.swaylock.text;
      assert !(builtins.any (lib.hasPrefix "flow-lock-test") (builtins.attrNames config.security.pam.services))
        && !(builtins.any (lib.hasPrefix "pam.d/flow-lock-test") (builtins.attrNames config.environment.etc));
      # before-sleep waits for flow-lock -f (15 s at most): logind must wait longer.
      assert config.services.logind.settings.Login.InhibitDelayMaxSec >= 20;
      assert lib.hasInfix "/pam_exec.so expose_authtok quiet /nix/store/" pinPam && lib.hasInfix "/pam_faildelay.so delay=1000000\n" pinPam;
      # (hasInfix matches a regex, which may not name a store path: the context of the PAM modules' path is dropped for it.)
      assert lib.hasInfix (builtins.unsafeDiscardStringContext "auth required ${pkgs.pam}/lib/security/pam_deny.so\n") pinPam
        && !(lib.hasInfix "pam_permit" pinPam);
      assert lib.hasInfix (builtins.unsafeDiscardStringContext "account required ${pkgs.pam}/lib/security/pam_unix.so") pinPam;
      assert builtins.any (p: lib.getName p == "flow-lock-pin") config.environment.systemPackages;
      assert pinSocket.socketConfig.ListenStream == "/run/flow-lock-pin.sock" && pinSocket.socketConfig.Accept
        && pinSocket.socketConfig.SocketMode == "0666" && pinSocket.socketConfig.MaxConnections <= 8
        && pinSocket.socketConfig.MaxConnectionsPerSource > 0  # 0 is systemd's "no limit"
        && pinSocket.socketConfig.MaxConnectionsPerSource <= pinSocket.socketConfig.MaxConnections / 2
        && builtins.elem "sockets.target" pinSocket.wantedBy;
      assert pinStore.StandardInput == "socket" && pinStore.StandardOutput == "socket" && pinStore.StateDirectory == "flow-lock-pin"
        && pinStore.StateDirectoryMode == "0700" && pinStore.CapabilityBoundingSet == "" && pinStore.NoNewPrivileges
        && pinStore.PrivateNetwork && pinStore.ProtectSystem == "strict" && pinStore.RuntimeMaxSec <= 30 && !(pinStore ? User)
        && pinStore.ProtectHome == true && pinStore.RestrictAddressFamilies == "AF_UNIX" && pinStore.UMask == "0077"
        && builtins.elem "@system-service" pinStore.SystemCallFilter;
      assert lib.hasInfix " -m lock_pin_store --libpam /nix/store/" pinStoreExec
        && !(lib.hasInfix "--store" pinStoreExec) && !(lib.hasInfix "--password-service" pinStoreExec);
      assert lib.hasInfix "auth required /nix/store/" pinPasswordPam && lib.hasInfix "account required /nix/store/" pinPasswordPam
        && lib.hasInfix "/pam_unix.so" pinPasswordPam && !(lib.hasInfix "pam_permit" pinPasswordPam)
        && !(lib.hasInfix "pam_exec" pinPasswordPam);
      pkgs.runCommand "flow-module-check" { } ''
      # The test-only PAM variable is never set by the shipped flow-lock.
      if grep -q FLOW_LOCK_TEST ${flowLock}/bin/flow-lock; then echo "flow-lock sets a test variable" >&2; exit 1; fi
      # The PIN's checker runs lock_pin check on the user's own state folder, and the lock finds flow-lock-pin on its PATH.
      pin_check=$(grep -o '/nix/store/[^ ]*-flow-lock-pin-check' ${pinPamFile})
      grep -qE -- '-m lock_pin check$' "$pin_check" || { echo "flow-lock-pin's PAM service runs no lock_pin check" >&2; exit 1; }
      if grep -qE -- '--state|FLOW_LOCK_TEST' "$pin_check"; then echo "flow-lock-pin's checker names a state folder" >&2; exit 1; fi
      lock_path=$(sed -n 's/^export PATH="\(.*\):\$PATH"$/\1/p' ${flowLock}/bin/flow-lock)
      found=
      for dir in $(echo "$lock_path" | tr : ' '); do [ -x "$dir/flow-lock-pin" ] && found=$dir; done
      [ -n "$found" ] || { echo "flow-lock lacks flow-lock-pin on its PATH" >&2; exit 1; }
      # The store's libpam exists, and its Python holds lock_pin_store and nothing else of the session's.
      libpam=$(echo '${pinStoreExec}' | sed -n 's/.*--libpam \([^ ]*\).*/\1/p')
      [ -e "$libpam" ] || { echo "flow-lock-pin's store names no libpam: $libpam" >&2; exit 1; }
      store_python=${config.systemd.services."flow-lock-pin@".environment.PYTHONPATH}
      [ "$(ls "$store_python" | grep -v '^__pycache__$')" = lock_pin_store.py ] \
        || { echo "flow-lock-pin's store Python holds more than lock_pin_store: $(ls "$store_python")" >&2; exit 1; }
      PYTHONPATH=$store_python ${lib.getExe pkgs.python3} -S -P -c 'import lock_pin_store; assert str(lock_pin_store.STORE) == "/var/lib/flow-lock-pin"' \
        || { echo "flow-lock-pin's store is not in its Python" >&2; exit 1; }
      # The lock warns at UPower's thresholds, as the shell does.
      for line in 'export FLOW_BATTERY_LOW=${toString config.services.upower.percentageLow}' \
                  'export FLOW_BATTERY_CRITICAL=${toString config.services.upower.percentageCritical}'; do
        grep -qxF "$line" ${flowLock}/bin/flow-lock || { echo "flow-lock lacks: $line" >&2; exit 1; }
      done
      for line in 'export FLOW_BATTERY_LOW=30' 'export FLOW_BATTERY_CRITICAL=10'; do
        grep -qxF "$line" ${customLock}/bin/flow-lock || { echo "flow-lock with UPower at 30 and 10 lacks: $line" >&2; exit 1; }
      done
      ${lib.getExe pkgs.jq} -e '."context.properties"."module.x11.bell" == false' \
        ${config.environment.etc.pipewire.source}/pipewire.conf.d/90-flow-no-x11-bell.conf
      # PipeWire must still load the bell module only on that setting, or the drop-in above turns nothing off.
      grep -qF 'module.x11.bell = !false' ${config.services.pipewire.package}/share/pipewire/pipewire.conf
      ${lib.getExe config.programs.niri.package} validate -c ${niriConfig}
      # The test system turns on services.flow.niriResizeEdges.enable: its Niri carries Flow's patch
      # (patches/niri-resize-edges.patch), whose IPC field is in the binary.
      grep -q interactive_resize_edges ${lib.getExe config.programs.niri.package} \
        || { echo "Niri lacks Flow's patch: no interactive_resize_edges in its IPC" >&2; exit 1; }
      # One grep per line: in `a && b` a failing `a` does not stop a build that runs under set -e.
      grep -qxF 'export FLOW_BATTERY_LOW=20' ${launcher}
      grep -qxF 'export FLOW_BATTERY_CRITICAL=5' ${launcher}
      grep -qxF 'export FLOW_BATTERY_LOW=30' ${customLauncher}
      grep -qxF 'export FLOW_BATTERY_CRITICAL=10' ${customLauncher}
      # With Reduce motion the user's include points at niri-still.kdl: Niri must accept it there too, or it would refuse
      # every reload, appearance changes included, while the setting is on.
      mkdir -p $TMPDIR/motion/.config/flow
      ln -s ${config.environment.etc."flow".source}/niri-still.kdl $TMPDIR/motion/.config/flow/niri-motion.kdl
      HOME=$TMPDIR/motion ${lib.getExe config.programs.niri.package} validate -c ${niriConfig}
      # The check above means something only if Niri reads that include at all: a broken file there must fail.
      mkdir -p $TMPDIR/broken/.config/flow
      printf 'animations { not-a-setting; }\n' > $TMPDIR/broken/.config/flow/niri-motion.kdl
      if HOME=$TMPDIR/broken ${lib.getExe config.programs.niri.package} validate -c ${niriConfig}; then
        echo "Niri did not read ~/.config/flow/niri-motion.kdl"; exit 1
      fi
      HOME=$TMPDIR PATH=/no-such ${search}/bin/flow-search --json > rows.json
      ${lib.getExe pkgs.python3} -c 'import json; rows = json.load(open("rows.json")); assert rows and rows[0]["kind"] == "settings", rows'
      mkdir -p $TMPDIR/Documents/.notes && touch "$TMPDIR/Documents/.notes/Quarterly report.txt"
      echo report | HOME=$TMPDIR PATH=/no-such ${search}/bin/flow-search --files > files.json
      ${lib.getExe pkgs.python3} -c 'import json; rows = json.load(open("files.json")); assert [r["title"] for r in rows] == ["Quarterly report.txt"], rows'
      rc=0; HOME=$TMPDIR PATH=/no-such ${search}/bin/flow-search --open file file:///no-such || rc=$?
      [ "$rc" -ne 0 ] && [ "$rc" -ne 127 ] || { echo "flow-search --open exited $rc: gio missing or a missing file opened"; exit 1; }
      # Swipes land on places (ADR-0021): the controller names a libinput, a libudev and a libsystemd that exist, and
      # the seat's user may read touchpads through a rule that runs before 73-seat-late.rules turns the uaccess tag
      # into the ACL.
      controller=$(printf '%s\n' ${lib.escapeShellArgs wrappers} | grep -- '-flow-controller$')/bin/flow-controller
      for name in FLOW_LIBINPUT FLOW_LIBUDEV FLOW_LIBSYSTEMD; do
        library=$(sed -n "s/^export $name=\"\(.*\)\"$/\1/p" "$controller")
        [ -e "$library" ] || { echo "flow-controller's $name is not there: '$library'" >&2; exit 1; }
      done
      rules=${config.environment.etc."udev/rules.d".source}
      grep -qxF 'ACTION!="remove", SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_TOUCHPAD}=="1", TAG+="uaccess"' \
        "$rules/70-flow-touchpad.rules" || { echo "no touchpad rule for the seat's user" >&2; exit 1; }
      grep -q 'RUN{builtin}+="uaccess"' "$rules/73-seat-late.rules" || { echo "73-seat-late.rules no longer applies uaccess" >&2; exit 1; }
      grep -qF 'IMPORT{builtin}="input_id"' "$rules/60-input-id.rules" || { echo "nothing before 70 sets ID_INPUT_TOUCHPAD" >&2; exit 1; }
      # Log out, Restart and Power off (ADR-0022): the shell stops, then the browsers' windows close (flow-close-browsers
      # closes them, then waits for them to quit); at a log out then the apps' scopes stop, and only then Niri; at a
      # restart or power off then systemctl. Each from a unit of its own.
      # A step not found leaves its number empty instead of ending the builder (set -e), so the message below shows.
      line() { grep -n -- "$1" "$2" | cut -d: -f1 || true; }
      grep -q -- '--slice=session.slice' ${logout}/bin/flow-logout || { echo "flow-logout runs in its caller's unit" >&2; exit 1; }
      now=$(grep -o '/nix/store/[^ ]*-flow-logout-now' ${logout}/bin/flow-logout)
      closer=$(grep -o '/nix/store/[^ ]*-flow-close-browsers$' "$now" || true)
      [ -n "$closer" ] || { echo "flow-logout does not run flow-close-browsers" >&2; exit 1; }
      close=$(line 'niri msg action close-window --id "''${window%:\*}"$' "$closer")
      waits=$(line '\[ -n "$running" \] || break$' "$closer")
      [ -n "$close" ] && [ -n "$waits" ] && [ "$close" -lt "$waits" ] \
        || { echo "flow-close-browsers does not close the browsers' windows, then wait for them to quit" >&2; exit 1; }
      shell=$(line 'systemctl --user stop flow-shell$' "$now")
      close=$(line "^ *$closer\$" "$now")
      apps=$(line "systemctl --user stop --no-block 'app-\*.scope'$" "$now")
      quit=$(line 'niri msg action quit --skip-confirmation$' "$now")
      [ -n "$shell" ] && [ -n "$close" ] && [ -n "$apps" ] && [ -n "$quit" ] \
        && [ "$shell" -lt "$close" ] && [ "$close" -lt "$apps" ] && [ "$apps" -lt "$quit" ] \
        || { echo "flow-logout does not stop the shell, then close the browsers' windows, then stop the apps, then Niri" >&2; exit 1; }
      grep -q -- '--slice=session.slice' ${power}/bin/flow-power || { echo "flow-power runs in its caller's unit" >&2; exit 1; }
      powerNow=$(grep -o '/nix/store/[^ ]*-flow-power-now' ${power}/bin/flow-power)
      shell=$(line '/bin/systemctl --user stop flow-shell$' "$powerNow")
      close=$(line "^ *$closer\$" "$powerNow")
      stop=$(line '/bin/systemctl "$1" || exec ' "$powerNow")
      [ -n "$shell" ] && [ -n "$close" ] && [ -n "$stop" ] && [ "$shell" -lt "$close" ] && [ "$close" -lt "$stop" ] \
        || { echo "flow-power does not stop the shell, then close the browsers' windows, then restart or power off" >&2; exit 1; }
      # Only when logind would go ahead without asking, asked about the right one; otherwise systemctl at once, as before.
      asks=$(line '^answer=$(/nix/store/[^ ]*/bin/busctl call org.freedesktop.login1 .* $can)$' ${power}/bin/flow-power)
      guard=$(line '^\[ "$answer" = .s "yes". \] || exec /nix/store/[^ ]*/bin/systemctl "$1"$' ${power}/bin/flow-power)
      unit=$(line '^exec /nix/store/[^ ]*/bin/systemd-run ' ${power}/bin/flow-power)
      grep -q '^ *reboot) can=CanReboot ;;$' ${power}/bin/flow-power \
        && grep -q '^ *poweroff) can=CanPowerOff ;;$' ${power}/bin/flow-power \
        && [ -n "$asks" ] && [ -n "$guard" ] && [ -n "$unit" ] && [ "$asks" -lt "$guard" ] && [ "$guard" -lt "$unit" ] \
        || { echo "flow-power closes the browsers though logind would ask or refuse" >&2; exit 1; }
      # Niri's Super+Shift+E asks in Search, whose Log out runs flow-logout, not Niri's quit with the apps running;
      # only a shell that doesn't answer "asked" leaves it to Niri's own question.
      ask=$(grep -E '^\s*Super\+Shift\+E .*\{ spawn "/nix/store/[^"]*-flow-logout-ask"; \}$' ${niriConfig} | grep -o '/nix/store/[^"]*') \
        && grep -q 'call desk logout' "$ask" \
        && grep -q '^\[ "$asked" = asked \] || exec /nix/store/[^ ]*/bin/niri msg action quit$' "$ask" \
        || { echo "Super+Shift+E does not ask in Search's Log out" >&2; exit 1; }
      mkdir $out
      ln -s ${niriConfig} $out/niri.kdl
      printf '%s\n' ${lib.escapeShellArgs wrappers} > $out/wrappers
    '';
    # A pointer for the guest tests (tests/flow-pointer/flow-pointer.c), as wtype is their keyboard. Test tooling:
    # the module does not install it; the test guest's own configuration does. CI builds it.
    packages.aarch64-linux.flow-pointer = let pkgs = nixpkgs.legacyPackages.aarch64-linux; in
      pkgs.stdenv.mkDerivation {
        pname = "flow-pointer";
        version = "1";
        src = ./tests/flow-pointer;
        strictDeps = true;
        nativeBuildInputs = [ pkgs.wayland-scanner pkgs.pkg-config ];
        buildInputs = [ pkgs.wayland ];
        buildPhase = ''
          xml=${pkgs.wlr-protocols}/share/wlr-protocols/unstable/wlr-virtual-pointer-unstable-v1.xml
          wayland-scanner client-header $xml virtual-pointer.h
          wayland-scanner private-code $xml virtual-pointer.c
          $CC -O2 -Wall -Wextra -Werror flow-pointer.c virtual-pointer.c $(pkg-config --cflags --libs wayland-client) -o flow-pointer
        '';
        installPhase = "install -Dm755 flow-pointer $out/bin/flow-pointer";
        # Steps are checked before it connects, so a typo moves nothing: each bad call must fail without a
        # display, and a good one must get as far as looking for one.
        doInstallCheck = true;
        installCheckPhase = ''
          p=$out/bin/flow-pointer
          for bad in "10" "0 10 move 1 1" "10 10 move 10 1" "10 10 move 1" "10 10 jump" "10 10 scroll 101" \
                     "10 10 scroll" "10 10 wait -1" "10 10 click 5"; do
            if out=$(WAYLAND_DISPLAY=no-such $p $bad 2>&1); then echo "flow-pointer $bad was accepted"; exit 1; fi
            case $out in *"cannot connect"*) echo "flow-pointer $bad reached the display: $out"; exit 1;; esac
          done
          out=$(XDG_RUNTIME_DIR=$TMPDIR WAYLAND_DISPLAY=no-such $p 10 10 move 9 9 down up click right scroll -3 hscroll 2 wait 0 2>&1) || true
          case $out in *"cannot connect"*) ;; *) echo "good steps did not reach the display: $out"; exit 1;; esac
        '';
        meta.mainProgram = "flow-pointer";
      };
    # Helium from its upstream binary (packages/helium.nix), to try as a Figma browser beside Chromium and Brave Origin.
    # Nothing installs it. .github/workflows/helium.yml builds the aarch64 one, whose install check runs it, evaluates the
    # x86_64 one and checks both hashes; packages/helium-update.py moves it to a new release.
    packages.aarch64-linux.helium = nixpkgs.legacyPackages.aarch64-linux.callPackage ./packages/helium.nix { };
    packages.x86_64-linux.helium = nixpkgs.legacyPackages.x86_64-linux.callPackage ./packages/helium.nix { };
    # nixosModules.macbook (modules/macbook.nix): Asahi's kernel, booted by systemd-boot without EFI variables, Flow's
    # session behind SDDM's Wayland login screen with a password (and sudo asking for it), NetworkManager on iwd, flakes,
    # and the cropped panel unless services.flow.macbook.notchBand asks for the notch band (ADR-0014). Some of these are
    # nixos-apple-silicon's or nixpkgs' defaults (the EFI variables, Asahi's speaker setup for PipeWire, Niri as the
    # session, no automatic login, sudo's password) and are checked because Flow needs them. hardware.asahi.enable must
    # be set, not left to its default, which nixos-apple-silicon says will change. Evaluated, and the rendered Niri
    # config validated; the kernel and EVDI for it are built by .github/workflows/macbook.yml, as no binary cache has them.
    checks.aarch64-linux.macbook = let
      inherit (nixpkgs) lib;
      mac = self.nixosConfigurations.macbook-check;
      config = mac.config;
      band = (mac.extendModules { modules = [ { services.flow.macbook.notchBand = true; } ]; }).config;
      # DisplayLink on the MacBook (ADR-0020's check 8): EVDI for Asahi's kernel, and DisplayLink's service.
      dock = (mac.extendModules { modules = [ {
        services.flow.displaylink.enable = true;
        nixpkgs.config.allowUnfreePackages = [ "displaylink" ];
      } ]; }).config;
      dm = config.services.displayManager;
    in assert config.hardware.asahi.enable && config.services.flow.enable;
      assert mac.options.hardware.asahi.enable.highestPrio < (lib.mkOptionDefault { }).priority;
      assert lib.hasInfix "asahi" config.boot.kernelPackages.kernel.version || lib.hasInfix "asahi" config.boot.kernelPackages.kernel.name;
      assert config.boot.loader.systemd-boot.enable && !config.boot.loader.efi.canTouchEfiVariables;
      assert config.boot.loader.systemd-boot.configurationLimit == 10;
      assert !(builtins.elem "appledrm.show_notch=1" config.boot.kernelParams);
      assert builtins.elem "appledrm.show_notch=1" band.boot.kernelParams;
      assert dm.sddm.enable && dm.sddm.wayland.enable && dm.defaultSession == "niri" && !dm.autoLogin.enable;
      assert config.networking.networkmanager.enable && config.networking.networkmanager.wifi.backend == "iwd";
      assert config.services.pipewire.enable && config.services.pipewire.pulse.enable;
      assert builtins.any (p: (p.pname or "") == "asahi-audio") config.services.pipewire.configPackages;
      assert builtins.elem "flakes" config.nix.settings.experimental-features;
      assert builtins.elem "evdi" dock.boot.kernelModules && dock.systemd.services ? dlm;
      assert builtins.any (p: p.drvPath == dock.boot.kernelPackages.evdi.drvPath) dock.boot.extraModulePackages;
      assert dock.boot.kernelPackages.kernel.drvPath == config.boot.kernelPackages.kernel.drvPath;
      assert config.security.sudo.wheelNeedsPassword;
      nixpkgs.legacyPackages.aarch64-linux.runCommand "flow-macbook-check" { } ''
        ${lib.getExe config.programs.niri.package} validate -c ${config.environment.etc."niri/config.kdl".source}
        touch $out
      '';
    # nixosModules.intel-mac (modules/intel-mac.nix), the trial's Intel MacBook Air, with nixos-hardware's profile for
    # the model, as docs/intel-mac-install.md puts them together. With both options off: Flow on, systemd-boot keeping
    # ten generations without writing the Mac's boot variables, a login screen to Niri, NetworkManager with
    # wpa_supplicant, flakes, sudo's password, nixos-hardware's fan daemon, and no unfree package. With them on (the
    # 2013 to 2017 Airs): Broadcom's wl driver for the default kernel, that one insecure package and nothing else, and
    # the FaceTime HD camera's driver and firmware. The 2011 to 2014 models' systems must evaluate too. flow-air-check,
    # the first-boot report, is installed and told the two options. Evaluated on every
    # PR (floe-tests.yml); building it validates the rendered Niri config and runs flow-air-check in the build, and
    # intel-mac.yml builds it with the whole system on an x86_64 runner.
    checks.x86_64-linux.intel-mac = let
      inherit (nixpkgs) lib;
      air = self.nixosConfigurations.intel-mac-check;
      # The fixture turns both options on, as a 2013 to 2017 Air needs; the module leaves them off.
      full = air.config;
      config = (air.extendModules { modules = [ {
        services.flow.intelMac = { broadcomWifi = lib.mkForce false; camera = lib.mkForce false; };
      } ]; }).config;
      # The Air with Figma's fonts switched off.
      withoutFonts = (air.extendModules { modules = [ { services.flow.figmaFonts.enable = false; } ]; }).config;
      wl = full.boot.kernelPackages.broadcom_sta;
      dm = config.services.displayManager;
      allowedInsecure = name: full.nixpkgs.config.allowInsecurePredicate { pname = name; version = "1"; };
      model = n: settings: (nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [ self.nixosModules.intel-mac nixos-hardware.nixosModules."apple-macbook-air-${n}"
                    ./tests/intel-mac-configuration.nix settings ];
      }).config.system.build.toplevel.drvPath;
      options = air.options.services.flow.intelMac;
      # flow-air-check (session/air_check.py), told the two options and the EFI partition.
      airCheck = config: lib.findFirst (p: lib.getName p == "flow-air-check") (throw "no flow-air-check")
        config.environment.systemPackages;
    in assert config.services.flow.enable && !options.broadcomWifi.default && !options.camera.default;
      assert config.boot.loader.systemd-boot.enable && !config.boot.loader.efi.canTouchEfiVariables;
      assert config.boot.loader.systemd-boot.configurationLimit == 10;
      assert dm.sddm.enable && dm.sddm.wayland.enable && dm.defaultSession == "niri" && !dm.autoLogin.enable;
      assert config.networking.networkmanager.enable && config.networking.networkmanager.wifi.backend == "wpa_supplicant";
      assert builtins.elem "flakes" config.nix.settings.experimental-features;
      assert config.security.sudo.wheelNeedsPassword && config.services.mbpfan.enable;
      assert builtins.any (p: lib.getName p == "pciutils") config.environment.systemPackages;
      assert !(builtins.elem "wl" config.boot.kernelModules) && !config.hardware.facetimehd.enable;
      assert !(config.nixpkgs.config.allowUnfree or false) && (config.nixpkgs.config.allowUnfreePackages or [ ]) == [ ];
      assert builtins.elem "wl" full.boot.kernelModules;
      assert builtins.any (p: p.drvPath == wl.drvPath) full.boot.extraModulePackages;
      assert full.boot.kernelPackages.kernel.drvPath == config.boot.kernelPackages.kernel.drvPath;
      assert lib.all (m: builtins.elem m full.boot.blacklistedKernelModules) [ "b43" "bcma" "ssb" "brcmsmac" ];
      assert allowedInsecure "broadcom-sta" && !(allowedInsecure "olm") && !(full.nixpkgs.config.allowUnfree or false);
      assert full.hardware.facetimehd.enable;
      # hardware.firmware merges into one package; its definitions are the packages given to it.
      assert builtins.any (p: lib.getName p == "facetimehd-firmware" && p.drvPath != "")
        (lib.flatten air.options.hardware.firmware.definitions);
      # The Air turns Figma's fonts on, and flow-air-check is told what the system was built with: the two options, the
      # fonts and the EFI partition.
      assert config.services.flow.figmaFonts.enable && config.systemd.user.services ? flow-figma-agent;
      assert builtins.all (line: lib.hasInfix "\n${line}\n" (airCheck full).text) [
        "export FLOW_AIR_BROADCOM_WIFI=1" "export FLOW_AIR_CAMERA=1" "export FLOW_AIR_FIGMA_FONTS=1" "export FLOW_AIR_ESP=/boot"
      ];
      assert builtins.all (line: lib.hasInfix "\n${line}\n" (airCheck config).text) [
        "export FLOW_AIR_BROADCOM_WIFI=0" "export FLOW_AIR_CAMERA=0"
      ];
      assert !(withoutFonts.systemd.user.services ? flow-figma-agent)
        && lib.hasInfix "\nexport FLOW_AIR_FIGMA_FONTS=0\n" (airCheck withoutFonts).text;
      assert builtins.all (d: d != "") [
        (model "6" { services.flow.intelMac = { broadcomWifi = true; camera = true; }; })
        (model "5" { })
        (model "4" { })
      ];
      nixpkgs.legacyPackages.x86_64-linux.runCommand "flow-intel-mac-check" { } ''
        ${lib.getExe config.programs.niri.package} validate -c ${config.environment.etc."niri/config.kdl".source}
        # flow-air-check runs, here with no Air, no session and no network: every line is read, the failures make it exit
        # 1, and each command it runs is on its PATH (one that isn't exits 127).
        rc=0; ${airCheck full}/bin/flow-air-check > report || rc=$?
        cat report
        [ "$rc" -eq 1 ] || { echo "flow-air-check exited $rc in the build" >&2; exit 1; }
        [ "$(grep -cE '^(PASS|FAIL|MANUAL) ' report)" -ge 23 ] || { echo "flow-air-check printed too few lines" >&2; exit 1; }
        tail -1 report | grep -qE '^[0-9]+ PASS, [0-9]+ FAIL, [0-9]+ MANUAL$'
        if grep -E "\(127\)|isn't installed" report; then echo "flow-air-check lacks a command on its PATH" >&2; exit 1; fi
        touch $out
      '';
    # The installer ISO for an Intel MacBook Air (nixosConfigurations.intel-mac-installer, docs/intel-mac-install.md): NixOS's
    # minimal installer with Broadcom's wl loaded and built for the ISO's own kernel, the kernel's Broadcom drivers blocked,
    # NetworkManager (nmtui) driving the one wpa_supplicant over D-Bus, broadcom-sta the one insecure package and
    # no other unfree one, git and lspci, flakes, and this flake's source, without the screenshots, in /etc/floe. Evaluated on every PR
    # (floe-tests.yml); building it builds wl for that kernel, and intel-mac-iso.yml builds the ISO itself.
    checks.x86_64-linux.intel-mac-installer = let
      inherit (nixpkgs) lib;
      iso = self.nixosConfigurations.intel-mac-installer.config;
      # NixOS keeps one allowInsecurePredicate of several, whichever it merges last: the ISO must define only wl's.
      # A definition written as a function of the package set is counted too: it may set one.
      predicates = builtins.filter (d: !(builtins.isAttrs d) || d ? allowInsecurePredicate)
        self.nixosConfigurations.intel-mac-installer.options.nixpkgs.config.definitions;
      wl = iso.boot.kernelPackages.broadcom_sta;
      allowedInsecure = name: iso.nixpkgs.config.allowInsecurePredicate { pname = name; version = "1"; };
      names = map lib.getName iso.environment.systemPackages;
    in assert builtins.elem "wl" iso.boot.kernelModules;
      assert builtins.any (p: p.drvPath == wl.drvPath) iso.boot.extraModulePackages;
      assert lib.all (m: builtins.elem m iso.boot.blacklistedKernelModules) [ "b43" "bcma" "ssb" "brcmsmac" ];
      assert iso.networking.networkmanager.enable && iso.networking.networkmanager.wifi.backend == "wpa_supplicant"
        && iso.networking.wireless.dbusControlled && iso.networking.wireless.networks == { };
      assert lib.getName iso.networking.networkmanager.package == "networkmanager";  # with nmtui
      assert allowedInsecure "broadcom-sta" && !(allowedInsecure "olm") && !(iso.nixpkgs.config.allowUnfree or false)
        && iso.nixpkgs.config.allowUnfreePackages == [ "broadcom-sta" ] && builtins.length predicates == 1;
      assert builtins.elem "git" names && builtins.elem "pciutils" names;
      assert builtins.elem "flakes" iso.nix.settings.experimental-features;
      assert builtins.pathExists "${iso.environment.etc.floe.source}/docs/intel-mac-install.md"
        && !(builtins.pathExists "${iso.environment.etc.floe.source}/docs/screenshots");
      assert iso.isoImage.makeEfiBootable && iso.isoImage.makeUsbBootable;
      nixpkgs.legacyPackages.x86_64-linux.runCommand "flow-intel-mac-installer-check" { } ''
        find -L ${iso.system.modulesTree} -name 'wl.ko*' | grep -q . || { echo "the ISO's kernel modules have no wl" >&2; exit 1; }
        touch $out
      '';
    # services.flow.displaylink.enable, off (the test system) and on (test-displaylink): on turns on nixpkgs' DisplayLink
    # support (EVDI, dlm.service, its udev rule) and no X server; off adds none of it. Either way the status reader's
    # wrapper passes the switch. Evaluated only: the driver itself needs the file a user downloads (requireFile).
    checks.aarch64-linux.displaylink = let
      inherit (nixpkgs) lib;
      reader = config: lib.findFirst (p: lib.getName p == "flow-displays") (throw "no flow-displays") config.environment.systemPackages;
      on = self.nixosConfigurations.test-displaylink.config;
      off = self.nixosConfigurations.test.config;
      hasDriver = config: builtins.any (p: lib.getName p == "displaylink") config.services.udev.packages;
      # The driver's file name and version as Settings' fix (session/shell.qml, displaysFixSteps) and the option's description
      # (modules/flow.nix) give them, copied from nixpkgs' requireFile message: a nixpkgs that changes them fails here.
      driver = self.nixosConfigurations.test-displaylink.pkgs.displaylink;
    in assert driver.version == "6.3.0-48" && driver.src.name == "displaylink-630.zip";
      assert on.services.xserver.videoDrivers == [ "fbdev" "modesetting" "displaylink" ];
      assert builtins.elem "evdi" on.boot.kernelModules && on.systemd.services ? dlm && hasDriver on;
      assert builtins.any (p: lib.getName p == "evdi") on.boot.extraModulePackages;
      assert !on.services.xserver.enable && !off.services.xserver.enable;
      assert !(builtins.elem "evdi" off.boot.kernelModules) && !(off.systemd.services ? dlm) && !(hasDriver off);
      # services.flow.niriResizeEdges.enable is off by default: a system that leaves it unset (test-displaylink) gets
      # nixpkgs' own Niri, not one compiled with Flow's patch. (The test system turns it on, for the module check.)
      assert on.programs.niri.package.drvPath == self.nixosConfigurations.test-displaylink.pkgs.niri.drvPath;
      nixpkgs.legacyPackages.aarch64-linux.runCommand "flow-displaylink-check" { } ''
        grep -qx 'export FLOW_DISPLAYLINK=1' ${reader on}/bin/flow-displays
        grep -qx 'export FLOW_DISPLAYLINK=0' ${reader off}/bin/flow-displays
        touch $out
      '';
    # Flow's module by its path, so a machine that imports this and nixosModules.macbook gets it once; and Floe's commit,
    # for the trial's daily log (flow-trial-log). A tree with no git (a path: input) is "unknown".
    nixosModules.default = { imports = [ ./modules/flow.nix revision ]; };
    # Floe on an Apple Silicon MacBook: Flow, nixos-apple-silicon and the machine profile (modules/macbook.nix).
    nixosModules.macbook = {
      imports = [ ./modules/flow.nix revision apple-silicon.nixosModules.apple-silicon-support ./modules/macbook.nix ];
    };
    # Floe on an Intel MacBook Air without a T2 chip, from 2011 to 2017: Flow and the machine profile
    # (modules/intel-mac.nix). A machine adds its model's nixos-hardware profile, from this flake's nixos-hardware input
    # (docs/intel-mac-install.md).
    nixosModules.intel-mac = { imports = [ ./modules/flow.nix revision ./modules/intel-mac.nix ]; };
    # A 2015 or 2017 Air as docs/intel-mac-install.md sets one up, with fixture file systems: nixosModules.intel-mac,
    # nixos-hardware's profile for model 7, Broadcom's driver and the camera. For the intel-mac check and CI; not a
    # machine to install.
    nixosConfigurations.intel-mac-check = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [ self.nixosModules.intel-mac nixos-hardware.nixosModules.apple-macbook-air-7
                  ./tests/intel-mac-configuration.nix
                  { services.flow.intelMac = { broadcomWifi = true; camera = true; }; } ];
    };
    # The installer for an Intel MacBook Air (docs/intel-mac-install.md): NixOS's minimal ISO, plus Broadcom's wl
    # (modules/intel-mac-wifi.nix, as the installed Air has it), so a 2013 to 2017 Air joins Wi-Fi with nmtui instead of
    # a cable. NixOS's installer already runs NetworkManager and has git and lspci: the two lines that add them change
    # nothing today, and say what the install needs. This turns on flakes, and puts this flake's source, the one the ISO
    # was built from, in /etc/floe, without docs/screenshots (25 of its 31 MB): docs/intel-mac-install.md is there to
    # read during the install. intel-mac-iso.yml builds it, and uploads it.
    nixosConfigurations.intel-mac-installer = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        "${nixpkgs}/nixos/modules/installer/cd-dvd/installation-cd-minimal.nix"
        ./modules/intel-mac-wifi.nix
        ({ pkgs, ... }: {
          services.flow.intelMac.broadcomWifi = true;
          # NixOS's installer has it already, and NetworkManager runs the one wpa_supplicant over D-Bus.
          networking.networkmanager.enable = true;
          nix.settings.experimental-features = [ "nix-command" "flakes" ];
          environment.systemPackages = [ pkgs.git pkgs.pciutils ];
          environment.etc.floe.source = nixpkgs.lib.cleanSourceWith {
            src = self.outPath;
            name = "floe-source";
            filter = path: _: !(nixpkgs.lib.hasSuffix "/docs/screenshots" path);
          };
          # nixos-floe-air-<release>-x86_64-linux.iso, and its volume ID, at most 32 characters.
          isoImage.edition = "floe-air";
        })
      ];
    };
    packages.x86_64-linux.intel-mac-iso = self.nixosConfigurations.intel-mac-installer.config.system.build.isoImage;
    # nixosModules.macbook with fixture file systems, for the macbook check and CI; not a machine to install.
    nixosConfigurations.macbook-check = nixpkgs.lib.nixosSystem {
      system = "aarch64-linux";
      modules = [ self.nixosModules.macbook ./tests/macbook-configuration.nix ];
    };
    # The test system, with Flow's Niri patch on (off by default) so the module check guards it.
    nixosConfigurations.test = nixpkgs.lib.nixosSystem {
      system = "aarch64-linux";
      modules = [ ./tests/configuration.nix ./modules/flow.nix { services.flow.niriResizeEdges.enable = true; } ];
    };
    # The test system with DisplayLink on. Its unfree driver is allowed here, as a user's own configuration would.
    nixosConfigurations.test-displaylink = nixpkgs.lib.nixosSystem {
      system = "aarch64-linux";
      modules = [ ./tests/configuration.nix ./modules/flow.nix ({ lib, ... }: {
        services.flow.displaylink.enable = true;
        nixpkgs.config.allowUnfreePackages = [ "displaylink" ];
        # Another module's list: the two must merge, and its driver must stay first.
        services.xserver.videoDrivers = [ "fbdev" ];
      }) ];
    };
  };
}
