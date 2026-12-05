# ADR-0018: A root-owned store for the lock screen's PIN

**Status:** Accepted, 5 December 2026: the user chose the system service and the three changes they see (below). Amends [ADR-0017](ADR-0017-lock-pin.md), whose *Consequences* left this open: the PIN's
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
| How many run at once | as many as the user starts | `MaxConnections=8`, 4 for each uid (`MaxConnectionsPerSource`). Each request has 5 s to arrive, and each process at most 30 s (`RuntimeMaxSec`) |
| scrypt runs (32 MiB each) at once, per user | 1 (under the count's lock), but waiting processes pile up | 1 (the same lock), and at most 8 processes in all |
| The PIN's PAM path | pam_exec → `flow-lock-pin-check` → the wrapper | pam_exec → `flow-lock-pin-check` → the socket |
| A rollback while locked | the wrapper is gone: the check fails, the lock asks for the password | the socket is gone: the same |
| Moving parts in the module | one wrapper | a socket unit and a template service |
| Cost per check | one Python start | two (the user's client and the root process) |

A third way, polkit, was set aside: it needs an authentication agent in the session, and Settings would show polkit's own
password dialog instead of its own step.

## Decision

**A system service.** The setuid helper would run Python as root with an environment and limits chosen by the person it must
defend against, and Flow has no setuid code to follow. The service's only input is one short request on a socket, and its
caller's identity comes from the kernel.

### The root side

`flow-lock-pin.socket` listens on `/run/flow-lock-pin.sock` (mode 666: any local user may ask about themselves, and only about
themselves) with `Accept=yes`, so each connection starts one `flow-lock-pin@.service`, which runs
`python3 -S -P -m lock_pin_store` with the connection as its standard input and output. Its `PYTHONPATH` holds `lock_pin_store`
alone, so root imports nothing else of the session's. At most 8 connections at once, 4 from any one uid. It reads one JSON line, answers one JSON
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

Each request is one JSON line of 4 KiB at most, which must arrive within 5 s. A longer line, one that is cut short, or one that
is not a JSON object gets `{"ok": false, "error": "request"}`. The store is trusted only if it is a real folder of root that no one
else may enter. A hash file is read only if it is a regular file of root that no one else may write (no link, no FIFO). Otherwise
the answer is `"error": "store"`, or no PIN.

The password is checked by `pam_authenticate` and `pam_acct_mgmt` through libpam (ctypes), as root, with a PAM service of its own,
`flow-lock-pin-password` (`pam_unix` for both). As root, pam_unix reads `/etc/shadow` itself. PAM asks once: a second prompt (a new
password, say) is never answered with the same one, and ends the check.

### The password at the lock's pace

A root process that checks passwords must not become a faster way to guess one than the lock is. At the lock a wrong password
costs pam_unix's delay, 2 s that libpam randomises to 1 to 3 s, and one try at a time. The store keeps that pace itself, whatever
its PAM service says:

- **One check at a time for each user.** A check holds an exclusive flock on `<uid>.password` while PAM runs. Eight connections
  (the socket's limit) still give one check at a time for that user.
- **A refusal takes 2 s at least** (`PASSWORD_DELAY`), measured from the start of the check, while the turn is still held. A
  right password doesn't wait.
- An empty password, one with a NUL, or one that isn't a string is refused (after the same delay) without reaching PAM.

So a user's process can try at most one password every 2 s, through the store, as through the lock. The store adds no count of
wrong passwords, as the lock has none. Each user's own `unix_chkpwd` (the setuid helper that pam_unix runs for an unprivileged
caller) is a way to try their own password that Flow does not change.

### The user side

`flow-lock-pin` keeps its commands, and sends them to the socket. `set`, `clear` and `reset` read the password from standard
input (a line before the PIN), never from their arguments. In a terminal they ask for it. `check` (for pam_exec) still refuses a
`PAM_USER` that isn't the user running it, and forwards the PIN. The PAM service `flow-lock-pin` is unchanged.

- **The lock**, after a password unlock while wrong PINs are counted (its last status said so), sends that password to
  `flow-lock-pin reset` on its standard input, and unlocks when it answers (3 s at most). With no wrong PIN counted, the password
  goes nowhere else.
- **Settings** keeps its password step (checked through `flow-lock`, for an answer at once), and holds the password until the PIN is
  confirmed. Then it sends both to `flow-lock-pin set`. It drops the password when the form is cancelled, when Settings or Desk
  closes, and a minute after the password step at most (the form goes back to the password). **Remove PIN** asks for the password
  first too.
- Settings checks the password with the lock's PAM service (`flow-lock`), the store with its own (`flow-lock-pin-password`,
  `pam_unix` only). On a machine that adds modules to `flow-lock` (a fingerprint, a key), the two can disagree: Settings then
  goes on to the PIN, and the store refuses at the end with "Wrong password". Nothing is changed by a refusal.

### Moving off the old files

A hash in `~/.local/state/flow/lock-pin` is not imported. Anyone could have written it, and importing it into the root store would
make a planted PIN lasting. The lock ignores it, so an old PIN stops working, and the lock asks for the password until a PIN is
set again. `flow-lock-pin status` says whether the old file is there, and Settings says that the PIN must be set again. After a
`set` or `clear` that the store accepted, `flow-lock-pin` (as the user, never root) deletes the two old files: the old hash can be
guessed offline, and the user is likely to set the same PIN again.

### Test hooks

FLOW_LOCK_TEST_PIN_SOCKET names a store's socket (`flow-lock-pin --socket PATH`), taken under ADR-0017's rule (only with a
`flow-lock-test` service), beside FLOW_LOCK_TEST_PIN_STATE, which now names the folder of the old files. The smokes start a store of their own as root, with `sudo -n systemd-socket-activate
--inetd --accept`, the same per-connection shape as the unit, with ADR-0015's token service as `--password-service`. Its socket,
store and a copy of the code sit in a folder that root makes under /tmp (mode 711; the code 755, the store 700), and the activator
and Python are their /nix/store paths. The one thing of the user's that runs as root is the token service's own script, which
pam_exec runs, with the token it reads, from the test's work folder (the guest's test user has `sudo -n` anyway). For a real password, a second test store uses a
copy of `flow-lock-pin-password` under a `flow-lock-test` name, and a throwaway account (made and deleted by the test) sets and
clears a PIN with its own password. `lock_pin_store` takes `--store` and `--password-service` only for that, and the latter only with a `flow-lock-test` name.
The flake's module check fails if the shipped unit passes either. The installed run sets its test PIN by writing a hash into the
shipped store as root (`sudo -n`), since it has no password to give, and deletes only the files it made.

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
- A local user can hold 4 of the socket's 8 connections (`MaxConnectionsPerSource`; for a Unix socket the source is the uid),
  for as long as it keeps reconnecting: an idle connection lasts 5 s, a password request waiting its turn up to 30 s
  (`RuntimeMaxSec`). A second user can still be answered; several users together can fill it, and then PIN checks fail meanwhile.
  The password still works.
- The password now reaches a root process: at each password unlock while a PIN is set and the count is above 0, and at each set
  or removal. It goes over the socket, never in arguments.
- A PIN set before this change stops working. The user sets it again in Settings, which says so.
- Each PIN check starts two Python processes instead of one.
- Settings holds the password in memory for up to a minute while the PIN is chosen.
