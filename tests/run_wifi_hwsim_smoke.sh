#!/bin/sh
# Runs tests/niri_wifi_hwsim_smoke.py against this checkout's shell and this checkout's flow-wifi-settings,
# inside a Niri session where Flow is installed (its flow-appmenu wrapper names a Python with pyatspi and
# PyGObject). Needs iw, hostapd, flow-pointer, wtype and passwordless sudo; stop the installed shell first
# (systemctl --user stop flow-shell). The wrapper comes from the module check CI builds
# (checks.aarch64-linux.module), built offline: on an installed Flow every input is in the store already, and
# the test guest reaches the binary cache only with sudo and an ssl-cert-file option. FLOW_WIFI_SETTINGS and
# FLOW_CONNECTION_EDITOR may name already built store paths of both wrappers instead.
set -eu
checkout=$(cd "$(dirname "$0")/.." && pwd)
appmenu=$(command -v flow-appmenu) || { echo "flow-appmenu not found: install Flow" >&2; exit 1; }
for tool in niri quickshell nmcli iw hostapd flow-pointer wtype grim ping dbus-run-session sudo; do
    command -v "$tool" >/dev/null || { echo "$tool not found" >&2; exit 1; }
done
eval "$(grep '^export GI_TYPELIB_PATH' "$appmenu")"
python=$(sed -n 's/^exec \([^ ]*python3\) .*/\1/p' "$appmenu")
[ -n "${GI_TYPELIB_PATH:-}" ] && [ -n "$python" ] \
    || { echo "$appmenu names no Python and GI_TYPELIB_PATH: its shape has changed" >&2; exit 1; }
if [ -z "${FLOW_WIFI_SETTINGS:-}" ]; then
    check=$(nix build --offline --no-link --print-out-paths "path:$checkout#checks.aarch64-linux.module") \
        || { echo "Could not build this checkout's module check; build it and set FLOW_WIFI_SETTINGS" >&2; exit 1; }
    FLOW_WIFI_SETTINGS=$(grep -e '-flow-wifi-settings$' "$check/wrappers") \
        || { echo "$check/wrappers lists no flow-wifi-settings" >&2; exit 1; }
    FLOW_CONNECTION_EDITOR=$(grep -e '-flow-connection-editor$' "$check/wrappers") \
        || { echo "$check/wrappers lists no flow-connection-editor" >&2; exit 1; }
fi
[ -x "$FLOW_WIFI_SETTINGS/bin/flow-wifi-settings" ] || { echo "$FLOW_WIFI_SETTINGS has no bin/flow-wifi-settings" >&2; exit 1; }
[ -x "${FLOW_CONNECTION_EDITOR:?set it with FLOW_WIFI_SETTINGS}/bin/flow-connection-editor" ] \
    || { echo "$FLOW_CONNECTION_EDITOR has no bin/flow-connection-editor" >&2; exit 1; }
# The access point's DHCP server, from the checkout's nixpkgs (in the store already: NetworkManager uses it for
# shared connections). FLOW_DNSMASQ may name a dnsmasq store path instead.
if [ -z "${FLOW_DNSMASQ:-}" ]; then
    FLOW_DNSMASQ=$(nix build --offline --no-link --print-out-paths --inputs-from "path:$checkout" nixpkgs#dnsmasq) \
        || { echo "Could not build dnsmasq offline; set FLOW_DNSMASQ" >&2; exit 1; }
fi
export PATH="$FLOW_WIFI_SETTINGS/bin:$FLOW_CONNECTION_EDITOR/bin:$FLOW_DNSMASQ/bin:$PATH" GI_TYPELIB_PATH
# The installed shell launches apps in systemd scopes (FLOW_APP_SCOPES); the development shell, on its own runtime
# directory, cannot reach the user manager that way, so it launches them directly.
dbus-run-session -- env -u FLOW_APP_SCOPES FLOW_SHELL="${FLOW_SHELL:-$checkout/session/shell.qml}" \
    "$python" "$checkout/tests/niri_wifi_hwsim_smoke.py"
