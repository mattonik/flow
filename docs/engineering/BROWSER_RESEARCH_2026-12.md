# A lighter, Chromium-compatible browser for Floe (2026-12-07)

**Status:** research input. Nothing here was installed, built or run. Every number comes from a linked source, and
the platform it was measured on is given. Sources were read on 2026-12-07 unless a date says otherwise.

**Question.** Floe ships Firefox (`environment.systemPackages` in `modules/flow.nix`). Memory is tight: on a 1 GiB
guest, zram half the memory's size was full at one Firefox tab, and only twice the memory kept Firefox alive past
four tabs ([performance](../performance.md), "One gigabyte of memory"). The user works in Figma in the browser and
wants a browser that is lighter than Firefox and compatible with Chromium-based browsers.

## Summary

- **Omaweb, Tarn and Hermes are all real, all new, and none is a fit today.** Two projects are called Omaweb; one of
  them runs on Chromium (through QtWebEngine), but it is an Arch-only alpha. Tarn and Hermes don't run Chromium on
  Linux at all. Details in [the three named browsers](#the-three-named-browsers).
- **No published measurement shows that Chromium is lighter than Firefox on Linux.** The one 2026 Linux test puts
  them level (Chrome 4.67 GB, Firefox 4.83 GB averaged over benchmarks). Tests on Windows and macOS disagree with
  each other. Brave comes out lightest in every third-party test that includes it, but none of those tests ran on
  Linux. See [weight](#weight-what-is-published).
- **The browsers that are clearly lighter can't run Figma.** WebKitGTK, Ladybird and Servo are not Figma browsers.
- **Recommendation:** make nixpkgs' `chromium` the default, with policies set in the NixOS module. Keep
  `brave-origin` as the fallback, and let the guest decide between them. Watch Helium until it is in nixpkgs.
  Measure all three against Firefox on the guest before Firefox goes (see the [test plan](#test-plan-for-the-guest)).
- **The task's premise about Google Chrome is out of date.** Google Chrome now has a Linux arm64 build. Google
  [announced it for Q2 2026](https://blog.google/chromium/bringing-chrome-to-arm64-linux-devices/) (2026-03-12), and
  nixpkgs' [`google-chrome`](https://github.com/NixOS/nixpkgs/blob/master/pkgs/by-name/go/google-chrome/package.nix)
  fetches the arm64 `.deb` from Google's repository, version 158.0.8127.107, for `aarch64-linux`.

## What Figma needs

- **Supported browsers.** Figma lists Chrome 122+, Firefox 128 ESR+ (141+ for shaders), Safari 17.4+ (26 for
  shaders) and Edge 122+. For Linux it lists "any Linux OS that supports the browsers mentioned above". Other
  Chromium browsers are not named, either as supported or as unsupported
  ([browser requirements](https://help.figma.com/hc/en-us/articles/360039827194-Figma-s-browser-requirements),
  undated). So Firefox is supported; the move to Chromium is about how well Figma runs, not whether it runs.
- **WebGL is the floor.** Figma needs WebGL 1.0. Shaders need WebGPU, and not WebGPU's compatibility mode (same
  page). Figma's renderer starts on WebGPU, falls back to WebGL during a session, and keeps a device blocklist of
  its own ([Figma blog](https://www.figma.com/blog/figma-rendering-powered-by-webgpu/), 2025-09-18). Without WebGL, a
  file doesn't open ([forum](https://forum.figma.com/report-a-problem-6/unable-to-open-figma-files-due-to-webgl-error-popup-53250),
  2026-04-23).
- **Software rendering no longer saves a VM.** Chrome 137 removed the automatic WebGL fallback to SwiftShader. When
  the GPU process can't do WebGL, WebGL context creation fails, so Figma can't open a file.
  `--enable-unsafe-swiftshader` turns the fallback back on
  ([blink-dev intent](https://groups.google.com/a/chromium.org/g/blink-dev/c/yhFguWS_3pM), 2025-02-13).
- **Memory.** Figma allows one tab 2 GB of active memory and locks the file at 100%
  ([help](https://help.figma.com/hc/en-us/articles/360040523973), undated;
  [reduce memory](https://help.figma.com/hc/en-us/articles/360040528173-Reduce-memory-usage-in-design-files)).
  So a 1 GiB device can't hold a real Figma file in any browser, and 4–8 GB is the realistic target.
- **WebAssembly threads and SharedArrayBuffer.** Not verified. The public figma.com pages send no
  `Cross-Origin-Opener-Policy` or `Cross-Origin-Embedder-Policy` headers, which SharedArrayBuffer needs. The
  logged-in editor page was not checked.
- **Fonts on Linux.**
  - Figma says it "does not support additional fonts" on Linux and ChromeOS
    ([local fonts](https://help.figma.com/hc/en-us/articles/360039956894-Access-local-fonts-on-your-computer)).
  - The community [figma-agent-linux](https://github.com/neetly/figma-agent-linux) fills the gap. It is Rust and MIT,
    and its latest release is 0.4.4 (2026-10-02), with x86_64 and aarch64 builds. A spoofed user agent is no longer
    needed ([#147](https://github.com/neetly/figma-agent-linux/issues/147), 2026-10-02).
  - Chrome asks for its "Apps on device" permission, called "Local network access" in Chrome 142–144
    ([help](https://help.figma.com/hc/en-us/articles/34458998159511-Local-network-access-in-Figma)).
  - nixpkgs has [`figma-agent`](https://github.com/NixOS/nixpkgs/blob/master/pkgs/by-name/fi/figma-agent/package.nix)
    0.4.3 for Linux. It ships no systemd units and NixOS has no module for it, so Floe would write the user service
    and socket itself.
  - With Brave, Shields must be off for figma.com
    ([#230](https://github.com/neetly/figma-agent-linux/issues/230), 2026-01-08).
  - No evidence was found that Figma uses the Local Font Access API (`queryLocalFonts`, Chromium only).
- **Clipboard.** Firefox shows an extra "Paste" prompt when pasting images into Figma. Figma staff say Firefox's
  security model causes it and they can't fix it
  ([forum](https://forum.figma.com/ask-the-community-7/how-to-hide-paste-button-in-figma-firefox-browser-25429),
  2024-07 to 2025-06). Chromium uses a `clipboard-read` permission instead. No Wayland-specific Figma clipboard bug was
  found.
- **Windows and pop-outs.** Tab pinning, split view, multiple windows and notifications are described only for
  Figma's desktop app, which exists for macOS and Windows only
  ([desktop app](https://help.figma.com/hc/en-us/articles/5601429983767)). Plugin development needs the desktop app
  ([plugin quickstart](https://developers.figma.com/docs/plugins/plugin-quickstart-guide/)). No evidence was found that
  the browser editor uses Document Picture-in-Picture.
- **Known problems by engine.**
  - Firefox: Figma staff acknowledged slower scrolling in Firefox and suggested another browser
    ([forum](https://forum.figma.com/t/figma-on-firefox-linux-is-slow/91879), 2024-11, old).
  - Chromium on Linux: the old reports are Mesa driver bugs worked around with Chrome flags
    ([2023-12](https://forum.figma.com/t/graphical-glitches-chunking-on-chrome/60398), old). Tool cursors are tiny on
    KDE Wayland in both Chrome and Firefox
    ([2026-01-04](https://forum.figma.com/report-a-problem-6/figma-tool-cursor-pen-line-crosshair-is-tiny-on-fedora-43-kde-plasma-6-5-4-wayland-49209)).
  - WebKitGTK, QtWebEngine and Servo: no reports at all.
  - Ladybird: it could load Figma in January 2025 ([newsletter](https://ladybird.org/newsletter/2025-01-31/)), but it
    did not claim editing.
- **The unofficial desktop app.** [figma-linux](https://github.com/Figma-Linux/figma-linux) (Electron, nixpkgs
  `figma-linux` 0.11.5) last released on 2024-10-10, and an open issue asks whether it is still maintained. It isn't an
  option.

## Graphics on Floe's targets

**Asahi (M1 and M2).**
- The GPU driver is conformant for OpenGL 4.6, OpenGL ES 3.2 and Vulkan 1.4 (honeykrisp), and "fully upstream in
  Mesa" ([Alyssa Rosenzweig](https://alyssarosenzweig.ca/blog/asahi-gpu-part-n.html), 2025-08-26).
- M3 is in the installer, but its 3D is not performant yet. M4 and M5 boot to a text console only
  ([7.3 report](https://asahilinux.org/2026/11/progress-report-7-3/), 2026-11-07).
- [nixos-apple-silicon](https://github.com/nix-community/nixos-apple-silicon/blob/main/docs/release-notes.md) dropped
  its Mesa override and uses nixpkgs' Mesa; only the kernel and U-Boot are its own.
- **Chromium on the 16K-page kernel.** Chromium has handled 16K pages since version 102, and the last listed crash
  (cppgc) was fixed in 133.0.6943.141 ([broken software](https://asahilinux.org/docs/sw/broken-software/)).
- **One known Chromium bug on Asahi.** Chromium and Electron apps can stop drawing after an update until their
  `GPUCache` directory is deleted. Asahi calls it an upstream bug
  ([FAQ](https://asahilinux.org/docs/project/faq/)).
- **WebGL should be accelerated.** Chromium's
  [`software_rendering_list.json`](https://chromium.googlesource.com/chromium/src/+/main/gpu/config/software_rendering_list.json)
  has no entry for the Asahi driver, so WebGL and GPU raster should be on. No first-hand `chrome://gpu` report from
  Asahi was found to confirm it.
- **WebGPU is off by default.** Chrome enables WebGPU on Linux only for Intel Gen12+
  ([Chrome 144](https://developer.chrome.com/blog/new-in-webgpu-144), 2026-01-07) and for NVIDIA on Wayland
  ([147–148](https://developer.chrome.com/blog/new-in-webgpu-147-148), 2026-04-22). Blocklist entry 186
  (`webgpu_on_vk_via_gl_interop`) disables it on every other Linux GPU. So Figma's shaders won't work on Asahi without
  flags (inferred, untested).
- **Video decode is software for now.** Asahi's video decoder driver handles H.264, HEVC and VP9 on M1 and M2. It
  reaches VA-API through a wrapper that Fedora Asahi Remix doesn't ship by default
  ([7.2 report](https://asahilinux.org/2026/08/progress-report-7-2/), 2026-08-26). nixos-apple-silicon's unreleased
  notes enable the driver and an optional `asahi-va-driver`. Chromium builds VA-API on arm64
  ([`args.gni`](https://chromium.googlesource.com/chromium/src/+/main/media/gpu/args.gni)), but nobody has reported
  Chromium decoding through that wrapper.

**The UTM guest (virgl).**
- QEMU's virgl gives the guest OpenGL 4.3, or 4.6 with blob resources
  ([QEMU docs](https://www.qemu.org/docs/master/system/devices/virtio/virtio-gpu.html)).
- Chromium has no blocklist entry for virgl, so it should accelerate WebGL there (inferred, not seen in a guest). If
  it doesn't, Figma won't open at all (see SwiftShader above).
- UTM 5 adds Vulkan through Venus, but its notes say Linux desktop rendering on Vulkan "doesn't work" and recommend
  virgl ([v5.0.9 notes](https://newreleases.io/project/github/utmapp/UTM/release/v5.0.9-1)). WebGPU would be blocked
  there anyway, by entry 186.
- Figma itself warns that a VM without a GPU performs poorly (browser requirements page).

**Wayland, scaling, screencast.**
- Chrome 140 made native Wayland the default in a Wayland session
  ([OMG! Ubuntu](https://omgubuntu.co.uk/2025/08/chrome-140-wayland-auto-detection-linux), 2025-08). So
  `NIXOS_OZONE_WL` only matters for nixpkgs' wrapper flags, such as the IME.
- Fractional scaling (`wp_fractional_scale_v1`) is enabled by default
  ([features.cc](https://chromium.googlesource.com/chromium/src/+/main/ui/ozone/common/features.cc)).
- Niri screencasts through xdg-desktop-portal-gnome and PipeWire, and it names Firefox, Chromium and Electron as
  working ([Niri wiki](https://github.com/YaLTeR/niri/wiki/Screencasting)). Chrome's PipeWire capturer has been the
  default since Chrome 110 ([Red Hat KB](https://access.redhat.com/solutions/6712111), 2023, old).

## Weight: what is published

| Source | Platform | Method | Result |
|---|---|---|---|
| [Phoronix](https://www.phoronix.com/review/firefox-chrome-2026) (2026-04-10) | Ubuntu 26.04, Intel Panther Lake | memory, CPU and power averaged over benchmark runs; RSS or PSS not stated | Chrome 147: 4.67 GB, 8.13% CPU, 11.44 W. Firefox 149: 4.83 GB, 8.35%, 11.74 W |
| [MakeUseOf](https://www.makeuseof.com/opened-same-10-tabs-in-chrome-edge-firefox-brave-this-one-uses-the-least/) (2026-04-21) | Windows 11, 32 GB | 10 heavy tabs, after 2 minutes; tool not named | Brave 2.2 GB, Chrome 2.7, Vivaldi 3.0, Firefox 3.4, Edge 3.5 |
| [Brave](https://brave.com/blog/brave-outperforms-other-browsers/) (vendor, 2026-09-02) | macOS, M2, 8 GB | top 50 sites with Playwright, RSS summed with `ps` | Brave ~1,200 MB, Firefox ~1,650, Chrome ~1,750 |
| [CleanMyMac](https://cleanmymac.com/blog/firefox-vs-chrome-ram-usage) (vendor, 2026-11-24) | macOS, M1, 16 GB | Activity Monitor, median of 3 runs | 1 tab: Chrome 1.97 GB, Firefox 1.16. 10 tabs: 4.31 against 2.56 |
| [Notebookcheck](https://www.notebookcheck.net/Checking-how-much-RAM-popular-Web-browsers-use.975889.0.html) (2025-03) | Windows 10, 16 GB | 4 tabs, Task Manager | Brave 860 MB, Firefox 1,327, Chrome 1,516, Vivaldi 1,536 |

- **What these tables show.**
  - Brave is lightest wherever it is tested. Much of that is its built-in ad blocking, which loads less of each page.
  - Chrome and Firefox swap places from test to test. On Linux they are level.
  - Vivaldi is a little heavier than Chrome.
  - No 2025–2026 test with numbers was found for qutebrowser, Falkon, Epiphany, Helium, Thorium, Cromite, ungoogled-chromium,
    LibreWolf or Zen on Linux.
  - No 2025–2026 measurement of idle power with tabs open, or of startup time, was found for Linux. Tarn publishes
    launch and idle-power figures, but for macOS only ([README](https://github.com/Quavon-dev/tarn-browser)).
- **How Chromium's processes scale.**
  - Desktop Chromium gives every site its own renderer
    ([process model](https://chromium.googlesource.com/chromium/src/+/main/docs/process_model_and_site_isolation.md)).
    Its soft renderer limit is half the RAM in MiB divided by 85; the source gives 6 renderers at 1 GB and 24 at 4 GB.
    `--renderer-process-limit` overrides it.
  - Chromium treats a desktop with 2048 MB or less as a low-end device (`base/features.cc`), which matters for a 1 GiB
    device.
  - Memory Saver discards idle tabs and exists on Linux ([Chrome help](https://support.google.com/chrome/answer/12929150)).
- **How Firefox compares.**
  - Firefox's Fission also isolates by site
    ([process model](https://firefox-source-docs.mozilla.org/dom/ipc/process_model.html)).
  - Its automatic tab unloading under low memory is off on Linux
    ([bug 1780058](https://bugzilla.mozilla.org/show_bug.cgi?id=1780058), open). Floe's own runs bear that out:
    Firefox was killed, not unloaded.
- **What it means for Floe.** Switching to Chromium is justified by Figma, not by weight. Whether it saves memory on
  Floe has to be measured, and Brave is the candidate most likely to.

## The three named browsers

### Omaweb

The name belongs to two unrelated projects. Neither is part of Omarchy: neither is under
[omacom](https://github.com/omacom/omarchy), and Omarchy's repository has no issue about Omaweb. One Omarchy pull
request uses it only as a test case ([#14277](https://github.com/omacom/omarchy/pull/14277), open).

| | **Omaweb** (villekivela) | **Omaweb** (Orchard Linux) |
|---|---|---|
| Project | [omaweb.app](https://omaweb.app), [villekivela/omaweb](https://github.com/villekivela/omaweb) | [OrchardLinux/omaweb](https://github.com/OrchardLinux/omaweb) |
| What it is | keyboard-driven browser with a tab sidebar, isolated Spaces, a built-in content blocker, Omarchy theme import and an `omaweb` CLI and MCP server for coding agents | one page per window, no tabs, for Orchard Linux's "Omarchy A" on 32-bit iPhones and iPads with 1 GB or less |
| Engine | QtWebEngine 6.140.0 (Chromium 140.0.7339.264, with security fixes up to 157) plus 36 patches of its own, installed beside the system engine ([engine-6.140.0-6](https://github.com/villekivela/omaweb/releases/tag/engine-6.140.0-6)) | WPE WebKit with Qt |
| Maturity | alpha, by its own README; repository created 2026-08-28 | created 2026-12-07, no release, "not yet tried on a device" |
| Latest release | v0.26.1 (pre-release, 2026-12-06) | none |
| Licence | MPL-2.0 (the engine: LGPL-3.0) | MIT |
| Linux packages | Arch and Arch Linux ARM pacman repository, x86_64 and aarch64 | aarch64 and armv7h CI packages |
| nixpkgs, Flathub | neither | neither |

The Orchard Linux Omaweb is the same idea as Floe's 1 GiB work. Its README says it exists because Firefox is "too heavy to
be usable" on 1 GB devices. It is WebKit, though, and has no tabs, so it is no Figma browser.

villekivela's Omaweb is the only one of the three named browsers that runs Chromium on Linux. For Floe, it has three
problems:
- It is alpha.
- It is packaged for Arch only.
- It runs on a patched QtWebEngine, so packaging it for NixOS means building Chromium from source with 36 extra
  patches. Hydra would not cache that build.

QtWebEngine browsers also lag Chromium. Qt WebEngine has stayed on Chromium 140 since 6.11
([Qt wiki](https://wiki.qt.io/QtWebEngine/ChromiumVersions)) and gets only security fixes from newer versions. Chrome
Web Store extensions don't install as they do in Chrome; the same author keeps patches so that password-manager
extensions can run ([omaweb-qtwebengine-patches](https://github.com/villekivela/omaweb-qtwebengine-patches)).

### Tarn

- **Project:** [tarnbrowser.com](https://tarnbrowser.com), [Quavon-dev/tarn-browser](https://github.com/Quavon-dev/tarn-browser).
  It is written in Rust, licensed GPL-3.0-or-later, and pitched as an open-source Arc or Dia: vertical tabs, Spaces,
  split view, its own blocker and no telemetry.
- **Who:** the GitHub account Quavon-dev. No company or person is named.
- **Maturity:** pre-1.0, and stored data can change between releases. The repository was created on 2026-11-15.
  Latest release v0.1.9 (2026-11-30), with a nightly.
- **Engine on Linux:** WebKitGTK 6.0. Chromium is used only on Windows, and is optional on macOS (README).
- **Packages:** x86_64 only, as `.deb`, `.rpm` and an Arch package
  ([v0.1.9 assets](https://github.com/Quavon-dev/tarn-browser/releases/tag/v0.1.9)). There is no aarch64 Linux build, and
  it is in neither nixpkgs nor Flathub.
- **Extensions:** from its own catalog only, not the Chrome Web Store.
- **For Floe:** not Chromium on Linux, no aarch64 build, and WebKitGTK isn't a Figma browser. Not a candidate.

### Hermes

"Hermes" is ambiguous. Three things go by the name:
- **[KaykCaputo/hermes-browser](https://github.com/KaykCaputo/hermes-browser)** is the only Linux web browser called
  Hermes that I found.
  - It is Rust with a Slint interface, on Servo 0.8.0, licensed MPL-2.0, and written by one developer.
  - Latest release v0.2.1 (2026-11-23), with x86_64 `.deb` and tarball only.
  - Its README calls it "an early technical preview" and says its content processes have no OS sandbox yet.
  - It isn't Chromium, has no aarch64 build, and no evidence was found that Servo runs Figma.
- **[wzy1991/hermes-releases](https://github.com/wzy1991/hermes-releases)** publishes a Windows-only installer called
  "Hermes Browser" (v0.2.10, 2026-11-17). It has no source, no description and no Linux build.
- **Hermes Agent** (Nous Research) is an AI agent, not a browser. Its browser tools drive a Chromium of their own
  ([docs](https://hermes-agent.nousresearch.com/docs/plugins/hermes-plugin-chrome-profiles)).

If the user meant something else by Hermes, I could not find it.

## Other candidates

nixpkgs versions are from master on 2026-12-07; Floe's `flake.lock` pins nixpkgs from 2026-11-07. "Hydra" means
the NixOS build farm built it and the binary cache has it, checked at `hydra.nixos.org/job/nixpkgs/unstable/<name>.<system>`.

| Browser | Engine | nixpkgs (aarch64 / x86_64) | Flathub | Latest | Notes |
|---|---|---|---|---|---|
| **Chromium** | Blink | `chromium` 158.0.8127.107; Hydra builds both (158.0.8127.88 succeeded 2026-12-01) | `org.chromium.Chromium`, both | follows Chrome stable within days | BSD; Chrome Web Store; no Google sync |
| **ungoogled-chromium** | Blink | `ungoogled-chromium` 158.0.8127.107; Hydra builds both | yes, both | [158.0.8127.107-1](https://github.com/ungoogled-software/ungoogled-chromium/releases) (2026-12-02) | no Google services; Web Store extensions need manual installs |
| **Google Chrome** | Blink | `google-chrome` 158, both (unfree) | `com.google.Chrome`, both | stable | Google's binary; Google sync |
| **Brave** | Blink | `brave` 1.100.62, both (MPL-2.0, Brave's `.deb`) | `com.brave.Browser`, both | 1.100.62 in nixpkgs (2026-12-03) | Shields blocker; hosts uBlock Origin and a few other MV2 extensions as best effort ([Neowin](https://www.neowin.net/amp/forget-google-chrome-brave-makes-new-official-bypass-to-support-ublock-origin-and-more/)) |
| **Brave Origin** | Blink | `brave-origin` 1.100.62, both | not checked | beta | Brave without Rewards, Wallet, Leo, News, VPN and Tor; free on Linux, $59.99 elsewhere ([It's FOSS](https://itsfoss.com/news/brave-origin-linux/), [Brave](https://brave.com/blog/brave-origin/)) |
| **Vivaldi** | Blink | `vivaldi` 8.3.4191.47, both (unfree) | yes, both | stable | proprietary interface; heavier than Chrome in both tests above |
| **Helium** | Blink (from ungoogled-chromium) | not in nixpkgs; the [init PR](https://github.com/NixOS/nixpkgs/pull/498572) has been open since 2026-03 | not found (`net.imput.helium`) | [0.22.7.1](https://github.com/imputnet/helium-linux/releases) (2026-12-04), Chromium 158; beta | GPL-3.0; arm64 and x86_64 AppImage, tarball and `.deb`; uBlock Origin built in; Web Store requests go through Helium's proxy ([helium.computer](https://helium.computer/)) |
| **Thorium** | Blink | no | no | the original author's builds stop at M138 (2026-02-18, x64 only); a collaborator's fork has M158 with arm64 ([gz83/thorium](https://github.com/gz83/thorium/releases), 2026-11-19) | upkeep in flux; no |
| **Cromite** | Blink | no | no | [v153.0.8010.37](https://github.com/uazo/cromite/releases) (2026-09-15) | Linux x64 only, five Chrome versions behind; no |
| **qutebrowser** | QtWebEngine (Chromium 140) | `qutebrowser` 3.7.0; Hydra builds both | stale (Qt 5.15 runtime) | [v3.7.0](https://github.com/qutebrowser/qutebrowser/releases) (2026-04-03) | keyboard-driven; no Chrome extensions; no Figma reports |
| **Falkon** | QtWebEngine | `falkon` 26.08.3 (KDE Gear) | `org.kde.falkon`, both | KDE Gear | no Chrome extensions; no Figma reports |
| **GNOME Web** | WebKitGTK 6.0 | `epiphany` 51.2; Hydra builds both | `org.gnome.Epiphany`, both | 51.2 | light, but not a Figma browser |
| **Ladybird** | Ladybird's own | `ladybird` 0-unstable-2026-11-01; Hydra builds both | not found | [2026.49.1](https://github.com/LadybirdBrowser/ladybird/releases) (alpha, 2026-12-04); first alpha 2026-11-23 | loaded Figma in 2025-01; editing unclaimed |
| **Firefox** (today) | Gecko | `firefox` 161.0.1, both | yes, both | monthly | the baseline |
| **LibreWolf** | Gecko | `librewolf` 161.0.1-1, both | `io.gitlab.librewolf-community`, both | follows Firefox | hardened Firefox; no lighter than Firefox |
| **Zen** | Gecko | not in nixpkgs (PRs [open](https://github.com/NixOS/nixpkgs/pull/363992) or closed) | `app.zen_browser.zen`, both | [1.25.1b](https://github.com/zen-browser/desktop/releases) (2026-12-05) | Arc-like Firefox; aarch64 tarball upstream |

Flathub availability comes from `flathub.org/api/v2/summary/<id>`.

**Extensions.** Chrome 150 removed the last switch for Manifest V2 extensions, and the Chrome Web Store deleted the
remaining ones on 2026-08-31 ([gHacks](https://www.ghacks.net/2026/09/01/manifest-v2-is-dead-as-chrome-web-store-permanently-purges-legacy-extensions/)).
So in Chromium the full uBlock Origin is gone, and uBlock Origin Lite (MV3) is what remains. Brave and Helium block
ads themselves.

**App mode and PWAs.** Every Blink browser above (not the QtWebEngine ones) runs a site in its own window with `--app=URL` and installs PWAs.
That gives Figma its own Niri window and app identity, separate from the browser.

**Portals.** Chromium, Brave and Firefox use the ScreenCast portal for screen sharing (above). Whether Chromium 158
opens its file dialogs through the FileChooser portal under Niri, or through GTK directly, was not verified; check it
in the guest.

**NixOS integration.** [`programs.chromium`](https://github.com/NixOS/nixpkgs/blob/master/nixos/modules/programs/chromium.nix)
writes enterprise policies for Chromium, Chrome and Brave: force-installed extensions, the homepage, the default
search and arbitrary policy keys (`extraOpts`). Floe can set its defaults there, as `programs.firefox.preferences`
does for Firefox.

## Recommendation

**Default: nixpkgs `chromium`.**
- It is the engine Figma names ("Chrome 122 or later"), though Figma doesn't name Chromium itself. It is open source, not marked unfree, and built by Hydra for both
  `aarch64-linux` and `x86_64-linux`, so Floe downloads it rather than builds it.
- It follows Chrome stable within days.
- It is native Wayland, does fractional scaling, and has screencast through the portal.
- It installs from the Chrome Web Store, and the NixOS module sets its policies.
- Set the policies:
  - force-install uBlock Origin Lite;
  - turn on Memory Saver;
  - leave sync off;
  - point the default browser and MIME types at it.
- Offer Figma as an app-mode window (`chromium --app=https://www.figma.com/files`).
- Ship `figma-agent` with a user socket and service.

**Fallback: `brave-origin`.**
- It is the lightest Chromium in every third-party test that includes Brave, though none ran on Linux. It is in
  nixpkgs for both architectures and needs no ad-block extension.
- Origin drops Rewards, Wallet, Leo and the VPN, which plain Brave turns on.
- Costs:
  - It is a vendor binary, repackaged rather than built from source.
  - Origin is in beta.
  - Figma's font agent needs Shields off for figma.com.
- If the guest shows Brave clearly lighter than Chromium with Figma open, swap the two.

**Watch: Helium.**
- It has the right shape: ungoogled-chromium, uBlock Origin built in, no telemetry, and arm64 builds.
- It is beta, not in nixpkgs, and its extension installs depend on Helium's proxy.
- Revisit when its nixpkgs package lands.

**Not now:**
- Omaweb (Arch-only alpha on a patched QtWebEngine).
- Tarn and Hermes (not Chromium on Linux, and no aarch64 build).
- qutebrowser and Falkon (Chromium 140 feature level, no Web Store extensions, no Figma evidence).
- Vivaldi (heavier, unfree).
- Thorium and Cromite (upkeep, no arm64 or behind).
- Epiphany and Ladybird (not Figma browsers).
- Zen and LibreWolf (Gecko, no lighter than Firefox).

**The trade-offs.**
- Chromium's site-per-process model can use more memory than Firefox with many tabs. The published tests disagree, and
  only the guest can say which way it goes on Floe.
- WebGPU, and with it Figma's shaders, is off on Asahi and virgl in every Chromium, by Chrome's own blocklist.
- If the guest's GPU process can't do WebGL under virgl, Figma won't open in Chromium at all, while Firefox may still
  work. That is the first thing to test.
- Keeping Firefox installable for a release, but not as the default, would cover that case.

## Test plan for the guest

**Setup.**
- Use the aarch64 UTM guest (virgl, Niri), at 8 GiB, then 4 GiB.
- Build one test system with `chromium`, `brave-origin` and `figma-agent` beside Firefox, so the system is the same
  for each browser. Run Helium from its arm64 tarball.
- Give each run a fresh profile.
- The guest's TLS-inspection certificates have to reach each browser. For Chromium and Brave that is the NSS
  database in `~/.pki/nssdb`; check whether `security.pki.certificateFiles` is enough.
- The user signs in to Figma by hand, once per profile. No one types credentials for them.
- Follow the guest's usual smoke rules:
  - work on an occupied, focused workspace;
  - close browsers with Niri's close action or by stopping their unit, never `pkill -f`;
  - delete the work folder at the end.

**First, does Figma run?** Open `chrome://gpu` and save it. Record:
- the GL renderer, which should be virgl;
- WebGL and WebGL2: hardware or unavailable;
- GPU rasterization and compositing;
- WebGPU, expected blocklisted.

If WebGL is unavailable, stop there and record it. Try `--enable-unsafe-swiftshader` only to see how a CPU-rendered
Figma behaves; it isn't a fix. In Firefox, record the same from `about:support`.

**What to measure.** Flow starts each app in a unit of its own in `app.slice`, so a browser's memory and CPU are
its cgroup's:
- **Memory:** `memory.current` and `anon` from `memory.stat` of the browser's unit, read 30 s after each step. Also
  record each process's proportional set size from `/proc/<pid>/smaps_rollup`, and the process count. Anonymous
  memory is the one that stays; see the performance notes' "Which memory counts".
- **The system:** `MemAvailable`, `full avg10` in `/proc/pressure/memory`, zram's `mm_stat`, and whether
  systemd-oomd or the kernel killed anything. These are the same as the 1 GiB runs in `docs/performance.md`, so the
  results compare.
- **Idle CPU:** the change in `usage_usec` in the unit's `cpu.stat` over 120 s with Figma open and untouched.
- **Startup:** from the launch to Niri's window-opened event, taken from timestamps in
  `niri msg --json event-stream`. Never time it with a child process's timeout. Measure it cold (after dropping
  caches as root) and warm, five times each.
- **Smoothness:** in Chromium, DevTools' Rendering panel, Frame Rendering Stats, while panning. In Firefox, the
  Firefox Profiler. Note visible tile redraws.

**Steps.** Run each stage in each browser.
1. Idle session: sample.
2. Start the browser on a blank page: startup time, then sample.
3. The three pages from the 1 GiB runs (Wikipedia's "Linux", GitHub's `torvalds/linux`, BBC News): sample. This
   ties the results to the Firefox numbers already recorded.
4. Open a large public Community file, the same one every time (for example a full design-system kit), and wait
   until Figma's memory indicator settles. Sample, and note Figma's own memory percentage.
5. Figma actions, in this order:
   1. Pan and zoom for 30 s (Shift+1, Shift+2, Ctrl+scroll). Record frame stats and CPU.
   2. Select every layer on a page with 1,000 or more layers, move them, undo and redo.
   3. Duplicate one frame 20 times, change auto layout on one, and watch the copies update.
   4. Edit text in a Google font, then in a local font through `figma-agent`: does the local font appear in the
      font list?
   5. Clipboard:
      - Copy as PNG, then check `wl-paste --list-types` and paste into another app.
      - Copy an image in Nautilus and paste it into Figma.
      - Copy and paste between two Figma tabs.
      - Note any paste prompt.
   6. Export a frame as PNG, SVG and PDF, and import an image through the file picker. Is the dialog the portal's?
   7. Present a prototype, which opens a new tab or window: where does Niri place it?
   8. Open Dev Mode on a frame, and run one community plugin.
   9. Try a shader effect, expecting the WebGPU message, and record what Figma says.
   10. Share a Figma window, then the whole display, in a browser video call (for example Jitsi Meet) through the
       ScreenCast portal.
   11. Leave the file idle for 5 min: idle CPU and memory.
6. Open a second Figma file in another tab beside the three pages: sample, then note any kill.
7. At 4 GiB, repeat steps 4–6.

**Runs.** Run three times per browser, in rotated order, on the same build and close together in time. The 1 GiB
runs showed stall figures change with the time of day. Keep the logs and `chrome://gpu` pages beside the
screenshots, as the 1 GiB runs did.

**Decision.** A browser replaces Firefox if it meets all four:
- Figma's actions all work with hardware WebGL under virgl.
- Its memory with Figma and the three pages is no higher than Firefox's, in runs made the same day.
- Nothing is killed at 4 GiB.
- The file chooser and screencast work through the portals.

If Chromium and Brave Origin both pass, pick the one with less anonymous memory at step 6.

## What needs bare metal

The guest can't show the following; a MacBook under Asahi has to:
- whether Chromium's GPU process accelerates WebGL on the Asahi driver;
- whether the `GPUCache` bug appears after an update;
- whether WebGPU works there with flags (`--enable-unsafe-webgpu`, `--ignore-gpu-blocklist`);
- whether video decodes through `asahi-va-driver`;
- battery use with Figma open.

## Open questions

- Does Chromium accelerate WebGL under virgl in this guest? Nothing published says so either way.
- Does Figma's editor use WebAssembly threads (it would need cross-origin isolation)? Not checked behind login.
- Is Chromium actually lighter than Firefox on Floe? No published Linux test says so; only the guest can tell.
- Does nixpkgs' Chromium 158 use the file chooser portal under Niri without extra settings?
- Is Brave Origin's beta stable enough for a default?
- Will Helium land in nixpkgs?
- Did the user mean one of these Omaweb, Tarn or Hermes projects, or a different one?
