# Sinty OS and Singularity Desktop: review for Floe

Research date: 2026-12-07. **Decision: evaluate, not adopt.** This is a review of public documentation and release listings, not a hands-on test, benchmark, security audit or change to the [Flow Master Specification](../Flow_MASTER_SPEC_v1.1.md). Floe remains NixOS + Niri + Quickshell. Sinty project descriptions below are upstream claims; feature availability in a particular image and on our hardware remains to be checked.

## Why it matters for Floe

The desired workflow is a row of places: a full-screen application such as Figma or a browser in one place, and several smaller apps such as Teams, Messages and ChatGPT together in another. The user prefers swiping between places and does not want every app automatically tiled into one screen. Floe models this as single-app spaces and Groups; the implementation is still experimental. Groups hold two to four apps, side by side or stacked, with widths and heights resized directly by keys and drag; a pinned three-app Group has moved between displays as one place ([implementation status](../IMPLEMENTATION_STATUS.md), F-005 and F-011). Still open: side-by-side Groups after a real reboot, touch, and a layout that mixes columns and stacks. See the [Floe README](../../README.md) and [desktop research](FLOE_DESKTOP_RESEARCH_2026-11.md).

Singularity deserves a hands-on comparison because its [touchpad documentation](https://sinty.dev/docs/touchpad-gestures/) describes four-finger workspace switching, a workspace overview and gesture-following animation. Its [form-factor documentation](https://sinty.dev/docs/screens/) describes movable, resizable desktop windows and a tablet mode with full-screen apps, touch navigation and a two-app split. [Scrolling tiling](https://sinty.dev/docs/scrolling-tiling/) is also described as a mode. These descriptions do not establish the default behavior, persistent named Groups, three-app tablet layouts, gesture reliability or equivalence to macOS Spaces in a specific release.

## Release and architecture

Public alpha and development images are listed on the [Sinty OS releases page](https://github.com/singularityos-lab/os/releases): a `nightly` and two alphas, whose only aarch64 files on 2026-12-07 were SDK and package-cache items. The [ARM guide](https://sinty.dev/docs/os/arm/) points to a `nightly-arm64` release that did not exist on 2026-12-07. The [first public alpha announcement](https://sinty.dev/news/first-public-alpha-is-ready/) warns of incomplete functionality, hardware problems, broken updates and potential data loss. The [download](https://sinty.dev/download/) page offers PC and ARM images, while the [install](https://sinty.dev/docs/install/) page still says the complete image is being built; consult the release artifacts and their exact dates, architecture and status instead of treating those pages as authoritative release inventory. Nightlies are not stable releases.

Two related but distinct choices:

- **Singularity Desktop** is an independent Wayland desktop built on GTK 4 and labwc, with a shell, workspaces, overview, settings, portals and first-party applications. It can be built for other distributions; upstream mentions a [community NixOS recipe](https://sinty.dev/docs/install-nixos/). See the [desktop repository](https://github.com/singularityos-lab/singularity-desktop) and [alpha announcement](https://sinty.dev/news/first-public-alpha-is-ready/). A separate session on NixOS would still use labwc; it is not a drop-in replacement for Quickshell on Niri.
- **Sinty OS** combines the desktop with a custom Linux-based system, image deployment and recovery, and a sandbox-oriented `ush` application runtime. The alpha announcement describes Debian packages inside that runtime rather than Debian as the host base. See [the announcement](https://sinty.dev/news/first-public-alpha-is-ready/) and [ush documentation](https://sinty.dev/docs/ush/). An immutable design or sandbox description is not independent proof of security or reliability.

The [build guide](https://sinty.dev/docs/build-from-source/) documents an ARM64 build path, and the [ARM guide](https://sinty.dev/docs/os/arm/) lists ARM nightlies and supported boards. Neither establishes support for the iPad Air 2 or for an arbitrary MacBook.

## Comparison and risks

| Question | Sinty / Singularity | Floe | SimplyLuma / Omarchy |
| --- | --- | --- | --- |
| Laptop workflow | Documented swipable workspaces, freeform windows and optional scrolling tiling; test the actual image. | Explicit single-app places and Groups on Niri; foundation only. | SimplyLuma targets an integrated adaptive OS; Omarchy provides an established keyboard-oriented desktop. Test the actual workspace behavior of each. |
| Tablet | Documented tablet shell and two-app split; physical touch and broader grouping unverified here. | Touch is a product requirement; physical-device acceptance and richer Groups remain open. | SimplyLuma also targets tablet use; our Omarchy-a iPad session is under active graphics bring-up. |
| System integration | Custom image, recovery, permissions and first-party desktop; alpha maturity. Desktop can be evaluated separately. | Existing NixOS, Niri and Quickshell integration and toolkit-independent Platform API direction. | SimplyLuma is Fedora-based with LumaUI on GTK; Omarchy is based on Arch and Hyprland. |
| Resources | [Background-app controls](https://sinty.dev/docs/os/performance/) are described, but no comparable measurements were reviewed. | Low-resource direction, not a demonstrated advantage over Sinty on matching hardware. | No ranking without equivalent measurements. |
| Maintenance | Fast-moving alpha, custom system components and a separate compositor add integration and update risk. | We own Floe-specific development and its unfinished features. | SimplyLuma is early-stage; Omarchy has a more established desktop and an active Mac effort, subject to model support. |

Do not infer that GTK, labwc, an immutable base, or a project's marketing makes it fast on the Air 2. Verify memory, CPU, GPU and responsiveness with identical workloads. Security and app compatibility need their own tests. The Sinty project describes a restrictive host privilege model in its alpha; check the current image's developer access and implications for local maintenance before adopting it.

## Orchard and iPad feasibility

Omarchy A runs on the iPad Air 2 with its compositor on the GPU and its shell and apps in software (a "hybrid" desktop). On 2026-12-07 a test kernel with an ISP_CTL fix and a patched Mesa ran it for 60 minutes with no GPU hang; the stock kernel and Mesa hung within 38–70 s ([J81 Omarchy GPU results](https://github.com/mattonik/ipad-nixos/blob/main/research/2026-12-04-j81-omarchy-gpu-results.md)). Apps draw in software; drawing them on the GPU needs Mesa's A8 backend to compile more shader forms. This is stronger evidence than the earlier custom graphics demo, but it does not demonstrate Singularity, labwc, GTK or a Sinty image on the iPad. Our earlier [iPad hardware results](https://github.com/mattonik/ipad-nixos/blob/main/research/2026-12-04-j81-stage-c10-kms-results.md) record display, touch and GPU test results, and remaining hardware limitations; check current bring-up notes before planning device tests.

A port could reuse the relevant Orchard kernel, device tree, firmware, boot and graphics work, but needs a compatible userspace, compositor renderer and device integration. The stock ARM image must not be assumed to boot through Apple's device-specific boot chain. Audio, power management, memory pressure, touch, rotation and update behavior would need separate verification. Interpret desktop comparisons on the iPad only with the fixed kernel and Mesa, and with each app's renderer recorded.

## Proposed evaluation

1. On a disposable VM or spare machine, identify the exact image, version, architecture and source revision; verify its published integrity information and record hardware and graphics renderer. Do not treat a nightly as a production system.
2. Reproduce the user's workflow: full-screen browser, full-screen Figma, and a workspace with three independently sized communication apps. Test touchpad swipes, overview, focus, moving apps between spaces, restoring layouts after logout and restart, and whether app or document state actually returns. Record what works versus what the documentation promises.
3. Compare the same workflow with Floe, SimplyLuma and Omarchy on equivalent hardware. Measure idle and loaded whole-system memory, CPU, startup, interaction latency and power where feasible; include rendering mode and active applications.
4. If the desktop is compelling, investigate a separate Singularity session on an existing disposable ARM64 Linux environment before attempting an iPad-specific boot or replacing any installation. Check device-specific boot, firmware, modules, graphics and storage independently.
5. Review the exact component licenses and third-party notices before copying code or redistributing it. The [prior research](FLOE_DESKTOP_RESEARCH_2026-11.md) notes GPL-family components; this is not a license determination for every file.

**Current recommendation:** keep Floe's architecture and existing work, complete the Orchard graphics investigation, and treat Singularity as a high-priority hands-on comparator. Decide on adoption only after the actual workspace interaction, app compatibility, stability and device performance have been tested.
