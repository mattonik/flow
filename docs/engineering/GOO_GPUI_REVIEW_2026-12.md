# Goo and GPUI for Floe

Research date: 2026-12-07. Source and documentation review only; neither framework was built, benchmarked or tested for Floe during this investigation. This does not change Floe's NixOS + Niri + Quickshell shell decision or its toolkit-independent Platform API. Existing GPUI context is in the [reuse atlas](REUSE_FIRST_REFERENCE_ATLAS.md#26-gpui--valid-application-framework-not-a-shell-replacement-b).

**Recommendation:** retain Quickshell for the shell. Goo is worth a constrained shell experiment because of its documented layer-shell and touch APIs; GPUI remains a candidate for Rust applications. Neither is proven on the iPad Air 2, and Goo's Vulkan 1.3 requirement is above that GPU's driver. Compare the exact revisions and hardware before choosing either.

## Comparison

| Concern | Goo | GPUI / Floe implication |
| --- | --- | --- |
| Model | Retained .NET GUI framework authored in G#, with a Vulkan renderer; other .NET languages can consume its API. [Source](https://github.com/obselate/goo/tree/7865e66d3dd7bc2ed6f9f60e93ce7accbb195f6d). | [GPUI](https://github.com/zed-industries/zed/tree/main/crates/gpui) is a Rust GPU UI framework with retained and immediate concepts. Each adds a distinct toolkit and maintenance burden to a QML shell rewrite. |
| Shell | Goo documents [Wayland layer-shell windows](https://github.com/obselate/goo/blob/7865e66d3dd7bc2ed6f9f60e93ce7accbb195f6d/docs/guides/window.md). | The selected GPUI version or fork needs independent layer-shell verification. Layer-shell support by itself does not replace Floe's existing services and integrations. |
| Touch | Goo documents [touch gesture arbitration](https://github.com/obselate/goo/blob/7865e66d3dd7bc2ed6f9f60e93ce7accbb195f6d/docs/guides/input.md). | Test actual Wayland touch, scrolling, IME and conflicts with compositor gestures for both; do not infer touchscreen support from trackpad gestures. |
| Linux ARM64 | Goo's pinned [platform preflight](https://github.com/obselate/goo/blob/7865e66d3dd7bc2ed6f9f60e93ce7accbb195f6d/docs/platform-preflight.md) lists Linux x64, not Linux ARM64, runtime assets. Android ARM64 is a different target. | Building the missing Linux ARM64 assets may be possible but is porting work. GPUI ARM64 packaging, graphics and runtime also require real testing. |
| Graphics | Goo requires Vulkan 1.3 and specific device features; its optional software renderer package is documented for Linux x64 and Windows x64. | The iPad Air 2's experimental Vulkan driver reports Vulkan 1.2 and loads only with `PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1` ([J81 Omarchy GPU results](https://github.com/mattonik/ipad-nixos/blob/e34f8b6bfdbc302f010a7f41d10e7e77535613ef/research/2026-12-04-j81-omarchy-gpu-results.md)), so Goo's GPU path cannot run there as it stands. GPUI on that GPU is untested. |
| Accessibility | Goo documents an AccessKit desktop bridge and Linux AT-SPI support in its [guide](https://github.com/obselate/goo/blob/7865e66d3dd7bc2ed6f9f60e93ce7accbb195f6d/docs/guides/accessibility.md). | Test real roles, keyboard focus and screen-reader actions. Do not assume accessibility parity in either toolkit. |
| Maturity | Small, actively developed project with a narrow documented platform matrix. | GPUI underpins Zed but evolves alongside it; test a pinned version and relevant Linux platform features. |

Goo was reviewed at commit `7865e66d3dd7bc2ed6f9f60e93ce7accbb195f6d`; current releases and requirements may differ. GPUI's code is in Zed's repository (`crates/gpui`); the standalone [zed-industries/gpui](https://github.com/zed-industries/gpui) repository held only a placeholder README on 2026-12-07. Pin a Zed revision rather than an old package or fork.

## Proposed gate

First prototype a small, isolated Goo Island on a supported x64 Niri session: layer surface, keyboard focus, touch scrolling, an AT-SPI control and one existing Floe service. Then investigate Linux ARM64 builds and compare with an equivalent GPUI experiment only if there is a concrete app or shell need. Record complete dependency closure, startup, idle memory, touch, input methods, graphics device, responsiveness and power on identical hardware. A successful prototype does not justify replacing the existing shell without testing all of its current integration and recovery behaviors.
