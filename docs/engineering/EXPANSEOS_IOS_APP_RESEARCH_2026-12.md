# Research note: ExpanseOS and a portable Floe application runtime

Date: 2026-12-07
Status: exploratory research / developer investigation requested; not an approved architecture change.

## Motivation

[ExpanseOS](https://www.expanseos.app/) advertises an iPhone-hosted desktop environment with external displays, embedded applications, web apps and phone-based input. It is an application rather than a replacement OS. Its source, actual stack, performance and beta functionality have not been independently verified. Use it as product inspiration, not a dependency or proof of feasibility.

What its site says, read on 2026-12-07 (vendor claims):
- It is an iPhone app; iPad is not mentioned. It recommends iPhone 15 or later.
- The external display connects by USB-C or HDMI (an adapter or dock), or by AirPlay. The site says wired works best.
- Input is a Bluetooth or USB mouse and keyboard. Without them, the phone's screen is the trackpad and keyboard.
- Its "apps" are its own: Web, Files, Notes, Documents, Spreadsheets, Presentations, Viewer, Photos, Media Player, Capture, Calendar, Reminders, Clock and Calculator. To edit a document, its FAQ sends the file to another app. It embeds no installed apps.
- It is a free beta with a sign-up list. No App Store listing was found, and the maker isn't named.

Could Floe offer its spatial interaction model as a standalone application on iPadOS/iOS, Android and desktop platforms, alongside the existing Linux session? This could bypass hardware enablement barriers for a subset of workflows, including our eventual phone-to-monitor experience. It does not replace the separate iPad Linux enablement project.

## What decides the direction

Checked against Apple's and Qt's documentation on 2026-12-07. Nothing here was run on a device.

1. **App Review rejects desktop environments.** [Guideline 2.5.8](https://developer.apple.com/app-store/review/guidelines/#2.5.8): "Apps that create alternate desktop/home screen environments will be rejected." So decide first who the app is for:
   - Personal or test use, installed from Xcode, is not reviewed.
   - TestFlight and the App Store are reviewed. A Floe app there would have to be framed as an app with its own workspaces, not as a desktop.
   - Whether EU alternative distribution (notarization) applies 2.5.8 wasn't checked.
   - Also relevant: 2.5.2 (no downloaded code that adds features), 2.5.9 (don't alter native UI behaviour), 4.7 (HTML5 mini apps), and 4.2.7. Under 4.2.7, a remote-desktop client that mirrors specific software may connect only to a user-owned computer or console on the local network.
2. **iPhone and iPad offer different things on an external display.** Apple's guide, [Presenting content on a connected display](https://developer.apple.com/documentation/uikit/presenting-content-on-a-connected-display), says:
   - By default the system mirrors the app's primary display.
   - A scene with the `windowExternalDisplayNonInteractive` role fills the external display and takes no input there. The app's interactive content stays on the built-in screen. This is the iPhone route, and ExpanseOS's model: the external display shows Floe, and the phone is the input device.
   - Interactive windows on the external display (`windowApplication` scenes) need an iPad with M1 or later, Stage Manager, an external keyboard and a pointing device.
   - From iOS 27, the noninteractive scene arrives only after the app registers a [`UISceneAccessory`](https://developer.apple.com/documentation/uikit/uisceneaccessory). Earlier releases connected it automatically.
   - On iPhone, a pointer on the external display would be Floe's own drawing, moved by the phone's screen or by a mouse. How a Bluetooth mouse reaches an iPhone app (the GameController framework's `GCMouse` is a lead) wasn't checked.
3. **Little of today's shell is portable.** Counted on main (047c8ac):
   - [`session/shell.qml`](../../session/shell.qml) is one 5,981-line file. It imports ten Quickshell modules (Wayland, Io, Pipewire, UPower, Notifications, Pam and others). `WlrLayershell` appears on 35 lines, `Process {` on 20 and Niri on 61.
   - Spaces, columns, scrolling and Group stacks are Niri's layout, not QML. A standalone app needs its own Space and layout engine.
   - Portable today: [`session/FloeTheme.qml`](../../session/FloeTheme.qml) (34 lines of plain QtQuick), [`design/tokens/floe.tokens.json`](../../design/tokens/floe.tokens.json), the specs and the assets.

## Preserve current direction

- NixOS + Niri + Quickshell remains the native Linux product; do not replace the compositor, rewrite the shell or regress existing functionality.
- Read [performance observations](../performance.md), [implementation status](../IMPLEMENTATION_STATUS.md), [master spec](../Flow_MASTER_SPEC_v1.1.md) and [reuse atlas](REUSE_FIRST_REFERENCE_ATLAS.md) first.
- README identifies session/shell.qml, Niri IPC, resident helpers, persistent Spaces/Groups/pins and recovery as current implementation areas. Existing performance smoke tests and event-driven architecture are valuable baselines. The count above shows the QML is not portable as it stands.

## Candidate architectures

1. **Portable Qt Quick host.** Extract standard QML components, design tokens, Space/Group/session models and Magnetic Flow mechanics where practical. Build a normal Qt Quick application using an in-process virtual Space backend. Retain Quickshell/Niri on Linux. Two limits:
   - What it would reuse is mostly the tokens and the visual language. The QML and the layout engine have to be rewritten or redesigned.
   - [Qt WebView](https://doc.qt.io/qt-6/qtwebview-index.html) on iOS shows the system's web view. Qt's docs say overlapping it with other QML items is not supported, and events inside it don't reliably reach Qt. A Desk or Overview that scales live web Spaces would have to show snapshots.
   - Qt's licence for App Store distribution: Qt's iOS page doesn't cover LGPL with static linking, and a [Qt wiki page](https://wiki.qt.io/Licensing-talk-about-mobile-platforms) calls it untested in court. A commercial licence is the clear route.
2. **Native Swift/UIKit/SwiftUI host.** It can move, scale and clip `WKWebView` directly, and it uses Apple's scene, accessibility and memory APIs without a layer between. Given how little QML would carry over, compare it with option 1 on equal terms rather than as a fallback. Share specifications, tokens, assets and state contracts even if UI code cannot be shared.
3. **Linux guest/emulation** via UTM/iSH-like approaches. Useful research comparator, not the default: CPU/GPU overhead, JIT restrictions, guest graphics, memory and distribution are independent blockers. Do not equate 1 GB guest viability with usable iOS emulation.
   - [UTM's docs](https://docs.getutm.app/installation/ios/): a sideloaded UTM needs JIT, enabled by AltJIT, another device or an on-device VPN with StikDebug. UTM SE, on the App Store, has no JIT and is slower. Reports on iOS 26 JIT are conflicting.
   - [iSH](https://ish.app/) is a usermode x86 emulator running a Linux shell.
4. **Remote Spaces** using established remote desktop/SSH protocols, optionally complementing local apps. Do not promise arbitrary native iOS or Linux app embedding. Guideline 4.2.7 applies. See [remote applications and shared Canvas](REMOTE_APPS_AND_SHARED_CANVAS_RESEARCH.md).

## Proposed separation

Shared core: design tokens, reusable QML, Flow navigation/gesture physics, Desk/Overview, System Island presentation, Space/Group/pin identities, versioned session schema. On Linux, the navigation physics and the Space/Group layout are Niri's, so "shared" here means a shared specification, reimplemented by the standalone host.
Platform adapters: displays and safe areas, input, application lifecycle, files, battery/status, notifications, settings, rendering and capability discovery.
Linux adapter: Niri + Quickshell + existing controller/services.
Standalone adapter: Qt Quick or native scene with virtual Spaces; native platform APIs where needed.

Do not force a universal abstraction prematurely. Inventory real dependencies (imports, singleton services, QML window types, subprocess calls, filesystem paths, IPC, compositor IDs, screenshots and state writers), identify pure UI versus platform coupling, and propose the smallest reversible extraction. Avoid conflating existing D-Bus/Linux integration API with a cross-platform in-process API.

## Standalone Space runtime

- Native Space: built-in lightweight views (notes, file picker, settings).
- Web Space: native web engine (`WKWebView`, directly or through Qt WebView on Apple platforms; desktop-class websites, downloads, clipboard, keyboard and accessibility). Verify native view composition with transforms, clipping, gestures and focus; Qt WebView does not support QML items overlapping it. [Qt WebEngine's platform notes](https://doc.qt.io/qt-6/qtwebengine-platform-notes.html) give build requirements only for Windows, Linux and macOS, and say static builds are not supported.
- Remote Space: remote application/session with explicit connection and security model.

Fullscreen-first is an advantage: no traditional floating-window manager necessary for the first prototype. Maintain stable Space identity while lazily creating, suspending or destroying its live content; preserve restorable state, and never silently lose unsaved work. Cached previews must respect privacy and memory limits. iOS cannot arbitrarily embed other installed apps or replace system lock screen/settings; expose only supported capabilities.

## External display investigation

Start from the facts above: on iPhone, a full-screen noninteractive scene, registered as a scene accessory from iOS 27, with the phone as the input device; on M1 or later iPads, interactive windows through Stage Manager. Still to check on physical hardware: wired USB-C/HDMI versus AirPlay (Apple's guide documents no difference), focus, keyboard and mouse routing, touchpad forwarding, and hotplug restoration. The phone can act as trackpad, keyboard, Space switcher or context-specific controller. The tablet must remain usable without an external display. Treat system-reserved gestures and app backgrounding as host constraints.

## Memory and performance

The existing 1 GB physical RAM Linux target is a motivation, not an iOS application budget. iOS memory limits are dynamic and per device, and Apple publishes no table; `os_proc_available_memory()` reports what the app has left. The [increased memory limit entitlement](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.kernel.increased-memory-limit) raises the limit on some device models. WebKit subprocesses, graphics allocations and OS headroom count in practice. Establish separate budgets and benchmark each platform.

Illustrative experiment only: 100 MiB shell/UI, 50 MiB state/integration, 100 MiB graphics/cache, 100 MiB lightweight apps, 350 MiB active web content, 324 MiB remaining within 1 GiB. These are unmeasured planning figures, not commitments or an assertion of iOS entitlement.

Measure cold/warm launch, idle CPU, peak and steady memory (Linux PSS/system available memory, Apple Instruments physical footprint and associated web processes where observable), frame pacing and input latency, switching with 1/5/10 Spaces, browser-heavy workload, memory warning behavior, background/foreground recovery, external display connection/disconnection. Reuse existing smoke tests where meaningful. Profile before optimizing, avoid polling, lazy-load inactive views and bound caches. Report hardware, OS, build, workload and methodology.

## Suggested developer investigation / exit criteria

1. Decide who the app is for: personal and test installs only, or the App Store under guideline 2.5.8. Decide the first device: iPhone (noninteractive external display) or an M1 or later iPad (interactive windows). These choose between different apps.
2. Physical spike on that device, before any refactor: a native build that registers the external-display scene accessory, draws Floe's own pointer moved by the phone's screen, and shows one lightweight view and one live web view. Then gestures, focus, clipboard, memory profiling and restoration after memory pressure.
3. Compare the Qt Quick and Swift hosts with evidence: Qt/iOS supported modules, Qt WebView's overlap limits against the Desk/Overview design, licensing (including static linking, LGPL/commercial obligations and store distribution), signing and Apple SDK constraints.
4. Audit the repository only for what the chosen host would reuse: a dependency map of the parts the count above didn't settle, plus the portable models, risks and estimated effort. No implementation refactor required for this step.
5. If approved, an isolated standalone spike: three mock Spaces, horizontal touch/trackpad/keyboard navigation, Desk/Overview and a persistent Space order; no Niri or Quickshell process. Document exactly which existing components were reused.
6. Produce go/no-go recommendation, measured results, blockers, cost of dual-runtime maintenance and incremental migration plan. Do not promote speculative memory or compatibility claims to verified findings. Keep Linux acceptance tests passing.

## Primary references for investigation

- ExpanseOS product and beta: https://www.expanseos.app/
- Apple, Presenting content on a connected display: https://developer.apple.com/documentation/uikit/presenting-content-on-a-connected-display
- Apple UISceneAccessory: https://developer.apple.com/documentation/uikit/uisceneaccessory
- Apple UIScene: https://developer.apple.com/documentation/uikit/uiscene
- Apple WKWebView: https://developer.apple.com/documentation/webkit/wkwebview
- Apple App Review Guidelines (2.5.2, 2.5.8, 2.5.9, 4.2.7, 4.7): https://developer.apple.com/app-store/review/guidelines/
- Apple increased memory limit entitlement: https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.kernel.increased-memory-limit
- Qt supported platforms / iOS: https://doc.qt.io/qt-6/ios.html
- Qt WebView: https://doc.qt.io/qt-6/qtwebview-index.html
- Qt WebEngine platform notes: https://doc.qt.io/qt-6/qtwebengine-platform-notes.html
- Qt licensing: https://www.qt.io/licensing/ and https://wiki.qt.io/Licensing-talk-about-mobile-platforms
- Quickshell: https://quickshell.org/
- Niri: https://github.com/niri-wm/niri
- UTM iOS: https://docs.getutm.app/installation/ios/
- iSH: https://ish.app/

These are starting points for developer verification, not a claim that every API, module or distribution route has been tested. The facts under "What decides the direction" were read from those pages and counted in this repository; no prototype was built.
