# Niri patch: the edges an interactive resize moves (2026-12-07)

Flow carries one patch to Niri 26.04, `patches/niri-resize-edges.patch`. It adds `interactive_resize_edges` to the
`WindowLayout` that Niri's IPC reports for each window: which edges an interactive resize holds, from when the drag
begins until it ends, and nothing otherwise. Flow needs it so that a drag of a Group app's left or top edge moves the
app on that side (`docs/IMPLEMENTATION_STATUS.md`, *Direct resizing*). It is opt-in: with
`services.flow.niriResizeEdges.enable` (off by default) the module installs it through `programs.niri.package` with
`lib.mkDefault` (`modules/flow.nix`); off, Niri is nixpkgs' own, the same derivation as without Flow's change, and
Flow falls back to the next app, as before. The flake's test system turns it on. Dropping it is that line, the option
and its warnings; in `flake.nix` the test system's setting, the module check's test for the field and the DisplayLink
check's Niri assert; `tests/niri_patch_flake_mutants.sh`; and the CI module job's comment and timeout. Nothing has been sent upstream: the draft issue and pull request below are for the user to
approve.

## Why this change, and not another

Measured in the guest on Niri 26.04 (three Foot windows, 1280×800):

- A Super+right-button drag from the middle app's left third and one from its right third send the same
  `WindowLayoutsChanged` stream, event for event. A plain left-button drag on Foot's client-side border does too.
- In a stack, a drag of the middle app's top edge and of its bottom edge also give identical sizes. Niri shares the
  height the app takes among all the other windows in the column by their weights, whichever edge was held
  (`interactive_resize_update` in `src/layout/scrolling.rs` calls `set_window_height` the same way for both).
- `tile_pos_in_workspace_view` is `None` for tiled windows, and no IPC request reports the view's offset.

Candidates, smallest first:

1. **Back-port upstream's tile positions.** Niri's main fills `tile_pos_in_workspace_view` for tiled windows since
   [niri-wm/niri#4711](https://github.com/niri-wm/niri/pull/4711) (merged 2026-11-06, commits b6fc9d9, c858d6a and
   e7a9281, after 26.04). It is already accepted, and side by side it would tell the edges apart: on a left-edge
   drag Niri moves the view so the dragged app's right edge stays on screen, so the app's left edge moves.
   **It cannot tell a stack's top edge from its bottom edge**: Niri lays out the column the same way for both, so
   every tile's position is the same. It also says nothing about when a drag ends. Not enough on its own.
2. **Report the edges themselves** (this patch). One optional field, filled from the layout's own
   `InteractiveResize` state (the scrolling and the floating layout each keep one), and printed by
   `niri msg windows`. It is set exactly while Niri's resize grab runs, so a client also learns when a drag begins
   and ends from the layouts it already reads: in `WindowLayoutsChanged`, or in `WindowOpenedOrChanged` when the
   window's title, workspace or floating state changed in the same refresh (`src/ipc/server.rs` sends the whole
   window then). 57 lines and a layout test. No upstream issue
   or pull request asks for it: searched 2026-12-07 for "interactive resize", "resize edge", "resizing" and
   "WindowLayoutsChanged".
