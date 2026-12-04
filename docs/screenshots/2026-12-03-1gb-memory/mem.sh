# usage: bash mem.sh label  — prints totals and top PSS processes
echo "== $1 at $(date -u +%FT%TZ), uptime: $(uptime -p)"
free -m | sed -n 1,3p
grep -E '^(MemTotal|MemAvailable|AnonPages|Slab|SReclaimable|Shmem|PageTables):' /proc/meminfo
tot=0; out=""
for p in $(ps -eo pid=); do
  v=$(sudo -n awk '/^Pss:/{print $2}' /proc/$p/smaps_rollup 2>/dev/null) || continue
  [ -n "$v" ] || continue
  n=$(basename "$(tr '\0' ' ' </proc/$p/cmdline 2>/dev/null | cut -d' ' -f1)" 2>/dev/null)
  m=$(tr '\0' ' ' </proc/$p/cmdline 2>/dev/null | grep -oE '\-m [a-z_]+' | cut -c4-)
  tot=$((tot+v)); out="$out$v ${n}${m:+ -m $m}\n"
done
echo "PSS total: $((tot/1024)) MiB"
printf "$out" | awk '{k=$2" "$3" "$4; s[k]+=$1; c[k]++} END {for (k in s) printf "%7.1f MiB  x%d  %s\n", s[k]/1024, c[k], k}' | sort -rn | head -${2:-25}
sudo -n grep -h . /proc/pressure/memory 2>/dev/null
