import math
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from ks_includes.screen_panel import ScreenPanel


class Panel(ScreenPanel):
    def __init__(self, screen, title):
        title = title or _("MechaSwap")
        super().__init__(screen, title)

        self.menu = ["mechaswap_menu"]
        self.command_buttons = []
        self.sensor_widgets = {}
        self.latest_error = ""
        self.tool_sections = self._tool_sections()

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

        links_row = Gtk.Box(homogeneous=True, spacing=3, vexpand=False)
        extrude_button = self._gtk.Button(
            "extruder", _("Extrude"), "color4", scale=0.6
        )
        extrude_button.connect("clicked", self.menu_item_clicked, {"panel": "extrude"})
        extrude_button.set_vexpand(False)
        fix_state_button = self._gtk.Button("settings", _("Fix State"), "color2", scale=0.6)
        fix_state_button.connect("clicked", self.open_fix_state_dialog)
        fix_state_button.set_vexpand(False)
        self.command_buttons.append(fix_state_button)
        temperature_button = self._gtk.Button(
            "heat-up", _("Temp"), "color3", scale=0.6
        )
        temperature_button.connect("clicked", self.menu_item_clicked, {"panel": "temperature"})
        temperature_button.set_vexpand(False)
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
        select_button = self._gtk.Button("toolchanger", _("Select"), "color3")
        select_button.connect("clicked", self.load_menu, "select", _("Select"))
        select_group = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=3,
            hexpand=True,
            vexpand=True,
        )
        select_group.add(select_button)
        unselect_button = self._gtk.Button("toolchanger", _("Unselect"), "color2")
        unselect_button.connect("clicked", self.send_gcode, "MS_DESELECT")
        select_group.add(unselect_button)
        self.command_buttons.append(unselect_button)
        actions_row.attach(select_group, 0, 0, 1, 1)
        actions_row.attach(
            self._create_main_action_group(
                "Rack",
                "rack_load",
                "rack_unload",
                "arrow-left",
                "arrow-right",
            ),
            1,
            0,
            1,
            1,
        )
        actions_row.attach(
            self._create_main_action_group(
                "Nozzle",
                "nozzle_load",
                "nozzle_unload",
                "extrude",
                "retract",
            ),
            2,
            0,
            1,
            1,
        )
        tx_button = self._gtk.Button("extruder", _("Tx"), "color3")
        tx_button.connect("clicked", self.load_menu, "tx", _("Tx"))
        actions_row.attach(tx_button, 3, 0, 1, 1)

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
            self.sensor_row.add(Gtk.Label(label=_("No MechaSwap sensors configured")))

        grid = Gtk.Grid(row_spacing=6, hexpand=True, vexpand=True)
        grid.attach(status_row, 0, 0, 1, 1)
        grid.attach(links_row, 0, 1, 1, 1)
        grid.attach(actions_row, 0, 2, 1, 1)
        grid.attach(self.sensor_row, 0, 3, 1, 1)
        self.labels["mechaswap_menu"] = grid
        self.content.add(grid)

        self.update_status()
        self.set_command_buttons_enabled()

    def _tool_sections(self):
        sections = []
        for section in self._printer.get_config_section_list("mechaswap "):
            match = re.fullmatch(r"mechaswap\s+(\d+)", section)
            if match:
                sections.append((int(match.group(1)), section))
        return [section for _, section in sorted(sections)]

    def _create_tool_menus(self):
        grids = {
            name: Gtk.Grid(
                row_homogeneous=True,
                column_homogeneous=True,
                row_spacing=5,
                column_spacing=5,
            )
            for name in (
                "select",
                "rack_load",
                "rack_unload",
                "nozzle_load",
                "nozzle_unload",
                "tx",
            )
        }
        tx_index = 0
        for index, section in enumerate(self.tool_sections):
            tool_number = int(section.rsplit(" ", 1)[1])
            self._add_menu_button(
                grids["select"],
                index,
                f"{_('Select')} T{tool_number}",
                "toolchanger",
                "color3",
                f"MS_SELECT T={tool_number}",
            )
            # Connect these placeholders to the future per-tool rack/nozzle commands.
            for menu_name in (
                "rack_load",
                "rack_unload",
                "nozzle_load",
                "nozzle_unload",
            ):
                self._add_menu_button(
                    grids[menu_name],
                    index,
                    f"T{tool_number}",
                    self._tool_action_icon(menu_name),
                    "color3" if menu_name in ("rack_load", "nozzle_load") else "color2",
                    tooltip=_("Future command not connected"),
                )

            config = self._printer.get_config_section(section)
            if not isinstance(config, dict) or str(
                config.get("declare_tx", "True")
            ).lower() not in ("false", "0", "no"):
                self._add_menu_button(
                    grids["tx"],
                    tx_index,
                    f"T{tool_number}",
                    "extruder",
                    "color3",
                    f"T{tool_number}",
                )
                tx_index += 1

        self._add_menu_button(
            grids["tx"], tx_index, "TNONE", "toolchanger", "color1", "TNONE"
        )

        if not self.tool_sections:
            for name in (
                "select",
                "rack_load",
                "rack_unload",
                "nozzle_load",
                "nozzle_unload",
            ):
                grids[name].attach(
                    Gtk.Label(label=_("No MechaSwap tools configured")),
                    0,
                    0,
                    2,
                    1,
                )

        for name, grid in grids.items():
            scroll = self._gtk.ScrolledWindow()
            scroll.add(grid)
            self.labels[f"{name}_menu"] = scroll

    @staticmethod
    def _tool_action_icon(menu_name):
        return {
            "rack_load": "arrow-left",
            "rack_unload": "arrow-right",
            "nozzle_load": "extrude",
            "nozzle_unload": "retract",
        }[menu_name]

    def _create_main_action_group(
        self, title, load_menu, unload_menu, load_icon, unload_icon
    ):
        group = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=3,
            hexpand=True,
            vexpand=True,
        )
        group.add(Gtk.Label(label=_(title), halign=Gtk.Align.CENTER))
        load_button = self._gtk.Button(load_icon, _("Load"), "color3", scale=0.6)
        load_button.connect(
            "clicked", self.load_menu, load_menu, _(title) + " " + _("Load")
        )
        unload_button = self._gtk.Button(unload_icon, _("Unload"), "color2", scale=0.6)
        unload_button.connect(
            "clicked", self.load_menu, unload_menu, _(title) + " " + _("Unload")
        )
        group.add(load_button)
        group.add(unload_button)
        return group

    def open_fix_state_dialog(self, _widget):
        mechaswap_state = self._printer.get_stat("mechaswap")
        if not isinstance(mechaswap_state, dict):
            mechaswap_state = {}

        has_selected_tool = "selected_tool" in mechaswap_state
        selected_tool = mechaswap_state.get("selected_tool")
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

        has_loaded_state = "is_extruder_loaded" in mechaswap_state
        is_loaded = mechaswap_state.get("is_extruder_loaded")
        load_state_grid = Gtk.Grid()
        selected_load_button = None
        for column, (loaded, label) in enumerate(
            ((True, _("Load")), (False, _("Unload")))
        ):
            load_button = self._gtk.Button(label=label)
            load_button.set_direction(Gtk.TextDirection.LTR)
            load_button.connect("clicked", self.change_fix_state_loaded, loaded)
            style = load_button.get_style_context()
            style.add_class("horizontal_togglebuttons")
            if has_loaded_state and loaded == is_loaded:
                style.add_class("horizontal_togglebuttons_active")
                selected_load_button = load_button
            load_state_grid.attach(load_button, column, 0, 1, 1)

        nozzle_distance = Gtk.Entry(hexpand=True)
        nozzle_distance.set_placeholder_text(_("Keep current"))
        nozzle_distance.set_input_purpose(Gtk.InputPurpose.NUMBER)
        last_nozzle_distance = mechaswap_state.get("last_nozzle_dist")
        if last_nozzle_distance is not None:
            nozzle_distance.set_text(str(last_nozzle_distance))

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
            "nozzle_distance": nozzle_distance,
        }
        buttons = [
            {
                "name": _("Apply"),
                "response": Gtk.ResponseType.APPLY,
                "style": "dialog-default",
            },
            {
                "name": _("Cancel"),
                "response": Gtk.ResponseType.CANCEL,
                "style": "dialog-error",
            },
        ]
        self._screen.remove_keyboard()
        dialog = self._gtk.Dialog(
            _("Fix MechaSwap State"), buttons, form, self.apply_fix_state
        )
        dialog_content = dialog.get_content_area()
        nozzle_distance.connect(
            "button-press-event", self._screen.show_keyboard, dialog_content
        )
        nozzle_distance.connect("touch-event", self._screen.show_keyboard, dialog_content)
        nozzle_distance.connect(
            "focus-out-event", self._screen.remove_keyboard, dialog_content
        )

    def change_fix_state_tool(self, button, tool_id):
        selected_button = self.fix_state_fields["tool_button"]
        if selected_button is not None:
            selected_button.get_style_context().remove_class(
                "horizontal_togglebuttons_active"
            )
        button.get_style_context().add_class("horizontal_togglebuttons_active")
        self.fix_state_fields["tool"] = tool_id
        self.fix_state_fields["tool_button"] = button

    def change_fix_state_loaded(self, button, is_loaded):
        selected_button = self.fix_state_fields["loaded_button"]
        if selected_button is not None:
            selected_button.get_style_context().remove_class(
                "horizontal_togglebuttons_active"
            )
        button.get_style_context().add_class("horizontal_togglebuttons_active")
        self.fix_state_fields["loaded"] = is_loaded
        self.fix_state_fields["loaded_button"] = button

    def apply_fix_state(self, dialog, response_id):
        if response_id != Gtk.ResponseType.APPLY:
            self._screen.remove_keyboard(box=dialog.get_content_area())
            self._gtk.remove_dialog(dialog)
            return

        fields = self.fix_state_fields
        params = []
        selected_tool = fields["tool"]
        if selected_tool == "none":
            params.append("TOOL=-1")
        elif selected_tool is not None:
            params.append(f"TOOL={int(selected_tool)}")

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

        self._screen.remove_keyboard(box=dialog.get_content_area())
        self._gtk.remove_dialog(dialog)
        command = "MS_SET_STATE"
        if params:
            command += " " + " ".join(params)
        self._screen._ws.api.gcode_script(command)

    def _add_menu_button(self, grid, index, label, icon, style, command=None, tooltip=None):
        button = self._gtk.Button(icon, label, style)
        if command:
            button.connect("clicked", self.send_gcode, command)
            self.command_buttons.append(button)
        else:
            button.set_sensitive(False)
            if tooltip:
                button.set_tooltip_text(tooltip)
        grid.attach(button, index % 2, index // 2, 1, 1)

    def _get_sensor_names(self):
        config = self._printer.get_config_section("mechaswap")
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
        data = self._printer.get_stat("mechaswap")
        if not isinstance(data, dict) or "selected_tool" not in data:
            self.latest_error = ""
            self.set_current_tool("--")
            self.filament_state.set_text("--")
            self.nozzle_distance.set_text(_("Nozzle: --"))
            self.set_status(_("Unavailable"), "gray")
            self.error_button.hide()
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
        for button in self.command_buttons:
            button.set_sensitive(enabled)

    def activate(self):
        self.update_status()
        for sensor_name in self.sensor_names:
            self.update_sensor(sensor_name)
        self.set_command_buttons_enabled()

    def send_gcode(self, _widget, command):
        self._screen._ws.api.gcode_script(command)

    def show_latest_error(self, _widget):
        self._screen.show_popup_message(self.latest_error, 3)

    def process_update(self, action, data):
        if action != "notify_status_update":
            return
        if "mechaswap" in data:
            self.update_status()
        for sensor_name in self.sensor_names:
            if sensor_name in data:
                self.update_sensor(sensor_name)
        self.set_command_buttons_enabled()