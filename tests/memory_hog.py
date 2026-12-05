#!/usr/bin/env python3
"""A deliberate memory hog for tests/niri_memory_pressure_smoke.py, started the way a user starts an app (from its
desktop entry, through Flow's launch path).

It allocates ``--step`` MiB every ``--interval`` seconds up to ``--max`` MiB, and between steps keeps touching every
page it holds, so that once it no longer fits, it thrashes as a real app that has run out of memory does. Each page is a quarter
random and the rest zeros: zram compresses it about four to one, near what a browser's pages compress to
(docs/performance.md). It exits by itself at ``--deadline`` seconds, whatever happens, and writes its pid and its
progress (``[seconds, MiB]`` lines) to ``--log``, so the smoke can see it grow and stop it by pid.
"""
import argparse
import json
import os
import time

PAGE = 4096
TOUCH = 0.2  # s of touching between two steps of growth


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, default=128)
    parser.add_argument("--interval", type=float, default=0.25)
    parser.add_argument("--max", type=int, required=True)
    parser.add_argument("--deadline", type=float, required=True)
    parser.add_argument("--pidfile", required=True)
    parser.add_argument("--log", required=True)
    args = parser.parse_args()
    start = time.monotonic()
    with open(args.pidfile + ".tmp", "w") as out:
        out.write(f"{os.getpid()}\n")
    os.replace(args.pidfile + ".tmp", args.pidfile)
    log = open(args.log, "a", buffering=1)
    template = (os.urandom(PAGE // 4) + bytes(PAGE - PAGE // 4)) * ((args.step << 20) // PAGE)
    blocks, held, tick, touch = [], 0, 0, 1
    mark = bytes([touch]) * ((args.step << 20) // PAGE)
    next_step = start
    while time.monotonic() - start < args.deadline:
        now = time.monotonic()
        if held < args.max and now >= next_step:
            blocks.append(bytearray(template))
            held += args.step
            next_step = now + args.interval
            log.write(json.dumps([round(now - start, 2), held]) + "\n")
        # Touch one byte of every page, block after block, for TOUCH seconds at a time: the whole hog stays in use, as
        # a working set does, and swapped-out blocks coming back in never stop it from growing.
        until = time.monotonic() + TOUCH
        while blocks and time.monotonic() < until:
            tick = (tick + 1) % len(blocks)
            if tick == 0:
                touch = (touch + 1) % 251 or 1
                mark = bytes([touch]) * ((args.step << 20) // PAGE)
            blocks[tick][PAGE // 2::PAGE] = mark
        if not blocks or held >= args.max:
            time.sleep(0.05)
    log.write(json.dumps(["deadline", round(time.monotonic() - start, 2), held]) + "\n")


if __name__ == "__main__":
    main()
