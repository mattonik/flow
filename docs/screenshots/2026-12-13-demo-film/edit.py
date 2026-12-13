#!/usr/bin/env python3
"""The demo film's edit, on the host: cards, captions and keycaps drawn with Pillow, cut and joined with ffmpeg.

    edit.py TAKES_DIR FONTS_DIR OUT_DIR [--only SHOT ...] [--preview]

TAKES_DIR holds the guest's takes (``NAME.mkv``, and ``NAME.json`` with the keys and gestures by time) and stills
(``*.png``). FONTS_DIR holds NotoSans.ttf and NotoSansMono.ttf (the guest's, OFL). OUT_DIR gets each shot's segment,
the music bed and ``floe-demo.mp4`` (H.264), plus ``floe-demo-preview.webm`` with ``--preview``.

The cut is ``SHOTS`` below: for each shot its take, where it starts and ends in the take, and its caption with when it
shows. The script's text is docs/demo-film-v3.md's.
"""

import argparse
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 2560, 1440, 60
FADE = 0.3  # between shots
INK, BG = (236, 242, 246), (11, 17, 23)

# (name, take or card, start in take, end in take, [(caption, from, to)], small print)
SHOTS = [
    ("01-title", "card:title", 0, 6.0, [], None),
    ("02-one-app", "02-one-app", 1.2, 10.2, [("One app fills the screen. No bar, no dock.", 0.6, 8.4)],
     "In the trial, this place is Figma."),
    ("03-island", "03-island", 1.0, 10.0,
     [("Push the pointer to the top edge for the Island. It goes when you leave.", 0.4, 8.6)], None),
    ("04-swipe", "04-swipe", 1.2, 13.0, [("Every app has a place. One swipe moves one place.", 0.5, 11.4)], None),
    ("05-group", "05-group", 1.2, 13.2, [("Three apps, one place: a Group. It moves as one.", 0.5, 11.6)],
     "In the trial: Teams, ChatGPT and Google Messages."),
    ("06-numbers", "06-numbers", 1.2, 11.2, [("Pinned places keep their number. Super+1 is always design.", 0.4, 9.6)],
     None),
    ("07-overview", "07-overview", 1.2, 11.2, [("Overview: every place in its row.", 0.4, 9.6)], None),
    ("08-desk", "08-desk", 1.2, 13.2, [("The Desk: search, pins and tools. Your work waits behind it.", 0.5, 11.6)],
     None),
    ("09-message", "09-message", 1.2, 15.2,
     [("A message arrives. Its banner passes.", 0.5, 6.4), ("One click takes you to its place.", 6.6, 13.6)], None),
    ("10-in-use", "10-in-use", 1.2, 15.2,
     [("Microphone, camera or screen in use? A small sign stays while they are.", 0.5, 13.6)], None),
    ("11-look", "11-look", 1.2, 13.2, [("Dark by default. Light when you want it.", 0.5, 11.6)], None),
    ("12-restart", "card:restart", 0, 20.0, [("Restart. Your places come back where they were.", 0.5, 19.4)], None),
    ("13-differs", "card:differs", 0, 8.0, [], None),
    ("14-close", "card:close", 0, 5.0, [], None),
]


class Fonts:
    def __init__(self, folder):
        self.folder = Path(folder)

    def sans(self, size, weight=400):
        font = ImageFont.truetype(str(self.folder / "NotoSans.ttf"), size)
        try:
            axes = font.get_variation_axes()
            font.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else a["default"] for a in axes])
        except OSError:
            pass
        return font

    def mono(self, size, weight=500):
        font = ImageFont.truetype(str(self.folder / "NotoSansMono.ttf"), size)
        try:
            axes = font.get_variation_axes()
            font.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else a["default"] for a in axes])
        except OSError:
            pass
        return font