3. **Interactive-resize begin and end events** (`WindowResizeStarted`/`Ended`). New event variants are more surface
   than a field, and they broke clients before: an unknown variant made Waybar fail
   ([niri-wm/niri#3935](https://github.com/niri-wm/niri/issues/3935),
   [niri-wm/niri#4044](https://github.com/niri-wm/niri/issues/4044)). A field with `#[serde(default)]` follows how
   upstream added optional fields in 964275e ("Add serde defaults to optional IPC fields").

Option 2 is the smallest change that answers both layouts, and its begin and end also replace the input-idle wait
on a patched Niri. The field reads the layout's resize state, not the window's: a window keeps its own until the
client commits after the drag, which Firefox and Chromium can put off for a while (the comment in
`ScrollingSpace::update_window`), so the end would come late.

## How Flow uses it

- The controller (`session/flow_controller.py`) follows drags from the field, in every event that carries a
  layout (`WindowLayoutsChanged`, `WindowOpenedOrChanged`, `WindowsChanged`): a window is being dragged while its
  layout has edges. A size a Group app commits while its drag goes on, or within 0.3 s after it ended (the app's
  last commits), is the drag's; the controller passes that drag's edges to `flow-spaces settle-resize` as
  `"edges"`. A drag that changed no size (a click without a move) lends its edges to nothing. On a Niri that sends the field, nothing is settled while a drag goes on,
  and the shell's input-idle is not waited for: the settle comes 0.3 s after the drag ended and sizes were still.
  A Niri that sends no such field (as released) is waited on through the input, as before; the controller asks
  again after its event stream reconnects, since another build may answer.
- `settle_resize` (`session/spaces.py`) takes the app with edges as the dragged one, and the app on the held edge's
  side as the one that gives or takes: the previous app for a left or top edge, the next for a right or bottom edge.
  An outer edge (the first app's left or top, the last app's right or bottom) has no app on its side, and the next
  app gives, as without edges. Edges across the layout (a top edge side by side) are not the drag's.

## Building it

The module applies the patch only to Niri 26.04. A machine whose nixpkgs has another Niri gets it unpatched rather
than a failed build, and Flow falls back to the next app; the flake's module check, which builds Flow's own pin,
fails then (it looks for the field in the binary), so a nixpkgs update shows the patch needs rebasing or dropping.

**Every machine that turns the option on compiles Niri**, as no binary cache has the patched package: on each
nixpkgs update that changes Niri or anything it builds from (rustc, mesa, libinput). Niri is Rust; the guest (4 cores, 7 GB) built the patched package in 454 s, including Niri's own tests (194 passed,
among them the new `interactive_resize_edges_in_ipc_layout`) and the download of the Rust toolchain. The cargo
dependencies come from the cache, as `Cargo.lock` is unchanged. The build used about 6 GB of the guest's disk while it
ran, and the host had 15 GB free. On a device with 1 GB of memory (docs/performance.md) nobody has tried it: it may
not finish, even with swap. The CI job that builds the module check now builds Niri as well, uncached, on each run,
as the test system turns the option on. The user chose (2026-12-07) to make the patch opt-in, off by default, over
on by default or a binary cache published from CI; a cache would let it be on by default later.

A switch to a build with the option on reaches the running Niri only once the session starts again (log out and in):
until then the installed `niri msg` is patched but the compositor is not, and the CLI fills the field in (`null`)
for a Niri that never sent it. The controller reads Niri's socket, so it sees the compositor's own answer and keeps
to the next app until then. In the test guest, starting the session again means `niri msg action quit` and then a
display-manager restart: a display-manager restart alone leaves the old Niri running without a logind session, and
it gets no more input from devices.

When nixpkgs moves to a Niri that the patch no longer applies to, the build fails at the patch phase: rebase it (the
hunk for upstream main is below), or drop it once upstream has the field.

## Draft upstream issue

> **IPC: report which edges an interactive resize moves**
>
> I'm writing a shell that keeps a group of tiled windows filling the screen: when one is resized, a neighbour
> gives or takes the difference. With the IPC as it is I can't tell which neighbour, because a resize by a window's
> left edge and one by its right edge send identical `WindowLayoutsChanged` events, and so do a top-edge and a
> bottom-edge resize in a column (niri shares the height among the other tiles by weight either way).
> `tile_pos_in_workspace_view` (#4711) helps side by side, since the view moves on a left-edge resize, but in a
> column the tiles end up at the same positions whichever edge was dragged.
>
> Would you take an optional `interactive_resize_edges` field in `WindowLayout`, set while an interactive resize
> of that window is ongoing? It would also let clients know when the resize ends, which today they have to guess
> from input idle.

## Draft upstream pull request

> **ipc: report the edges an interactive resize moves**
>
> Adds `WindowLayout::interactive_resize_edges: Option<ResizeEdges>`, set from when an interactive resize of the
> window begins (mod+drag, touch, or a client's `xdg_toplevel.resize`) until it ends, from the scrolling and
> floating layouts' own interactive resize state. Its start and end reach clients as any layout change does
> (`WindowLayoutsChanged`, or `WindowOpenedOrChanged` when more of the window changed). `niri msg windows`
> prints it.
>
> Motivation in #<issue>. Tested with a layout test (begin, update, end, for a tiled and a floating window) and
> on a VM: a left-edge and a right-edge mod+drag now differ, and the field clears when the button is released.

The patch carried for 26.04 applies to upstream main (cdd93aa) except for one hunk in `src/layout/scrolling.rs`,
whose `tiles_with_ipc_layouts` main has rewritten for #4711. Rebased, that hunk is:

```diff
         let view_pos = self.column_x(self.active_column_idx) + self.view_offset.stationary();
+        let resize = self.interactive_resize.as_ref();
 
         self.columns
@@
                             tile_pos_in_workspace_view: Some(pos.into()),
+                            interactive_resize_edges: resize
+                                .filter(|resize| tile.window().id() == &resize.window)
+                                .map(|resize| resize.data.edges.into()),
                             ..tile.ipc_layout_template()
```

The rebased patch has not been built against main.
