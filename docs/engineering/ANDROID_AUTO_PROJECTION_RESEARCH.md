# Android Auto projection: future mobile research

Recorded 2026-11-29. **Status: research only, after Floe has mobile support.** This does not change the [Flow Master Specification](../Flow_MASTER_SPEC_v1.1.md) or commit Floe to car support.

## Lead: Sinty Auto

[Sinty Auto at `7b2ecb18`](https://github.com/singularityos-lab/sinty-auto/tree/7b2ecb18f08bba31241bbcc1797867d62d84d62f) describes a phone-side implementation that projects a Sinty session onto a car head unit via USB or wireless. Its README describes a compositor output encoded as H.264, with audio and return input, plus a test head unit. It uses Sinty's labwc projection interface and other Sinty services, so integration with Floe's Niri/Quickshell architecture is not established. These are upstream claims; we have not built, run or independently verified it.

The README states that the phone creates a self-signed identity and that head units requiring a Google-certified phone certificate reject it. A loopback or permissive test head unit therefore does not demonstrate compatibility with a production vehicle. Exact USB gadget, wireless, audio, input and permission requirements must be evaluated on the target hardware. Sinty Auto is GPL-3.0 according to its repository; review exact component and dependency licenses and notices before any reuse or distribution with Floe's MIT-licensed code.

## Future investigation

Once Floe has a working mobile device and touch foundation:

1. Establish the desired scope: Floe device as a projection **sender** to an existing head unit, distinct from a receiver that accepts an Android phone or an operating system installed in the car.
2. Review current protocol, supported USB and wireless modes, pairing/authentication, certificate requirements, licensing and supported head units. Compare Sinty Auto and other maintained implementations before writing a replacement. Do not assume a protocol version or permissive test receiver works with a real car.
3. Map compositor capture/output, touch and physical controls, audio, microphone, navigation and phone integration to Floe's existing services. Keep the car interface simple and appropriate for its context; no full desktop interaction is implied.
4. First use synthetic data and an isolated test receiver. Record software versions, device and head-unit model, connection mode and observable limitations. Separately test a real parked vehicle before making any hardware-compatibility claim. Vehicle safety and applicable requirements must inform any real driving use.

No source was copied and no projection or vehicle test was performed for this note. This remains separate from Floe's immediate desktop and Group priorities.
