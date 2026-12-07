# Browsers for Floe: one for 1 GB, one for Figma (2026-12-07)

**Status:** research input. Nothing here was installed, built or run. Every fact comes from a linked source, and every
number gives its platform and method. **Inference** marks a conclusion that no source states. Sources were read on
2026-12-07 unless a date says otherwise. "nixpkgs" means `NixOS/nixpkgs` master on 2026-12-07. "Hydra" means the
latest finished build at `hydra.nixos.org/job/nixpkgs/unstable/<attr>.<system>`, checked the same day. Floe's
`flake.lock` pins nixpkgs from 2026-11-07, so some versions here are newer than what Floe builds today.

**The two questions.** Floe ships Firefox (`environment.systemPackages` in `modules/flow.nix`).
1. **Everyday browsing on a 1 GB device.** News, Wikipedia, GitHub, webmail, YouTube and docs sites, lighter on
   memory than Firefox. Figma is not needed here. On a 1 GiB guest without swap, one Firefox tab left 48 MiB available
   and a 37% memory stall, and the kernel killed Firefox. With zram twice the memory's size, eight tabs ran
   ([performance](../performance.md), "One gigabyte of memory").
2. **Figma on a laptop.** A full-featured browser, still light and fast, that runs Figma with all its requirements,
   on 8–32 GB laptops: x86_64 with Intel, AMD or NVIDIA graphics, and M1 or M2 MacBooks under Asahi.

## Summary

**1 GB, everyday:**
- **How an engine reacts to low memory matters more at 1 GB than how much it weighs.** On desktop Linux, by default:
  - Firefox detects low memory, but its tab unloader is switched off on Linux only. Even when it's on, it skips any
    tab used in the last 10 minutes. So in the 1 GiB runs nothing could have unloaded a tab before the kernel or
    systemd-oomd stepped in. Whether turning it on helps is untested.
  - Chromium's source gets no low-memory signal from desktop Linux at all.
  - WebKit (WebKitGTK and WPE) is the only engine that watches memory on Linux and reacts by default, and it reads the
    process's cgroup limit as well. See [near the limit](#how-each-engine-behaves-near-the-memory-limit).
- **On one page, the small WebKitGTK browsers use about a third of Firefox's memory.** The only 2026 side-by-side
  numbers are one hobbyist's summed RSS on a Raspberry Pi 5: luakit 589 MB, surf 601, Epiphany 1.1 GB, Chromium 1.3,
  Firefox 1.6. They rank browsers roughly, but they don't predict behaviour at 1 GiB. See [measurements](#measurements).
- **Nobody with 1–3 GB devices ships a lighter engine as the default.**
  - Raspberry Pi OS offers Chromium or Firefox on every board.
  - Mobian ships Firefox ESR with uBlock Origin.
  - Nura (formerly postmarketOS) ships Firefox.
