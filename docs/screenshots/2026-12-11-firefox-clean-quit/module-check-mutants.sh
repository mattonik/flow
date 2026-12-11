#!/bin/sh
# module-mutants.sh TREE: checks.aarch64-linux.module on TREE as it is, then on two copies of it whose flow-logout
# doesn't close Firefox's windows, or closes them after the apps' scopes stop. Prints each one's result and message.
tree=$1
build() {
    sudo -n nix build "path:$1#checks.aarch64-linux.module" --option ssl-cert-file /etc/floe-test/host-trust.pem \
        --option flake-registry '' --no-link -L 2>&1 | grep -E 'flow-logout does not|Super\+Shift' | sed 's/^flow-module-check> //'
    echo "  exit ${PIPESTATUS[0]:-?}"
}
echo "== as it is"; build "$tree"
for mutant in no-close close-after-scopes; do
    copy=$(mktemp -d) && cp -r "$tree/." "$copy"
    case $mutant in
        no-close) sed -i '/niri msg action close-window --id/d' "$copy/modules/flow.nix" ;;
        # The close line is kept as it is (the check looks for it), moved after the scopes stop.
        close-after-scopes) python3 - "$copy/modules/flow.nix" <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
close = "          niri msg action close-window --id \"''${window%:*}\"\n"
stop = "    systemctl --user stop --no-block 'app-*.scope'\n"
assert close in s and stop in s
s = s.replace(close, "          firefox_ids=\"$firefox_ids ''${window%:*}\"\n")
s = s.replace(stop, stop + "    for id in $firefox_ids; do\n      niri msg action close-window --id \"''${window%:*}\"\n    done\n")
open(p, "w").write(s)
PY
        ;;
    esac
    echo "== $mutant: $(diff <(cat "$tree/modules/flow.nix") "$copy/modules/flow.nix" | grep -c '^[<>]') lines changed"
    build "$copy"
    rm -rf "$copy"
done