def caption_png(text, fonts, path, small=None):
    """A caption: the text in a dark pill, at the bottom centre; ``small`` a second, quieter line above it."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = fonts.sans(42, 500)
    box = d.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    pad_x, pad_y = 40, 24
    x0, y1 = (W - tw) // 2 - pad_x, H - 110
    y0 = y1 - th - 2 * pad_y
    d.rounded_rectangle((x0, y0, x0 + tw + 2 * pad_x, y1), radius=(y1 - y0) // 2, fill=(10, 16, 22, 196))
    d.text((x0 + pad_x - box[0], y0 + pad_y - box[1]), text, font=font, fill=INK + (255,))
    if small:
        sf = fonts.sans(28, 400)
        sb = d.textbbox((0, 0), small, font=sf)
        sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        sx0, sy1 = (W - sw) // 2 - 24, y0 - 14
        d.rounded_rectangle((sx0, sy1 - sh - 24, sx0 + sw + 48, sy1), radius=(sh + 24) // 2, fill=(10, 16, 22, 150))
        d.text((sx0 + 24 - sb[0], sy1 - sh - 12 - sb[1]), small, font=sf, fill=(190, 204, 214, 255))
    img.save(path)


def keycap_png(label, fonts, path):
    """Keys as caps at the bottom left: "Super+O" is two caps; a gesture or a typed word is one."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    parts = label.split("+") if "+" in label and " " not in label else [label]
    font = fonts.mono(34, 500)
    x, y1 = 96, H - 110
    for i, part in enumerate(parts):
        box = d.textbbox((0, 0), part, font=font)
        tw, th = box[2] - box[0], 40
        w = max(tw + 44, 76)
        y0 = y1 - th - 36
        d.rounded_rectangle((x, y0 + 6, x + w, y1 + 6), radius=14, fill=(0, 0, 0, 90))
        d.rounded_rectangle((x, y0, x + w, y1), radius=14, fill=(24, 33, 41, 235), outline=(120, 140, 154, 255), width=2)
        d.text((x + (w - tw) // 2 - box[0], y0 + 18 - box[1] + (th - (box[3] - box[1])) // 2), part, font=font,
               fill=INK + (255,))
        x += w
        if i < len(parts) - 1:
            pf = fonts.sans(34, 500)
            d.text((x + 12, y0 + 14), "+", font=pf, fill=(150, 166, 178, 255))
            x += 48
    img.save(path)


def backdrop(still):
    """A card's background: a still of the guest, blurred and darkened, or Floe's graphite."""
    if still and Path(still).exists():
        img = Image.open(still).convert("RGB").resize((W, H)).filter(ImageFilter.GaussianBlur(28))
        return Image.blend(img, Image.new("RGB", (W, H), BG), 0.72)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for y in range(H):  # a quiet vertical gradient, as the Desk's
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(11 + 6 * t), int(17 + 9 * t), int(23 + 12 * t)))
    return img


