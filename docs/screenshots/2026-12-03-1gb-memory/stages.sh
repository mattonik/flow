W=~/work-1gb-measure-20261203; cd $W; tag=$1
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock) WAYLAND_DISPLAY=wayland-1 XDG_RUNTIME_DIR=/run/user/1000
pause() { perl -e "select(undef,undef,undef,$1)"; }
sp() { niri msg action spawn -- "$@"; }
FF="firefox --profile $W/ff-$tag"; rm -rf $W/ff-$tag; mkdir -p $W/ff-$tag; cp $W/nssdb/* $W/ff-$tag/; case $tag in ffprefs*) cp $W/prefs-for-ff.js $W/ff-$tag/user.js;; esac
bash mem.sh "$tag idle" 12 > $tag-0.txt
sp foot; sp nautilus; pause 30
bash mem.sh "$tag foot+files" 12 > $tag-1.txt
sp $FF https://en.wikipedia.org/wiki/Linux; pause 60
bash mem.sh "$tag +firefox 1 tab" 14 > $tag-2.txt; grim $tag-2.png
sp $FF --new-tab https://github.com/torvalds/linux; pause 30
sp $FF --new-tab https://www.bbc.com/news; pause 60
bash mem.sh "$tag +firefox 3 tabs" 14 > $tag-3.txt; grim $tag-3.png
# time for a new terminal window to appear under this load
n=$(niri msg windows | grep -c '^Window'); t0=$(date +%s%N); sp foot
while [ $(niri msg windows | grep -c '^Window') -le $n ]; do pause 0.05; [ $(( ($(date +%s%N)-t0)/1000000 )) -gt 60000 ] && break; done
echo "new foot window after $(( ($(date +%s%N)-t0)/1000000 )) ms" > $tag-4.txt
bash mem.sh "$tag after foot" 6 >> $tag-4.txt
niri msg windows | grep -E 'Title|App ID' > $tag-windows.txt
sudo -n journalctl -b -k | grep -iE "oom|killed process" > $tag-oom.txt
swapon --show >> $tag-4.txt
echo done
