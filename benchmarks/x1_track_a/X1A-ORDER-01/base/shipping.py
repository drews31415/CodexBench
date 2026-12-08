"""Shipping cost by parcel weight, with a free-shipping threshold.

``cost(weight, merchandise_total)``: free when ``merchandise_total`` reaches the threshold;
otherwise the first tier whose ``max_grams`` covers the weight, or the heaviest tier plus a
per-started-kilogram surcharge above it. ``split_by_weight`` spreads one shipping charge
over several parcels (used for multi-parcel labels).
"""

from decimal import Decimal

from money import ZERO, allocate, round_money, to_decimal


class ShippingTable:
    def __init__(self, tiers, surcharge_per_kg="0", free_threshold=None):
        parsed = sorted((int(grams), round_money(price)) for grams, price in tiers)
        if not parsed:
            raise ValueError("at least one tier is required")
        self.tiers = tuple(parsed)
        self.surcharge_per_kg = round_money(surcharge_per_kg)
        self.free_threshold = round_money(free_threshold) if free_threshold is not None else None

    def cost(self, weight_grams: int, merchandise_total) -> Decimal:
        if weight_grams <= 0:
            return ZERO
        if self.free_threshold is not None and to_decimal(merchandise_total) >= self.free_threshold:
            return ZERO
        for max_grams, price in self.tiers:
            if weight_grams <= max_grams:
                return price
        heaviest, price = self.tiers[-1]
        extra_kg = -(-(weight_grams - heaviest) // 1000)
        return price + self.surcharge_per_kg * extra_kg


def order_weight(catalog, lines: dict) -> int:
    return sum(catalog.get(sku).weight_grams * quantity for sku, quantity in lines.items())


def split_by_weight(cost, weights) -> list[Decimal]:
    """Shipping charge per parcel, proportional to parcel weight."""
    if not weights:
        return []
    if sum(weights) == 0:
        return [ZERO for _ in weights]
    return allocate(cost, weights)