- **Recommendation:** decide by measuring, on a 1 GiB clone.
  1. Firefox stays the default for now, because every site works in it. It is also the heaviest browser in every
     measurement.
  2. The cheapest experiment is a low-memory Firefox profile: unloading on, fewer processes, Android's site-isolation
     setting and uBlock Origin. It is untested.
  3. The challenger is Epiphany. If it wins, or a tab-capped WebKit browser is wanted, a small Floe-owned WebKitGTK
     6.0 shell is the option with the most control.

  See [recommendation for 1 GB](#recommendation-for-1-gb).

**Laptop, Figma:**
- **Figma needs WebGL. Only its shaders need WebGPU.** By default, Chrome's WebGPU on Linux works only on Intel Gen12+
  and NVIDIA. So AMD laptops, Asahi MacBooks and the virgl guest get no Figma shaders in any Blink browser. See
  [what Figma needs](#what-figma-needs).
- **Firefox is a supported Figma browser.** On AMD and Asahi it may be the only route to shaders under native Wayland,
  through an opt-in pref that Mozilla doesn't support yet on Linux.
- **Recommendation:**
  - Make `chromium` the Figma browser now. It is the reference engine, built from source and cached by Hydra, with
    the fewest unknowns.
  - Test `brave-origin` against it, and switch if it wins.
    - For: it is stable, not beta. It blocks ads itself. It was lighter than Chrome in tests on Windows and macOS.
    - Against: on Linux the one test shows 540 MB against Chromium's 548, which is noise. No test compares it with
      Chromium plus uBlock Origin Lite. It needs Shields off for figma.com, because its 2026 GPU fingerprinting
      defaults hide the GPU details Figma checks, and the policy path for that is unverified.
  - Keep Firefox installed.

  See [recommendation for laptops](#recommendation-for-laptops).

**Omaweb, Tarn and Hermes** are real, new and not a fit for either target. Details are in
[the three named browsers](#the-three-named-browsers).

**Two tests decide it:**
- a 1 GiB run that extends the earlier ones;
- a laptop run on Intel, AMD and Asahi hardware, with a smoke test first in the guest.

See [tests](#tests).

---

## Target 1: everyday browsing at 1 GB

### How each engine behaves near the memory limit

This decides whether a 1 GiB device slows down gracefully, or whether systemd-oomd or the kernel kills the browser.

**Gecko (Firefox, ESR, LibreWolf, Mullvad Browser).**
- **It detects low memory on Linux.**
  [`AvailableMemoryWatcherLinux.cpp`](https://github.com/mozilla-firefox/firefox/blob/main/xpcom/base/AvailableMemoryWatcherLinux.cpp)
  polls `/proc/meminfo`, every 5 s and then every 1 s under pressure. Memory counts as low when MemAvailable is at or
  below 5% of MemTotal (`browser.low_commit_space_threshold_percent`), or below 200 MB
  (`browser.low_commit_space_threshold_mb`).
- **The unloader is off on Linux.**
  [`firefox.js`](https://github.com/mozilla-firefox/firefox/blob/main/browser/app/profile/firefox.js) sets
  `browser.tabs.unloadOnLowMemory` to true only on macOS and Windows.
  - The reason is [bug 1780058](https://bugzilla.mozilla.org/show_bug.cgi?id=1780058): ZFS caches make the signal fire
    spuriously. The bug is still NEW, last changed 2026-10-02.
  - Floe doesn't use ZFS (inference: the cause doesn't apply).
- **Recently used tabs are never unloaded.**
  [`TabUnloader.sys.mjs`](https://github.com/mozilla-firefox/firefox/blob/main/browser/components/tabbrowser/TabUnloader.sys.mjs)
  skips tabs used in the last `browser.tabs.min_inactive_duration_before_unload` ms, 10 minutes by default. Floe's runs
  opened every tab within minutes, so the unloader wouldn't have fired even if it had been on (inference).
- **The process knobs, from
  [`all.js`](https://github.com/mozilla-firefox/firefox/blob/main/modules/libpref/init/all.js) and
  [`StaticPrefList.yaml`](https://github.com/mozilla-firefox/firefox/blob/main/modules/libpref/init/StaticPrefList.yaml):**
  - `dom.ipc.processCount`: 8 shared web processes.
  - `dom.ipc.processCount.webIsolated`: 4 per site on desktop, 1 on Android.
  - `dom.ipc.processPrelaunch.fission.number`: 3 on desktop, 1 on Android.
  - `fission.webContentIsolationStrategy`: 1, isolating every site. Android uses 2, which isolates only high-value
    sites: those you're logged in to, and those that send COOP headers.
  - `browser.sessionhistory.max_total_viewers` and `browser.cache.memory.capacity` are sized automatically.
- **Recent memory work hasn't changed this.** Firefox 141, 156, 159 and 161.0.1 each cut memory in a specific case
  ([141](https://www.omgubuntu.co.uk/2025/07/firefox-141-release-ai-tabs-linux-memory),
  [156](https://www.phoronix.com/news/Firefox-156), [159](https://phoronix.com/news/Firefox-159-Released)). None turns
  tab unloading on for Linux.

**Blink (Chromium, Brave, and QtWebEngine browsers).**
- **A 1 GiB desktop counts as low-end automatically.** `LOW_MEMORY_DEVICE_THRESHOLD_MB` is 2048 on desktop
  ([`base/features.cc`](https://chromium.googlesource.com/chromium/src/+/main/base/features.cc),
  [`sys_info.cc`](https://chromium.googlesource.com/chromium/src/+/main/base/system/sys_info.cc)). What low-end mode
  changes on desktop isn't documented in one place.
- **The renderer limit is soft.** It is half the RAM in MiB divided by 85, so 6 at 1024 MB
  ([`render_process_host_impl.cc`](https://chromium.googlesource.com/chromium/src/+/main/content/browser/renderer_host/render_process_host_impl.cc)).
  With site isolation, Chromium goes past it whenever more sites are open.
- **Site isolation stays on.** Android turns site isolation off below about 2 GB, but desktop always isolates every
  site ([process model](https://chromium.googlesource.com/chromium/src/+/main/docs/process_model_and_site_isolation.md)).
  Only `--disable-site-isolation-trials` turns it off, at a security cost.
- **No low-memory signal on desktop Linux.**
  [`system_memory_pressure_evaluator.cc`](https://chromium.googlesource.com/chromium/src/+/main/components/memory_pressure/system_memory_pressure_evaluator.cc)
  creates an evaluator only for Fuchsia, Apple and Windows; ChromeOS has its own.
  - Inference, unverified at runtime: Chromium on desktop Linux discards tabs only through Memory Saver's inactivity
    timer, never because memory is low.
- **Ad blocking.**
  - The Chrome Web Store removed the last Manifest V2 extensions on 2026-08-31
    ([gHacks](https://www.ghacks.net/2026/09/01/manifest-v2-is-dead-as-chrome-web-store-permanently-purges-legacy-extensions/)),
    so Chromium gets uBlock Origin Lite only.
  - Brave says its built-in blocker uses 104 MB in 1.85, down from 162 MB in 1.79. The Register measured 121 MB on
    macOS ([The Register](https://www.theregister.com/2026/01/06/brave_refurbishes_rust_adblocking_engine/),
    2026-01-06).

**WebKit (WebKitGTK 6.0 and 4.1, WPE; all 2.54).**
- **A system-wide monitor on Linux.**
  [`MemoryPressureMonitor.cpp`](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/linux/MemoryPressureMonitor.cpp)
  reads MemAvailable *and* the process's cgroup memory files. It signals pressure at 90% used and critical pressure at
  95%. If Floe sets `MemoryHigh` on the browser's unit, WebKit reacts to that limit (inference from the code).
- **Each web process tightens its own caches.**
  [`MemoryPressureHandler.cpp`](https://github.com/WebKit/WebKit/blob/main/Source/WTF/wtf/MemoryPressureHandler.cpp)
  sets the base at min(3 GB, RAM), with a conservative policy at 33% of it and a strict one at 50%.
  - At 929 MiB that is about 300 MiB and 465 MiB per process (inference).
  - An active web process is killed only above 7 GB or more on 64-bit. An inactive one is killed if it can't shrink
    below min(3 GB plus a GB per tab, 0.9 × RAM), so about 836 MiB at 929 MiB (read from `main`, not the 2.54 tag).
- **The app can set a hard limit.**
  [`WebKitMemoryPressureSettings`](https://webkitgtk.org/reference/webkitgtk/stable/struct.MemoryPressureSettings.html)
  (since 2.34) sets a per-process memory limit and kill threshold.
  - Epiphany doesn't expose it.
  - A Floe-owned shell could set a limit well below WebKit's defaults, so a runaway tab is killed long before the
    system runs out (inference).
- **2.54.2 frees suspended pages and idle processes under pressure,** and fixes a leak of prewarmed web processes
  ([notes](https://webkitgtk.org/2026/10/23/webkitgtk2.54.2-released.html), 2026-10-23).
- **The 6.0 API keeps every app sandboxed.** It gives one web process per web view, swaps processes on cross-site
  navigation, and always turns on the web-process sandbox
  ([migrating to 6.0](https://webkitgtk.org/reference/webkitgtk/stable/migrating-to-webkitgtk-6.0.html)). The GTK3
  (4.1) API keeps the sandbox opt-in for each app.

**Ladybird.** 2026.48.0 (2026-11-26) unloads background tabs when memory runs low and can share one process per site
([release](https://github.com/LadybirdBrowser/ladybird/releases/tag/2026.48.0)). How it detects low memory on Linux
wasn't checked.

### Measurements

None of these was taken on a 1 GB device running current browsers.

| Source (date) | Platform | Method | Result |
|---|---|---|---|
| Floe, [performance](../performance.md) (2026-12-03/04) | 1 GiB aarch64 UTM guest, virgl, Niri | MemAvailable, PSI `full`, cgroup | Firefox 159, one tab, no swap: 48 MiB available, 37% stall, killed. zram 2×: eight tabs, 186–252 MiB available. zram 512 MiB: killed at six to eight tabs |
| [Raspberry Pi forum](https://forums.raspberrypi.com/viewtopic.php?p=2366461) (2026-03-04) | Pi 5, 8 GB | `top` RES plus swap, summed over a browser's processes; one page | Dillo 17 MB, NetSurf 132, Basilisk 332, SeaMonkey 340, Ekioh Flow 447, Cog (WPE) 498, luakit 589, surf 601, qutebrowser 633, Konqueror 701, Falkon 820, Epiphany 1.1 GB, Min 1.2, Chromium 1.3, Firefox 1.6–1.7 |
| [Same thread](https://forums.raspberrypi.com/viewtopic.php?p=2364621) (2026-02-19) | x86_64 ex-Chromebook, 8 GB, Manjaro | same | NetSurf 137 MB, Pale Moon 486, luakit 767, Falkon 940, qutebrowser 1.1 GB, Epiphany 1.2, Chromium 1.3, Firefox 1.7–1.9 |
| [RaspberryTips](https://raspberrytips.com/best-web-browsers-raspberry-pi/) (2026-10-22) | Raspberry Pi OS, board not stated | home page loading; tool and run count not given | Brave 540 MB, Chromium 548, Vivaldi 653, Firefox 776 |
| [Phoronix](https://www.phoronix.com/review/firefox-chrome-2026) (2026-04-10) | Ubuntu 26.04, Intel Panther Lake | averaged over a benchmark suite, not browsing; the figures are from the article's charts and weren't re-checked | Chrome 147: 4.67 GB, Firefox 149: 4.83 GB |
| [Mozilla](https://wiki.mozilla.org/Project_Fission/Memory) (2018–2019, old) | Linux CI | unique memory per content process | 34.3 MB (2018) to 19.5 MB (2019) |
| [Brave](https://brave.com/memory-savings-in-brave/) (2019, vendor) | desktop | browser total with and without its blocker | "33%–66%" less |

**What they show (inference):**
- **Both forum rows are one hobbyist's.** His earlier luakit readings in the same thread were 900–958 MB, against 589
  later, so a single number can be off by half.
- **Summed RSS double-counts shared pages,** which flatters single-process browsers such as Basilisk and Pale Moon.
- **The 8 GB Pi sizes its caches for 8 GB.** So the ranking holds, but the absolute numbers don't carry over to
  1 GiB.
- **Epiphany is about twice as heavy as the other WebKitGTK browsers.** No source says why.
- **On Linux, Chromium sits between the WebKitGTK shells and Firefox, and is lighter than Firefox in every Pi
  number.** The x86 desktop test puts Chrome and Firefox level.
- **WPE, the WebKit port built for embedded devices, was no lighter than surf or luakit.**

### What 1–3 GB Linux devices ship

- **Raspberry Pi OS.** Its standard images no longer include a browser, and the full image keeps both. The
  first-boot wizard offers Chromium or Firefox, and nothing lighter; the post doesn't say which boards the wizard
  covers. The reason given is security, not memory
  ([Raspberry Pi](https://www.raspberrypi.com/news/a-new-approach-to-raspberry-pi-os-releases/), 2026-11-30).
- **Mobian** ships `firefox-esr` with `webext-ublock-origin-firefox` for Phosh, Plasma Mobile and Lomiri
  ([recipes](https://salsa.debian.org/Mobian-team/mobian-recipes), 2026-10-21).
- **Nura**, renamed from postmarketOS on 2026-09-27
  ([Linuxiac](https://linuxiac.com/postmarketos-is-now-nura-after-major-project-rebrand/)), ships Firefox with
  [mobile-config-firefox](https://docs.postmarketos.org/mobile-config-firefox/main/index.html). Its Plasma Mobile
  default is Angelfish, which runs on QtWebEngine.
- **PinePhone users** call Epiphany faster than Firefox "until it encounters badly-coded advertising javascript and
  OOMs itself" ([fosstonaut](https://fosstonaut.gitlab.io/posts/pinephone-browsers), undated, anecdotal).
- **Orchard Linux's Omarchy A**, for iPhones and iPads with 1 GB or less, is writing its own WPE browser because
  Firefox is "too heavy to be usable" ([Omaweb](https://github.com/OrchardLinux/omaweb)). To stay light it has no
  tabs, and it hasn't run on a device yet.

**Inference:** the distributions with the most small-memory users rely on a mainstream engine and an ad blocker.

### Candidates for 1 GB

| Browser | Engine | nixpkgs, Hydra (aarch64 / x86_64) | Wayland | Ad blocking | Sandbox | Everyday sites | For 1 GB |
|---|---|---|---|---|---|---|---|
| **Firefox, tuned** | Gecko 161 | `firefox` 161.0.1, both | native | uBlock Origin (full) | yes | all | **default for now**: every site works; heaviest in every number; the profile is untested |
| **Epiphany** (GNOME Web) | WebKitGTK 6.0, 2.54.3 | `epiphany` 51.2, both | native, GTK4 | built in (WebKit content filters) | always on | expected to work (Safari's engine; inference) | **the challenger**: measure it |
| **vimb** | WebKitGTK 6.0 (4.0.0, 2026-08-10) | `vimb` 3.7.1, still the GTK3 version | native | none | 4.0: always on | as Epiphany | a stand-in for a minimal shell |
| luakit | WebKitGTK 4.1 | `luakit` 2.4.0, both | native | Lua module | opt-in | as Epiphany | no commits since 2026-06 |
| surf | WebKitGTK 4.1 | `surf` 2025-04-19 snapshot, both | native | none | opt-in | as Epiphany | no release since 2021 |
| **Chromium, tuned** | Blink 158 | `chromium` 158.0.8127.107, both | native | uBO Lite only | yes | all | a control: no low-memory reaction on Linux |
| Brave Origin | Blink 158 | `brave-origin` 1.100.62 (Hydra: 1.100.59), both | native | built in | yes | all | 540 MB in the one Pi test |
| qutebrowser, Falkon | QtWebEngine (Chromium 140) | `qutebrowser` 3.7.0, `kdePackages.falkon` 26.08.3 | native | host lists, plug-in | yes | most | Chromium 140's feature level |
| Ladybird | its own | `ladybird` 2026-11-01 snapshot, both | Qt | basic | "no security promises" | crashes | watch: nixpkgs predates the memory work |
| Servo (servoshell) | Servo 0.8.0 | `servo` 0.8.0, both | native | none | opt-in | "tech demo" | no |
| Cog (WPE) | WPE WebKit | not packaged (nixpkgs' `cog` is a Grafana tool; [WPE PR](https://github.com/NixOS/nixpkgs/pull/449108) open) | WPE | none | yes | kiosk, no interface | no |
| Pale Moon, Basilisk | Goanna | Pale Moon removed 2026-09-21; Basilisk not packaged | XWayland | own | single process | mixed YouTube and Gmail reports | no |
| Mullvad Browser | Gecko ESR 153 | `mullvad-browser` 16.0.3, both | native | uBO, NoScript | yes | logins suffer (inference) | wrong defaults for daily use |
| NetSurf | its own, minimal JS | `netsurf-browser` 3.11, both | GTK3 | none | none | Wikipedia and news only | a reader at best |
| Dillo | its own, no JS | `dillo` 3.3.0, both | X11 (FLTK 1.3 build) | none | none | static pages | a reader at best |

**Gone or changed:**
- Nyxt 5 moved to Chromium through CEF ([5.0.0](https://github.com/atlas-engineer/nyxt/releases/tag/5.0.0),
  2026-11-15).
- Verso was archived on 2025-10-08.
- Kagi stopped Orion for Linux on 2026-10-02 ([Kagi](https://blog.kagi.com/update-orion-linux-windows)).
- nixpkgs removed Midori (2025-05-19), Cromite (2025-06-12), `floorp` (2025-09-06), Pale Moon (2026-09-21) and
  `floorp-bin` (2026-11-27) (`pkgs/top-level/aliases.nix`).
- Gmail's basic HTML view went in January 2024
  ([TechCrunch](https://techcrunch.com/2023/09/25/google-is-killing-gmails-basic-html-view-in-2024/)), so no browser
  without JavaScript can do webmail.

### Recommendation for 1 GB

Nothing here is ready to ship without the [1 GiB run](#1-gib-which-everyday-browser).

**Firefox stays the default until that run.** Every site works in it, and it is what Floe ships. Against it:
- It is the heaviest browser in every measurement above.
- Floe's own runs tie its survival to zram's size more than to anything in Firefox. At 512 MiB of zram the kernel
  killed it at six to eight tabs, and at twice the memory it ran eight
  ([performance](../performance.md), "Six and eight tabs").

**The cheapest experiment: a low-memory Firefox profile.** It is untested. It costs no compatibility, and it gives
Firefox's unloader a chance to act before the kernel does. Set it through `programs.firefox.preferences` and
`programs.firefox.policies`:
- `browser.tabs.unloadOnLowMemory = true`;
- `browser.tabs.min_inactive_duration_before_unload = 60000` (one minute);
- `fission.webContentIsolationStrategy = 2` (Android's: logged-in sites stay isolated);
- `dom.ipc.processCount = 2`, `dom.ipc.processCount.webIsolated = 1`, `dom.ipc.processPrelaunch.fission.number = 1`;
- `browser.sessionhistory.max_total_viewers = 0`, `browser.cache.memory.capacity = 16384`;
- uBlock Origin installed by policy. Loading less of each page saves memory, though the only figures (30% to 66%)
  are old, and one is a vendor's.

Turning Fission off altogether (`fission.autostart = false`) saves more, but also drops isolation for logged-in sites.

**The challenger: Epiphany.** It is the most complete lighter browser:
- native GTK4;
- a built-in blocker;
- an always-on sandbox;
- the only Linux memory-pressure handling that reads cgroups.

The open question is whether its weight on Floe is closer to the other WebKit shells or to Firefox. Only the 1 GiB run
can tell.

**Later, if WebKit wins: a small Floe-owned WebKitGTK 6.0 shell.** It is the only design that can use
`WebKitMemoryPressureSettings`:
- cap each tab well below WebKit's defaults;
- kill a runaway tab and reload it when it is focused again;
- take Floe's theme.

vimb 4.0 is the nearest existing shell, but nixpkgs still has 3.7.1. This costs engineering time (inference).

**Not for 1 GB:**
- Chromium and Brave: no low-memory reaction on Linux, and full site isolation even at 1 GiB. Measure them only as a
  control.
- Ladybird: watch.
- NetSurf or Dillo: at most a separate "reader" app, not the browser.

---

## Target 2: Figma on a laptop

### What Figma needs

- **Supported browsers.** Figma lists Chrome 122+, Firefox 128 ESR+ ("minimum 141 for shaders"), Safari 17.4+ (26 for
  shaders) and Edge 122+. Edge also needs its Strict privacy mode off for figma.com. For Linux it says "Any Linux OS
  that supports the browsers mentioned above"
  ([browser requirements](https://help.figma.com/hc/en-us/articles/360039827194-Figma-s-browser-requirements),
  undated).
  - No other Chromium browser is named, as supported or as unsupported, and no browser is blocked by name.
  - For VMs, the page warns of "sub-optimal performance" without a GPU.
- **WebGL 1.0 is the floor.** WebGPU is needed only for shaders, and "cannot be in compatibility mode" (same page;
  [shaders](https://help.figma.com/hc/en-us/articles/41175721167767), undated).
  - Figma's renderer starts on WebGPU, can fall back to WebGL mid-session, and keeps a device blocklist of its own
    ([Figma blog](https://www.figma.com/blog/figma-rendering-powered-by-webgpu/), 2025-09-18).
- **2 GB per tab.** Figma gives each tab 2 GB of active memory, which "can differ across devices", and locks the
  file at 100%, in the desktop app too
  ([reduce memory](https://help.figma.com/hc/en-us/articles/360040528173-Reduce-memory-usage-in-design-files)).
  - Inference: the cap comes from a 32-bit WebAssembly heap, so it is the same in every browser. A 32 GB laptop runs
    more tabs, not larger files.
- **Local fonts.**
  - Figma "does not support additional fonts" on Linux
    ([local fonts](https://help.figma.com/hc/en-us/articles/360039956894-Access-local-fonts-on-your-computer)).
  - The community [figma-agent-linux](https://github.com/neetly/figma-agent-linux) fills the gap:
    - It listens on `127.0.0.1:18412`.
    - Release 0.4.4 (2026-10-02) has x86_64 and aarch64 builds, and nixpkgs has `figma-agent` 0.4.3, built by Hydra
      for both.
    - It needs no user-agent change, but ad blockers can block it, so figma.com needs an exception.
    - Floe would write its user service itself: the package ships no units, and NixOS has no module.
  - It works in Helium ([#294](https://github.com/neetly/figma-agent-linux/issues/294)). In Brave it needed Shields
    off ([#230](https://github.com/neetly/figma-agent-linux/issues/230), 2026-01-08).
- **Local Network Access.** Figma uses it for local fonts, some spell-check languages and "Open in Desktop".
  - Chrome labels the permission "Local network access" in 142–144 and "Apps on device" from 145
    ([Figma](https://help.figma.com/hc/en-us/articles/34458998159511-Local-network-access-in-Figma)).
  - Firefox has a `LocalNetworkAccess` policy since Firefox 145
    ([policy](https://firefox-admin-docs.mozilla.org/reference/policies/localnetworkaccess/)).
  - Floe can preset it in Firefox. The Chromium policy key wasn't verified.
- **Clipboard.** Firefox shows a "Paste" button on Ctrl+V into Figma. Figma's staff say it's Firefox's security model;
  it costs a click and doesn't block the paste
  ([forum](https://forum.figma.com/ask-the-community-7/how-to-hide-paste-button-in-figma-firefox-browser-25429),
  2024–2025). No Wayland-specific clipboard problem was found in any engine.
- **No Linux desktop app.**
  - Figma has made no commitment
    ([forum](https://forum.figma.com/report-a-problem-6/when-will-the-figma-team-make-a-native-linux-app-58905),
    2026-10-12).
  - Plugin development needs the desktop app
    ([quickstart](https://developers.figma.com/docs/plugins/plugin-quickstart-guide/)).
  - The remote MCP server needs no desktop app
    ([Figma](https://help.figma.com/hc/en-us/articles/35281385065751)).
  - `figma-linux` (Electron) last released in 2024-10. A repackaging of the official Windows app was archived on
    2026-11-07, and it was x86_64 only ([repo](https://github.com/IliyaBrook/figma-linux)).

### Graphics: WebGPU by GPU on Linux

Chromium's [`software_rendering_list.json`](https://chromium.googlesource.com/chromium/src/+/main/gpu/config/software_rendering_list.json)
entry 186, "Disable webgpu on vk via gl interop", covers all of Linux. It has two exceptions: Intel Gen12+ on Mesa 22 or
later, and NVIDIA 535.183.01 or later. Figma's staff traced a "Shaders require WebGPU support" report to this entry
and said Figma can't fix it
([forum](https://forum.figma.com/report-a-problem-6/figma-shaders-require-webgpu-support-on-hp-chromebook-56922),
2026-08).

| GPU | Blink (Chromium, Brave, Chrome) by default | Firefox |
|---|---|---|
| Intel Gen12+ (Tiger Lake on) | yes, since Chrome 144 ([2026-01-07](https://developer.chrome.com/blog/new-in-webgpu-144)) | Nightly only |
| NVIDIA 535.183.01+ | yes on Wayland, since 147 ([2026-04-22](https://developer.chrome.com/blog/new-in-webgpu-147-148)) | Nightly only |
| AMD (RADV) | no; Chrome 144 called it a "tentative plan" | Nightly only; the AMD meta bug is fixed |
| Apple M1/M2 under Asahi | no (inference from entry 186) | Nightly only. In a comment on an Asahi power-management issue, one M1 Pro user reports `dom.webgpu.enabled` "rendering very smoothly", while Chromium fell back to software ([AsahiLinux/linux#459](https://github.com/AsahiLinux/linux/issues/459), 2026-02-27; anecdotal) |
| virgl (the test guest) | no; no WebGL either, [measured](#measured-in-the-test-guest-2026-12-07) | no WebGPU; WebGL works, [measured](#measured-in-the-test-guest-2026-12-07) |

The table's Firefox column rests on these:
- The [gpuweb status page](https://github.com/gpuweb/gpuweb/wiki/Implementation-Status) (edited 2026-10-02) says
  Mozilla expects to ship WebGPU on Linux in 2026. Firefox 159–162's release notes don't mention it.
- A Mozilla engineer called the presentation problems a blocker for shipping
  ([bug 2028252](https://bugzilla.mozilla.org/show_bug.cgi?id=2028252)).

The flags don't help on Niri as written:
- The documented route around the blocklist,
  `--enable-unsafe-webgpu --ozone-platform=x11 --use-angle=vulkan --enable-features=Vulkan,VulkanFromANGLE`,
  needs X11, so on Niri it runs through XWayland (gpuweb page).
- One report says Chrome 148 refuses Vulkan with native Wayland, on a hybrid NVIDIA laptop under KDE
  ([NVIDIA forum](https://forums.developer.nvidia.com/t/chrome-chromium-wayland-performance-regression-and-dma-buf-failure-on-rtx-4060-laptop-gpu-with-driver-580-126-09-kde-plasma-6/371832),
  2026-05-31). It is unverified in general. It doesn't contradict NVIDIA's WebGPU on Wayland, which runs through
  the GL interop path rather than Vulkan compositing (inference).
- Whether `--ignore-gpu-blocklist` alone enables WebGPU under Wayland is untested. It also lifts every other driver
  block, so it is a test idea, not a default.

Other graphics notes:
- **WebKitGTK:** no release note mentions WebGPU
  ([2.55.1 news](https://webkitgtk.org/releases/webkitgtk-2.55.1.tar.xz.news), 2026-12-02). No source shows Figma
  editing working in any WebKitGTK browser.
- **SwiftShader:** the blink-dev intent removed the automatic WebGL fallback to SwiftShader, planned for Chrome 137
  ([intent](https://groups.google.com/a/chromium.org/g/blink-dev/c/yhFguWS_3pM), 2025-02-13). Chromium's
  [doc](https://chromium.googlesource.com/chromium/src/+/main/docs/gpu/swiftshader.md) still says the fallback is
  "deprecated" and that WebGL "will soon fail". In the test guest the fallback is off by default and
  `--enable-unsafe-swiftshader` turns it back on ([measured](#measured-in-the-test-guest-2026-12-07)). It matters
  whenever the GPU process rejects the driver, as it rejects the guest's virgl: then Figma won't open in Blink
  without that flag.

### Measured in the test guest (2026-12-07)

The aarch64 UTM guest, main's build, Niri, with Helium 0.22.7.1 from [`packages/helium.nix`](../../packages/helium.nix),
nixpkgs' Chromium 157 and the installed Firefox, each started alone in `app.slice` with a fresh profile. The page
asked for WebGL, WebGL 2 and a WebGPU adapter. Scripts, logs and screenshots:
[`2026-12-07-helium`](../screenshots/2026-12-07-helium).

| Browser | WebGL | WebGL 2 | WebGPU adapter |
|---|---|---|---|
| Helium | no | no | none |
| Chromium 157 (nixpkgs) | no | no | none |
| Helium, `--use-angle=gles`, or `--use-angle=vulkan` with Vulkan on | no | no | none |
| Helium, `--enable-unsafe-swiftshader` | yes, SwiftShader on the CPU | yes | none |
| Firefox | yes, Mesa | yes | no `navigator.gpu` |

- **The guest's virgl offers OpenGL 2.1 and OpenGL ES 3.0 only** (`eglinfo`, Mesa 26.2.6), not the OpenGL 4.3 that
  [QEMU's docs](https://www.qemu.org/docs/master/system/devices/virtio/virtio-gpu.html) give for virgl. Chromium's GPU process asks for an ES 3.0 context, gets `EGL_BAD_ATTRIBUTE`, gives up and
  falls back to software compositing. nixpkgs' Chromium fails the same way, so this is the guest, not Helium; Brave
  Origin wasn't tried; it shares Chromium's GPU code.
- **So in the guest WebGL works only in Firefox,** or in Helium with `--enable-unsafe-swiftshader`, which renders it
  on the CPU (the flag is Chromium's, so other Blink browsers should take it too). Neither applies to a laptop with a
  real GPU.
- **Helium itself works.** It runs as a native Wayland client under Niri, app ID `helium`: Niri gives the window
  the browser's own pid, no xwayland-satellite was running, and the wrapper passed `--ozone-platform-hint=auto`
  because Floe sets `NIXOS_OZONE_WL=1` ([`package-mutants.log`](../screenshots/2026-12-07-helium/package-mutants.log)).
  Its uBlock Origin blocked 51
  requests on Figma Community. Whether that page made a WebGL context wasn't checked; the run that loaded it had
  SwiftShader on. Memory, per the unit's cgroup, from two separate starts:
  - three tabs (the test page, `helium://gpu`, Figma Community), no WebGL: 411 MiB, 189 MiB anonymous, 13 processes;
  - a second start, SwiftShader on, Figma Community alone: 786 MiB, 640 MiB anonymous, 11 processes;
  - the same start after figma.com's sign-in page opened in a second tab: 534 MiB, 388 MiB anonymous, 12 processes.
    Memory fell with a tab more, so these are snapshots of a page still loading, not a cost per tab.
- **A fresh home asks for a keyring.** Helium, like any Chromium, asked GNOME Keyring to create a "Default keyring"
  with a password. The later run passed `--password-store=basic`. Whether a Floe login already has an unlocked
  keyring wasn't checked.
- **Asahi:**
  - The GPU driver is conformant for OpenGL 4.6 and Vulkan 1.4
    ([Alyssa Rosenzweig](https://alyssarosenzweig.ca/blog/asahi-gpu-part-n.html), 2025-08-26).
  - Chromium has handled 16K pages since 102
    ([broken software](https://asahilinux.org/docs/sw/broken-software/)).
  - Chromium-based apps can stop drawing after an update until their `GPUCache` is deleted
    ([FAQ](https://asahilinux.org/docs/project/faq/)).
- **Wayland:** Chrome 140 made native Wayland the default
  ([Arch wiki](https://wiki.archlinux.org/title/Chromium)). Niri screencasts Chromium and Firefox windows through the
  portal ([Niri wiki](https://github.com/YaLTeR/niri/wiki/Screencasting)).

### Brave's GPU fingerprinting defaults

Since Brave 1.93, rolled out in stages, Brave by default:
- gives every user the same generic WebGL vendor and renderer;
- empties WebGPU's adapter `vendor`, `architecture` and `device`;
- randomizes the list of WebGL extensions for each site and session.

Source: [Brave](https://brave.com/privacy-updates/38-webgl-webgpu-fingerprinting-protections), 2026-08-13.

Inference: this works against Figma's device blocklist and capability checks.

The fix is to turn Shields off for figma.com:
- The `BraveShieldsDisabledForUrls` policy does it ([brave-browser#25394](https://github.com/brave/brave-browser/issues/25394)).
  Check the result on `brave://policy`.
- NixOS's [`programs.chromium`](https://github.com/NixOS/nixpkgs/blob/master/nixos/modules/programs/chromium.nix)
  writes `/etc/brave/policies/managed`. Whether the Origin build reads that path is unverified.

### Candidates for laptops

| Browser | Engine | nixpkgs, Hydra (x86_64 / aarch64) | Linux arm64 | Ad blocking | Figma | Verdict |
|---|---|---|---|---|---|---|
| **Chromium** | Blink 158 | `chromium` 158.0.8127.107, both | yes | uBO Lite only | reference engine | **default now** |
| **Brave Origin** | Blink 158 | `brave-origin` 1.100.62 (Brave's `.deb`); Hydra's latest is 1.100.59, both | yes | Shields, plus uBO as a hosted MV2 extension | Shields off for figma.com | **test against Chromium** |
| **Firefox** | Gecko 161 | `firefox` 161.0.1, both | yes | uBO (full) | supported; extra Paste click | **keep**: the possible shader route on AMD and Asahi |
| Brave | Blink 158 | `brave` 1.100.62, both | yes | as Origin | as Origin | Origin minus Rewards, Wallet, VPN, Leo |
| Helium | Blink 158, from ungoogled-chromium | not in nixpkgs ([PR](https://github.com/NixOS/nixpkgs/pull/498572) open since 2026-03, still at 0.20.3); Floe packages the upstream binary, [`packages/helium.nix`](../../packages/helium.nix) | yes (0.22.7.1, 2026-12-04) | uBO built in | figma-agent works | test beside Brave Origin: beta |
| ungoogled-chromium | Blink 158 | `ungoogled-chromium`; aarch64 lags (.88) | yes | none | as Chromium | no gain for Figma |
| Google Chrome | Blink 158 | `google-chrome` 158, unfree, not cached | yes, since 2026 | none | named by Figma | the baseline to beat |
| Vivaldi | Blink | `vivaldi` 8.3, unfree | yes | built in | not named | heavier than Chrome in two tests |
| Microsoft Edge | Blink 158 | `microsoft-edge`, x86_64 only | **no** | none | named; Strict mode off | not on Asahi |
| Opera, Opera GX | Blink | removed from nixpkgs 2025-05 | no (GX for Linux is x86_64 only, since 2026-03) | built in | not named | no |
| Thorium | Blink 158 | no | a collaborator's fork | none | — | upkeep in flux |
| Zen | Gecko | not in nixpkgs | yes | none | as Firefox | not lighter than Firefox |
| LibreWolf | Gecko | `librewolf` 161.0.1-1, both | yes | uBO | WebGL behind a per-site prompt ([settings](https://librewolf.net/docs/settings/)) | no: as Firefox, with an extra prompt |
| Arc, Dia, Comet, Supermium | Blink | no | no Linux builds (Supermium is Windows only) | — | — | no |
| Orion (Kagi) | WebKitGTK | macOS only | Linux beta stopped 2026-10-02 | — | — | no |
| Epiphany | WebKitGTK 2.54 | `epiphany` 51.2 | yes | built in | no WebGPU, no evidence of editing | no |

Sources for the table:
- **nixpkgs:**
  - [`brave`](https://github.com/NixOS/nixpkgs/tree/master/pkgs/applications/networking/browsers/brave),
    [`chromium/info.json`](https://github.com/NixOS/nixpkgs/blob/master/pkgs/applications/networking/browsers/chromium/info.json),
    [`microsoft-edge`](https://github.com/NixOS/nixpkgs/blob/master/pkgs/by-name/mi/microsoft-edge/package.nix);
  - removals in [`aliases.nix`](https://github.com/NixOS/nixpkgs/blob/master/pkgs/top-level/aliases.nix).
- **Brave Origin:**
  - It is stable: `brave-origin_1.100.62` `.deb` files for amd64 and arm64 sit in Brave's non-prerelease GitHub
    release of 2026-12-02.
  - Its first stable release was reported in June 2026
    ([PiunikaWeb](https://piunikaweb.com/2026/06/01/brave-origin-stable-channel-desktop/)).
  - It is free on Linux ([Brave](https://brave.com/blog/brave-origin/)).
- **Arm64 builds:** Google Chrome arm64 ([Google](https://blog.google/chromium/bringing-chrome-to-arm64-linux-devices/),
  2026-03-12); Edge has none ([Arm guide](https://learn.arm.com/install-guides/browsers/edge/), 2026-07-27).
- **Opera GX:** [GamingOnLinux](https://www.gamingonlinux.com/2026/03/opera-gx-is-now-available-for-linux/).
- **Arc:** sunsets on 2026-12-22
  ([TechCrunch](https://techcrunch.com/2026/10/22/arc-browser-sunsets-december-22-as-the-browser-company-doubles-down-on-dia/)).

Published weight for these:
- **macOS M2 (vendor):** Brave 1.92 about 1.2 GB, against Chrome 150 at 1.75 and Playwright's Gecko 146 at 1.65. Each
  page was loaded alone, not as tabs ([Brave](https://brave.com/blog/brave-outperforms-other-browsers/), 2026-09-02).
- **Windows 11:** Brave 2.2 GB, Chrome 2.7, Firefox 3.4
  ([MakeUseOf](https://www.makeuseof.com/opened-same-10-tabs-in-chrome-edge-firefox-brave-this-one-uses-the-least/),
  2026-04-21).
- **Linux:**
  - Brave 540 MB against Chromium 548 on one Raspberry Pi page (RaspberryTips, above), which is noise.
  - Chrome and Firefox level on a benchmark suite (Phoronix, above).

These tests are of plain Brave, not Origin. None compares Brave with Chromium plus uBO Lite, and none measures Figma
itself in different browsers.

### Recommendation for laptops

**Default Figma browser now: `chromium`.**
- It is the reference engine, built from source and cached by Hydra for both architectures.
- It has no vendor quirks, and no policy path that needs checking.
- It is not lighter than Chrome: it is the same engine without Google's services.
- Settings through `programs.chromium.extraOpts`:
  - force-install uBlock Origin Lite;
  - Memory Saver on;
  - sync off.
- Also ship:
  - Figma as an app-mode window (`chromium --app=https://www.figma.com/files`), so it gets its own Niri window and
    identity;
  - `figma-agent`, with a user service.

**Test `brave-origin` against it, and switch if it wins.**
- It blocks ads without an extension, and still hosts uBlock Origin.
- It drops Rewards, Wallet, VPN and Leo, and it is free and stable on Linux.
- Plain Brave was lighter than Chrome on Windows and macOS. On Linux there is no evidence either way.
- It needs `BraveShieldsDisabledForUrls = [ "https://www.figma.com" ]`, for the GPU fingerprinting changes and the
  font agent. It is unverified that the policy undoes them, or that Origin reads `/etc/brave/policies`.
- It wins if Figma works with that policy, and its anonymous memory and idle power are lower than Chromium's
  ([laptop test](#laptops-which-figma-browser)).

**Keep Firefox installed.**
- Figma supports it.
- On Linux it is level with Chrome on memory.
- On AMD and Asahi laptops, `dom.webgpu.enabled` may be the only way to get Figma's shaders under native Wayland.
  Mozilla doesn't support that on Linux yet, so it stays a per-machine opt-in until the laptop test shows no device
  loss.

**Test Helium beside Brave Origin.** It has the right shape: ungoogled-chromium, uBO built in, arm64 builds. It is
beta, and it isn't in nixpkgs, so Floe packages its upstream binary
([`packages/helium.nix`](../../packages/helium.nix)); nothing installs it yet. In the guest it runs under Niri, but
gets no WebGL there, like nixpkgs' Chromium ([measured](#measured-in-the-test-guest-2026-12-07)).

**Not now:**
- Edge: no arm64.
- Vivaldi: unfree and heavier.
- Opera: x86_64 only, not in nixpkgs.
- LibreWolf: Firefox with an extra WebGL prompt.
- Zen: not packaged, and no lighter.
- Thorium: its upkeep.
- WebKit browsers: no WebGPU, and no evidence of Figma editing.

---

## The three named browsers

**Omaweb.** The name belongs to two unrelated projects. Neither is part of Omarchy itself
([omacom/omarchy](https://github.com/omacom/omarchy)):
- **[villekivela/omaweb](https://github.com/villekivela/omaweb)**
  ([omaweb.app](https://omaweb.app)) is a keyboard-driven browser:
  - It has a tab sidebar, Spaces, a built-in blocker, Omarchy theme import, and a CLI and MCP server for coding
    agents.
  - It runs on its own patched QtWebEngine 6.140 (Chromium 140, with security fixes up to 157) and carries 36 patches
    ([engine](https://github.com/villekivela/omaweb/releases/tag/engine-6.140.0-6)).
  - It is alpha by its own README, with v0.26.1 a pre-release (2026-12-06).
  - It is packaged for Arch only, x86_64 and aarch64.
  - For NixOS it means building Chromium with 36 extra patches, which Hydra wouldn't cache.
  - Like every QtWebEngine browser, it stays on Chromium 140 ([Qt wiki](https://wiki.qt.io/QtWebEngine/ChromiumVersions)).
- **[OrchardLinux/omaweb](https://github.com/OrchardLinux/omaweb)** is a WPE WebKit browser with one page per window.
  It is part of Omarchy A, an Omarchy derivative for 1 GB iPhones and iPads:
  - It was created on 2026-12-07 and hasn't run on a device.
  - It is the same idea as Floe's 1 GB work. Worth watching for target 1, but it has no tabs.

**Tarn** ([Quavon-dev/tarn-browser](https://github.com/Quavon-dev/tarn-browser)) is a Rust browser pitched as an
open-source Arc:
- It is pre-1.0, with v0.2.0 released on 2026-12-07.
- On Linux it uses WebKitGTK 6.0. Chromium is used on Windows only, and is optional on macOS.
- It is built for x86_64 only, and it isn't in nixpkgs.
- It is not a Figma browser, and it has no aarch64 build for target 1.

**Hermes.** The only Linux web browser by that name found is
[KaykCaputo/hermes-browser](https://github.com/KaykCaputo/hermes-browser):
- It is Rust and Slint on Servo 0.8.0, by one developer.
- v0.2.1 (2026-11-23) is x86_64 only.
- Its README calls it "an early technical preview" with no OS sandbox.

Two other things share the name: a Windows-only "Hermes Browser" with no source, and Nous Research's Hermes Agent,
which isn't a browser. If a different Hermes was meant, it wasn't found.

---

## Tests

The earlier 1 GiB clone was removed to free disk on 2026-12-07. A new one is an APFS copy of the test guest's disk with
1024 MiB of memory, made the same way as before ([performance](../performance.md)).

### 1 GiB: which everyday browser

This extends the 2026-12-04 tabs run.

**Setup:**
- Use the same build and zram at twice the memory, with a fresh profile and an empty saved session for each run.

**Configurations,** three runs each, in rotated order, within one hour:
1. Firefox with defaults.
2. Firefox with the low-memory profile and uBlock Origin.
3. Epiphany.
4. Chromium with uBO Lite, then the same with `--renderer-process-limit=3`.
5. vimb 3.7.1, as a stand-in for a minimal shell.

**Stages:**
1. Open Wikipedia's "Linux", GitHub's `torvalds/linux`, BBC News, The Guardian, MDN's JavaScript page, YouTube
   (playing for 60 s) and Wikipedia's "Firefox".
2. Wait 11 minutes, past Firefox's 10-minute rule.
3. Open three more tabs.

**After each stage, record:**
- the browser unit's `memory.current`, `memory.swap.current`, and `anon` from `memory.stat`;
- MemAvailable, `full total` from `/proc/pressure/memory`, and zram's `mm_stat`;
- the process count;
- which tabs were unloaded or discarded: `about:unloads`, `chrome://discards`, and Epiphany's "web process
  terminated";
- any systemd-oomd or kernel kill;
- a screenshot;
- the Mac's load and memory pressure, since the 1 GiB runs showed results change with the time of day.

**Then** rerun the best two with 512 MiB of zram to find where each one gets killed.

**Decision:** pick the configuration that renders every tab with the fewest kills and the least anonymous memory at
eight tabs, with ties going to the lower `full total`.

### Laptops: which Figma browser

**In the guest (aarch64, virgl): a smoke test only.** Helium and Chromium get no WebGL there, so a Blink browser
needs `--enable-unsafe-swiftshader` in the guest, and its Figma numbers say nothing about a laptop
([measured](#measured-in-the-test-guest-2026-12-07)). Build one system with `brave-origin`, `chromium`, `helium`,
`firefox` and `figma-agent`, then:
- Pass `--password-store=basic` in a fresh home, or the keyring prompt covers the page.
- On figma.com in Brave, with the Shields policy on and off:
  - read `(await navigator.gpu?.requestAdapter())?.info`;
  - count the WebGL extensions.

  The policy works if both are stable and complete.
- In each browser, check that:
  - Figma's "Apps on device" shows the font agent connected;
  - image paste works;
  - export goes through the portal's file chooser.
- The user signs in to Figma by hand, once per profile.

**On bare metal: the decider.**
- **Machines:** an Intel Gen12+ laptop, an AMD Ryzen laptop on RADV, and an M1 or M2 under Asahi, each with 8 GB or
  more.
- **Files:** the same large public Community file and one file with a Figma shader.
- **In each browser, record:**
  1. cold and warm start to Niri's window-opened event, five times each (never timed with a child process's
     timeout);
  2. 60 s after opening the file: Figma's memory percentage, and the unit's `memory.current`, anonymous memory and
     process count;
  3. frame stats and CPU over 30 s of scripted pan and zoom (Perfetto in Blink, the Firefox Profiler);
  4. whether the shader renders or Figma says "Shaders require WebGPU";
  5. CPU and battery draw (`power_now`) over 5 minutes idle;
  6. a second Figma tab and three ordinary pages: sample again.
- **Runs:** three rotations on the same day.
- **Decision:**
  - Brave Origin replaces Chromium if Figma works with Shields off by policy, and its anonymous memory and idle power
    are lower than Chromium's on all three machines.
  - On any machine where only Firefox renders shaders, Firefox is that machine's Figma app.

Bare metal also answers what the guest can't:
- whether Blink accelerates WebGL on the Asahi driver;
- whether the `GPUCache` bug appears after an update;
- whether video decodes in hardware;
- battery life with Figma open.

---

## Open questions

- Does Firefox's unloader, once on, act before systemd-oomd at 1 GiB?
- Is Brave lighter than Chromium plus uBO Lite on Linux at all?
- Is Epiphany's weight on Floe nearer the WebKit shells (about 600 MB on the Pi) or Firefox (1.6 GB)?
- Does Chromium on desktop Linux really never react to low memory? This comes from reading the source, not from
  running it.
- Does Brave Origin read `/etc/brave/policies`, and does `BraveShieldsDisabledForUrls` undo the GPU fingerprinting
  changes for figma.com?
- Does Blink accelerate WebGL on Asahi? Under the guest's virgl it doesn't
  ([measured](#measured-in-the-test-guest-2026-12-07)).
- Does a Floe login have an unlocked keyring, or does every Chromium ask for one on first start?
- Does `--ignore-gpu-blocklist` alone give Blink WebGPU under native Wayland on AMD or Asahi?
- When does Firefox ship WebGPU on Linux?
- Does Figma's editor use WebAssembly threads? This wasn't checked behind the login.
- Will Helium and vimb 4.0 land in nixpkgs? Until Helium does, someone has to run `packages/helium-update.py` for
  each release, or Floe's copy misses Chromium's security fixes.
