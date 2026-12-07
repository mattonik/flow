#!/usr/bin/env python3
"""Keep packages/helium.nix on an upstream Helium release.

    packages/helium-update.py            move to the latest release
    packages/helium-update.py 0.22.8.1   move to that release
    packages/helium-update.py --check    fail unless both hashes match the pinned release

The hashes come from the SHA-256 digests GitHub publishes for each release asset, so nothing is downloaded. CI runs
--check, which is the only check of the x86_64 hash (CI builds only the aarch64 package). Set GITHUB_TOKEN to avoid
the API's limit of 60 unauthenticated requests an hour.
"""

import base64
import json
import os
import re
import sys
import urllib.request

NIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "helium.nix")
REPO = "imputnet/helium-linux"
ARCHES = ("arm64", "x86_64")


def api(path):
    request = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}")
    request.add_header("Accept", "application/vnd.github+json")
    if os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def release_hashes(release):
    """The SRI hash of each architecture's tarball in a release, from GitHub's asset digests."""
    tag = release["tag_name"]
    digests = {asset["name"]: asset.get("digest") for asset in release["assets"]}
    hashes = {}
    for arch in ARCHES:
        name = f"helium-{tag}-{arch}_linux.tar.xz"
        digest = digests.get(name)
        if not digest or not digest.startswith("sha256:"):
            sys.exit(f"release {tag} has no sha256 digest for {name}")
        hashes[arch] = "sha256-" + base64.b64encode(bytes.fromhex(digest.removeprefix("sha256:"))).decode()
    return hashes


def pinned(text):
    version = re.search(r'^  version = "([^"]+)";$', text, re.M)
    hashes = {arch: re.search(rf'^      {arch} = "(sha256-[^"]+)";$', text, re.M) for arch in ARCHES}
    if not version or not all(hashes.values()):
        sys.exit(f"{NIX}: cannot find the version and both hashes")
    return version.group(1), {arch: m.group(1) for arch, m in hashes.items()}


def main(args):
    text = open(NIX).read()
    version, hashes = pinned(text)
    if args == ["--check"]:
        want = release_hashes(api(f"releases/tags/{version}"))
        bad = [arch for arch in ARCHES if hashes[arch] != want[arch]]
        for arch in bad:
            print(f"{arch}: helium.nix has {hashes[arch]}, release {version} has {want[arch]}")
        if bad:
            return 1
        print(f"Helium {version}: both hashes match the release's digests")
        return 0
    if len(args) > 1 or (args and args[0].startswith("-")):
        sys.exit(__doc__)
    release = api(f"releases/tags/{args[0]}" if args else "releases/latest")
    new_version, new_hashes = release["tag_name"], release_hashes(release)
    text = text.replace(f'  version = "{version}";', f'  version = "{new_version}";', 1)
    for arch in ARCHES:
        text = text.replace(f'      {arch} = "{hashes[arch]}";', f'      {arch} = "{new_hashes[arch]}";', 1)
    open(NIX, "w").write(text)
    print(f"Helium {version} -> {new_version}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
