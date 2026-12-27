"""Adapt the approved flat v4 lookup to MealMentor's catalog interface."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.infrastructure.nutrition.catalog_v3 import nutrient_unit, parse_cell, scaled_nutrients
from app.infrastructure.nutrition.catalog_v4_labels import display_state, labels
from app.infrastructure.nutrition.nutrition_v4_lookup import Catalog, answer, context_prepared, normalize, split_state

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
        self.editor_names = {}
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
            title, _ = labels(row["food_key"], row["state"], row["state"], row["name_ru"], "exact")
            self.editor_names.setdefault(normalize(title), []).append(food_id)

    def candidate(self, food_id):
        row = self.rows[food_id]
        return {
            "food_id": food_id, "group_id": None, "state": row["state"],
            "name_ru": row["name_ru"], "name_en": row["name_en"], "facets": [],
        }

    def select_match(self, name, state, *, choice=None, context="manual"):
        row = self.rows.get(choice)
        if row and normalize(name) == normalize(row["name_en"]) and state == row["state"]:
            match = answer("exact", "Профиль выбран пользователем.", row)
        else:
            match = self.resolve(name, state, context)
            if row and choice in match["candidates"]:
                match = answer("exact", "Профиль выбран пользователем.", row)
        if row and match["status"] == "exact" and match["food_id"] == choice:
            match.update(selection_name=row["name_en"], selection_state=row["state"])
        return {
            **match, "group_id": None,
            "requested_state": self.requested_state(name, state),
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

    @staticmethod
    def requested_state(name, state):
        if state != "unknown":
            return state
        _, described = split_state(normalize(name))
        return next(iter(described)) if len(described) == 1 else state

    def _editor_option(self, food_id, name, state, status, reason=None):
        row = self.rows[food_id]
        key, source_state = row["food_key"], row["state"]
        title, basis = labels(key, state, source_state, row["name_ru"], status, name)
        return {
            "food_id": food_id, "name": name, "state": state, "source_state": source_state,
            "name_ru": title, "name_en": row["name_en"], "status": status, "estimate_basis": basis,
            "reason": reason,
            "calories_per_100g": scaled_nutrients(self.profiles[food_id], 100)["calories"]["value"],
        }

    def editor_options(self, name, state, *, current_food_id=None):
        # An existing row provides its product identity, independent of the localized label.
        # Typing a new query omits current_food_id and uses the ordinary manual lookup.
        match = self.resolve(name, state, "manual")
        requested = self.requested_state(name, state)
        current = self.rows.get(current_food_id)
        if current:
            options = [self._editor_option(row["food_id"], row["name_en"], row["state"], "exact")
                       for row in self.rows.values() if row["food_key"] == current["food_key"]]
            # Keep an explicitly requested proxy as a distinct, clearly labelled estimate.
            if (match["food_id"] == current_food_id and match["status"] == "estimated"
                    and requested not in {"unknown", "cooked"}
                    and display_state(current["food_key"], requested) != display_state(current["food_key"], current["state"])):
                options.append(self._editor_option(current_food_id, name, requested, "estimated", match["reason"]))
            return options

        editor_ids = self.editor_names.get(normalize(name), []) if state == "unknown" else []
        if match["status"] == "unresolved" and not editor_ids:
            return []
        food_ids = dict.fromkeys(editor_ids or [match["food_id"], *match["candidates"]])
        options = []
        for food_id in filter(None, food_ids):
            row = self.rows[food_id]
            key, source_state = row["food_key"], row["state"]
            is_proxy = (
                food_id == match["food_id"] and match["status"] == "estimated"
                and requested != "unknown" and display_state(key, requested) != display_state(key, source_state)
            )
            options.append(self._editor_option(
                food_id, name if is_proxy else row["name_en"], requested if is_proxy else source_state,
                "estimated" if is_proxy else "exact", match["reason"] if is_proxy else None,
            ))
        return options
