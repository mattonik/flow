# BlueZ's controller emulator, for tests/niri_bluetooth_smoke.py. `btvirt -l2` makes two virtual controllers (through
# /dev/vhci) that reach each other over an emulated radio, so BlueZ on one of them finds, pairs and connects the other.
# nixpkgs builds BlueZ without its testing tools; this builds the same source with them and keeps btvirt alone.
# Test tooling only: nothing in Flow's module uses it. tests/run_bluetooth_smoke.sh builds it.
{ bluez }:
bluez.overrideAttrs (old: {
  pname = "bluez-btvirt";
  configureFlags = old.configureFlags ++ [ "--enable-testing" ];
  outputs = [ "out" ];
  installPhase = ''
    runHook preInstall
    install -Dm755 emulator/btvirt $out/bin/btvirt
    runHook postInstall
  '';
  postInstall = "";
  doCheck = false;
  doInstallCheck = false;
})
