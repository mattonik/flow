# neutnix.sh NAME OLD NEW : a copy of the tree with modules/flow.nix neutralised, installed, then a smoke run.
set -u
W=~/work-bt-20261211; name=$1
rm -rf $W/neut/$name; cp -a $W/flow $W/neut/$name
python3 - "$W/neut/$name/modules/flow.nix" "$2" "$3" <<"PY"
import sys, pathlib
p = pathlib.Path(sys.argv[1]); s = p.read_text()
assert s.count(sys.argv[2]) == 1, s.count(sys.argv[2])
p.write_text(s.replace(sys.argv[2], sys.argv[3]))
PY
find $W/neut/$name -name __pycache__ -prune -exec rm -rf {} +
bash $W/install.sh $W/neut/$name "neutralised $name (claude/hopeful-albattani-0ab868@a29b6a4+)" 2>&1 | grep -v "^warning" | tail -2
timeout 800 bash $W/runsmoke.sh $W/neut/$name $W/neut-runs/$name > /dev/null 2>&1
f=$(grep "^Bluetooth test failed" $W/neut-runs/$name/smoke.log || { grep -q '"result": "pass"' $W/neut-runs/$name/smoke.log && echo PASSED; } || echo "NO RESULT")
n=$(grep -c "passed:" $W/neut-runs/$name/smoke.log)
printf "%s %s: modules/flow.nix: %s -> %s (installed)\n    %s (after %s passed steps)\n" "$(date -u +%H:%M:%SZ)" "$name" "$2" "$3" "$f" "$n" | tee -a $W/neutralised.log
