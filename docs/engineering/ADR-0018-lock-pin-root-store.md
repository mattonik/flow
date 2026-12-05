# ADR-0018: A root-owned store for the lock screen's PIN

**Status:** Proposed, 5 December 2026. Amends [ADR-0017](ADR-0017-lock-pin.md), whose *Consequences* left this open: the PIN's
hash and its count of wrong tries were files the user owns, so anyone who found the session unlocked could set a PIN or clear the
count from a terminal, with no password, and use that PIN on every later lock.

## Context

ADR-0017 keeps `lock-pin` (the scrypt hash) and `lock-pin-failures` (the count) in `~/.local/state/flow`, mode 600, owned by
the user. Three things follow:

1. `echo 1234 | flow-lock-pin set`, `flow-lock-pin reset`, or writing the files by hand, needs no password. One minute at an
   unlocked session leaves a PIN that the lock accepts until the user notices.
2. Any process of the user can read the hash and guess it offline: a 4-digit PIN in about 8 minutes on one core.
3. Any process of the user can reset the count, so the limit of 5 tries holds only against the keyboard.

The lock runs as the user, and Quickshell's `PamContext` runs `pam_authenticate` in a child of the lock, as the user (ADR-0015).
Whatever the PIN's PAM service runs, it runs as the user. So the hash can be out of the user's reach only if something running as
root holds it and answers the check. ADR-0017 named the two ways: a setuid helper, or a system service.

What this has to defend, unchanged from ADR-0015 and ADR-0017: the session against **people at the keyboard** who don't know the
password. Not code already running as the user.

## Options

Both options keep the same user-side shape: `flow-lock-pin` (Settings, the lock, the terminal) and `flow-lock-pin-check` (PAM)
stay user programs, and the root side holds the hash and the count, and checks the password itself before any change. The root
side would be the same Python in both (`hashlib.scrypt`, the flock'd count, and `pam_authenticate` through libpam for the
password). They differ in how a user process reaches it.

