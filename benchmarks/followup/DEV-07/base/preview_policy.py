"""Select an explicit preview policy from high to low precedence."""


def select_value(name, layers):
    for layer in layers:
        if name in layer:
            return layer[name]
    return None
