#!/usr/bin/env bash
# Runs inside the 1 GB clone (port 41223 only), after a fresh boot of the build under test with an empty saved
# session: the first runs' stages (stages.sh's, up to four tabs), then two more tabs and two more again, each followed
# by 60 s and a sample, then a new terminal timed. Usage: bash tabs-run.sh <tag> 2x|512
# 2x keeps the module's zram (twice the memory); 512 swaps it for 512 MiB of zstd zram by hand before the idle sample.
set -u
W=/home/floe/work-1gb-measure-20261203; tag=$1; size=$2
cd $W || exit 2
export $(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)=')
echo "system $(readlink /run/current-system)"
st=$(systemctl is-system-running); case $st in running|degraded) ;; *) echo "system is $st"; exit 9;; esac
[ "$(cut -d. -f1 /proc/uptime)" -lt 600 ] || { echo "not a fresh boot"; exit 10; }
[ "$(niri msg windows | grep -c '^Window')" -eq 0 ] || { echo "windows open at login"; niri msg windows | grep 'App ID'; exit 5; }
up=$(cut -d. -f1 /proc/uptime); start=$(systemctl --user show -p ActiveEnterTimestampMonotonic --value niri.service)
login=$(( start / 1000000 )); wait=$(( login + 80 - up )); [ $wait -gt 0 ] && sleep $wait
case $size in
  2x) dev=/dev/zram0; [ "$(swapon --noheadings --show=NAME)" = $dev ] || { echo "no module zram"; exit 6; } ;;
  # swapoff alone makes systemd stop its zram units, which remove the device under zramctl: stop and mask them
  # (until reboot) first, then take a free device as the control run did
  512) sudo -n systemctl stop dev-zram0.swap systemd-zram-setup@zram0.service \
         && sudo -n systemctl mask --runtime dev-zram0.swap systemd-zram-setup@zram0.service >/dev/null \
         && sudo -n modprobe zram && dev=$(sudo -n zramctl --find --algorithm zstd --size 512M) \
         && sudo -n mkswap $dev >/dev/null && sudo -n swapon --priority 5 $dev || exit 7 ;;
  *) echo "size is 2x or 512"; exit 8 ;;
esac
swapon --show; echo "zram ready at uptime $(cut -d' ' -f1 /proc/uptime) s, session started at $login s"
pause() { perl -e "select(undef,undef,undef,$1)"; }
sp() { niri msg action spawn -- "$@"; }
FF="firefox --profile $W/ff-$tag"; rm -rf $W/ff-$tag; mkdir -p $W/ff-$tag; cp $W/nssdb/* $W/ff-$tag/
bash mem.sh "$tag idle" 12 > $tag-0.txt 2>/dev/null
sp foot; sp nautilus; pause 30
bash mem.sh "$tag foot+files" 12 > $tag-1.txt 2>/dev/null
sp $FF https://en.wikipedia.org/wiki/Linux; pause 60
bash mem.sh "$tag +firefox 1 tab" 14 > $tag-2.txt 2>/dev/null; grim $tag-2.png
sp $FF --new-tab https://github.com/torvalds/linux; pause 30
sp $FF --new-tab https://www.bbc.com/news; pause 60
bash mem.sh "$tag +firefox 3 tabs" 14 > $tag-3.txt 2>/dev/null; grim $tag-3.png
sp $FF --new-tab https://www.theguardian.com/international; pause 30
sp $FF --new-tab https://developer.mozilla.org/en-US/docs/Web/JavaScript; pause 60
bash mem.sh "$tag +firefox 6 tabs" 14 > $tag-5.txt 2>/dev/null; grim $tag-5.png
sp $FF --new-tab https://www.youtube.com/; pause 30
sp $FF --new-tab https://en.wikipedia.org/wiki/Firefox; pause 60
bash mem.sh "$tag +firefox 8 tabs" 14 > $tag-6.txt 2>/dev/null; grim $tag-6.png
n=$(niri msg windows | grep -c '^Window'); t0=$(date +%s%N); sp foot
while [ $(niri msg windows | grep -c '^Window') -le $n ]; do pause 0.05; [ $(( ($(date +%s%N)-t0)/1000000 )) -gt 60000 ] && break; done
echo "new foot window after $(( ($(date +%s%N)-t0)/1000000 )) ms" > $tag-7.txt
bash mem.sh "$tag after foot" 6 >> $tag-7.txt 2>/dev/null
swapon --show >> $tag-7.txt
cat /sys/block/${dev#/dev/}/mm_stat > $tag-zram.txt
niri msg windows | grep -E 'Title|App ID' > $tag-windows.txt
sudo -n journalctl -b | grep -iE "oom|killed process" > $tag-oom.txt
cat $tag-0.txt $tag-1.txt $tag-2.txt $tag-3.txt $tag-5.txt $tag-6.txt $tag-7.txt > $tag-stages.log
echo "done: $(grep -h 'new foot' $tag-7.txt); firefox windows $(grep -c firefox $tag-windows.txt)"
# close every window and move the saved session aside, so the next boot reopens nothing
for id in $(niri msg windows | awk '/^Window ID/{sub(":","",$3); print $3}'); do niri msg action close-window --id $id; done
for i in $(seq 1 30); do [ "$(niri msg windows | grep -c '^Window')" -eq 0 ] && break; sleep 1; done
echo "windows left: $(niri msg windows | grep -c '^Window')"
[ -e ~/.local/state/flow/session.json ] && mv ~/.local/state/flow/session.json $W/$tag-session.json
true
