import math
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from ks_includes.screen_panel import ScreenPanel


class Panel(ScreenPanel):
    def __init__(self, screen, title):
        title = title or _("RackRunner")
        super().__init__(screen, title)

        self.menu = ["rackrunner_menu"]
        self.command_buttons = []
        self.sensor_widgets = {}
        self.latest_error = ""
        self.tool_sections = self._tool_sections()
        self.tool_buttons = {}
        self.stats_button = None
        self.extrude_button = None
        self.temperature_button = None
        self.cal_button = None

        self.current_tool = Gtk.Label(xalign=0.5, hexpand=True)
        self.filament_state = Gtk.Label(xalign=0.5, hexpand=True)
        self.nozzle_distance = Gtk.Label(xalign=0.5, hexpand=True)
        self.status = Gtk.Label(xalign=0.5, hexpand=True)
        self.error_button = self._gtk.Button(
            "notifications_important", _("Error"), "color1", scale=0.6
        )
        self.error_button.connect("clicked", self.show_latest_error)
        self.error_button.set_tooltip_text(_("View latest error"))
        self.error_button.set_no_show_all(True)
        self.error_button.hide()
        self.error_button.set_vexpand(False)

        status_row = Gtk.Grid(column_spacing=3, hexpand=True)
        status_row.attach(self.current_tool, 0, 0, 1, 1)
        status_row.attach(self.filament_state, 1, 0, 1, 1)
        status_row.attach(self.nozzle_distance, 2, 0, 1, 1)
        status_row.attach(self.status, 3, 0, 1, 1)

        links_row = Gtk.Box(homogeneous=True, spacing=3, vexpand=True)
        extrude_button = self._gtk.Button(
            "extruder", _("Extrude"), "color4", scale=0.6
        )
        extrude_button.connect("clicked", self.menu_item_clicked, {"panel": "extrude"})
        extrude_button.set_vexpand(True)
        self.extrude_button = extrude_button
        fix_state_button = self._gtk.Button("settings", _("Fix State"), "color2", scale=0.6)
        fix_state_button.connect("clicked", self.open_fix_state_menu)
        fix_state_button.set_vexpand(True)
        self.command_buttons.append(fix_state_button)
        temperature_button = self._gtk.Button(
            "heat-up", _("Temp"), "color3", scale=0.6
        )
        temperature_button.connect("clicked", self.menu_item_clicked, {"panel": "temperature"})
        temperature_button.set_vexpand(True)
        self.temperature_button = temperature_button
        links_row.add(extrude_button)
        links_row.add(fix_state_button)
        links_row.add(temperature_button)
        links_row.add(self.error_button)

        actions_row = Gtk.Grid(
            column_homogeneous=True,
            column_spacing=3,
            hexpand=True,
            vexpand=True,
        )
        cal_button = self._gtk.Button("settings", _("Calibration"), "color3", scale=0.6)
        cal_button.connect("clicked", self.load_menu, "calibration", _("Calibration"))
        cal_button.set_vexpand(False)
        self.cal_button = cal_button
        actions_row.attach(cal_button, 0, 0, 1, 1)
        stats_button = self._gtk.Button("clock", _("Stats"), "color2", scale=0.6)
        stats_button.connect("clicked", self.load_menu, "stats", _("Stats"))
        stats_button.set_vexpand(False)
        actions_row.attach(stats_button, 1, 0, 1, 1)
        self.stats_button = stats_button
        self.actions_row = actions_row

        self._create_tool_menus()

        self.sensor_row = Gtk.Box(homogeneous=True, spacing=5)
        self.sensor_names = self._get_sensor_names()
        if self.sensor_names:
            for sensor_name in self.sensor_names:
                sensor_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                sensor_label = Gtk.Label(
                    label=self._sensor_label(sensor_name),
                    halign=Gtk.Align.CENTER,
                )
                state_label = Gtk.Label(halign=Gtk.Align.CENTER)
                sensor_box.add(sensor_label)
                sensor_box.add(state_label)
                sensor_box.get_style_context().add_class("filament_sensor")
                self.sensor_row.add(sensor_box)
                self.sensor_widgets[sensor_name] = {
                    "box": sensor_box,
                    "state": state_label,
                }
                self.update_sensor(sensor_name)
        else:
            self.sensor_row.add(Gtk.Label(label=_("No RackRunner sensors configured")))

        grid = Gtk.Grid(row_spacing=4, hexpand=True, vexpand=True)
        grid.attach(status_row, 0, 0, 1, 1)
        grid.attach(links_row, 0, 1, 1, 1)
        grid.attach(actions_row, 0, 2, 1, 1)
        grid.attach(self.sensor_row, 0, 3, 1, 1)
        self.labels["rackrunner_menu"] = grid
        self.content.add(grid)

        self.update_status()
        self.set_command_buttons_enabled()

    def _tool_sections(self):
        sections = []
        for section in self._printer.get_config_section_list("rackrunner "):
            match = re.fullmatch(r"rackrunner\s+(\d+)", section)
            if match:
                sections.append((int(match.group(1)), section))
        return [section for _, section in sorted(sections)]

    def _create_tool_menus(self):
        # Calibration grid: custom layout with tall left button and right-side selectors
        cal_grid = Gtk.Grid(row_spacing=5, column_spacing=5)

        # Initialize estimate state
        sensor_names = self._get_sensor_names()
        self.estimate_sensor = sensor_names[0] if sensor_names else None
        self.estimate_is_load = True
        self.estimate_sensor_buttons = {}
        self.estimate_load_buttons = {}

        # Extruder-to-toolhead button: left side, tall (spans 2 rows)
        ext_th_button = self._gtk.Button(
            "settings", _("Estimate extruder to toolhead sensor distance"), "color3", scale=0.6
        )
        ext_th_button.connect("clicked", self.send_gcode, "RR_ESTIMATE_EXT_TH_SENSOR_DIST")
        ext_th_button.set_vexpand(True)
        cal_grid.attach(ext_th_button, 0, 0, 2, 1)

        # Sensor toggle buttons: right top
        if sensor_names:
            sensor_grid = Gtk.Grid()
            for column, sensor_name in enumerate(sensor_names):
                button = self._gtk.Button(label=self._sensor_label(sensor_name))
                button.set_direction(Gtk.TextDirection.LTR)
                button.connect("clicked", self.change_estimate_sensor, sensor_name)
                style = button.get_style_context()
                style.add_class("horizontal_togglebuttons")
                if column == 0:
                    style.add_class("horizontal_togglebuttons_active")
                sensor_grid.attach(button, column, 0, 1, 1)
                self.estimate_sensor_buttons[sensor_name] = button
            cal_grid.attach(sensor_grid, 0, 1, 1, 1)

        # Load/unload toggle buttons: right bottom
        load_grid = Gtk.Grid()
        for column, (is_load, label) in enumerate(
            ((True, _("Load")), (False, _("Unload")))
        ):
            button = self._gtk.Button(label=label)
            button.set_direction(Gtk.TextDirection.LTR)
            button.connect("clicked", self.change_estimate_load, is_load)
            style = button.get_style_context()
            style.add_class("horizontal_togglebuttons")
            if column == 0:
                style.add_class("horizontal_togglebuttons_active")
            load_grid.attach(button, column, 0, 1, 1)
            self.estimate_load_buttons[is_load] = button
        cal_grid.attach(load_grid, 0, 2, 1, 1)

        # Distance-to-sensor button: bottom, full width, taller
        dist_button = self._gtk.Button(
            "timer", _("Estimate distance to sensor"), "color2", scale=0.6
        )
        dist_button.connect("clicked", self.run_estimate_distance)
        dist_button.set_vexpand(True)
        cal_grid.attach(dist_button, 1, 1, 1, 2)

        cal_scroll = self._gtk.ScrolledWindow()
        cal_scroll.add(cal_grid)
        self.labels["calibration_menu"] = cal_scroll

        # TX grid: tool select commands, placed on the main screen
        tx_grid = Gtk.Grid(
            column_homogeneous=True,
            row_spacing=5,
            column_spacing=5,
        )
        tx_index = 0
        for section in self.tool_sections:
            tool_number = int(section.rsplit(" ", 1)[1])
            config = self._printer.get_config_section(section)
            if not isinstance(config, dict) or str(
                config.get("declare_tx", "True")
            ).lower() not in ("false", "0", "no"):
                button = self._add_menu_button(
                    tx_grid,
                    tx_index,
                    f"T{tool_number}",
                    "extruder",
                    "color3",
                    f"T{tool_number}",
                )
                self.tool_buttons[f"T{tool_number}"] = button
                tx_index += 1

        self.tool_buttons["TNONE"] = self._add_menu_button(
            tx_grid, tx_index, "TNONE", "toolchanger", "color1", "TNONE"
        )
        tx_index += 1

        self.actions_row.attach(tx_grid, 2, 0, 1, 1)

        # Stats viewer: displays total swaps, streak, and averages
        stats_box = self._create_stats_viewer()
        stats_scroll = self._gtk.ScrolledWindow()
        stats_scroll.add(stats_box)
        self.labels["stats_menu"] = stats_scroll

    def _create_stats_viewer(self):
        """Create a stats viewer panel showing swap timing statistics."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, vexpand=True)

        # Title
        title = Gtk.Label(label=_("RackRunner Swap Statistics"), halign=Gtk.Align.CENTER)
        title.get_style_context().add_class("panel-title")
        box.pack_start(title, False, False, 10)

        # Total swaps and streak row
        stats_row = Gtk.Grid(column_homogeneous=True, column_spacing=10, row_spacing=10)
        self.stats_labels = {}

        stat_items = [
            ("total_swaps", _("Total Swaps"), "--"),
            ("successful_streak", _("Success Streak"), "--"),
            ("avg_pre_unload", _("Avg Pre-unload"), "--"),
            ("avg_unload", _("Avg Unload"), "--"),
            ("avg_load", _("Avg Load"), "--"),
            ("avg_swap", _("Avg Swap"), "--"),
            ("avg_total", _("Avg Total"), "--"),
        ]

        for i, (key, label_text, default) in enumerate(stat_items):
            row = i // 2
            col = i % 2
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            label = Gtk.Label(label=label_text, halign=Gtk.Align.CENTER)
            label.get_style_context().add_class("stat-label")
            value = Gtk.Label(label=default, halign=Gtk.Align.CENTER)
            value.get_style_context().add_class("stat-value")
            cell.pack_start(label, False, False, 0)
            cell.pack_start(value, False, False, 0)
            stats_row.attach(cell, col, row, 1, 1)
            self.stats_labels[key] = value

        box.pack_start(stats_row, False, False, 10)

        return box

    def _refresh_stats(self, widget):
        """Refresh the stats display from printer status."""
        data = self._printer.get_stat("rackrunner")
        if not isinstance(data, dict) or "stats" not in data:
            return
        stats = data["stats"]
        self.stats_labels["total_swaps"].set_text(str(stats.get("total_swaps", 0)))
        self.stats_labels["successful_streak"].set_text(str(stats.get("successful_streak", 0)))
        avg = stats.get("averages", {})
        self.stats_labels["avg_pre_unload"].set_text(f"{avg.get('pre_unload', 0.0):.2f}s")
        self.stats_labels["avg_unload"].set_text(f"{avg.get('unload', 0.0):.2f}s")
        self.stats_labels["avg_load"].set_text(f"{avg.get('load', 0.0):.2f}s")
        self.stats_labels["avg_swap"].set_text(f"{avg.get('swap', 0.0):.2f}s")
        self.stats_labels["avg_total"].set_text(f"{avg.get('total', 0.0):.2f}s")

    def open_fix_state_menu(self, _widget):
        rackrunner_state = self._printer.get_stat("rackrunner")
        if not isinstance(rackrunner_state, dict):
            rackrunner_state = {}

        has_selected_tool = "selected_tool" in rackrunner_state
        selected_tool = rackrunner_state.get("selected_tool")
        selected_tool_id = None
        if has_selected_tool:
            selected_tool_id = "none" if selected_tool is None else str(selected_tool)

        tool_options = [("none", _("None"))]
        for section in self.tool_sections:
            tool_number = int(section.rsplit(" ", 1)[1])
            tool_options.append((str(tool_number), f"T{tool_number}"))
        if selected_tool_id is not None and all(
            tool_id != selected_tool_id for tool_id, _ in tool_options
        ):
            tool_options.append((selected_tool_id, f"T{selected_tool_id}"))

        toolgrid = Gtk.Grid()
        tool_buttons = {}
        selected_tool_button = None
        for column, (tool_id, label) in enumerate(tool_options):
            tool_buttons[tool_id] = self._gtk.Button(label=label)
            tool_buttons[tool_id].set_direction(Gtk.TextDirection.LTR)
            # tool_buttons[tool_id].set_vexpand(False)
            tool_buttons[tool_id].connect(
                "clicked", self.change_fix_state_tool, tool_id
            )
            style = tool_buttons[tool_id].get_style_context()
            style.add_class("horizontal_togglebuttons")
            if tool_id == selected_tool_id:
                style.add_class("horizontal_togglebuttons_active")
                selected_tool_button = tool_buttons[tool_id]
            toolgrid.attach(tool_buttons[tool_id], column, 0, 1, 1)

        has_loaded_state = "is_extruder_loaded" in rackrunner_state
        is_loaded = rackrunner_state.get("is_extruder_loaded")
        if selected_tool_id == "none":
            is_loaded = False
            has_loaded_state = True
        load_state_grid = Gtk.Grid()
        selected_load_button = None
        loaded_buttons = {}
        for column, (loaded, label) in enumerate(
            ((True, _("Load")), (False, _("Unload")))
        ):
            load_button = self._gtk.Button(label=label)
            load_button.set_direction(Gtk.TextDirection.LTR)
            load_button.connect("clicked", self.change_fix_state_loaded, loaded)
            load_button.set_sensitive(selected_tool_id != "none")
            style = load_button.get_style_context()
            style.add_class("horizontal_togglebuttons")
            if has_loaded_state and loaded == is_loaded:
                style.add_class("horizontal_togglebuttons_active")
                selected_load_button = load_button
            load_state_grid.attach(load_button, column, 0, 1, 1)
            loaded_buttons[loaded] = load_button

        nozzle_distance = Gtk.Entry(hexpand=True)
        nozzle_distance.set_placeholder_text(_("Keep current"))
        nozzle_distance.set_input_purpose(Gtk.InputPurpose.NUMBER)
        last_nozzle_distance = rackrunner_state.get("last_nozzle_dist")
        if last_nozzle_distance is not None:
            nozzle_distance.set_text(str(last_nozzle_distance))
        # Like the other entry fields in KlipperScreen (bed_mesh, network,
        # gcode_macros), let show_keyboard pack the keyboard into the base
        # panel content. Passing a custom box (the old dialog content area)
        # orphaned the keyboard: remove_keyboard() defaults to the base
        # panel everywhere else, so the pad's dismiss key stopped working.
        nozzle_distance.connect("touch-event", self.show_fix_state_keyboard)
        nozzle_distance.connect("button-press-event", self.show_fix_state_keyboard)
        nozzle_distance.connect("focus-out-event", self.hide_fix_state_keyboard)

        toolbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        toolbox.pack_start(Gtk.Label(label=_("Tool")), False, False, 0)
        toolbox.pack_start(toolgrid, False, False, 0)

        load_state_box = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=6,
        )
        load_state_box.add(
            Gtk.Label(label=_("Load state"), halign=Gtk.Align.START, hexpand=True)
        )
        load_state_box.add(load_state_grid)

        distance_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        distance_box.pack_start(
            Gtk.Label(
                label=_("Last nozzle distance (mm)"),
                halign=Gtk.Align.START,
            ),
            False,
            False,
            0,
        )
        distance_box.pack_start(nozzle_distance, False, False, 0)

        form = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=4,
            hexpand=True,
            vexpand=False,
        )
        form.pack_start(toolbox, False, False, 0)
        form.pack_start(load_state_box, False, False, 0)
        form.pack_start(distance_box, False, False, 0)

        self.fix_state_fields = {
            "tool": selected_tool_id,
            "tool_button": selected_tool_button,
            "loaded": is_loaded if has_loaded_state else None,
            "loaded_button": selected_load_button,
            "loaded_buttons": loaded_buttons,
            "nozzle_distance": nozzle_distance,
        }
        apply_button = self._gtk.Button(
            "complete", _("Apply"), "dialog-default", scale=0.6
        )
        apply_button.set_size_request(-1, self._gtk.dialog_buttons_height)
        apply_button.connect("clicked", self.apply_fix_state)
        cancel_button = self._gtk.Button(
            "cancel", _("Cancel"), "dialog-error", scale=0.6
        )
        cancel_button.set_size_request(-1, self._gtk.dialog_buttons_height)
        cancel_button.connect("clicked", self.cancel_fix_state)
        buttons_box = Gtk.Box(homogeneous=True, spacing=3)
        buttons_box.add(apply_button)
        buttons_box.add(cancel_button)

        # Show the form as a panel menu (like calibration/stats above)
        # instead of a modal dialog, so the entry's keyboard behaves like
        # every other keyboard in KlipperScreen. The action-bar back
        # button also leaves this menu via unload_menu().
        fix_state_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=4,
            hexpand=True,
            vexpand=True,
        )
        fix_state_box.pack_start(form, False, False, 0)
        fix_state_box.pack_end(buttons_box, False, False, 0)
        # Wrap the form in a ScrolledWindow (like the network panel's
        # add-network form and gcode_macros, the other keyboard panels):
        # show_keyboard() packs the keyboard into the base panel at half
        # the content height, and this form plus the dialog-height buttons
        # is taller than the half that remains. A plain box cannot shrink
        # below that minimum, so the base panel overflowed and the
        # keyboard's bottom rows were clipped off screen. A scrolled
        # window can shrink and scroll its content instead.
        fix_state_scroll = self._gtk.ScrolledWindow()
        fix_state_scroll.add(fix_state_box)
        self.fix_state_scroll = fix_state_scroll
        self.labels["fix_state_menu"] = fix_state_scroll
        self._screen.remove_keyboard()
        self.load_menu(None, "fix_state", _("Fix RackRunner State"))

    def show_fix_state_keyboard(self, entry, event=None):
        self._screen.show_keyboard(entry, event)
        # The keyboard takes the bottom half of the base panel, so give
        # the layout a tick to shrink the scroll viewport, then scroll
        # the entry into view (mirrors gcode_macros.show_keyboard).
        GLib.timeout_add(100, self._scroll_fix_state_to_entry, entry)

    def hide_fix_state_keyboard(self, entry=None, event=None):
        self._screen.remove_keyboard(entry, event)
        scroll = getattr(self, "fix_state_scroll", None)
        if scroll is not None:
            scroll.get_vadjustment().set_value(0)

    def _scroll_fix_state_to_entry(self, entry):
        scroll = getattr(self, "fix_state_scroll", None)
        content = scroll.get_child() if scroll is not None else None
        if content is None:
            return False
        coords = entry.translate_coordinates(content, 0, 0)
        if coords is None:
            return False
        adj = scroll.get_vadjustment()
        page = adj.get_page_size()
        value = adj.get_value()
        y = coords[1]
        height = entry.get_allocation().height
        if y < value:
            adj.set_value(y)
        elif y + height > value + page:
            adj.set_value(max(0, y + height - page))
        return False

    def _set_fix_state_loaded(self, is_loaded):
        buttons = self.fix_state_fields.get("loaded_buttons") or {}
        for loaded, load_button in buttons.items():
            if loaded == is_loaded:
                load_button.get_style_context().add_class(
                    "horizontal_togglebuttons_active"
                )
            else:
                load_button.get_style_context().remove_class(
                    "horizontal_togglebuttons_active"
                )
        self.fix_state_fields["loaded"] = is_loaded
        self.fix_state_fields["loaded_button"] = buttons.get(is_loaded)

    def _sync_fix_state_load_toggle(self):
        is_none = self.fix_state_fields.get("tool") == "none"
        buttons = self.fix_state_fields.get("loaded_buttons") or {}
        for load_button in buttons.values():
            load_button.set_sensitive(not is_none)
        if is_none:
            self._set_fix_state_loaded(False)

    def change_fix_state_tool(self, button, tool_id):
        selected_button = self.fix_state_fields["tool_button"]
        if selected_button is not None:
            selected_button.get_style_context().remove_class(
                "horizontal_togglebuttons_active"
            )
        button.get_style_context().add_class("horizontal_togglebuttons_active")
        self.fix_state_fields["tool"] = tool_id
        self.fix_state_fields["tool_button"] = button
        self._sync_fix_state_load_toggle()

    def change_fix_state_loaded(self, button, is_loaded):
        if self.fix_state_fields.get("tool") == "none":
            return
        selected_button = self.fix_state_fields["loaded_button"]
        if selected_button is not None:
            selected_button.get_style_context().remove_class(
                "horizontal_togglebuttons_active"
            )
        button.get_style_context().add_class("horizontal_togglebuttons_active")
        self.fix_state_fields["loaded"] = is_loaded
        self.fix_state_fields["loaded_button"] = button

    def _close_fix_state_menu(self):
        self._screen.remove_keyboard()
        self.unload_menu()

    def cancel_fix_state(self, _widget=None):
        self._close_fix_state_menu()

    def apply_fix_state(self, _widget=None):
        fields = self.fix_state_fields
        params = []
        selected_tool = fields["tool"]
        if selected_tool == "none":
            params.append("TOOL=-1")
        elif selected_tool is not None:
            params.append(f"TOOL={int(selected_tool)}")

        if selected_tool == "none":
            params.append("LOADED=0")
        else:
            is_loaded = fields["loaded"]
            if is_loaded is not None:
                params.append("LOADED=1" if is_loaded else "LOADED=0")

        distance_text = fields["nozzle_distance"].get_text().strip()
        if distance_text:
            try:
                distance = float(distance_text)
            except ValueError:
                self._screen.show_popup_message(
                    _("Enter a valid non-negative nozzle distance"), 3
                )
                return
            if not math.isfinite(distance) or distance < 0:
                self._screen.show_popup_message(
                    _("Enter a valid non-negative nozzle distance"), 3
                )
                return
            params.append(f"NOZZLE_DIST={distance:g}")

        self._close_fix_state_menu()
        command = "RR_SET_STATE"
        if params:
            command += " " + " ".join(params)
        self._screen._ws.api.gcode_script(command)

    def change_estimate_sensor(self, button, sensor_name):
        selected = self.estimate_sensor_buttons.get(self.estimate_sensor)
        if selected is not None:
            selected.get_style_context().remove_class(
                "horizontal_togglebuttons_active"
            )
        button.get_style_context().add_class("horizontal_togglebuttons_active")
        self.estimate_sensor = sensor_name

    def change_estimate_load(self, button, is_load):
        selected = self.estimate_load_buttons.get(self.estimate_is_load)
        if selected is not None:
            selected.get_style_context().remove_class(
                "horizontal_togglebuttons_active"
            )
        button.get_style_context().add_class("horizontal_togglebuttons_active")
        self.estimate_is_load = is_load

    def run_estimate_distance(self, widget):
        if not self.estimate_sensor:
            self._screen.show_popup_message(
                _("No RackRunner sensors configured"), 3
            )
            return
        command = (
            f"RR_ESTIMATE_DIST_TO_SENSOR "
            f"SENSOR={self.estimate_sensor} "
            f"LOAD={1 if self.estimate_is_load else 0}"
        )
        self.send_gcode(widget, command)

    def _add_menu_button(self, grid, index, label, icon, style, command=None, tooltip=None):
        button = self._gtk.Button(icon, label, style)
        button.set_vexpand(False)
        if command:
            button.connect("clicked", self.send_gcode, command)
            self.command_buttons.append(button)
        else:
            button.set_sensitive(False)
            if tooltip:
                button.set_tooltip_text(tooltip)
        grid.attach(button, index % 2, index // 2, 1, 1)
        return button

    def _get_sensor_names(self):
        config = self._printer.get_config_section("rackrunner")
        if not isinstance(config, dict):
            return []
        sensors = self._printer.get_filament_sensors()
        return list(
            dict.fromkeys(
                sensor
                for sensor in (
                    config.get("extruder_sensor"),
                    config.get("toolhead_sensor"),
                )
                if sensor and sensor in sensors
            )
        )

    @staticmethod
    def _sensor_label(sensor_name):
        name = sensor_name.rsplit(" ", 1)[-1].replace("_", " ")
        if name == "extruder":
            return _("Extruder Sensor")
        if name == "toolhead":
            return _("Toolhead Sensor")
        return f"{name.title()} {_('Sensor')}"

    def update_status(self):
        data = self._printer.get_stat("rackrunner")
        if not isinstance(data, dict) or "selected_tool" not in data:
            self.latest_error = ""
            self.set_current_tool("--")
            self.filament_state.set_text("--")
            self.nozzle_distance.set_text(_("Nozzle: --"))
            self.set_status(_("Unavailable"), "gray")
            self.error_button.hide()
            self._update_tool_buttons(None)
            return

        selected_tool = data["selected_tool"]
        tool_label = _("None") if selected_tool is None else f"T{selected_tool}"
        self.set_current_tool(tool_label)
        filament_state = _("Loaded") if data.get("is_extruder_loaded") else _("Unloaded")
        self.filament_state.set_text(filament_state)
        distance = data.get("last_nozzle_dist")
        distance_label = "--" if distance is None else f"{distance:.2f} mm"
        self.nozzle_distance.set_text(_("Nozzle: ") + distance_label)

        error = data.get("latest_error") or data.get("last_error") or data.get("error")
        self.latest_error = self._error_message(error)
        is_error = data.get("state") == "error" or bool(error)
        self.set_status(_("Error") if is_error else _("OK"), "red" if is_error else "green")
        if is_error:
            self.error_button.show()
        else:
            self.error_button.hide()

        self._update_tool_buttons(selected_tool)

    def _update_tool_buttons(self, selected_tool, during_print=False):
        """Grey out the button matching the selected tool.

        TNONE is greyed out when no tool is selected.
        During a print run (state == 'printing' and not 'paused'), all tool
        buttons are disabled so the user cannot change tools mid-print; the
        stats viewer remains usable.
        """
        printing = self._printer and self._printer.state == "printing" and self._printer.state != "paused"
        if printing:
            # During printing, disable every tool button (T0..TN) so the
            # user cannot switch tools while a job is running. The stats
            # viewer (not in self.tool_buttons) stays interactive.
            for label, button in self.tool_buttons.items():
                button.set_sensitive(False)
        else:
            enabled = self._printer.state in ("ready", "paused", "printing")
            selected_label = "TNONE" if selected_tool is None else f"T{selected_tool}"
            for label, button in self.tool_buttons.items():
                button.set_sensitive(enabled and label != selected_label)

    def set_current_tool(self, tool_label):
        escaped = GLib.markup_escape_text(tool_label)
        self.current_tool.set_markup(
            f'<span size="xx-large" weight="bold">{escaped}</span>'
        )

    def set_status(self, text, color):
        escaped = GLib.markup_escape_text(text)
        self.status.set_markup(
            f'<span foreground="{color}" weight="bold">{escaped}</span>'
        )

    @staticmethod
    def _error_message(error):
        if isinstance(error, dict):
            error = error.get("message", "")
        if isinstance(error, str):
            return error
        return _("No error details available")

    def update_sensor(self, sensor_name):
        if sensor_name not in self.sensor_widgets:
            return
        sensor = self._printer.get_stat(sensor_name)
        state_label = self.sensor_widgets[sensor_name]["state"]
        box = self.sensor_widgets[sensor_name]["box"]
        if not isinstance(sensor, dict) or "filament_detected" not in sensor:
            state_label.set_text(_("Unknown"))
            return
        if sensor.get("enabled") is False:
            state_label.set_text(_("Disabled"))
            box.get_style_context().remove_class("filament_sensor_detected")
            box.get_style_context().remove_class("filament_sensor_empty")
            return
        detected = bool(sensor["filament_detected"])
        state_label.set_text(_("Detected") if detected else _("Empty"))
        box.get_style_context().remove_class(
            "filament_sensor_empty" if detected else "filament_sensor_detected"
        )
        box.get_style_context().add_class(
            "filament_sensor_detected" if detected else "filament_sensor_empty"
        )

    def set_command_buttons_enabled(self):
        enabled = self._printer.state in ("ready", "paused", "printing")
        printing = self._printer and self._printer.state == "printing" and self._printer.state != "paused"

        if printing:
            # During printing (not paused), disable every button except stats
            # so the user cannot change tools or run actions mid-print.
            for button in self.command_buttons:
                button.set_sensitive(False)
            for button in (self.extrude_button, self.temperature_button, self.cal_button, self.error_button):
                if button is not None:
                    button.set_sensitive(False)
            # stats_button is deliberately left enabled.
        else:
            for button in self.command_buttons:
                if button in self.tool_buttons.values():
                    continue
                button.set_sensitive(enabled)
            for button in (self.extrude_button, self.temperature_button, self.cal_button, self.error_button):
                if button is not None:
                    button.set_sensitive(enabled)

    def activate(self):
        self.update_status()
        for sensor_name in self.sensor_names:
            self.update_sensor(sensor_name)
        self.set_command_buttons_enabled()
        if hasattr(self, 'stats_labels') and self.stats_labels:
            self._refresh_stats(None)

    def send_gcode(self, _widget, command):
        self._screen._ws.api.gcode_script(command)

    def show_latest_error(self, _widget):
        self._screen.show_popup_message(self.latest_error, 3)

    def process_update(self, action, data):
        if action != "notify_status_update":
            return
        if "rackrunner" in data:
            self.update_status()
            if "stats" in data["rackrunner"]:
                self._refresh_stats(None)
        for sensor_name in self.sensor_names:
            if sensor_name in data:
                self.update_sensor(sensor_name)
        self.set_command_buttons_enabled()