| | Setuid helper (`security.wrappers`) | System service (socket, one process per connection) |
|---|---|---|
| What a user controls in the root process | argv, all of the environment, cwd, umask, every rlimit, open fds, signal dispositions, and the process itself: its real uid is the user's, so the user may stop or kill it mid-write | ≤ 4 KiB of one JSON request on a socket. The caller's uid comes from the kernel (`SO_PEERCRED`). Environment, limits and cwd come from the unit |
| Root code started per request | NixOS's C wrapper, then CPython. CPython reads `PYTHON*` variables unless run with `-I`, bash drops a setuid euid without `-p`, and the kernel ignores setuid on scripts, so Flow's usual `writeShellScript` launcher can't be used, and nothing else in Flow is written that way | CPython with `-S -P`, started by systemd in a clean environment, as Flow's other helpers are |
| Sandbox | none: it inherits the caller's | `ProtectSystem=strict`, `ProtectHome`, `PrivateNetwork`, `PrivateDevices`, `NoNewPrivileges`, no capabilities, `AF_UNIX` only, writable only its `StateDirectory` (0700) |
| How many run at once | as many as the user starts | `MaxConnections=8`. Each request has 5 s to arrive, and each process at most 30 s (`RuntimeMaxSec`) |
| scrypt runs (32 MiB each) at once, per user | 1 (under the count's lock), but waiting processes pile up | 1 (the same lock), and at most 8 processes in all |
| The PIN's PAM path | pam_exec → `flow-lock-pin-check` → the wrapper | pam_exec → `flow-lock-pin-check` → the socket |
| A rollback while locked | the wrapper is gone: the check fails, the lock asks for the password | the socket is gone: the same |
| Moving parts in the module | one wrapper | a socket unit and a template service |
| Cost per check | one Python start | two (the user's client and the root process), about 40 ms more |

A third way, polkit, was set aside: it needs an authentication agent in the session, and Settings would show polkit's own
password dialog instead of its own step.

## Decision

**A system service.** The setuid helper would run Python as root with an environment and limits chosen by the person it must
defend against, and Flow has no setuid code to follow. The service's only input is one short request on a socket, and its
caller's identity comes from the kernel.

### The root side

`flow-lock-pin.socket` listens on `/run/flow-lock-pin.sock` (mode 666: any local user may ask about themselves, and only about
themselves) with `Accept=yes`, so each connection starts one `flow-lock-pin@.service`, which runs
`python3 -S -P -m lock_pin_store` with the connection as its standard input and output. It reads one JSON line, answers one JSON
line, and exits. The caller is the uid from `SO_PEERCRED`, never a field of the request.

The store is `/var/lib/flow-lock-pin` (`StateDirectory`, mode 700, root): `<uid>` holds the hash line of ADR-0017 (scrypt, the same
costs and bounds), and `<uid>.failures` the count. The count keeps ADR-0017's rules: each try counted before it is checked, under
an exclusive flock held for the whole check, 5 wrong in a row and every PIN is refused, an unreadable count is the limit.

| Request | Needs the password | Does |
|---|---|---|
| `status` | no | set, failures, limit, locked out |
| `check` + PIN | no (the PIN is the secret) | counts the try, then compares |
| `set` + password + PIN | yes | a new hash, the count to 0 |
| `clear` + password | yes | removes the hash and the count |
| `reset` + password | yes, when the count is above 0 | the count to 0. With the count already 0 it changes nothing, so it answers yes without checking the password |

The password is checked by `pam_authenticate` and `pam_acct_mgmt` through libpam (ctypes), as root, with a PAM service of its own,
`flow-lock-pin-password` (`pam_unix`, and pam_faildelay's second on a refusal). As root, pam_unix reads `/etc/shadow` itself.

### The user side

`flow-lock-pin` keeps its commands, and sends them to the socket. `set`, `clear` and `reset` read the password from standard
input (a line before the PIN), never from their arguments. In a terminal they ask for it. `check` (for pam_exec) still refuses a
`PAM_USER` that isn't the user running it, and forwards the PIN. The PAM service `flow-lock-pin` is unchanged.

- **The lock**, after a password unlock with a PIN set, sends that password to `flow-lock-pin reset` on its standard input, and
  unlocks when it answers (2 s at most).
- **Settings** keeps its password step (checked through `flow-lock`, for an answer at once), and holds the password until the PIN is
  confirmed. Then it sends both to `flow-lock-pin set`. **Remove PIN** asks for the password first too.

### Moving off the old files

A hash in `~/.local/state/flow/lock-pin` is not imported. Anyone could have written it, and importing it into the root store would
make a planted PIN lasting. The lock ignores it, so an old PIN stops working, and the lock asks for the password until a PIN is
set again. `flow-lock-pin status` says whether the old file is there, and Settings says that the PIN must be set again. After a
`set` or `clear` that the store accepted, `flow-lock-pin` (as the user, never root) deletes the two old files: the old hash can be
guessed offline, and the user is likely to set the same PIN again.

### Test hooks

ADR-0017's FLOW_LOCK_TEST_PIN_STATE becomes FLOW_LOCK_TEST_PIN_SOCKET (`flow-lock-pin --socket PATH`), taken under the same rule
(only with a `flow-lock-test` service). The smokes start a store of their own as root, with `sudo -n systemd-socket-activate
--inetd --accept`, the same per-connection shape as the unit, on a socket and store in their work folder, with
`--password-service flow-lock-test` (ADR-0015's token service). `lock_pin_store` takes `--store` and `--password-service` only
for that, and the latter only with a `flow-lock-test` name. The flake's module check fails if the shipped unit passes either.

## Consequences

- Without the password, a person at an unlocked session can no longer set, change or remove the PIN, or clear its count: not with
  `flow-lock-pin`, and not by writing the store, which only root can read or write.
- Code running as the user can no longer read the hash, so it can't guess the PIN offline. It can still use up the 5 tries
  through the socket (the PIN turns off until the password is typed). It can also still read the PIN or the password as they are
  typed, or end the lock outright (ADR-0015). That is unchanged.
- **This closes the PIN's way, not every way.** A person with one moment at an unlocked session can still leave code that runs as
  the user later: a key binding in Niri's configuration, an autostart entry, a user unit. Code like that can end a Wayland lock.
  The PIN was the way that needed no code, used a feature Flow ships, and left a credential that the lock itself accepts.
- Two new units run as root, and a root process parses requests from any local user. Its input is one JSON line of at most 4 KiB.
- The password now reaches a root process: at each password unlock while a PIN is set and the count is above 0, and at each set
  or removal. It goes over the socket, never in arguments.
- A PIN set before this change stops working. The user sets it again in Settings, which says so.
- Each PIN check starts two Python processes instead of one.
