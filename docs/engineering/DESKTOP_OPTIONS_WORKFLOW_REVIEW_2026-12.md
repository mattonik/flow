# Floe, Omarchy and SimplyLuma: workspace fit

Research date: 2026-12-07. This records the discussion's product comparison, not hands-on validation, a change to the [master specification](../Flow_MASTER_SPEC_v1.1.md), or a decision to replace Floe's NixOS + Niri + Quickshell architecture. For detailed earlier research see the [desktop research](FLOE_DESKTOP_RESEARCH_2026-11.md), [reuse atlas](REUSE_FIRST_REFERENCE_ATLAS.md), and [Luma source review](LUMA_GLIDE_SYNC_SOURCE_REVIEW.md). [Sinty / Singularity](SINTY_SINGULARITY_REVIEW_2026-12.md) is a separate comparison.

## The actual problem

The desired daily workflow resembles macOS Spaces: swipe between a full-screen Figma space, a full-screen browser space, and a place containing several smaller windows such as Teams, Messages and ChatGPT. Avoid both constant manual window management and forcing every open app to tile on one screen. A useful Group should keep an intentional arrangement and provide a clear return path; test what happens after an app closes, a display changes, or a session restarts. Touch is a longer-term goal alongside use on an aging MacBook.

## Comparison

| Option | Relevant strengths | Limits for this choice |
| --- | --- | --- |
| **Floe** | Its full-screen single-app places and Groups directly express this workflow; we control the interaction model. | The [README](../../README.md) calls it a foundation rather than a working MVP. Existing experimental two-app Groups do not establish persistent, freely sized three-app spaces. Niri's behavior must be evaluated against the desired experience, not assumed to be a fit. |
| **Omarchy** | Curated desktop and working integration are useful references; the user reports Omarchy-a running on the Air 2 during GPU stall investigation. [Mac support](https://omarchy.org/manual/mac-support/) depends on the exact model. | Arch/Hyprland is a different stack from Floe. A working desktop or ARM package does not establish a polished touch-first tablet or the desired grouping model. |
| **SimplyLuma** | [SimplyLuma](https://simplyluma.com/) targets an integrated desktop/tablet/mobile experience with first-party apps and an adaptive [GTK 4 + LumaUI stack](https://hub.simplyluma.com/developer/docs/the-stack). | The project calls the product [alpha](https://simplyluma.com/blog/alpha); its actual workspace, cross-device and hardware behavior requires testing. It is the Fedora-based SimplyLuma project, distinct from the unrelated Ubuntu/Niri LumaOS at lumaoslinux.org. |

**Working recommendation:** Floe's product direction best matches the stated interaction model, while Omarchy-a is a practical hardware and desktop test bed and SimplyLuma is an integrated-environment comparator. Earlier advice favoring SimplyLuma for an all-in-one vision was made before the user clarified the importance of macOS Spaces and mixed-size windows. Do not equate product fit with implementation readiness; Floe needs a concrete trial and substantially more work before it can be treated as a daily driver.

## Orchard and SimplyLuma

SimplyLuma publishes an [ARM porting guide](https://simplyluma.com/download/mobile/generic) describing a shared ARM system image plus device-specific boot and device integration. The iPad's Orchard kernel, boot, display, graphics and input work could be a starting point for an experimental port, but its ARM image is not an iPad installer. The user reports an Omarchy-a GPU desktop running with stalls still under investigation; this is not a SimplyLuma or Mutter/GTK test. Earlier device evidence is recorded in the [J81 results](../../../ipad-nixos/research/2026-12-04-j81-stage-c10-kms-results.md). A port still needs matching graphics userspace, firmware and boot integration, and tests for memory, touch, audio and power management.

## Next decision gate

On disposable environments, reproduce the same three places in Floe, Omarchy, SimplyLuma and Singularity: open and resize the three communication apps, swipe away and back, change focus, close and reopen an app, and test session recovery and touchpad gestures. Record exact versions, hardware and renderer. Follow with tablet touch, rotation and memory tests when the iPad graphics stalls are understood. Judge workflow comfort and reliability before choosing an OS or implementing a broad rewrite.
