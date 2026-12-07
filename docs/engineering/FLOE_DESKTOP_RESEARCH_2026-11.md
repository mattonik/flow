# Floe: research on spatial work, continuity and shared environments

**Research synthesis · 29 November 2026**

**Status:** research input, not a product specification or proof of implementation.

**Scope:** local spatial work, Group layout, cross-device continuity, shared work, desktop design and application compatibility.

**Updated 2026-12-07:** the Group baseline (§2, §3.2 and step 3 of §8) now includes stack heights and direct resizing, §4 the state of Niri's input-capture and remote-desktop work, and §10 the December notes on browsers and an iOS app.

**Architecture:** NixOS, Niri and Quickshell remain the committed platform; Floe's Platform API remains toolkit-independent. The [Flow Master Specification](../Flow_MASTER_SPEC_v1.1.md) is authoritative if this paper differs from it.

## Abstract

Floe's design premise is a swipeable flow of work: each place is a full-display application or a Group of applications arranged for a task. The user's stated workflow calls for both focused individual apps and multiple smaller apps that fill the display without continuous manual window management. This paper synthesizes recent research into COSMIC, Novastart, pzwm, Mango, Sway, Luma, Sinty, PureDarwin, Darling and Kido. It finds strong product parallels in predictable tiling, durable places, cross-device continuation and sharing a task-specific space. It also finds material implementation differences: most alternative window managers are separate compositors, not reusable Niri modules; portable snapshots, file sync, live app streaming and remote input are different problems; and successful command-line compatibility does not establish graphical application compatibility. The strongest near-term direction is to make local Groups predictable, accessible and recoverable before adding networked collaboration. The work below defines hypotheses and evaluation gates rather than claiming untested features as implemented.

## 1. Method and evidence

The synthesis combines the user's stated preferences, Floe's repository and the linked project documentation, source and issue reports reviewed in the accompanying notes between 25 and 29 November 2026. A public source file or vendor statement establishes what the project publishes or claims, not that its software works in Floe. Reported bugs and individual opinions illustrate risks; they are not population-level usability findings. The related projects were not independently installed, benchmarked or tested on physical touch hardware for this paper. Historical Floe test claims refer only to the explicitly documented guest setups and scenarios. Version, licensing and implementation details can change and must be rechecked before adoption.

## 2. Floe baseline

At the reviewed repository revision, [implementation status](../IMPLEMENTATION_STATUS.md) records the following:

- Groups support two to four applications, stack and side-by-side arrangements, member actions, stored proportions and orientation-related reflow, with guest evidence and remaining edge cases. Since 2026-12-06 a stacked Group's apps have heights of their own, and a Group's apps are resized directly with the keys and with a mouse drag, the next app following (*Stack heights* and *Direct resizing* in the implementation status); with Flow's opt-in Niri patch (2026-12-07) the app on the held edge's side follows. Neither stack heights nor direct resizing has touch. A stacked Group is one Niri column, built with Niri's consume and expel actions, and can be tabbed; a side-by-side Group gives each app its own column. No Group mixes the two, so a 2D grid inside one logical Group is not established (see 3.2).
- F-003 pinned recovery, F-007 Desk/Overview, F-012 the specified portals and F-018 shell restart passed their named guest acceptance journeys. Those passes do not cover every hardware, input, display or recovery condition. F-005 Groups and F-017 Platform API remain partial; F-016 real touch and F-021 sync/conflicts remain open.
- [ADR-0012](ADR-0012-semantic-snapshot.md) defines local semantic export, preview and confirmed import. It transports app identities, Group layout intent and pin order rather than session window IDs. It has no network transport, trusted devices, document restoration or conflict resolution. A Group name is user-supplied text and may itself be sensitive.
- Layers provide a path for temporary floating work over a space. Niri remains the compositor; Floe uses and orchestrates its actual windows rather than inventing application surfaces.
- [ADR-0014](ADR-0014-resting-chrome-by-device.md) (accepted 27 November 2026) decides how the shell's chrome rests: nothing of the shell rests over an app. A plain screen shows nothing at rest, and the Island is summoned from the top edge or Super+B. On a notched MacBook in Asahi's full-panel mode, the Island lives in the band beside the camera; that case is simulated only, not verified on a MacBook.

