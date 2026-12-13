# Reads of a refused member-taller while one app never commits (hung), in the unit tests' fake Niri, and the
# heights each wait asked for. Run from a checkout: python3 PATH/trace.py
import sys, unittest
sys.path.insert(0, "tests")
import test_stack_heights as t, spaces
class P(t.StackHeightsTest):
    def test_probe(self):
        for hung in (1, 2, 3):
            niri, registry = self.niri(), [t.trio()]
            niri.snapshot(); niri.hung = {hung}
            orig = spaces.column_heights
            def wrapped(*a, **k):
                r0 = niri.reads; b0 = k.get("budget", [None])[0]
                out = orig(*a, **k)
                print("  wait", "asked=%s" % (k.get("asked"),), "reads", niri.reads - r0, "budget", b0, "->", k.get("budget", [None])[0])
                return out
            spaces.column_heights = wrapped
            start = niri.reads
            try: self.run_op(niri, "member-taller", "1", registry)
            except ValueError as e: print(e)
            spaces.column_heights = orig
            print("hung", hung, "total", niri.reads - start, [a for a in niri.log if a[1] in ("set-window-height", "reset-window-height")])
unittest.main(argv=["x", "P.test_probe"], exit=False)
