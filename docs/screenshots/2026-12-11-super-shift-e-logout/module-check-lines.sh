#!/bin/sh
# The module check's Super+Shift+E lines (flake.nix), run on a built system's Niri configuration.
for sys in "$@"; do
  niriConfig=$sys/etc/niri/config.kdl
  if ask=$(grep -E '^\s*Super\+Shift\+E .*\{ spawn "/nix/store/[^"]*-flow-logout-ask"; \}$' $niriConfig | grep -o '/nix/store/[^"]*') \
    && grep -q 'call desk logout' "$ask" \
    && grep -q '^\[ "$asked" = asked \] || exec /nix/store/[^ ]*/bin/niri msg action quit$' "$ask"; then
    echo "$sys: passes"
  else
    echo "$sys: Super+Shift+E does not ask in Search's Log out"
  fi
done