Guest work runs in the UTM ARM64 guest described in the [implementation status](../IMPLEMENTATION_STATUS.md); it was in active use when this paper was written (resting chrome by device, display identity without an EDID and the performance smoke were tested there on 27–28 November 2026, in [#77](https://github.com/mattonik/flow/pull/77), [#78](https://github.com/mattonik/flow/pull/78) and [#80](https://github.com/mattonik/flow/pull/80)). It has no touchscreen, rotation sensor or notched panel (see *What needs bare metal* in the implementation status); Wi-Fi is covered by simulated radios and USB dongles passed through from the Mac.

## 3. Findings: a place for work

### 3.1 Arrange a Group deliberately

[System76 COSMIC](https://system76.com/cosmic) documents automatic tiling, stacks and floating windows. [pzwm](https://github.com/Makstvell/pzwm) describes an infinite canvas with row/column splits, direct boundary resizing, bookmarks and several ways to place a new window. [Mango](https://github.com/mangowm/mango) offers scrolling, monocle, grid and master-stack layouts per tag. [Sway](https://github.com/swaywm/sway) provides nested split and stacked/tabbed arrangements.

These projects suggest useful **behavioral hypotheses** for Floe:

1. On explicitly creating or adding to a Group, offer a sensible arrangement without making unrelated apps move.
2. Preserve a Group's identity, member order, focus and user-chosen proportions as it is revisited or resized.
3. Make resizing legible: a visible boundary may communicate its effect better than an abstract grow/shrink command. Keep keyboard and touch alternatives.
4. Preview the result of adding, moving or stacking an app, and make cancellation or undo easy.
5. Treat dialogs and temporary tools as Layers where appropriate; an exception should not silently turn into another Group member.

These are not instructions to reproduce another desktop's chrome or introduce an assortment of layout modes. COSMIC user reports show that automatic placement and resizing may not match everyone’s expectations; they are examples to investigate, not representative measurements. [COSMIC research](COSMIC_TILING_RESEARCH.md) links the relevant reports and [the project’s compositor implementation](https://github.com/pop-os/cosmic-comp/blob/0681eaf68324d2afd8cac175d1e10a22b7d34cdf/src/shell/layout/tiling/mod.rs).

### 3.2 The 2D layout question

Three or four apps in adjacent narrow columns may be less useful than a grid or a large app beside two smaller ones. The hypothesis should be tested with the user's actual work, real app minimum sizes and portrait as well as landscape. COSMIC, pzwm and Sway implement arrangements inside their own compositor. Their layout trees and IPC cannot simply be attached to Niri. Before promising a grid, establish whether Niri primitives can support its geometry, focus, app lifecycle, one logical Group, reliable recovery and external-window isolation. If not, record the limitation and consider upstream work; do not draw fake windows to simulate a compositor feature.

Niri's geometry answers part of this. Its scrolling layout is a row of columns, and a column holds one or more tiled windows, stacked vertically or tabbed. So two arrangements fit Niri's layout:

- **2×2:** two adjacent columns of two windows each.
- **Primary plus two secondaries:** a wide column beside a column of two windows.

No tiled window can span two columns, so one wide app above two side by side is outside Niri's layout and would need upstream work.

Neither feasible arrangement exists in Floe's Group model today. A Group's layout is stack or side-by-side; `split_of` in `session/spaces.py` reads any mix of the two as an interrupted layout change; recovery (`group_column_matches` in `session/restore.py`) expects a stacked Group in one column; and [ADR-0012](ADR-0012-semantic-snapshot.md) stores proportions only as widths of a side-by-side Group. A split inside a column exists since 2026-12-06: a stacked Group keeps a height per app, set with Niri's `set-window-height`. Each arrangement still needs a new layout value that mixes stack and side-by-side, recovery, and a snapshot format change (snapshots carry no mixed layout and, yet, no stack heights). Only then do the Group questions apply: whether it stays one logical destination with stable focus when a member closes, a column is consumed or expelled, or the display rotates, and whether other windows of the same apps stay outside it.

### 3.3 Navigation and visual language

pzwm's named places, minimap and zoomed-out overview and Novastart's persistent canvases demonstrate the value of knowing where work is. Floe should test recognizable Group names, a clear return path and an overview that preserves spatial meaning. Freeform 2D navigation and infinite zoom remain research ideas, not default requirements: they can add orientation effort, tiny targets and gesture conflicts. [Sinty/Singularity](https://sinty.dev/) is a reference for calm presentation and coherent shared widgets; COSMIC's UI has mixed individual reactions. Visual style must be evaluated with actual users and accessibility, not copied from a competitor.

Floe's own resting chrome is already decided in [ADR-0014](ADR-0014-resting-chrome-by-device.md): content owns a plain screen at rest, and the Island is summoned from the top edge or a shortcut; on a notched MacBook in Asahi's full-panel mode it lives in the band beside the camera, which a fullscreen window still covers. New navigation surfaces, such as Group names, a minimap or a return path, should fit that rule: shown when summoned or for a moment, never resting over an app. Luma's nightly notes apply a similar rule to one status item: Sync shows in its status island only while syncing, paused or needing attention ([nightly 20261125.3](https://simplyluma.com/releases/1.0.0-nightly.20261125.3); Luma's claim, not tested here).

## 4. Findings: continuity across devices

[Luma Glide and Connect Sync](LUMA_GLIDE_SYNC_SOURCE_REVIEW.md) are useful references for an opt-in, cohesive multi-device experience. Their source describes device approval and revocation, encrypted records, conflict copies, and applying app-data snapshots while the app is closed. Glide shares keyboard and mouse using a separate input transport and Luma device trust. Luma's Sync integrates its account, Hub, application identities and desktop services; it is not established as a drop-in self-hosted Floe service. Its documented source tests and security properties have not been independently run or audited for Floe.

For Floe, keep four services conceptually independent:

1. **Files:** use an established provider where it satisfies requirements; conflicts and selection remain visible.
2. **Preferences:** selectively synchronize settings and Group metadata under explicit device trust.
3. **Continue:** carry semantic workspace intent, preview what can open, preserve the destination's existing work, and ask before launching or moving anything.
4. **Glide-like input:** explicitly share keyboard and pointer between trusted devices, with visible status, permission, revocation and emergency return to local control.

A snapshot cannot restore unsaved documents or arbitrary app-internal state. Syncing secrets or Wi-Fi credentials is not implied by semantic workspace transfer. Offline changes, stale versions, conflicts, different screen sizes and missing apps need explicit policies.

**Niri gate:** Luma Glide calls Mutter's input-capture and remote-desktop D-Bus interfaces directly. Niri's [input-capture issue](https://github.com/niri-wm/niri/issues/823) was still open on 2026-12-07, as was a [remote-desktop portal pull request](https://github.com/niri-wm/niri/pull/1966); a [Mutter RemoteDesktop pull request](https://github.com/niri-wm/niri/pull/4228) was closed unmerged on 2026-10-27. Capture and input injection must be tested independently on Floe's pinned versions; file/screen portal tests do not establish either. Compare an existing candidate such as [Deskflow](https://github.com/deskflow/deskflow) and any narrowly scoped injection backend before building a transport. No candidate has yet passed Floe's two-device, touch or security tests. The [Luma source review](LUMA_GLIDE_SYNC_SOURCE_REVIEW.md) records concrete candidates, licenses, effort and proposed tests.

## 5. Findings: shared work as a future layer

[Novastart's shared Canvas](https://novastart.com/team-collaboration/) depicts multiple people working with live app windows and cursors on a persistent shared board. This is a compelling product idea: let a person invite collaborators into a specific Group rather than exposing an entire display. The source reviewed is vendor marketing and a demonstration, not an independent verification of security, app support or simultaneous editing.

A safe Floe exploration must distinguish:

- **Shared structure and presence:** names, order, positions and cursors.
- **Viewing an application:** a live media stream, potentially showing sensitive app content.
- **Controlling an application:** separate, explicit permission to send input.
- **Sharing application data:** file or application-specific collaboration, with its own conflicts and permissions.

A CRDT may reconcile the board's metadata; it does not automatically make arbitrary applications or files support concurrent editing. A streamed view may reveal secrets, notifications and private content. Candidate requirements are view-only by default; per-person and per-app control; a clear indicator and immediate stop; explicit behavior on lock, disconnection and revocation; no sharing of adjacent private spaces; and an honest placeholder for unavailable work. Encryption, device identity and access control need independent design and review.

The lowest-cost next experiment is **local-only**: two test clients manipulating non-sensitive mock cards, with simulated invite, view/control permissions, hide, disconnect/reconnect and stop. Observe whether participants can explain exactly what is shared. This validates interaction only, not networking, real apps or security. Existing capture/portal infrastructure may be a foundation for later experiments, but its current acceptance does not validate multiuser sharing or remote input. See [spatial and shared Canvas research](SPATIAL_AND_SHARED_CANVAS_RESEARCH.md).

## 6. Findings: apps and the system around them

Sinty provides a reference for calm system presentation, a shared GTK widget framework, permission-oriented app isolation and user-facing recovery. Those ideas should be compared to Floe's current tokens, Flatpak/portal integration and NixOS generations before building replacements. Its [ush documentation](https://sinty.dev/docs/ush/) describes a separate runtime; its security properties and NixOS integration were not independently tested. Its compositor and UI toolkit do not replace Floe's committed stack.

For macOS software, three different research paths must not be conflated:

- [Darling](https://github.com/darlinghq/darling) implements a Linux-hosted compatibility environment. Upstream reported initial ARM64 support and CI; this is not evidence that a desired app works in Floe.
- The PureDarwin runtime described in the user's shared [announcement](https://x.com/puredarwin/status/2125795869916016939) was inaccessible for independent inspection when reviewed. Its claimed x86-64 demonstration and planned ARM64/source are not a validated Floe dependency.
- [Kido](https://github.com/kido-sh/kido) documents small Darwin/XNU VMs for some ARM64 command-line tools. Its README says GUI apps and GPU are unsupported and Linux live mounts are not currently provided. Its [security documentation](https://github.com/kido-sh/kido/blob/main/docs/security.md) warns that guest crypto is unaudited. Kido needs usable ARM64 KVM; nested virtualization in Floe's UTM guest was not verified.

These remain optional, long-term research, not the basis of Floe's core desktop. Use named redistributable fixtures and a disposable environment; test a CLI first, then a GUI only when the candidate supports one. A remote session to a real Mac is a distinct fallback. See [macOS compatibility research](MACOS_COMPATIBILITY_RESEARCH_2026-11.md).

## 7. Reuse, licensing and security

Reuse-first means first checking Niri, existing Floe services, Linux portals and maintained upstream projects; it does not mean adopting a project's entire architecture. COSMIC and Mango are separate GPL-family compositors; pzwm is Apache-2.0; Sway is MIT; original Luma source is generally Apache-2.0 with file-level and upstream exceptions; Sinty's shell and Darling use GPL-family licensing; Kido's host and its multi-license guest have separate terms. These are starting points, not a legal determination. Before copying or redistributing any component, inspect its exact revision, file headers, third-party notices and license obligations. Keep Floe's MIT code and provenance clear. Novastart's relevant source and reuse rights were not established.

Compositor features are not automatically transferable through IPC. Likewise, an app compatibility prefix is not automatically a sandbox, encryption claims are not an audit, and a rendered thumbnail is not proof that a real native app can be moved or shared. Apply least-privilege capture and remote input permissions, visibly report state, and preserve user data on failure.

## 8. Proposed investigation sequence

| Order | Question / smallest experiment | Evidence needed to proceed |
|---|---|---|
| 1 | **Local Group journey:** create, resize, navigate away from and return to 2/3/4 real apps; include minimum-size apps and dialogs. | Named app and version, expected/actual geometry, focus, identity, correction count, failure/recovery, pointer and keyboard results. Repeat with real touch when hardware is available. |
| 2 | **2D feasibility:** build a 2×2 (two columns of two) and a primary-plus-two (a wide column beside a column of two) from Niri columns; this needs a new Group layout in Floe, its recovery and an ADR-0012 change (see 3.2). A window spanning two columns is outside Niri's layout and out of scope. | Real independent app surfaces, stable logical Group, no unexpected moves of neighbors, and focus, sizes and recovery that hold when a member closes, a column is consumed or expelled, or the display rotates. If either fails, record the limit rather than fake it. |
| 3 | **Discoverability:** compare explicit Group creation, placement preview and a visible divider against the keys and drag resize Floe has had since 2026-12-06. | Observe task completion, unexpected actions, reversal and legibility on portrait/landscape; use reduced-motion and accessibility paths. |
| 4 | **Continue:** carry ADR-0012 fixture snapshots between two isolated devices through an established provider. | Explicit preview/confirmation, unchanged destination work on refusal, missing-app reporting, offline/conflict behavior, no secrets. This is not live collaboration. |
| 5 | **Glide:** run a known working upstream control setup, then probe Niri capture and injection separately. | Consent, active indicator, emergency release, lock/disconnect/revoke behavior and measurable latency. No claim of touch support without a real-device test. |
| 6 | **Shared Group:** test a local mock with simulated participants and permissions before any network or live-app implementation. | People correctly identify shared content, controller, stop action and offline behavior. A future real version requires a separate security and protocol review. |
| 7 | **Optional compatibility:** build a specifically licensed runtime/fixture in a disposable environment when appropriate hardware is available. | Pinned sources and licenses, host architecture, isolation, reproducible CLI and, separately, supported GUI results. |

## 9. Open decisions

- What arrangement for three apps feels predictable to the user: equal columns, a primary app with two secondary apps, or a choice? What changes on portrait displays?
- Should entering a Group preserve a manual arrangement exactly when the display changes, or offer a reversible adaptation? How are app minimum sizes explained?
- How should a person intentionally add, remove or temporarily float an app using touch, keyboard and pointer without accidental grouping?
- Does “share a Group” mean a shared layout, view-only apps, remotely controlled apps, or collaborative documents in each use case?
- Which privacy expectations govern Group names, device discovery, metadata retention and invitations? What remains local when a device is offline or revoked?

## 10. References and traceability

- [Flow Master Specification](../Flow_MASTER_SPEC_v1.1.md), [implementation status](../IMPLEMENTATION_STATUS.md), [reuse-first reference atlas](REUSE_FIRST_REFERENCE_ATLAS.md), [ADR-0012](ADR-0012-semantic-snapshot.md) and [ADR-0014](ADR-0014-resting-chrome-by-device.md).
- [COSMIC tiling research](COSMIC_TILING_RESEARCH.md) and [spatial/shared Canvas research](SPATIAL_AND_SHARED_CANVAS_RESEARCH.md): COSMIC, Novastart, pzwm, Mango and Sway, source links, reported UX risks and licensing details.
- [Remote apps and shared Canvas](REMOTE_APPS_AND_SHARED_CANVAS_RESEARCH.md): one host serving selected app views to a TV or tablet, possible streaming baselines, permission boundaries and proposed tests.
- [Android Auto projection](ANDROID_AUTO_PROJECTION_RESEARCH.md): Sinty Auto as a lead for projecting a future mobile Floe onto a car head unit; research only, after mobile support.
- [Luma Glide and Sync source review](LUMA_GLIDE_SYNC_SOURCE_REVIEW.md) and [Luma Sync/Wi-Fi notes](LUMA_SYNC_AND_WIFI_NOTES.md): pinned source evidence, candidate implementations and test limits.
- [Browser research](BROWSER_RESEARCH_2026-12.md): a lighter everyday browser and a Figma browser for Floe, with Helium measured in the guest.
- [ExpanseOS and a Floe iOS app](EXPANSEOS_IOS_APP_RESEARCH_2026-12.md): Floe's model as an iPhone or iPad app on an external display, and the App Review and platform facts that decide it.
- [macOS compatibility research](MACOS_COMPATIBILITY_RESEARCH_2026-11.md): PureDarwin and Darling with specific source and build boundaries; [Kido upstream](https://github.com/kido-sh/kido) and its [guest licensing](https://github.com/kido-sh/darwin/blob/main/LICENSING.md).
- [Sinty desktop documentation](https://sinty.dev/docs/getting-started/) and [ush runtime](https://sinty.dev/docs/ush/).

This paper does not alter the product brief, claim a new acceptance pass, or recommend replacing the current architecture. Follow the individual references for precise test evidence and update this synthesis when newer primary evidence changes a conclusion.
