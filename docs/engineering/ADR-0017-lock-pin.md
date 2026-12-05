# ADR-0017: A PIN for the lock screen

**Status:** Accepted, 5 December 2026. The user asked for a PIN on the lock screen, "especially for touch devices like tablet",
and chose a follow-up to [ADR-0015](ADR-0015-flow-lock.md) with the PIN's hash in the user's own state folder.
**Amended by [ADR-0018](ADR-0018-lock-pin-root-store.md)** (5 December 2026): the hash and the count moved to a store that root
owns, behind a socket, which checks the account password before any change. *Where the PIN lives*, the gap in *Settings* and the
first two *Consequences* below describe this ADR as it was merged; ADR-0018 says what replaced them.

## Context

Flow's lock (ADR-0015) asks for the account password. On a tablet with no keyboard attached, typing a password is slow, and the
lock has no on-screen keyboard: a layer-shell keyboard such as wvkbd sits under an `ext-session-lock` surface, so it can't be used
while the session is locked. A short numeric PIN, typed on a number pad that the lock draws itself, fixes this for touch.

A PIN is weaker than a password. The design has to keep it from opening anything except the lock screen, keep a person at the
keyboard from guessing it, and leave the password working in every case.

The lock runs as the user. Quickshell's `PamContext` forks a child that runs `pam_start_confdir` and `pam_authenticate` as that
user, with no `pam_acct_mgmt` (ADR-0015). So anything a PAM module reads for the lock, the user can read too. That rules out a
root-only hash, unless Flow adds a setuid helper or a system service. The user chose the simpler option, the state folder, after
being shown that trade-off.

## Decision

### Where the PIN lives

`flow-lock-pin` (`session/lock_pin.py`, standard library only, run as `python3 -S -P -m lock_pin` from the session's compiled
Python, like `flow-lock`) owns two files in `~/.local/state/flow`, the folder that `pin_store.py` and the shell already use:

- **`lock-pin`**: one line, `scrypt:<log2 N>:<r>:<p>:<salt, base64>:<key, base64>`, mode 600. It is written as a temporary
  file (`O_EXCL`, mode 600, fsync) and renamed over the old one, in a folder created with mode 700. A new PIN gets a new random
  16-byte salt (`secrets`), and the key is 32 bytes.
- **`lock-pin-failures`**: the number of wrong PINs in a row, mode 600.

The folder comes from the password database (`pw_dir`), never from `$HOME` or `$XDG_STATE_HOME`: pam_exec runs its program with an
empty environment, and Settings and the lock must agree with it. Only `--state DIR` names another folder, and only tests pass it
(below).

`lock-pin` is read only if it is a regular file (`O_NOFOLLOW`, so not a symbolic link), owned by the user, and writable by no one
else. Otherwise there is no PIN, and the lock asks for the password.

### The hash

The hash is scrypt (`hashlib.scrypt`) with N = 2^15, r = 8 and p = 1, which needs 32 MiB per check. One check takes about 45 ms on
the Mac this was written on (Apple silicon, measured over 10 checks). At the lock, the service's delay on a refusal (about a
second, below) limits the pace of guessing more than scrypt does. A stored hash may use other costs, but only within bounds: log2
N from 14 to 20, r from 8 to 16 and p from 1 to 4, with `maxmem` at 300 MiB. A line out of bounds is refused before anything is
derived, so a planted line with a huge cost can't make the check hang or take the machine's memory (a unit test checks each bound
with the derivation replaced, so that only the bound can refuse). A malformed line never matches. The file is opened without
blocking, so a FIFO planted in its place is refused at once instead of holding the check. Keys are compared with
`hmac.compare_digest`.

### Checked by its own PAM service

`/etc/pam.d/flow-lock-pin` (modules/flow.nix):

```
auth optional  pam_faildelay.so delay=1000000
auth [success=done default=ignore] pam_exec.so expose_authtok quiet <flow-lock-pin-check>
auth required  pam_deny.so
account required pam_unix.so
```

