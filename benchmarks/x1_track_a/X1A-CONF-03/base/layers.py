"""Configuration layers and how they merge.

Layers are merged in order; a later layer wins. Sections (dicts) merge key by key; any
other value, lists included, replaces the earlier one. The ``!unset`` marker
(``loader.UNSET``) is meant to remove a setting that an earlier layer made.
"""

from dataclasses import dataclass, field

from paths import copy_tree


@dataclass
class Layer:
    name: str
    tree: dict = field(default_factory=dict)


def merge(base, override):
    """A new tree: ``override`` merged over ``base`` (neither is changed)."""
    if isinstance(base, dict) and isinstance(override, dict):
        result = {key: copy_tree(value) for key, value in base.items()}
        for key, value in override.items():
            result[key] = merge(result[key], value) if key in result else copy_tree(value)
        return result
    return copy_tree(override)


class LayerStack:
    def __init__(self, layers=()):
        self.layers: list[Layer] = []
        for layer in layers:
            self.add(layer)

    def add(self, layer: Layer) -> None:
        if any(existing.name == layer.name for existing in self.layers):
            raise ValueError(f"duplicate layer: {layer.name}")
        self.layers.append(layer)

    def names(self) -> list[str]:
        return [layer.name for layer in self.layers]

    def resolve(self) -> dict:
        """All layers merged in order."""
        result: dict = {}
        for layer in self.layers:
            result = merge(result, layer.tree)
        return result

    def remove(self, name: str) -> Layer:
        layer = self.layer(name)
        self.layers.remove(layer)
        return layer

    def layer(self, name: str) -> Layer:
        for layer in self.layers:
            if layer.name == name:
                return layer
        raise KeyError(name)
