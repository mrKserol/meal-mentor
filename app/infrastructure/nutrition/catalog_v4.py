"""Adapt the approved flat v4 lookup to MealMentor's catalog interface."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.infrastructure.nutrition.catalog_v3 import nutrient_unit, parse_cell, scaled_nutrients
from app.infrastructure.nutrition.catalog_v4_labels import display_state, labels
from app.infrastructure.nutrition.nutrition_v4_lookup import Catalog, GROUND_BEEF_KEYS, answer, context_prepared, normalize, split_state

CATALOG_SHA256 = "7a8c86a9aeecd075b72c0711be9a615897297775ec452ec0b38b3d9cff01c640"

GENERIC_CHEESE = {"сыр", "cheese"}
GENERIC_SAUSAGES = {"сосиски", "сосиска", "сосиски мясные", "сосиски готовые", "sausage", "sausages",
                    "frankfurter", "frankfurters", "meat frankfurter"}
GENERIC_BEEF = {"ground beef", "beef mince", "minced beef", "говяжий фарш", "фарш говяжий"}
SAUSAGE_STATES = {"unknown": "готовые", "cooked": "готовые", "boiled": "варёные",
                  "fried": "жареные", "grilled": "на гриле", "baked": "запечённые",
                  "roasted": "запечённые", "as_sold": ""}



class NutritionCatalogV4(Catalog):
    provider = "v4"
    source = "nutrition_v4.csv"
    version = f"v4:{CATALOG_SHA256}"

    def __init__(self, path: Path):
        if hashlib.sha256(path.read_bytes()).hexdigest() != CATALOG_SHA256:
            raise ValueError(f"Nutrition v4 catalog SHA-256 mismatch: {path}")
        super().__init__(path)
        if len(self.rows) != 448:
            raise ValueError("Nutrition v4 must contain 448 distinct food IDs")
        columns = list(next(iter(self.rows.values())))
        self.fields = columns[columns.index("calories"):columns.index("water") + 1]
        if len(self.fields) != 74:
            raise ValueError("Nutrition v4 must contain 74 nutrient fields")
        self.empty_nutrients = {key: {"value": None, "unit": nutrient_unit(key)} for key in self.fields}
        self.profiles = {}
        self.editor_names = {}
        self.editor_terms = {}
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
            # Search hints belong to the editor only, never the automatic resolver.
            terms = [title, row["name_ru"], row["name_en"],
                     *json.loads(row["aliases_ru"]), *json.loads(row["aliases_en"])]
            source_name = row["source_name"]
            key = row["food_key"]
            if source_name.startswith("Cheese,") and not key.startswith("cottage_"):
                terms.extend((f"сыр {row['name_ru']}", f"cheese {row['name_en']}"))
            if source_name.startswith("Frankfurter,"):
                terms.extend((f"сосиски {row['name_ru']}", f"сосиска {row['name_ru']}",
                              f"sausage {row['name_en']}", f"sausages {row['name_en']}",
                              f"frankfurter {row['name_en']}", f"frankfurters {row['name_en']}"))
            if source_name.startswith(("Nuts,", "Peanuts,")) and key not in {"coconut_milk", "coconut_cream"}:
                terms.extend((f"орех {row['name_ru']}", f"орехи {row['name_ru']}",
                              f"nut {row['name_en']}", f"nuts {row['name_en']}"))
            self.editor_terms[food_id] = [tuple(normalize(term).split()) for term in terms]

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
        # Keep a vague recognition vague in the diary even when a representative
        # source profile is available. The ID and nutrient cells are still real.
        selected = self.rows.get(match["food_id"])
        base, _ = split_state(normalize(name))
        requested = self.requested_state(name, state)
        if selected and match["status"] == "estimated":
            key = selected["food_key"]
            if key == "gouda" and base in GENERIC_CHEESE:
                match.update(display_name_ru="Сыр (вид не уточнён)",
                             estimate_basis_ru="оценка по профилю «Гауда»")
            elif key == "frankfurter_generic" and base in GENERIC_SAUSAGES:
                adjective = SAUSAGE_STATES.get(requested, "")
                title = "Сосиски" + (f" {adjective}" if adjective else "") + " (вид не уточнён)"
                match.update(display_name_ru=title,
                             estimate_basis_ru=f"оценка по профилю «{selected['name_ru']}»")
            elif key == "date" and base in selected["typical"]:
                match.update(display_name_ru="Финики (сорт не уточнён)",
                             estimate_basis_ru=f"расчёт по профилю «{selected['name_ru']}»")
            elif base in selected["typical"]:
                title = None
                if key in GROUND_BEEF_KEYS and base in GENERIC_BEEF:
                    adjective = {"unknown": "готовый", "cooked": "готовый", "raw": "сырой",
                                 "fried": "жареный", "pan_browned": "обжаренный"}.get(requested, "")
                    title = "Говяжий фарш" + (f" {adjective}" if adjective else "")
                elif key == "milk_2":
                    title = "Молоко"
                elif key == "cottage_2":
                    title = "Зернёный творог"
                elif key == "muffin_plain":
                    title = "Кекс" if base == "кекс" else "Маффин"
                if title:
                    match.update(display_name_ru=title + " (вид не уточнён)",
                                 estimate_basis_ru=f"расчёт по профилю «{selected['name_ru']}»")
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

    def _partial_editor_options(self, name, state):
        """Offer actual profiles by whole words or word prefixes, not a new match."""
        words = normalize(name).split()
        if not words or any(len(word) < 2 for word in words):
            return []
        # An explicitly requested state must not broaden to unrelated preparations.
        if state != "unknown" or self.requested_state(name, state) != "unknown":
            return []
        ranked = []
        for food_id, terms in self.editor_terms.items():
            # A bare cheese category should not return a sauce containing cheese.
            if words in (["сыр"], ["cheese"]) and not self.rows[food_id]["source_name"].startswith("Cheese,"):
                continue
            if " ".join(words) in GENERIC_SAUSAGES and not self.rows[food_id]["source_name"].startswith("Frankfurter,"):
                continue
            scores = [
                sum(word in term for word in words)
                for term in terms
                if all(any(token.startswith(word) for token in term) for word in words)
            ]
            if scores:
                ranked.append((max(scores), food_id))
        # For a whole-word query, prefer whole words over mere prefixes:
        # "сыр" must not list every product described as "сырой".
        if len(words) == 1 and any(score == 1 for score, _ in ranked):
            ranked = [(score, food_id) for score, food_id in ranked if score == 1]
        ranked.sort(key=lambda item: (-item[0], normalize(self.rows[item[1]]["name_ru"]), item[1]))
        return [
            self._editor_option(food_id, self.rows[food_id]["name_en"],
                                self.rows[food_id]["state"], "exact")
            for _, food_id in ranked
        ]

    def editor_options(self, name, state, *, current_food_id=None):
        # An existing row provides its product identity, independent of the localized label.
        # Typing a new query omits current_food_id and uses the ordinary manual lookup.
        current = self.rows.get(current_food_id)
        term = normalize(name)
        # When editing a generic estimate show actual products, not just its default ID.
        if current and "вид не уточнен" in term:
            if current["food_key"] == "gouda":
                return self._partial_editor_options("сыр", "unknown")
            if current["food_key"] == "frankfurter_generic":
                return self._partial_editor_options("сосиски", "unknown")
        if current:
            base, _ = split_state(normalize(name.split(" (", 1)[0]))
            if base in current["typical"] or base in GENERIC_BEEF and current["food_key"] in GROUND_BEEF_KEYS:
                variants = self.index.get(base, {})
                if len({row["food_key"] for row in variants.values()}) > 1:
                    return [self._editor_option(r["food_id"], r["name_en"], r["state"], "exact")
                            for r in variants.values()]
        if not current and state == "unknown":
            if term in GENERIC_CHEESE:
                return self._partial_editor_options(term, "unknown")
            if term in GENERIC_SAUSAGES:
                return self._partial_editor_options("сосиски" if any(ord(ch) > 127 for ch in term) else "sausage", "unknown")
        match = self.resolve(name, state, "manual")
        requested = self.requested_state(name, state)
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
            return self._partial_editor_options(name, state)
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
