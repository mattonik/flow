# Reads of member-taller and member-shorter, each app, with one app at its minimum height, in the unit tests' fake
# Niri. Run from a checkout (with a diff of this folder applied, or not): python3 PATH/minprobe.py
import sys, unittest
sys.path.insert(0, "tests")
import test_stack_heights as t, spaces
class P(t.StackHeightsTest):
    def test_probe(self):
        for mins in ({2: 233}, {2: 200}, {1: 233}, {3: 233}):
            for op in ("member-taller", "member-shorter"):
                for arg in ("1", "2", "3"):
                    niri, registry = self.niri(), [t.trio()]
                    niri.min_height = dict(mins)
                    niri.snapshot(); start = niri.reads
                    try: self.run_op(niri, op, arg, registry); r = "ok"
                    except ValueError as e: r = str(e)[:30]
                    print(mins, op, arg, r, niri.reads - start, self.shares(niri))
unittest.main(argv=["x", "P.test_probe"], exit=False)
