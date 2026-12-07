# Browser candidates for Floe and low-resource hardware

Research date: 2026-12-07. Web and project documentation review only; no candidate was installed, benchmarked, security audited or tested with Figma or the iPad. Browser projects and package support change rapidly; recheck current releases before testing. A Rust user interface or a small binary does not establish a small total memory footprint: the rendering engine, content processes and pages matter.

**Recommendation:** follow the [browser research](BROWSER_RESEARCH_2026-12.md), which measured Helium, Chromium and Firefox in the guest and sets the 1 GB and Figma tests. It finds Omaweb, Tarn and Hermes not a fit for either target: Omaweb on NixOS means building Chromium with its 36 patches, which Hydra wouldn't cache, and Tarn and Hermes are built for x86_64 only. This note keeps them as design references (Spaces, split view) and adds Epiphany as a comparison. A browser Space is distinct from a Floe Group, and integrating them is an untested product idea.

| Candidate | Evidence and possible fit | Gaps |
| --- | --- | --- |
| [Omaweb](https://github.com/villekivela/omaweb) | Wayland-oriented, keyboard-driven browser with Spaces, vertical tabs, and x86_64 and aarch64 packages for Arch only. Uses QtWebEngine (Chromium-derived); exposes commands for tab inspection and focus. | Alpha. No comparative RAM or energy advantage established. ARM64 packages do not establish iPad support, touch quality or Figma compatibility. |
| [Tarn](https://github.com/Quavon-dev/tarn-browser) | Rust-based browser with Spaces and split view; project describes WebKitGTK on Linux. Interesting for a coherent, modern Floe browser design. | Its README makes no performance claims, and its screenshots are of macOS. Built for x86_64 only (see the browser research); verify Linux feature parity, ARM64 build/packaging, sandbox and actual memory and battery consumption. |
| [GNOME Web / Epiphany](https://gitlab.gnome.org/GNOME/epiphany) | WebKitGTK-based browser and useful established minimalist-interface comparison. | A simple interface does not guarantee low whole-process RAM or full compatibility with complex sites. |
| [Hermes](https://github.com/KaykCaputo/hermes-browser) | Rust desktop browser based on the independent [Servo](https://servo.org/) engine; research candidate. | Upstream labels it a technical preview and warns its content processes lack reliable OS sandbox restrictions. Avoid sensitive browsing during evaluation; engine/site compatibility and ARM64 must be verified. |
| Firefox / Chromium | Compatibility and security-update baselines. | Complex web apps and many active tabs may remain demanding, especially on 2 GB devices. |

Figma's [browser guidance](https://help.figma.com/hc/en-us/articles/360039828614-How-do-I-configure-my-browser-for-Figma) lists Chrome, Safari, Edge and Firefox and requires WebGL. A derivative engine or browser wrapper does not establish support, acceleration or acceptable performance on the Air 2. Video calls and screen sharing also need separate portal, microphone and codec testing.

## Proposed comparison

On the same MacBook and Linux environment, record version, architecture, engine, sandbox state, GPU renderer and power settings. Measure total whole-browser proportional memory including helper/content processes, idle CPU, startup time, active and background tabs, tab return latency and power where feasible. Test the same Figma file, ChatGPT, Teams, YouTube and representative research pages; include login, input, video, WebGL and screen sharing. Use isolated test profiles and avoid sensitive accounts on experimental browsers.

With the iPad's fixed kernel and Mesa in the image (see the [J81 Omarchy GPU results](https://github.com/mattonik/ipad-nixos/blob/main/research/2026-12-04-j81-omarchy-gpu-results.md)), repeat an appropriate subset on the Air 2: basic page and input first, then scrolling, touch, WebGL, tab restoration and heavier sites. Check ARM64 builds and package dependencies rather than assuming availability from an x86 release. Record failures and whether rendering is hardware accelerated; do not extrapolate laptop benchmarks to this device.
