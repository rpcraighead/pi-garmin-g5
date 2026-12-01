"""Common knob commands for the Pi and desktop applications."""

KNOB_COMMANDS = {
    "BARO": ("sim/instruments/barometer_down", "sim/instruments/barometer_up"),
    "HDG": ("sim/autopilot/heading_down", "sim/autopilot/heading_up"),
    "ALT": ("sim/autopilot/altitude_down", "sim/autopilot/altitude_up"),
    "OBS": ("sim/radios/obs_HSI_down", "sim/radios/obs_HSI_up"),
}


def apply_knob_step(source, mode: str, direction: int) -> None:
    if direction != 0 and mode in KNOB_COMMANDS:
        source.send_cmnd(KNOB_COMMANDS[mode][direction > 0])
