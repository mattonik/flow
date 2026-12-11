#!/usr/bin/env bash
# module-check-mutants.sh TREE: checks.aarch64-linux.module on TREE as it is, then on copies of it with one of
# flow-power's or flow-close-browsers' steps gone or moved. Prints each one's result and message. Run in the guest.
tree=$1
build() {
    sudo -n nix build "path:$1#checks.aarch64-linux.module" --option ssl-cert-file /etc/floe-test/host-trust.pem \
        --option flake-registry '' --no-link -L 2>&1 | grep -E 'flow-(logout|power|close-browsers) ' | sed 's/^flow-module-check> //'
    echo "  exit ${PIPESTATUS[0]:-?}"
}
echo "== as it is"; build "$tree"
for mutant in power-no-close power-close-after power-no-shell power-no-guard power-guard-after power-guard-mapping \
        power-guard-constant power-no-slice close-wait-unbroken logout-no-close; do
    copy=$(mktemp -d) && cp -r "$tree/." "$copy"
    python3 - "$copy/modules/flow.nix" "$mutant" <<'PY'
import sys
path, mutant = sys.argv[1:]
s = open(path).read()
power = s[s.index('  powerNow = pkgs.writeShellScript "flow-power-now"'):s.index('  flowPower = ')]
wrapper = s[s.index('  flowPower = '):s.index("  # Super+Shift+E (session/niri.kdl)")]
closer = s[s.index('  closeBrowsers = '):s.index("  # Log out (ADR-0022)")]
logout = s[s.index('  logoutNow = '):s.index('  flowLogout = ')]
close, shell = "    ${closeBrowsers}\n", "    ${pkgs.systemd}/bin/systemctl --user stop flow-shell\n"
stop = '    ${pkgs.systemd}/bin/systemctl "$1" || exec ${pkgs.systemd}/bin/systemctl --user start flow-shell\n'
guard = "    [ \"$answer\" = 's \"yes\"' ] || exec ${pkgs.systemd}/bin/systemctl \"$1\"\n"
if mutant == "power-no-close":
    new, old = power.replace(close, ""), power
elif mutant == "power-close-after":  # kept as it is, after systemctl
    new, old = power.replace(close, "").replace(stop, stop + close), power
elif mutant == "power-no-shell":
    new, old = power.replace(shell, ""), power
elif mutant == "power-no-guard":
    new, old = wrapper.replace(guard, ""), wrapper
elif mutant == "power-guard-after":  # kept as it is, after the exec, where it never runs
    new, old = wrapper.replace(guard, "").replace("${powerNow} \"$1\"\n", "${powerNow} \"$1\"\n" + guard), wrapper
elif mutant == "power-guard-mapping":
    new, old = wrapper.replace("reboot) can=CanReboot", "reboot) can=CanPowerOff"), wrapper
elif mutant == "power-guard-constant":
    new, old = wrapper.replace("answer=$(${pkgs.systemd}/bin/busctl call", "answer='s \"yes\"' #"), wrapper
elif mutant == "power-no-slice":
    new, old = wrapper.replace(" --slice=session.slice", ""), wrapper
elif mutant == "close-wait-unbroken":  # the loop's exit deleted: always the full 10 s, a grep target, not the wait
    new, old = closer.replace('      [ -n "$running" ] || break\n', ""), closer
elif mutant == "logout-no-close":
    new, old = logout.replace("    ${closeBrowsers}\n", ""), logout
assert new != old, mutant
open(path, "w").write(s.replace(old, new))
PY
    echo "== $mutant: $(diff "$tree/modules/flow.nix" "$copy/modules/flow.nix" | grep -c '^[<>]') lines changed"
    build "$copy"
    rm -rf "$copy"
done
