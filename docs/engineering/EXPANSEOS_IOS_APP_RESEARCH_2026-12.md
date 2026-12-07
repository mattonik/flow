# Research note: ExpanseOS and a portable Floe application runtime

Date: 2026-12-07
Status: exploratory research / developer investigation requested; not an approved architecture change.

## Motivation

[ExpanseOS](https://www.expanseos.app/) advertises an iPhone-hosted desktop environment with external displays, embedded applications, web apps and phone-based input. It is an application rather than a replacement OS. Its source, actual stack, performance and beta functionality have not been independently verified. Use it as product inspiration, not a dependency or proof of feasibility.

Could Floe offer its spatial interaction model as a standalone application on iPadOS/iOS, Android and desktop platforms, alongside the existing Linux session? This could bypass hardware enablement barriers for a subset of workflows, including our eventual phone-to-monitor experience. It does not replace the separate iPad Linux enablement project.

## Preserve current direction

- NixOS + Niri + Quickshell remains the native Linux product; do not replace the compositor, rewrite the shell or regress existing functionality.
- Read [performance observations](../performance.md), [implementation status](../IMPLEMENTATION_STATUS.md), [master spec](../Flow_MASTER_SPEC_v1.1.md) and [reuse atlas](REUSE_FIRST_REFERENCE_ATLAS.md) first.
- README identifies session/shell.qml, Niri IPC, resident helpers, persistent Spaces/Groups/pins and recovery as current implementation areas. Existing performance smoke tests and event-driven architecture are valuable baselines. This note does not claim that existing QML or helpers are already portable.

## Candidate architectures

1. **Portable Qt Quick host (preferred experiment, not commitment).** Extract standard QML components, design tokens, Space/Group/session models and Magnetic Flow mechanics where practical. Build a normal Qt Quick application using an in-process virtual Space backend. Retain Quickshell/Niri on Linux. Quickshell types, layer surfaces, Wayland IPC, Linux services and Python helpers may need adapters or substantial redesign; audit before estimating reuse.
2. **Native Swift/UIKit/SwiftUI host** if Qt integration, memory, licensing, accessibility or native WebKit embedding make the first approach impractical. Share specifications, assets and state contracts even if UI code cannot be shared.
3. **Linux guest/emulation** via UTM/iSH-like approaches. Useful research comparator, not the default: CPU/GPU overhead, JIT restrictions, guest graphics, memory and distribution are independent blockers. Do not equate 1 GB guest viability with usable iOS emulation.
4. **Remote Spaces** using established remote desktop/SSH protocols, optionally complementing local apps. Do not promise arbitrary native iOS or Linux app embedding.

## Proposed separation

Shared core: design tokens, reusable QML, Flow navigation/gesture physics, Desk/Overview, System Island presentation, Space/Group/pin identities, versioned session schema.
Platform adapters: displays and safe areas, input, application lifecycle, files, battery/status, notifications, settings, rendering and capability discovery.
Linux adapter: Niri + Quickshell + existing controller/services.
Standalone adapter: Qt Quick scene with virtual Spaces; native platform APIs where needed.

Do not force a universal abstraction prematurely. Inventory real dependencies (imports, singleton services, QML window types, subprocess calls, filesystem paths, IPC, compositor IDs, screenshots and state writers), identify pure UI versus platform coupling, and propose the smallest reversible extraction. Avoid conflating existing D-Bus/Linux integration API with a cross-platform in-process API.

## Standalone Space runtime

- Native Space: built-in lightweight views (notes, file picker, settings).
- Web Space: native web engine (investigate WKWebView/Qt WebView on Apple platforms, desktop-class websites, downloads, clipboard, keyboard and accessibility). Verify native view composition with QML transforms, clipping, gestures and focus; do not assume Qt WebEngine works on iOS.
- Remote Space: remote application/session with explicit connection and security model.

Fullscreen-first is an advantage: no traditional floating-window manager necessary for the first prototype. Maintain stable Space identity while lazily creating, suspending or destroying its live content; preserve restorable state, and never silently lose unsaved work. Cached previews must respect privacy and memory limits. iOS cannot arbitrarily embed other installed apps or replace system lock screen/settings; expose only supported capabilities.

## External display investigation

Use Apple's supported scene APIs; check iPhone vs iPad differences, wired USB-C/HDMI vs AirPlay, interactive versus noninteractive external scenes, focus, keyboard/mouse routing, touchpad forwarding and hotplug restoration. Verify on physical hardware. Phone can act as trackpad, keyboard, Space switcher or context-specific controller. Tablet must remain usable without an external display. Treat system-reserved gestures and app backgrounding as host constraints.

## Memory and performance

The existing 1 GB physical RAM Linux target is a motivation, not an iOS application budget. iOS memory limits are dynamic; WebKit subprocesses, graphics allocations and OS headroom count in practice. Establish separate budgets and benchmark each platform.

Illustrative experiment only: 100 MiB shell/UI, 50 MiB state/integration, 100 MiB graphics/cache, 100 MiB lightweight apps, 350 MiB active web content, 324 MiB remaining within 1 GiB. These are unmeasured planning figures, not commitments or an assertion of iOS entitlement.

Measure cold/warm launch, idle CPU, peak and steady memory (Linux PSS/system available memory, Apple Instruments physical footprint and associated web processes where observable), frame pacing and input latency, switching with 1/5/10 Spaces, browser-heavy workload, memory warning behavior, background/foreground recovery, external display connection/disconnection. Reuse existing smoke tests where meaningful. Profile before optimizing, avoid polling, lazy-load inactive views and bound caches. Report hardware, OS, build, workload and methodology.

## Suggested developer investigation / exit criteria

1. Audit repository: dependency map, portable vs Linux-specific files, existing performance baseline, risks, estimated effort and recommended architecture. No implementation refactor required for this step.
2. Check Qt/iOS supported modules, licensing (including static linking, LGPL/commercial obligations and store distribution), signing and Apple SDK constraints. Compare Qt Quick vs Swift host with evidence.
3. If approved, isolated standalone Qt Quick spike on macOS/Linux: three mock Spaces, horizontal touch/trackpad/keyboard navigation, Desk/Overview and a persistent Space order; no Niri or Quickshell process. Document exactly which existing components were reused.
4. Physical iPad/iPhone spike: native build, one lightweight view and one web view, gestures/focus/clipboard, memory profiling and restoration after memory pressure. Check external display independently.
5. Produce go/no-go recommendation, measured results, blockers, cost of dual-runtime maintenance and incremental migration plan. Do not promote speculative memory or compatibility claims to verified findings. Keep Linux acceptance tests passing.

## Primary references for investigation

- ExpanseOS product and beta: https://www.expanseos.app/
- Qt supported platforms / iOS: https://doc.qt.io/qt-6/ios.html
- Qt WebView: https://doc.qt.io/qt-6/qtwebview-index.html
- Qt licensing: https://www.qt.io/licensing/
- Quickshell: https://quickshell.org/
- Niri: https://github.com/niri-wm/niri
- Apple UIScene: https://developer.apple.com/documentation/uikit/uiscene
- Apple WKWebView: https://developer.apple.com/documentation/webkit/wkwebview
- Apple App Review Guidelines: https://developer.apple.com/app-store/review/guidelines/
- UTM iOS: https://docs.getutm.app/installation/ios/
- iSH: https://ish.app/

These are starting points for developer verification, not a claim that every API, module or distribution route has been tested. No source audit or prototype was performed for this note.
