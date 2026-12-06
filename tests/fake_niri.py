"""A tiny model of Niri's scrolling columns, for checking Flow's action sequences."""


class Heights:
    """Heights in a column, as Niri 26.04 shares them (src/layout/scrolling.rs, Column).

    At most one window of a column has a fixed height; the others have weights and share what is left. Giving a
    window that has a weight a height first turns every window's committed height into a weight, the median
    window's being 1; ``reset-window-height`` gives a window weight 1. A window that joins a column has weight 1.
    A tabbed column's tiles are all the fixed window's height, else the column's. An app commits what it is
    given, at least its ``min_height``, and with ``cell`` set snaps down to whole cells as Foot does
    (``pad`` + whole ``cell``s). With ``lag`` set, an app commits a new height only ``lag`` reads after Niri asked
    for it, and until then Niri reports (and takes weights from) the height it committed before, as a slow app's;
    a window in ``hung`` never commits a new height.
    ``band`` is what the shell keeps at the top of the output (an exclusive zone): columns, and the percentages
    windows are given, are of the height below it.
    Subclasses say which column a window is in and how tall it is (``column_height``), and count each read of the
    windows in ``reads``.
    """

    def init_heights(self):
        self.height_data = {}  # a window's ("weight", w) or ("fixed", px); none is weight 1
        self.min_height = {}  # an app's minimum height in logical pixels
        self.tabbed = set()  # the windows of tabbed columns: Niri's flag is the column's, and a window joining one is a tab
        self.cell, self.pad = None, 10
        self.lag, self.reads = 0, 0
        self.band = 0
        self.hung = set()
        self.shown, self.pending = {}, {}  # with lag: each window's committed height, and the one it was asked for

    def commit(self, ident, px):
        px = max(px, self.min_height.get(ident, 1))
        if self.cell:
            px = max(self.pad + self.cell, self.pad + (px - self.pad) // self.cell * self.cell)
        return float(px)

    def is_tabbed(self, column):
        return bool(set(column) & self.tabbed)

    def column_heights(self, column, height):
        """Each window's committed tile height in ``column`` (window IDs, top to bottom)."""
        height -= self.band
        data = [self.height_data.get(i, ("weight", 1.0)) for i in column]
        fixed = next((v for kind, v in data if kind == "fixed"), None)
        if len(column) == 1 or self.is_tabbed(column):
            px = height if fixed is None or len(column) == 1 and data[0][0] == "weight" else fixed
            return {i: self.commit(i, round(px)) for i in column}
        left = height - sum(v for kind, v in data if kind == "fixed")
        weights = {i: v for i, (kind, v) in zip(column, data) if kind == "weight"}
        result = {i: v for i, (kind, v) in zip(column, data) if kind == "fixed"}
        while weights:  # an app below its minimum takes the minimum and the rest is shared again
            total = sum(weights.values())
            short = next((i for i, w in weights.items() if left * w / total < self.min_height.get(i, 1)), None)
            if short is None:
                break
            result[short] = self.min_height.get(short, 1)  # Niri's minimum is a pixel at least
            left -= result[short]
            weights.pop(short)
        total = sum(weights.values())
        for i, w in weights.items():
            share = round(left * w / total)
            result[i] = share
            left, total = left - share, total - w
        return {i: self.commit(i, result[i]) for i in column}

    def committed(self, column, height):
        """The heights Niri reports for ``column``: what each app last committed (with ``lag``, maybe an old one)."""
        target = self.column_heights(column, height)
        if not self.lag and not self.hung:
            return target
        out = {}
        for i, px in target.items():
            old = self.shown.get(i)
            if i in self.hung and old is not None:
                out[i] = old
                continue
            if old is None or old == px:
                self.shown[i] = out[i] = px
                self.pending.pop(i, None)
                continue
            want, since = self.pending.get(i, (None, None))
            if want != px:
                self.pending[i] = (px, self.reads)
                since = self.reads
            if self.reads - since >= self.lag:
                self.shown[i] = out[i] = px
                self.pending.pop(i)
            else:
                out[i] = old
        return out

    def set_height(self, column, ident, change, height):
        if self.height_data.get(ident, ("weight", 1.0))[0] == "weight":
            target = self.column_heights(column, height)
            committed = {i: self.shown.get(i, target[i]) if self.lag or self.hung else target[i] for i in column}
            median = sorted(committed.values())[len(column) // 2]
            for i in column:
                self.height_data[i] = ("weight", committed[i] / median)
        height -= self.band
        px = height * float(change.rstrip("%")) / 100 if change.endswith("%") else float(change)
        if not self.is_tabbed(column):
            px = min(px, height - sum(max(1, self.min_height.get(i, 1)) for i in column if i != ident))
        self.height_data[ident] = ("fixed", round(max(1.0, px, self.min_height.get(ident, 1))))  # Niri clamps it too

    def reset_height(self, column, ident):
        for i in (column if self.is_tabbed(column) else [ident]):
            self.height_data[i] = ("weight", 1.0)

    def joined(self, ident, column):
        """``ident`` joined ``column`` (window IDs, itself included), or left one for a column of its own."""
        self.height_data[ident] = ("weight", 1.0)
        if self.is_tabbed([i for i in column if i != ident]):
            self.tabbed.add(ident)
        else:
            self.tabbed.discard(ident)

    def toggle_tabbed(self, column):
        if self.is_tabbed(column):
            self.tabbed -= set(column)
        else:
            self.tabbed |= set(column)


class FakeNiri(Heights):
    def __init__(self, columns, apps, active, output="Virtual-1", workspace=1):
        self.columns = [list(c) for c in columns]  # window IDs, top to bottom
        self.apps = dict(apps)
        self.active = active
        self.output = output
        self.workspace = workspace
        self.widths = {}  # a window's width, in percent of the output
        self.logical = {"width": 1000, "height": 700}  # the output's logical size; Flow's Niri has no gaps
        self.floating = []
        self.shell_has_keyboard = False  # Desk, a launcher or the overview holds the keyboard
        self.tiled_active = active  # Niri remembers the active column while a floating window has focus
        self.opened_from = {}  # a new window remembers the column it was opened from
        self.log = []
        self.fail_on = None
        self.init_heights()

    def column_of(self, ident):
        return next(i for i, column in enumerate(self.columns) if ident in column)

    def tile_height(self, ident):
        return self.committed(self.columns[self.column_of(ident)], self.logical["height"])[ident]

    def snapshot(self):
        self.reads += 1
        windows = []
        for c, column in enumerate(self.columns, 1):
            for r, ident in enumerate(column, 1):
                width = self.widths.get(ident, 50.0) * self.logical["width"] / 100
                windows.append({"id": ident, "app_id": self.apps[ident], "title": self.apps[ident],
                                "workspace_id": self.workspace, "is_floating": False,
                                "is_focused": ident == self.active and not self.shell_has_keyboard,
                                "layout": {"pos_in_scrolling_layout": [c, r],
                                           "tile_size": [width, self.tile_height(ident)]}})
        for ident in self.floating:
            windows.append({"id": ident, "app_id": self.apps[ident], "title": self.apps[ident],
                            "workspace_id": self.workspace, "is_floating": True,
                            "is_focused": ident == self.active and not self.shell_has_keyboard,
                            "layout": {"pos_in_scrolling_layout": None, "tile_size": [576, 480]}})
        return {"id": self.workspace, "active_window_id": self.active, "output": self.output,
                "is_focused": True, "is_active": True}, windows

    def display_state(self):
        return {self.output: {"logical": dict(self.logical)}}, [self.snapshot()[0]]

    def after_active_column(self):
        tiled = [i for column in self.columns for i in column]
        return self.column_of(self.tiled_active) + 1 if self.tiled_active in tiled else len(self.columns)

    def open_window(self, ident, app):
        """A new window opens in its own column after the active column, even under a floating window."""
        self.apps[ident] = app
        self.columns.insert(self.after_active_column(), [ident])
        self.opened_from[ident] = self.tiled_active
        self.active = self.tiled_active = ident

    def __call__(self, *args):
        self.log.append(args)
        if self.fail_on and self.fail_on(args):
            raise OSError("Niri stopped")
        if args[0] != "action":
            return "{}"
        name, rest = args[1], args[2:]
        ident = int(rest[rest.index("--id") + 1]) if "--id" in rest else self.active
        if name == "focus-window":
            self.active = ident
            if ident not in self.floating:
                self.tiled_active = ident
                self.opened_from.clear()
        elif name == "focus-tiling":
            self.active = self.tiled_active
        elif name == "move-window-to-floating" and ident not in self.floating:
            c = self.column_of(ident)
            self.columns[c].remove(ident)
            if not self.columns[c]:
                self.columns.pop(c)
            self.floating.append(ident)
            if self.tiled_active == ident:
                # Niri returns to the column a new window was opened from, else the one taking its place.
                origin = self.opened_from.get(ident)
                if origin in [i for column in self.columns for i in column]:
                    self.tiled_active = origin
                else:
                    self.tiled_active = self.columns[min(c, len(self.columns) - 1)][0] if self.columns else None
        elif name == "move-window-to-tiling" and ident in self.floating:
            self.floating.remove(ident)
            self.columns.insert(self.after_active_column(), [ident])
            if self.active == ident:
                self.tiled_active = ident
        elif name == "close-window":
            if ident in self.floating:
                self.floating.remove(ident)
                if self.active == ident:
                    self.active = self.tiled_active
            else:
                c = self.column_of(ident)
                self.columns[c].remove(ident)
                if not self.columns[c]:
                    self.columns.pop(c)
                if self.active == ident:
                    self.active = self.tiled_active = self.columns[0][0] if self.columns else None
        elif name.startswith("consume-or-expel-window-"):
            left = name.endswith("left")
            c = self.column_of(ident)
            if len(self.columns[c]) > 1:
                self.columns[c].remove(ident)
                self.columns.insert(c if left else c + 1, [ident])
                self.joined(ident, [ident])
            else:
                target = c - 1 if left else c + 1
                if 0 <= target < len(self.columns):
                    self.columns.pop(c)
                    self.columns[target if left else c].append(ident)
                    self.joined(ident, self.columns[target if left else c])
        elif name == "consume-window-into-column":
            c = self.column_of(self.active)
            if c + 1 < len(self.columns):
                moved = self.columns[c + 1].pop(0)
                self.columns[c].append(moved)
                self.joined(moved, self.columns[c])
                if not self.columns[c + 1]:
                    self.columns.pop(c + 1)
        elif name == "set-window-height" and ident not in self.floating:
            self.set_height(self.columns[self.column_of(ident)], ident, rest[-1], self.logical["height"])
        elif name == "reset-window-height" and ident not in self.floating:
            self.reset_height(self.columns[self.column_of(ident)], ident)
        elif name == "toggle-column-tabbed-display":
            self.toggle_tabbed(self.columns[self.column_of(self.active)])
        elif name == "move-column-to-index":
            c = self.column_of(self.active)
            column = self.columns.pop(c)
            self.columns.insert(int(rest[0]) - 1, column)
        elif name in ("move-column-left", "move-column-right"):
            c = self.column_of(self.active)
            t = c + (-1 if name.endswith("left") else 1)
            if 0 <= t < len(self.columns):
                self.columns[c], self.columns[t] = self.columns[t], self.columns[c]
        elif name in ("move-window-up", "move-window-down"):
            column = self.columns[self.column_of(self.active)]
            r = column.index(self.active)
            t = r + (-1 if name.endswith("up") else 1)
            if 0 <= t < len(column):
                column[r], column[t] = column[t], column[r]
        elif name == "set-window-width" and ident not in self.floating:
            self.widths[ident] = float(rest[-1].rstrip("%"))
        return ""

    def layout(self):
        return [[self.apps[i] for i in column] for column in self.columns]


class MultiNiri(Heights):
    """Niri with several outputs, each showing one workspace of columns (window IDs, top to bottom).

    Moving a column to another monitor inserts it after that monitor's active column and focuses it,
    as Niri does; the source monitor activates the column before the one that left.
    """

    def __init__(self, layout, apps, focused, outputs):
        self.outputs = outputs
        self.workspace_ids = {name: index for index, name in enumerate(layout, 1)}
        self.columns = {name: [list(c) for c in columns] for name, columns in layout.items()}
        self.active = {name: (columns[0][0] if columns else None) for name, columns in self.columns.items()}
        self.apps = dict(apps)
        self.focused_output = self.output_of(focused)
        self.active[self.focused_output] = focused
        self.widths = {}
        self.minimum = {}  # an app's minimum width, in percent of its output
        self.shell_has_keyboard = False
        self.log = []
        self.fail_on = None
        self.init_heights()

    def column_list(self, ident):
        name = self.output_of(ident)
        return self.columns[name][self.column_of(name, ident)], self.outputs[name]["logical"].get("height", 700)

    def output_of(self, ident):
        return next(name for name, columns in self.columns.items() if any(ident in c for c in columns))

    def column_of(self, name, ident):
        return next(i for i, column in enumerate(self.columns[name]) if ident in column)

    def workspaces(self):
        return [{"id": self.workspace_ids[name], "output": name, "is_active": True,
                 "is_focused": name == self.focused_output, "active_window_id": self.active[name]}
                for name in self.columns]

    def snapshot(self):
        self.reads += 1
        windows = []
        for name, columns in self.columns.items():
            for c, column in enumerate(columns, 1):
                for r, ident in enumerate(column, 1):
                    windows.append({"id": ident, "app_id": self.apps[ident], "title": self.apps[ident],
                                    "workspace_id": self.workspace_ids[name], "is_floating": False,
                                    "is_focused": (name == self.focused_output and ident == self.active[name]
                                                   and not self.shell_has_keyboard),
                                    "layout": {"pos_in_scrolling_layout": [c, r],
                                               "tile_size": [self.widths.get(ident, 50.0)
                                                             * self.outputs[name]["logical"]["width"] / 100,
                                                             self.committed(*self.column_list(ident))[ident]]}})
        return next(w for w in self.workspaces() if w["is_focused"]), windows

    def display_state(self):
        return self.outputs, self.workspaces()

    def take_column(self, name, index):
        column = self.columns[name].pop(index)
        remaining = self.columns[name]
        self.active[name] = remaining[max(0, index - 1)][0] if remaining else None
        return column

    def insert_after_active(self, name, column):
        active = self.active[name]
        index = self.column_of(name, active) + 1 if active is not None else 0
        self.columns[name].insert(index, column)
        self.active[name] = column[0]
        self.focused_output = name

    def __call__(self, *args):
        self.log.append(args)
        if self.fail_on and self.fail_on(args):
            raise OSError("Niri stopped")
        if args[0] != "action":
            return "{}"
        name, rest = args[1], args[2:]
        ident = int(rest[rest.index("--id") + 1]) if "--id" in rest else None
        if name == "focus-window":
            self.focused_output = self.output_of(ident)
            self.active[self.focused_output] = ident
        elif name == "focus-monitor":
            self.focused_output = rest[0]
        elif name == "move-column-to-monitor":
            source = self.focused_output
            column = self.take_column(source, self.column_of(source, self.active[source]))
            self.insert_after_active(rest[0], column)
        elif name == "move-column-to-index":
            out = self.focused_output
            column = self.columns[out].pop(self.column_of(out, self.active[out]))
            self.columns[out].insert(int(rest[0]) - 1, column)
        elif name == "set-window-width":
            self.widths[ident] = max(float(rest[-1].rstrip("%")), self.minimum.get(ident, 0))
        elif name.startswith("consume-or-expel-window-"):
            out, left = self.output_of(ident), name.endswith("left")
            columns = self.columns[out]
            c = self.column_of(out, ident)
            if len(columns[c]) > 1:
                columns[c].remove(ident)
                columns.insert(c if left else c + 1, [ident])
                self.joined(ident, [ident])
            elif 0 <= (c - 1 if left else c + 1) < len(columns):
                columns.pop(c)
                columns[c - 1 if left else c].append(ident)
                self.joined(ident, columns[c - 1 if left else c])
        elif name == "set-window-height":
            column, height = self.column_list(ident)
            self.set_height(column, ident, rest[-1], height)
        elif name == "reset-window-height":
            self.reset_height(self.column_list(ident)[0], ident)
        return ""

    def layout(self):
        return {name: [[self.apps[i] for i in column] for column in columns]
                for name, columns in self.columns.items()}
