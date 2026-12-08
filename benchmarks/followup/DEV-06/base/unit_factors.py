_SCALES = {
    "C": (1.0, 0.0),
    "F": (5 / 9, -32 * 5 / 9),
    "K": (1.0, -273.15),
}


def scale_and_offset(unit):
    return _SCALES[unit]
