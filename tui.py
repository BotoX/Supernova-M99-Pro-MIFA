#!/usr/bin/env python3
import can
from textual.app import App, ComposeResult
from textual.widgets import Button, Header, Footer, Label
from textual.containers import Grid

class SupernovaTUI(App):
    """A TUI to control and monitor the Supernova M99 Pro via CAN bus."""

    # Added styling for the display labels
    CSS = """
    Grid {
        grid-size: 2;
        padding: 1 2;
        grid-gutter: 1 2;
    }
    Button, Label {
        width: 100%;
        height: 3;
        content-align: center middle;
    }
    Label {
        background: $surface;
        color: $text;
        border: solid $secondary;
    }
    .btn-off {
        background: $error;
        color: white;
    }
    .btn-on {
        background: $success;
        color: white;
    }
    """

    def __init__(self):
        super().__init__()
        self.state = {
            "power": False,
            "brake": False,
            "high_beam": False,
            "low_beam_override": False,
            "speed_dependent": False,
            "battery_full": True,
            "speed": 0,
            "light_level": 0,
            "brightness": 0
        }

        # Initialize CAN Bus
        try:
            self.bus = can.interface.Bus(channel='can0', bustype='socketcan')
        except Exception as e:
            self.bus = None
            self.log(f"CAN Bus initialization failed: {e}")

    def compose(self) -> ComposeResult:
        """Create child widgets for the app."""
        yield Header(show_clock=True)
        with Grid():
            # Live Status Displays
            yield Label("Light Level: Waiting...", id="lbl_light_level")
            yield Label("Brightness: Waiting...", id="lbl_brightness")

            # Standard Controls
            yield Button("Power: OFF", id="btn_power", classes="btn-off")
            yield Button("Brake Light: OFF", id="btn_brake", classes="btn-off")
            yield Button("High Beam: OFF", id="btn_high_beam", classes="btn-off")
            yield Button("Low Beam Override: OFF", id="btn_low_beam", classes="btn-off")
            yield Button("Speed Dependent Light: OFF", id="btn_speed_dep", classes="btn-off")
            yield Button("Battery: FULL", id="btn_battery", classes="btn-on")

            # Speed Controls
            yield Button("Speed: 0 km/h", id="btn_speed_0", classes="btn-on")
            yield Button("Speed: 10 km/h", id="btn_speed_10", classes="btn-off")
            yield Button("Speed: 20 km/h", id="btn_speed_20", classes="btn-off")
            yield Button("Speed: 30 km/h", id="btn_speed_30", classes="btn-off")
        yield Footer()

    def on_mount(self):
        """Set up a polling interval to read incoming CAN messages."""
        self.set_interval(0.1, self.read_can_messages)

    def read_can_messages(self):
        """Non-blocking read of CAN bus to update UI status."""
        if not self.bus: return

        while True:
            msg = self.bus.recv(0.0)
            if msg is None:
                break

            # Parse 0x500 Status
            if msg.arbitration_id == 0x500 and len(msg.data) >= 3:
                # Update bits
                self.state["high_beam"] = bool(msg.data[1] & 0x01)
                self.state["low_beam_override"] = bool(msg.data[1] & 0x02)
                self.state["speed_dependent"] = bool(msg.data[1] & 0x04)

                # Update new byte fields
                self.state["light_level"] = msg.data[0]
                self.state["brightness"] = msg.data[2]
                # Low Beam turns on if brightness drops below 30%
                # and turns back off if brightness stays above 65% for ~10 seconds

                self.update_front_light_buttons()
                self.update_status_displays()

            # Parse 0x502 Brake Status
            elif msg.arbitration_id == 0x502 and len(msg.data) >= 1:
                self.state["brake"] = bool(msg.data[0] == 1)
                self.update_button("btn_brake", self.state["brake"], "Brake Light")

    def send_can_message(self, arb_id: int, data: list):
        """Helper to send CAN frames."""
        if self.bus:
            msg = can.Message(arbitration_id=arb_id, data=data, is_extended_id=False)
            self.bus.send(msg)

    def update_button(self, btn_id: str, is_on: bool, label_prefix: str):
        """Update a button's text and color based on boolean state."""
        btn = self.query_one(f"#{btn_id}", Button)
        btn.label = f"{label_prefix}: {'ON' if is_on else 'OFF'}"
        btn.remove_class("btn-off" if is_on else "btn-on")
        btn.add_class("btn-on" if is_on else "btn-off")

    def update_front_light_buttons(self):
        """Update the three buttons driven by 0x501 / 0x500 bits."""
        self.update_button("btn_high_beam", self.state["high_beam"], "High Beam")
        self.update_button("btn_low_beam", self.state["low_beam_override"], "Low Beam Override")
        self.update_button("btn_speed_dep", self.state["speed_dependent"], "Speed Dependent Light")

    def update_status_displays(self):
        """Update the read-only labels for Light Level and Brightness."""
        level = self.state["light_level"]
        level_str = "Daytime Running" if level == 0 else f"Low Beam Level {level}"

        lbl_light = self.query_one("#lbl_light_level", Label)
        lbl_light.update(f"Light Level: {level_str}")

        lbl_bright = self.query_one("#lbl_brightness", Label)
        lbl_bright.update(f"Brightness Sensor: {self.state['brightness']}%")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle UI button clicks."""
        btn_id = event.button.id

        if btn_id == "btn_power":
            self.state["power"] = not self.state["power"]
            self.update_button("btn_power", self.state["power"], "Power")
            self.send_can_message(0x400, [1 if self.state["power"] else 0])

        elif btn_id == "btn_brake":
            self.state["brake"] = not self.state["brake"]
            self.update_button("btn_brake", self.state["brake"], "Brake Light")
            self.send_can_message(0x503, [1 if self.state["brake"] else 0])

        elif btn_id in ["btn_high_beam", "btn_low_beam", "btn_speed_dep"]:
            if btn_id == "btn_high_beam":
                self.state["high_beam"] = not self.state["high_beam"]
            elif btn_id == "btn_low_beam":
                self.state["low_beam_override"] = not self.state["low_beam_override"]
            elif btn_id == "btn_speed_dep":
                self.state["speed_dependent"] = not self.state["speed_dependent"]

            self.update_front_light_buttons()

            data_byte = 0
            if self.state["high_beam"]: data_byte |= 0x01
            if self.state["low_beam_override"]: data_byte |= 0x02
            if self.state["speed_dependent"]: data_byte |= 0x04
            self.send_can_message(0x501, [data_byte])

        elif btn_id == "btn_battery":
            self.state["battery_full"] = not self.state["battery_full"]
            btn = self.query_one("#btn_battery", Button)

            if self.state["battery_full"]:
                btn.label = "Battery: FULL"
                btn.remove_class("btn-off")
                btn.add_class("btn-on")
                self.send_can_message(0x402, [100])
            else:
                btn.label = "Battery: LOW (<10%)"
                btn.remove_class("btn-on")
                btn.add_class("btn-off")
                self.send_can_message(0x402, [5])

        elif btn_id.startswith("btn_speed_"):
            speed_kmh = int(btn_id.split("_")[-1])

            # Update all speed buttons
            for s in [0, 10, 20, 30]:
                b = self.query_one(f"#btn_speed_{s}", Button)
                b.remove_class("btn-on" if s != speed_kmh else "btn-off")
                b.add_class("btn-on" if s == speed_kmh else "btn-off")

            speed_val = speed_kmh * 100 + 1
            speed_bytes = list(speed_val.to_bytes(2, byteorder='little'))
            self.send_can_message(0x201, speed_bytes)

if __name__ == "__main__":
    app = SupernovaTUI()
    app.run()
