# Replacing GNOME's network panels (2026-12-04)

The only GNOME Settings panel Flow opens is Wi-Fi (`flow-wifi-settings`, `gnome-control-center wifi`). Until now,
Quick settings' *Network* row opened it, and nm-applet ran all session as NetworkManager's secret agent: the program
NetworkManager asks for a password it lacks. Outside GNOME Shell, GNOME's panel has no prompt of its own. nm-applet
draws no icon in Flow (the shell has no tray), and it held 21 MiB of memory that stays in a 1 GiB guest.

This note records what could replace them, and what Flow does now.

## What Flow does now

Quick settings has a **Wi-Fi picker** in QML, on Quickshell 0.3.2's NetworkManager client (`Quickshell.Networking`).
It costs no process and no new toolkit. The picker:
- lists the networks the radios see;
- joins open networks, and networks with a password (WPA, WPA2, WPA3 Personal), asking for the password in the row:
  `WifiNetwork.connectWithPsk` hands NetworkManager the password, so no agent is needed. The password goes into
  the network's profile, kept for the whole system (`psk-flags` 0, readable by root only), as GNOME's panel and
  nm-applet do by default;
- disconnects from and forgets networks;
- turns Wi-Fi on and off.

nm-applet is no longer installed, so its login autostart entry is gone too. It runs only while GNOME's Settings or the
connection editor is open, one nm-applet for all their windows (`withSecretAgent` in `modules/flow.nix`). Those two
stay, for what the picker doesn't do:
- hidden networks;
- work networks that ask for a user name (802.1X);
- WEP;
- a saved profile whose password an agent keeps for one user, or asks for each time (`psk-flags` 1 or 2):
  `connectWithPsk` keeps the profile's flags, so NetworkManager would still ask an agent, and none runs;
- a hotspot;
- editing a profile.

Read from Quickshell 0.3.2's source ([`src/network/nm/network.cpp`](https://github.com/quickshell-mirror/quickshell/blob/v0.3.2/src/network/nm/network.cpp)):
- `connectWithPsk` writes the password into the network's profile, or adds a profile with it.
- A failed join reports `connectionFailed(NoSecrets)`. NetworkManager reports that when no agent answers its request
  for a password, a wrong password included.
- Quickshell registers no secret agent.

**What is lost without an agent at login.** NetworkManager can't ask anyone for a password when nothing can answer:
- a saved network whose password changed, when it connects on its own;
- a VPN that asks each time;
- a password kept "for this user only", which nm-applet stores in the keyring (the picker sends these to GNOME's
  panel).

Each of these fails quietly until the user opens the picker (which asks again for a Wi-Fi password) or GNOME's panel.
A secret agent of Flow's own would fix this (below).

## Options considered

| Option | What it is | For Flow |
|---|---|---|
| Quickshell `Quickshell.Networking` | the shell's own NetworkManager client | **Used**: the picker. No agent ([docs](https://quickshell.org/docs/v0.3.2/types/Quickshell.Networking/WifiNetwork/)) |
| COSMIC Settings (`cosmic-settings`, Rust, libcosmic/iced) | COSMIC's settings app; in nixpkgs, 1.12.0, GPL-3.0-only | Not standalone-proven: it uses `cosmic-config` and talks to `cosmic-comp` and `cosmic-settings-daemon`. Its pages are cargo features (`page-networking`, …) ([Cargo.toml](https://github.com/pop-os/cosmic-settings/blob/master/cosmic-settings/Cargo.toml)). It draws with wgpu. Not tried |
| COSMIC's network applet (`cosmic-applet-network`) | a cosmic-panel applet with a Rust secret agent ([`app.rs`](https://github.com/pop-os/cosmic-applets/blob/master/cosmic-applet-network/src/app.rs)) | A pattern, not a part: it needs cosmic-panel |
| `nmrs` (Rust, zbus) | a NetworkManager library with a `SecretAgent` and an example ([repo](https://github.com/freedesktop-rs/nmrs), crates.io 3.5.13, 2026-11-18) | The likeliest base for a Rust agent. Not in nixpkgs. Its Cargo.toml says MIT and its LICENSE file Apache-2.0: settle that first |
| DankMaterialShell (a Quickshell shell) | a Go back end implements the agent and sends "credentials needed" to QML, which shows the prompt ([agent](https://github.com/AvengeMedia/DankMaterialShell/blob/master/core/internal/server/network/agent_networkmanager.go), [modal](https://github.com/AvengeMedia/DankMaterialShell/blob/master/quickshell/Modals/WifiPasswordModal.qml)) | The model to follow: the agent outside QML, the prompt in the shell |
| GPUI (Zed's toolkit, crates.io 0.2.2, pre-1.0) | Rust GPU UI. Layer-shell support is in the tree, the back end is wgpu (Vulkan or GLES), AccessKit is a dependency | **No help here.** A settings page needs no GPU stack, and a wgpu window costs more than the 21 MiB it would save. Whether it runs under virgl or llvmpipe is untested. The picker lives where the shell already draws |
| nm-applet all session (before) | NetworkManager's GTK applet | 21 MiB that stays; with the picker, it would also answer a wrong password with a dialog of its own |

The COSMIC, nmrs, DMS and GPUI rows come from reading their source and pages on 2026-12-04; none was built or run
here. COSMIC Settings outside COSMIC, and GPUI on virgl, are open questions.

## Recommendation

1. **Done:** the picker in Quick settings, nm-applet only beside GNOME's panels.
2. **Next: Flow's own secret agent**, with the prompt in the shell (DMS's model), so NetworkManager can ask for a
   password at any time and nm-applet can go entirely. Two ways:
   - inside Flow's resident controller (`session/flow_controller.py`, about 11 MiB of memory that stays), which is
     already running: no new process. NetworkManager's `SecretAgent` interface is a few D-Bus methods (`GetSecrets`,
     `CancelGetSecrets`, `SaveSecrets`, `DeleteSecrets`);
   - a small Rust helper on `nmrs`, as COSMIC's applet does: a new process of a few MiB (not measured).

   Either way the password passes from the shell to the agent over the user's own socket and never into a log. VPN
   plugins have prompts of their own (`nm-openvpn-auth-dialog` and the like); an agent can run those as nm-applet does.
3. **Later, in the picker:** hidden networks (Quickshell's `connectWithSettings` takes a saved profile only, so a new
   hidden one needs NetworkManager's D-Bus API directly, from the controller), then work networks. After that GNOME's
   Wi-Fi panel is a fallback only, and can leave the default install.
4. **Not now:** COSMIC Settings (tied to COSMIC's session, a GPU toolkit, GPL-3.0) and GPUI (no gain for a settings
   page). GPUI stays an option for apps (the master spec's D-015).