def card_png(kind, fonts, path, takes):
    if kind == "title":
        img = backdrop(takes / "desk.png")
        d = ImageDraw.Draw(img)
        d.text((W // 2, H // 2 - 90), "floe.", font=fonts.sans(220, 600), fill=INK, anchor="mm")
        d.text((W // 2, H // 2 + 70), "Everything in its place.", font=fonts.sans(64, 500), fill=(196, 222, 214),
               anchor="mm")
        d.text((W // 2, H // 2 + 190), "A desktop for Linux  ·  NixOS, Niri, Quickshell", font=fonts.sans(34),
               fill=(160, 176, 188), anchor="mm")
        d.text((W // 2, H - 120), "Recorded live in a virtual machine  ·  In development", font=fonts.sans(30),
               fill=(130, 146, 158), anchor="mm")
    elif kind == "differs":
        img = backdrop(takes / "group.png")
        d = ImageDraw.Draw(img)
        lines = [("GNOME", "a bar at the top, always."), ("macOS", "a menu bar and a Dock."),
                 ("Omarchy", "a bar, and tiled workspaces.")]
        y = H // 2 - 230
        for name, rest in lines:
            d.text((W // 2 - 520, y), name, font=fonts.sans(52, 600), fill=(150, 166, 178))
            d.text((W // 2 - 140, y), rest, font=fonts.sans(52, 400), fill=(150, 166, 178))
            y += 110
        y += 40
        d.text((W // 2 - 520, y), "Floe", font=fonts.sans(60, 700), fill=INK)
        d.text((W // 2 - 140, y), "nothing at rest.", font=fonts.sans(60, 600), fill=INK)
        d.text((W // 2 - 140, y + 84), "Places, Groups, and they come back.", font=fonts.sans(52, 500), fill=(196, 222, 214))
        d.text((W // 2, H - 120), "Out of the box; each can be changed.", font=fonts.sans(28), fill=(120, 136, 148),
               anchor="mm")
    elif kind == "close":
        img = backdrop(None)
        d = ImageDraw.Draw(img)
        d.text((W // 2, H // 2 - 60), "floe.", font=fonts.sans(200, 600), fill=INK, anchor="mm")
        d.text((W // 2, H // 2 + 90), "Everything in its place.", font=fonts.sans(60, 500), fill=(196, 222, 214),
               anchor="mm")
        d.text((W // 2, H - 120), "In development  ·  recorded live in a virtual machine", font=fonts.sans(30),
               fill=(130, 146, 158), anchor="mm")
    else:
        raise ValueError(kind)
    img.save(path)


def run(*argv):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, argv)], check=True)


def segment(shot, takes, fonts, out):
    """One shot, cut, with its overlays, at W×H and FPS, without sound."""
    name, source, start, end, captions, small = shot
    length = end - start
    work = out / "overlays"
    work.mkdir(parents=True, exist_ok=True)
    inputs, filters = [], []
    if source == "card:restart":
        return restart_segment(shot, takes, fonts, out)
    if source.startswith("card:"):
        card = work / f"{name}-card.png"
        card_png(source[5:], fonts, card, takes)
        inputs += ["-loop", "1", "-framerate", FPS, "-t", length, "-i", card]
        filters.append(f"[0:v]format=yuv420p,setsar=1,fps={FPS}[base]")
        events = []
    else:
        take = json.loads((takes / f"{source}.json").read_text())
        # A live event (the user's message, their call) came ``shift`` seconds after the scripted one would have:
        # the cut moves with it, so the captions stay on what they describe.
        start, end = start + take.get("shift", 0), end + take.get("shift", 0)
        inputs += ["-i", takes / f"{source}.mkv"]
        filters.append(f"[0:v]trim=start={start}:end={end},setpts=PTS-STARTPTS,scale={W}:{H}:flags=lanczos,"
                       f"fps={FPS},format=yuv420p,setsar=1[base]")
        events = take["events"]
        if take.get("real"):
            small = None  # the trial's own apps: no stand-in to explain
    overlays = []
    for i, (text, a, b) in enumerate(captions):
        png = work / f"{name}-caption-{i}.png"
        caption_png(text, fonts, png, small if i == 0 else None)
        overlays.append((png, a, b))
    for i, event in enumerate(events):
        a = event["t"] - start
        if a < -0.2 or a > length:
            continue
        png = work / f"{name}-key-{i}.png"
        keycap_png(event["label"], fonts, png)
        overlays.append((png, max(a, 0), min(a + event.get("length", 1.0) + 0.6, length)))
    last = "base"
    for i, (png, a, b) in enumerate(overlays, 1):
        inputs += ["-loop", "1", "-framerate", FPS, "-t", length, "-i", png]
        fade_out = max(a + 0.25, b - 0.25)
        filters.append(f"[{i}:v]format=rgba,fade=t=in:st={a:.3f}:d=0.25:alpha=1,"
                       f"fade=t=out:st={fade_out:.3f}:d=0.25:alpha=1[o{i}]")
        filters.append(f"[{last}][o{i}]overlay=0:0:enable='between(t,{a:.3f},{b:.3f})'[v{i}]")
        last = f"v{i}"
    target = out / f"{name}.mp4"
    run(*inputs, "-filter_complex", ";".join(filters), "-map", f"[{last}]", "-t", length, "-r", FPS,
        "-c:v", "libx264", "-preset", "medium", "-crf", "12", "-pix_fmt", "yuv420p", target)
    return target, length


def restart_segment(shot, takes, fonts, out):
    """Shot 12: the restart's first take up to the dark screen, a jump cut marked with the measured time, and the
    login's take from the session's start to the places back and Super+1."""
    name, _, _, _, captions, _ = shot
    a = json.loads((takes / "12-restart-a.json").read_text())
    b = json.loads((takes / "12-restart-b.json").read_text())
    enter = max(e["t"] for e in a["events"])
    parts = [("12-restart-a", 1.2, enter + 3.2, a["events"]),
             ("12-restart-b", max(0.0, b["back_at"] - 9.0), b["events"][0]["t"] + 2.6, b["events"])]
    pieces = []
    for i, (take, s, e, events) in enumerate(parts):
        piece = (f"{name}-{'ab'[i]}", take, s, e,
                 [(captions[0][0], 0.4, e - s - 0.4)] if i == 0 else
                 [(f"{round(b['restart_to_back'])} s later", 0.0, 2.4)], None)
        target, length = segment(piece, takes, fonts, out)
        pieces.append((target, length))
    target = out / f"{name}.mp4"
    join(pieces, target, fade=0.2)
    return target, sum(length for _, length in pieces) - 0.2


def join(pieces, target, fade=FADE):
    inputs, filters, offset, last = [], [], 0.0, "0:v"
    for path, _ in pieces:
        inputs += ["-i", path]
    for i, (_, length) in enumerate(pieces[:-1], 1):
        offset += length - fade
        filters.append(f"[{last}][{i}:v]xfade=transition=fade:duration={fade}:offset={offset:.3f}[x{i}]")
        last = f"x{i}"
    if not filters:
        filters = ["[0:v]null[x0]"]
        last = "x0"
    run(*inputs, "-filter_complex", ";".join(filters), "-map", f"[{last}]", "-r", FPS,
        "-c:v", "libx264", "-preset", "medium", "-crf", "12", "-pix_fmt", "yuv420p", target)


def music(seconds, target):
    """An original ambient bed: four slow major-ninth pads that cross-fade every eight seconds, each voice softly
    detuned, under a slow swell. Synthesised here; nothing is sampled or licensed."""
    import numpy as np
    import wave
    rate = 48000
    t = np.arange(int(seconds * rate)) / rate
    chords = [[110.0, 164.81, 246.94, 277.18], [92.5, 138.59, 220.0, 277.18],
              [73.42, 146.83, 220.0, 329.63], [82.41, 123.47, 207.65, 246.94]]
    left, right = np.zeros_like(t), np.zeros_like(t)
    for i, chord in enumerate(chords):
        # A raised-cosine window 12 s wide every 32 s, centred on its 8 s turn: neighbours overlap by 4 s.
        phase = (t - 8 * i - 4) % 32
        phase = np.where(phase > 16, phase - 32, phase)
        weight = np.where(np.abs(phase) < 6, 0.5 + 0.5 * np.cos(np.pi * phase / 6), 0.0)
        for f in chord:
            left += weight * (0.16 * np.sin(2 * np.pi * f * t) + 0.05 * np.sin(2 * np.pi * f * 2.003 * t))
            right += weight * (0.16 * np.sin(2 * np.pi * f * 1.002 * t + 0.7) + 0.05 * np.sin(2 * np.pi * f * 1.998 * t))
    swell = 0.7 + 0.3 * np.sin(2 * np.pi * t / 16)
    stereo = np.stack([left * swell, right * swell], axis=1)
    stereo /= np.abs(stereo).max() * 1.25
    raw = Path(target).with_suffix(".raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((stereo * 32767).astype("<i2").tobytes())
    run("-i", raw, "-af", f"lowpass=f=1600,aecho=0.8:0.6:140|310:0.3|0.2,afade=t=in:d=3,"
                          f"afade=t=out:st={seconds - 5:.2f}:d=5,loudnorm=I=-24:TP=-3",
        "-ar", "48000", "-ac", "2", target)
    raw.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("takes", type=Path)
    parser.add_argument("fonts", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--join-only", action="store_true", help="use the segments already in OUT_DIR")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    fonts = Fonts(args.fonts)
    pieces = []
    for shot in SHOTS:
        if args.only and shot[0] not in args.only:
            continue
        done = args.out / f"{shot[0]}.mp4"
        if args.join_only and done.exists():
            length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                           "csv=p=0", done], text=True, stdout=subprocess.PIPE).stdout)
            pieces.append((done, length))
        else:
            pieces.append(segment(shot, args.takes, fonts, args.out))
        print(f"{shot[0]}: {pieces[-1][1]:.1f} s", flush=True)
    if args.only:
        return
    silent = args.out / "film-silent.mp4"
    join(pieces, silent)
    total = sum(length for _, length in pieces) - FADE * (len(pieces) - 1)
    bed = args.out / "music.wav"
    music(total, bed)
    film = args.out / "floe-demo.mp4"
    run("-i", silent, "-i", bed, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        "-shortest", film)
    print(f"film: {film} ({total:.1f} s)")
    if args.preview:
        # Shots 4 to 7: the swipe, the Group, the numbers and Overview, at 1280×720, about 15 s.
        start = sum(length - FADE for _, length in pieces[:3])
        run("-ss", f"{start:.2f}", "-t", "15", "-i", film, "-an", "-vf", "scale=1280:720:flags=lanczos,fps=30",
            "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "36", "-row-mt", "1", args.out / "floe-demo-preview.webm")


if __name__ == "__main__":
    main()
