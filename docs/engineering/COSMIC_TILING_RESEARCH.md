# COSMIC tiling: lessons for Floe

Research date: 2026-11-29. This is a source/documentation review, not a runtime test or a decision to adopt COSMIC's UI. Floe's direction is a swipeable flow of single apps and Groups; people can fill a display with a focused app or arrange multiple apps together. NixOS, Niri and Quickshell remain committed. The user's working preference is the primary input; COSMIC supplies testable ideas, not a design specification.

## What COSMIC offers

System76 documents [per-workspace tiling, manual arrangement, floating and dragging windows into stacks](https://www.system76.com/support/pop-basics/). Its [keyboard bindings](https://support.system76.com/support/pop-cosmic-keyboard-shortcuts) include tiling, floating, resizing and selecting a parent in the tiling tree. COSMIC's [tiling source at `0681eaf`](https://github.com/pop-os/cosmic-comp/blob/0681eaf68324d2afd8cac175d1e10a22b7d34cdf/src/shell/layout/tiling/mod.rs) implements layout data, split orientations, stacks and drop targets inside its own compositor. This is architectural evidence, not a demonstrated reusable Niri plugin or proof of behavior in a particular release.

**Floe today:** [F-005 and Group milestones](../IMPLEMENTATION_STATUS.md) describe Groups of two to four apps, a stack or side-by-side columns, member reordering and relative width controls, orientation-driven layout, size-constraint reporting and several guest checks. A side-by-side Group that cannot fit on a destination can be stacked. F-005 remains partial; physical touch, several recovery journeys and other documented cases remain open. Floe's side-by-side Groups map to Niri columns; the current Group model is not a general two-dimensional tiling tree. A stack is not the same thing as multiple apps simultaneously visible in a grid.

## Assess the mechanics, not the look

| Candidate | Why it might help | Risk / decision for Floe | Proposed validation |
|---|---|---|---|
| Simple auto-arrangement when deliberately forming a Group | Start with two to four real apps arranged without overlap. | Worth investigating as a Group behavior, scoped to the apps the user chose. Don't assume a whole-workspace auto-tiling switch fits the flow. | On a disposable session create two-, three- and four-app Groups; record placement, focus and effort; compare with current stack and side-by-side. |
| Direct manipulation of a boundary | A visible divider can explain what changes when two neighboring apps resize. | Promising for touch and pointer; preserve keyboard alternatives and ratios. Existing +/- width actions already exist; direct manipulation has not been established by this review. | Prototype a touch-sized divider; test two fingers/pointer/keyboard, cancellation, minimum sizes and restoring prior proportions. |
| Preview before moving or stacking | A clear drop target can make arrangement discoverable. | Test the idea without adopting COSMIC's graphics or duplicating an app's controls. It must not consume a swipe meant for navigation. | Compare an explicit Group action with a drag preview; measure accidental Group creation and undo success. |
| A temporary floating app / Layer | A small transient app can help without disturbing the Group. | Floe already has Layers; make their open/close and join behavior clear rather than adding another window mode. | Open and dismiss a calculator or dialog over a Group and check focus and Group positions by mouse, keyboard and touch. |
| More than one row of apps | Three or four apps may fit more usefully in a 2D arrangement than four narrow columns. | **Open design and compositor question**, not a supported Floe layout. Determine whether Niri's column/stack primitives can preserve one logical Group, order, independent resizing and navigation before promising a grid. | Test a 2×2 arrangement with real apps in a disposable Niri session, including 3→4→3 apps and portrait. If it cannot preserve Group semantics, document the limitation rather than simulating a surface. |

## Why restraint matters

Experiences of tiling are not uniform. A COSMIC user [asked for a different auto-placement pattern](https://www.reddit.com/r/pop_os/comments/1xrkgrm/concerns_about_cosmics_tiling_behavior/); another [reported confusion with resize shortcuts](https://github.com/pop-os/cosmic-epoch/issues/1166). These are individual reports, not representative measurements and not proof the same issue remains in every version. They suggest questions to test: does the placement match the person's intent, and can they predict which boundary will move?

Correctness is equally important: reported COSMIC issues include [unexpected effects of treating floating windows as tiled](https://github.com/pop-os/cosmic-comp/issues/3029) and a [tiling-tree crash on window removal](https://github.com/pop-os/cosmic-comp/issues/2339). These are issue reports for the stated versions, not independent confirmation or a judgement on current stability. For Floe, make tests cover app minimum sizes, dialogs, app exits, focused member, interrupted reflows and recovery; keep unrelated windows and pins intact. Reduced motion and stable positioning need observation, not a presumption that animation alone feels good.

## Reuse and licensing

COSMIC's `cosmic-comp` is a separate compositor; importing its internal tiling tree is not a drop-in extension to Niri. Its repository is [GPL-3.0](https://github.com/pop-os/cosmic-comp/blob/0681eaf68324d2afd8cac175d1e10a22b7d34cdf/LICENSE). Review exact files, third-party notices and distribution obligations before copying code into MIT-licensed Floe. No COSMIC code was copied. Reuse first means checking Niri's real actions and existing Floe Group/recovery helpers before adding a new layout engine.

## Next experiment

Write down expected behavior with the user for 2, 3 and 4 apps: desired arrangement, how a new app joins, focus, resize, removal and return to the same Group. Then run the same scenarios in COSMIC and current Floe with named versions and real apps, including portrait, an app with a minimum width and an intentionally floating dialog. Capture before/after screenshots, count corrections and time to recover a preferred layout; include pointer, keyboard and real touch where available. Compare calmness and predictability by observation rather than declaring a preferred visual style in advance. The Flow UTM VM was archived; test availability and current environment must be confirmed before claiming results. No COSMIC UI, Floe VM, performance or physical-touch test was performed for this review.