`flow-lock-pin-check` runs `lock_pin check` and nothing else: no `--state`, no test variable (the flake's module check asserts
both). pam_exec writes the typed PIN to its standard input, ending in a NUL. `check` refuses with exit 1 in these cases:

- `PAM_TYPE` is not `auth`;
- `PAM_USER` is not the user running the check. A PAM stack run by root for another user, if any service ever included this
  one, gets a refusal and never a PIN check;
- the input is not 4 to 12 digits;
- the PIN is wrong;
- or the PIN is turned off (below).

pam_exec's own failure is a system error, so `pam_deny` turns every non-success into an ordinary refusal. pam_faildelay delays
every refusal by about a second: libpam randomises the delay it asks for by up to half either way (`pam_fail_delay(3)`), so 0.5 to
1.5 s. The `account` line is never run by the lock (Quickshell runs only `pam_authenticate`). It is there
so that anything else using this service checks the account as for a password.

**The PIN opens the lock screen only.** No other service includes `flow-lock-pin`: login, greetd, sudo, polkit and the keyring
use their own services, and the swaylock fallback uses swaylock's service. So a PIN never answers a login, an administrator's
prompt, or swaylock. The swaylock fallback is password-only.

### Five wrong PINs turn it off

After LIMIT = 5 wrong PINs in a row, `check` refuses every PIN, the right one included, until one of these:

- a password unlock while a PIN is set: the lock runs `flow-lock-pin reset` and only then unlocks, waiting 1 s at most;
- a new PIN set in Settings;
- or the PIN removed.

A right PIN before the limit sets the count back to 0. The rules:

- **Each try is counted before it is checked**, under an exclusive `flock` on `lock-pin-failures`, which is held for the whole
  check. A check that is killed mid-way has still counted its try. Tries running in parallel wait for each other, so a burst of
  tries can't slip past the limit.
- A try that is not 4 to 12 digits counts too, while a PIN is set.
- An unreadable count is treated as the limit. A broken file never gives tries back.

For a person at the keyboard this allows 5 guesses in 10^4 for a 4-digit PIN (0.05 %), or in 10^6 for a 6-digit one, before only
the password works.

### The lock

`lock.qml` asks `flow-lock-pin status --service flow-lock-pin` when it starts. The answer says whether a PIN is set, the count, the
limit, whether it is turned off, and whether `/etc/pam.d/flow-lock-pin` exists. The lock asks for the PIN only when all of these
hold: a PIN is set, the service is installed, and the PIN is not turned off. A rollback while locked can remove the service, and a
PIN that every check would refuse is not offered. In every other case the lock asks for the password, as before.

In PIN mode the lock shows the following:

- **The field, PIN-only.** It is labelled "PIN" and takes digits only (a validator, and the digits-only input hint). A letter
  typed there is a password typed from habit: it switches the field to the password and keeps what was typed, so the digits of a
  password never reach the PIN's check as a wrong PIN. Typing that began before `status` answered stays the password. Fewer than
  4 digits are refused by the lock itself ("A PIN has 4 to 12 digits") and count no try.
- **A number pad.** Keys 1 to 9, ⌫, 0 and OK, each at least 48 px, on every output.
- **"Use password instead".** It is always there, and it switches the field to the password, with "Use PIN" to come back.

The PIN goes through `PamContext` with the `flow-lock-pin` service, and the password through `flow-lock`, as before. After a
wrong PIN the lock reads the count and says "Wrong PIN · N tries left". At the limit it says "PIN turned off after 5 wrong tries.
Unlock with your password to turn it on again." and switches to the password.

### Settings

