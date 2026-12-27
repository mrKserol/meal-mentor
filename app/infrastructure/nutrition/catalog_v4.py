"""Adapt the approved flat v4 lookup to MealMentor's catalog interface."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.infrastructure.nutrition.catalog_v3 import nutrient_unit, parse_cell
from app.infrastructure.nutrition.nutrition_v4_lookup import Catalog, answer, context_prepared

CATALOG_SHA256 = "b875babd464ad4d7c163a32d7d70541a2456839b08955dcf9f3356bf2ec8e395"


class NutritionCatalogV4(Catalog):
    provider = "v4"
    source = "nutrition_v4.csv"
    version = f"v4:{CATALOG_SHA256}"

    def __init__(self, path: Path):
        if hashlib.sha256(path.read_bytes()).hexdigest() != CATALOG_SHA256:
            raise ValueError(f"Nutrition v4 catalog SHA-256 mismatch: {path}")
        super().__init__(path)
        if len(self.rows) != 389:
            raise ValueError("Nutrition v4 must contain 389 distinct food IDs")
        columns = list(next(iter(self.rows.values())))
        self.fields = columns[columns.index("calories"):columns.index("water") + 1]
        if len(self.fields) != 74:
            raise ValueError("Nutrition v4 must contain 74 nutrient fields")
        self.empty_nutrients = {key: {"value": None, "unit": nutrient_unit(key)} for key in self.fields}
        self.profiles = {}
        for food_id, row in self.rows.items():
            raw_values = {key: row[key] or None for key in self.fields}
            if row["basis_g"] != "100":
                raise ValueError(f"Invalid nutrition basis for {food_id}")
            for key, raw in raw_values.items():
                if raw:
                    parse_cell(key, raw)
            self.profiles[food_id] = {
                "profile": self.candidate(food_id),
                "source_id": row["source_id"],
                "source_name": row["source_name"],
                "profile_source": row["source"],
                "per_100g": raw_values,
                "unconfirmed_zero_nutrients": json.loads(row["unconfirmed_zero_nutrients"]),
            }

    def candidate(self, food_id):
        row = self.rows[food_id]
        return {
            "food_id": food_id, "group_id": None, "state": row["state"],
            "name_ru": row["name_ru"], "name_en": row["name_en"], "facets": [],
        }

    def select_match(self, name, state, *, choice=None, context="manual"):
        match = self.resolve(name, state, context)
        if choice and choice in match["candidates"]:
            match = answer("exact", "Профиль выбран пользователем.", self.rows[choice],
                           candidates=[candidate for candidate in [match["food_id"], *match["candidates"]]
                                       if candidate and candidate != choice])
        return {
            **match, "group_id": None,
            "input_context": "prepared_dish" if context_prepared(context) else "manual",
        }

    def snapshot(self, match):
        return {
            **match,
            "version": self.version, "source": self.source,
            "candidates": [self.candidate(food_id) for food_id in match["candidates"]],
            **self.profiles.get(match["food_id"], {}),
        }

    def match(self, name, state, *, choice=None, context="manual"):
        return self.snapshot(self.select_match(name, state, choice=choice, context=context))
