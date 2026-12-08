from unit_factors import scale_and_offset


def convert_temperature(value, from_unit, to_unit):
    from_scale, from_offset = scale_and_offset(from_unit)
    to_scale, to_offset = scale_and_offset(to_unit)
    celsius = value * from_scale + from_offset
    return (celsius - to_offset) / to_scale
