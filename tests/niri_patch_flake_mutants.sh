#!/bin/sh
# Flow's Niri patch (patches/niri-resize-edges.patch) must reach the Niri the test system installs (it turns on
# services.flow.niriResizeEdges.enable, off by default), and Niri's own test of it
# must fail when the patch reports no edges for tiled windows: each mutant is a copy of the tree with one text undone,
# and the flake's module check must fail to build. A system that leaves the option unset must get nixpkgs' Niri: the
# DisplayLink check (test-displaylink leaves it unset) must fail when the option is on by default or ungated. Run in the
# test guest (Nix, aarch64):
#   [SKIP="NAME..."] sh tests/niri_patch_flake_mutants.sh TREE WORK [NIX_ARGS...]
# TREE is the repository (copied again for each mutant, never changed), WORK a scratch folder (deleted at the end).
# The last mutant compiles Niri again (about 6 minutes in the guest).
set -u
TREE=${1:?TREE}; WORK=${2:?WORK}; shift 2
NIX_ARGS="$*"
missed=0
echo "flake module check, Flow's Niri patch, each undone in a copy of $TREE; $(date -u +%FT%TZ)"
try() {
  name=$1; file=$2; old=$3; new=$4; why=$5; check=${6:-module}
  case " ${SKIP:-} " in *" $name "*) echo "skip $name (SKIP)"; return;; esac
  rm -rf "$WORK"; cp -r "$TREE" "$WORK"
  python3 - "$WORK/$file" "$old" "$new" <<PY || { echo "BROKEN $name: no single match"; missed=$((missed + 1)); return; }
import sys; p, old, new = sys.argv[1:]; s = open(p).read()
assert s.count(old) == 1, s.count(old)
open(p, "w").write(s.replace(old, new))
PY
  out=$(cd /tmp && sudo -n nix build --no-link -L $NIX_ARGS "path:$WORK#checks.aarch64-linux.$check" 2>&1); rc=$?
  seen=$(echo "$out" | grep -m1 -F "$why" | sed "s/^ *//" | cut -c1-160)
  if [ $rc -ne 0 ] && [ -n "$seen" ]; then echo "ok   $name: the check fails: $seen"
  elif [ $rc -ne 0 ]; then echo "?    $name: the check fails, but not on: $why"; missed=$((missed + 1))
  else echo "MISS $name: the check still builds"; missed=$((missed + 1)); fi
}
try patch-dropped modules/flow.nix \
  '    programs.niri.package = lib.mkIf cfg.niriResizeEdges.enable (lib.mkDefault (if pkgs.niri.version == "26.04" then pkgs.niri.overrideAttrs (old: { patches = (old.patches or [ ]) ++ [ ../patches/niri-resize-edges.patch ]; }) else pkgs.niri));
' '' "Niri lacks Flow's patch"
# The patch is opt-in: the test system turns it on, and without that the check must fail too.
try enable-dropped flake.nix ' { services.flow.niriResizeEdges.enable = true; } ];' ' ];' "Niri lacks Flow's patch"
# Off by default, and off means nixpkgs' Niri: on by default, or the line no longer gated, fails the DisplayLink check.
try default-on modules/flow.nix '  options.services.flow.niriResizeEdges.enable = lib.mkOption {
    type = lib.types.bool;
    default = false;' '  options.services.flow.niriResizeEdges.enable = lib.mkOption {
    type = lib.types.bool;
    default = true;' "programs.niri.package.drvPath" displaylink
try gate-dropped modules/flow.nix 'programs.niri.package = lib.mkIf cfg.niriResizeEdges.enable (lib.mkDefault' \
  'programs.niri.package = lib.mkIf true (lib.mkDefault' "programs.niri.package.drvPath" displaylink
# Flow's pin is Niri 26.04: a gate that names another version leaves it unpatched, and the check says so.
try version-gate-misses modules/flow.nix 'if pkgs.niri.version == "26.04" then' 'if pkgs.niri.version == "26.05" then' "Niri lacks Flow's patch"
try tiled-edges-none patches/niri-resize-edges.patch \
  '+                            .map(|resize| resize.data.edges.into()),' \
  '+                            .and(None::<niri_ipc::ResizeEdges>),' \
  "interactive_resize_edges_in_ipc_layout ... FAILED"
rm -rf "$WORK"
echo "$missed missed or broken"
[ "$missed" -eq 0 ]
