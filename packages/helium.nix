# Helium (https://helium.computer), a browser built on ungoogled-chromium with uBlock Origin built in, from its
# upstream Linux release tarball. It is not in nixpkgs: the init PR (NixOS/nixpkgs#498572) builds it from source, which
# Hydra would not cache. This repacks the prebuilt binary the way nixpkgs' google-chrome does: the executables get
# NixOS's loader and library path, and the bundled Vulkan loader is replaced by nixpkgs'. A candidate Figma browser for
# laptops (docs/engineering/BROWSER_RESEARCH_2026-12.md); the module does not install it.
#
# Nothing but a manual bump brings Chromium's security fixes here, and Helium releases every week or two:
# packages/helium-update.py moves the version and both hashes to a release, and CI checks the hashes against GitHub's
# digests. The release's .asc signature is not checked. Delete this package when nixpkgs packages Helium, or when the
# Figma test ends without Floe choosing it.
{
  lib, stdenvNoCC, fetchurl, makeWrapper, patchelf, bintools,
  alsa-lib, at-spi2-atk, at-spi2-core, atk, cairo, cups, dbus, expat, fontconfig, freetype, gcc-unwrapped, gdk-pixbuf,
  glib, gtk3, gtk4, libdrm, libglvnd, libkrb5, libx11, libxcb, libxcomposite, libxcursor, libxdamage, libxext,
  libxfixes, libxi, libxkbcommon, libxrandr, libxrender, libxscrnsaver, libxshmfence, libxtst, libgbm, nspr, nss,
  pango, pipewire, vulkan-loader, wayland, systemdLibs, libexif, pciutils, libpulseaudio, libva, coreutils,
  xdg-utils, adwaita-icon-theme, gsettings-desktop-schemas, addDriverRunpath,
}:
let
  version = "0.22.7.1";
  arch = { aarch64-linux = "arm64"; x86_64-linux = "x86_64"; }.${stdenvNoCC.hostPlatform.system};
  # The libraries the binaries link or load at run time: nixpkgs' google-chrome list, less what only Chrome's
  # extras need.
  deps = [
    alsa-lib at-spi2-atk at-spi2-core atk cairo coreutils cups dbus expat fontconfig freetype gcc-unwrapped.lib
    gdk-pixbuf glib libdrm libexif libglvnd libkrb5 libx11 libxcb libxcomposite libxcursor libxdamage libxext
    libxfixes libxi libxkbcommon libxrandr libxrender libxscrnsaver libxshmfence libxtst libgbm nspr nss pango
    pciutils pipewire systemdLibs vulkan-loader wayland libpulseaudio libva gtk3 gtk4
  ];
in
stdenvNoCC.mkDerivation {
  pname = "helium";
  inherit version;
  src = fetchurl {
    url = "https://github.com/imputnet/helium-linux/releases/download/${version}/helium-${version}-${arch}_linux.tar.xz";
    hash = {
      arm64 = "sha256-BYxize9KlsRrbX3sJZTOg015yk+Wagxh2Ltyc20msMs=";
      x86_64 = "sha256-eTzO/hwYkCMK3Njaf3styZPrs61gzRdZIc3Fd4IH3M0=";
    }.${arch};
  };
  nativeBuildInputs = [ makeWrapper patchelf ];
  # For XDG_ICON_DIRS and GSETTINGS_SCHEMAS_PATH in the wrapper.
  buildInputs = [ adwaita-icon-theme glib gtk3 gtk4 gsettings-desktop-schemas ];
  dontBuild = true;
  dontConfigure = true;
  # patchelf's setup hook would shrink every rpath in the output to the libraries the ELF file links, dropping the
  # ones Chromium dlopens (EGL, Vulkan, VA-API, PulseAudio). The strip hook doesn't reach share/, so needs no switch.
  dontPatchELF = true;

  installPhase = ''
    runHook preInstall
    dir=$out/share/helium
    mkdir -p $dir $out/bin $out/share/applications $out/share/icons/hicolor/256x256/apps
    cp -a . $dir
    # Upstream's launcher only sets LD_LIBRARY_PATH; the wrapper below does that.
    rm $dir/helium-wrapper
    rm $dir/libvulkan.so.1
    ln -s ${lib.getLib vulkan-loader}/lib/libvulkan.so.1 $dir/libvulkan.so.1

    rpath=${lib.makeLibraryPath deps}:${lib.makeSearchPathOutput "lib" "lib64" deps}
    # The wrapper's LD_LIBRARY_PATH alone is enough for bin/helium (the install check passes without this rpath);
    # the rpath is for the binaries run without the wrapper, such as chromedriver.
    for elf in $dir/helium $dir/helium_crashpad_handler $dir/chromedriver; do
      patchelf --set-interpreter ${bintools.dynamicLinker} --set-rpath "$rpath" $elf
    done

    makeWrapper $dir/helium $out/bin/helium \
      --prefix LD_LIBRARY_PATH : "$dir:$rpath" \
      --prefix PATH : ${lib.makeBinPath deps} \
      --suffix PATH : ${lib.makeBinPath [ xdg-utils ]} \
      --prefix XDG_DATA_DIRS : "$XDG_ICON_DIRS:$GSETTINGS_SCHEMAS_PATH:${addDriverRunpath.driverLink}/share" \
      --set CHROME_WRAPPER helium \
      --set CHROME_VERSION_EXTRA nixos \
      --add-flags "\''${NIXOS_OZONE_WL:+\''${WAYLAND_DISPLAY:+--ozone-platform-hint=auto --enable-features=WaylandWindowDecorations --enable-wayland-ime=true}}"

    substitute $dir/helium.desktop $out/share/applications/helium.desktop \
      --replace-fail "Exec=helium" "Exec=$out/bin/helium"
    mv $dir/product_logo_256.png $out/share/icons/hicolor/256x256/apps/helium.png
    runHook postInstall
  '';

  # The patched binary must load: --version runs no renderer and needs no display, only the libraries it links. The
  # ones it dlopens (EGL, Vulkan, VA-API, PulseAudio, PipeWire) load only when a window opens, which a build can't do;
  # the guest start in docs/screenshots/2026-12-07-helium covers EGL and Vulkan.
  doInstallCheck = true;
  installCheckPhase = ''
    out_v=$(HOME=$TMPDIR $out/bin/helium --version)
    echo "$out_v"
    case $out_v in "Helium ${version} "*) ;; *) echo "helium --version did not say Helium ${version}"; exit 1;; esac
    test -e $out/share/helium/libvulkan.so.1 || { echo "libvulkan.so.1 is a dangling link"; exit 1; }
    # The main entry and its two actions (new window, incognito).
    # grep -c exits 1 on no match, which would end the phase before the message.
    n=$(grep -c "^Exec=$out/bin/helium" $out/share/applications/helium.desktop || true)
    [ "$n" = 3 ] || { echo "$n of 3 Exec lines start Helium from the store"; exit 1; }
  '';

  meta = {
    description = "Privacy-focused Chromium-based browser with uBlock Origin built in (upstream binary)";
    homepage = "https://helium.computer";
    license = lib.licenses.gpl3Only;
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
    platforms = [ "aarch64-linux" "x86_64-linux" ];
    mainProgram = "helium";
  };
}
