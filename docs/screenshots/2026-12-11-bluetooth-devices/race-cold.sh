# race-cold.sh : race.sh with the page cache dropped before each start, 4 raw and 4 through the wrapper.
export XDG_RUNTIME_DIR=/run/user/1000 NIRI_SOCKET=$(ls /run/user/1000/niri*.sock | head -1) WAYLAND_DISPLAY=wayland-1
B=/nix/store/a3zgcg1538cd3zlrjbsp6ivnmc5mf43z-bluez-btvirt-5.87/bin/btvirt
GCC=$(grep -o "/nix/store/[^ ]*/bin/gnome-control-center" $(readlink -f /run/current-system/sw/bin/flow-bluetooth-settings))
sudo -n $B -l2 >/dev/null 2>&1 &
sleep 5; P=$(pgrep -x btvirt)
mkdir -p ~/work-bt-20261211/race; cd ~/work-bt-20261211/race; rm -f *.png
for how in coldraw coldwrapper; do for i in 1 2 3 4; do sync; sudo -n sh -c "echo 3 > /proc/sys/vm/drop_caches";
  for u in $(systemctl --user list-units --no-legend --plain "dbus-*org.gnome.SettingsDaemon.Rfkill*" | awk "{print \$1}"); do systemctl --user stop $u; done
  pgrep -x gsd-rfkill >/dev/null && echo "still running"
  if [ $how = coldraw ]; then niri msg action spawn -- $GCC bluetooth; else niri msg action spawn -- flow-bluetooth-settings; fi
  sleep 6
  grim -g "560,460 440x60" $how-$i.png
  niri msg windows | awk "/Window ID/{id=\$3} /App ID: \"org.gnome.Settings\"/{print id}" | tr -d : | while read w; do niri msg action close-window --id $w; done
  sleep 2
done; done
sudo -n kill $P; sleep 1; pgrep -x btvirt || echo btvirt gone
sudo -n rm -rf /var/lib/bluetooth/00:AA:01:00:00:00 /var/lib/bluetooth/00:AA:01:01:00:01
md5sum *.png | sort