Settings has a *Lock screen* section. **Set up PIN** first asks for the password, which it checks through Flow's lock's own
service, `flow-lock`. Then it asks for the new PIN, 4 to 12 digits, and once more to confirm. The PIN goes to `flow-lock-pin set`
on its standard input, never in its arguments, because `/proc/<pid>/cmdline` can be read by other users. The section also offers
**Change PIN** (the same steps) and **Remove PIN**. The field is emptied at each step and after a wrong password, and each step
keeps the buttons on screen.

The password step guards only the Settings path. It does not stop a person at an unlocked session from setting a PIN.
`flow-lock-pin` is in `environment.systemPackages`, so anyone at an unlocked session can open a terminal and run
`echo 1234 | flow-lock-pin set` (or `flow-lock-pin reset`) with no password, and later unlock the lock with that PIN (see
*Consequences*).

### Test hooks

The guest smokes never type a real password or a real PIN. Two variables extend ADR-0015's FLOW_LOCK_TEST_PAM_SERVICE:

- FLOW_LOCK_TEST_PIN_SERVICE names the PIN's PAM service;
- FLOW_LOCK_TEST_PIN_STATE names its state folder.

`lock.qml` and `shell.qml` honour them only when the service's name starts with `flow-lock-test`, and the state folder only
together with such a service. A unit test fails if any shipped file (anything outside `tests` and `docs`) sets one of these
variables, or names one other than in those two files and `flow_lock.py`. The flake's module check fails in three cases:

- the PIN's checker names a state folder;
- the shipped flow-lock sets a test variable;
- any `flow-lock-test` service is in the system.

The smokes write their own services into the guest's `/etc/pam.d` with `sudo -n` and delete them at the end:

- `flow-lock-test` (ADR-0015's token);
- `flow-lock-test-pin`: pam_exec running the lock's own `lock_pin` on a state folder in the test's work folder;
- the Settings smoke's pair.

The test PIN is 6 random digits from `secrets`, and the token is 12 random bytes. Neither is ever a real secret. The installed run
(`pin-installed`) uses the shipped service and the user's own state folder. It refuses to start if the user has a PIN, and it
deletes the files it made.

## Consequences

- A tablet can unlock with a PIN on a number pad, and the password always works.
- *(Closed by ADR-0018.)* **Code running as the user can read the hash and guess it offline.** It can also reset the count or set a new PIN. A 4-digit PIN
  at about 45 ms per scrypt check falls in about 8 minutes on one core, and a 6-digit one in about 13 hours. ADR-0015 already
  says that the lock defends the session against people at the keyboard, not against code running as the user: such code can
  already end any Wayland lock, or read what the user types. The user accepted this when choosing the state folder. A root-owned
  hash would need a setuid helper or a system service, which would be a later decision.
- *(Closed by ADR-0018, for the PIN's way.)* **One moment at an unlocked session becomes a lasting way past the lock.** Whoever finds the session unlocked can set a PIN
  from a terminal with no password (`echo 1234 | flow-lock-pin set`), or clear the count of wrong tries with `flow-lock-pin
  reset`, and unlock with that PIN on any later lock, until the user changes or removes it. Settings' password step does not
  prevent this: it guards only Settings. The fix is a root-owned store, behind a setuid helper or a system service, that asks
  for the password before it changes the PIN. That is left for later.
- The lock and Settings run `flow-lock-pin`, a short-lived Python process, at the lock's start and after each wrong PIN.
- After 5 wrong PINs on a tablet with no keyboard, only the password works, and the lock has no on-screen keyboard. That is a
  follow-up: a keyboard the lock draws itself, as it draws the number pad.
- The swaylock fallback asks for the password only.
- Touch itself is not checked: the guest smokes press the number pad with a virtual pointer (`tests/pointer.py`), not a touch
  device, so Niri's touch events on a lock surface and Qt's touch-to-mouse in the keys' `MouseArea`s are unverified.
- Five wrong PINs turn the PIN off, as the user chose, rather than slowing further tries down (as phones do). The nemesis review
  pointed out that on a tablet without a keyboard this leaves only the password, which the lock can't take without a keyboard
  (above).
