"""Load the verified v3 catalog and resolve references to immutable nutrient profiles."""
from __future__ import annotations

import json
import hashlib
import logging
import re
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from threading import Lock

from app.core.config import NUTRITION_ENABLE_SEMANTIC
from app.infrastructure.nutrition.group_lookup import GroupIndex, answer, normalize, read_csv, words

logger = logging.getLogger(__name__)
STATUSES = {"exact", "estimated", "needs_clarification", "unresolved"}
CELL = re.compile(r"(\d+(?:\.\d+)?)\s*(g|mg|mcg|IU)?")
MICROGRAMS = set("""
folate folic_acid vitamin_a_rae carotene_alpha carotene_beta cryptoxanthin_beta
lutein_zeaxanthin lycopene vitamin_b12 vitamin_k selenium
""".split())
MILLIGRAMS = set("""
cholesterol sodium choline niacin pantothenic_acid riboflavin thiamin vitamin_b6
vitamin_c vitamin_e tocopherol_alpha calcium copper iron magnesium manganese
phosphorus potassium zinc fatty_acids_total_trans caffeine theobromine
""".split())


# Some source records share the generic animal entity and have no part facet.
# Require explicit wording for parts that materially differ from muscle meat.
PARTS = {
    "feet": ("feet", "лапки", "лапы"),
    "liver": ("liver", "печень"),
    "heart": ("heart", "сердце"),
    "kidney": ("kidney", "kidneys", "почки"),
    "gizzard": ("gizzard", "gizzards", "желудки"),
    "tongue": ("tongue", "язык"),
    "tripe": ("tripe", "рубец"),
    "sweetbread": ("sweetbread",),
    "brain": ("brain", "мозг"),
    "marrow": ("marrow",),
    "tail": ("oxtail", "tail", "хвост"),
    "fat": ("separable fat only", "suet", "tallow"),
    "offal": ("variety meats", "and by products", "offal", "субпродукты"),
    "manufacturing": ("manufacturing beef", "mechanically separated"),
}
QUERY_PART_TERMS = {"fat": ("fat", "жир")}
ANIMAL_GROUPS = {"mm-group-chicken", "mm-group-beef"}
ANIMAL_ADJECTIVES = {
    "куриные": "курица", "куриный": "курица", "куриная": "курица",
    "говяжьи": "говядина", "говяжий": "говядина", "говяжья": "говядина",
}



def nutrient_unit(field):
    if field == "calories":
        return "kcal"
    if field in {"vitamin_a", "vitamin_d"}:
        return "IU"
    if field in MICROGRAMS:
        return "mcg"
    if field in MILLIGRAMS:
        return "mg"
    return "g"


def parse_cell(field, raw):
    match = CELL.fullmatch(raw.strip())
    if not match:
        raise ValueError(f"Invalid master cell {field}={raw!r}")
    value, unit = match.groups()
    expected = nutrient_unit(field)
    if unit == expected or field == "vitamin_a" and unit == "mcg":
        return Decimal(value), unit
    if unit is None and (expected == "kcal" or Decimal(value) == 0):
        return Decimal(value), expected
    raise ValueError(f"Invalid unit for {field}: {unit!r}")


def scaled_nutrients(snapshot, grams):
    if not snapshot or not snapshot.get("per_100g"):
        return None
    factor = Decimal(str(grams)) / 100
    unknown = set(snapshot["unconfirmed_zero_nutrients"])
    result = {}
    for field, raw in snapshot["per_100g"].items():
        value, unit = parse_cell(field, raw) if raw else (None, nutrient_unit(field))
        result[field] = {
            "value": float(value * factor) if value is not None and field not in unknown else None,
            "unit": unit,
        }
    return result


class NutritionCatalogV3(GroupIndex):
    provider = "v3"

    def __init__(self, path: Path, *, semantic=NUTRITION_ENABLE_SEMANTIC):
        super().__init__(path, semantic=self.semantic_lookup if semantic else None)
        master = path / "nutrition_master.csv"
        digest = hashlib.sha256(master.read_bytes()).hexdigest()
        if digest != self.policy["master_sha256"]:
            raise ValueError("Nutrition master SHA-256 mismatch")
        if self.policy["version"] != 1:
            raise ValueError("Unsupported nutrition policy version")
        checksum = hashlib.sha256()
        for filename in ("nutrition_search_index.csv", "food_group_mapping.csv", "food_group_policy.json"):
            checksum.update(hashlib.sha256((path / filename).read_bytes()).digest())
        self.version = f'v3:{digest}:{checksum.hexdigest()}'
        self.master = {}
        self.parts = {}
        self.empty_nutrients = {}
        allowed = set()
        fields = []
        for row in read_csv(master):
            fid = row["food_id"]
            if not fid or fid in self.master or row["basis_g"] != "100":
                raise ValueError(f"Invalid nutrition profile {fid!r}")
            fields = list(row)[list(row).index("calories"):]
            if len(fields) != 74 or None in fields:
                raise ValueError("Expected 74 master nutrient columns")
            unknown = json.loads(row["unconfirmed_zero_nutrients"])
            if not set(unknown) <= set(fields):
                raise ValueError(f"Invalid unknown nutrient flag in {fid}")
            for field in fields:
                if row[field]:
                    value, _ = parse_cell(field, row[field])
                    if field in unknown and value != 0:
                        raise ValueError(f"Nonzero nutrient marked as unknown in {fid}")
            self.master[fid] = row
            if row["search_scope"] == "general" and row["tier"] in {"Core", "Extended"} and (
                row["source_id"] not in self.policy["excluded_master_source_ids"]
            ):
                allowed.add(fid)
        if not self.master:
            raise ValueError("Empty nutrition master")
        self.fields = tuple(fields)
        self.empty_nutrients = {k: {"value": None, "unit": nutrient_unit(k)} for k in self.fields}
        if allowed != self.by_id.keys():
            raise ValueError("Nutrition group mapping does not cover exactly the allowed profiles")
        for part, terms in PARTS.items():
            for term in (*terms, *QUERY_PART_TERMS.get(part, ())):
                tokens = words(term)
                self.terms[tokens[0]].append((tokens, f"part:{part}"))
        for matches in self.terms.values():
            matches.sort(key=lambda item: (-len(item[0]), item[1]))
        for fid, link in self.by_id.items():
            row = self.master[fid]
            if link["group_id"] in ANIMAL_GROUPS:
                name = f" {' '.join(words(row['source_name']))} "
                self.parts[fid] = {f"part:{part}" for part, terms in PARTS.items()
                                   if any(f" {term} " in name for term in terms)}
            if any(row[key] != link[key] for key in ("source_id", "state", "tier")):
                raise ValueError(f"Nutrition link metadata differs from master: {fid}")
            if f'state:{row["state"]}' not in link["facets"]:
                raise ValueError(f"Missing nutrition state facet: {fid}")
        for gid, group in self.groups.items():
            if not self.members.get(gid) or len(self.members[gid]) != int(group["profile_count"]):
                raise ValueError(f"Invalid profile count for {gid}")
        for rules in self.policy["curated_rules"].values():
            for rule in rules:
                gid, fid = rule["group_id"], rule["food_id"]
                if (
                    rule["status"] not in STATUSES
                    or (gid and gid not in self.groups)
                    or (fid and (fid not in allowed or self.by_id[fid]["group_id"] != gid))
                    or (bool(fid) != (rule["status"] in {"exact", "estimated"}))
                    or not set(rule["alternatives"]) <= allowed
                ):
                    raise ValueError("Invalid nutrition curated rule reference")
        self._semantic_index = None
        self._semantic_lock = Lock()
        self._resolve_cached = lru_cache(maxsize=4096)(super().resolve)

    def find_groups(self, query):
        tokens = words(query)
        if any(term in tokens for term in ANIMAL_ADJECTIVES):
            expanded = " ".join(ANIMAL_ADJECTIVES.get(token, token) for token in tokens)
            return super().find_groups(query) or super().find_groups(expanded)
        return super().find_groups(query)

    def compatible_members(self, gid, state, modifiers):
        if gid not in ANIMAL_GROUPS:
            return super().compatible_members(gid, state, modifiers)
        parts = {code for code in modifiers if code.startswith("part:")}
        candidates = super().compatible_members(gid, state, modifiers - parts)
        return [row for row in candidates if self._part_matches(row["food_id"], parts)]

    def _part_matches(self, food_id, requested):
        source_parts = self.parts.get(food_id, set())
        if not requested:
            return not source_parts
        if requested == {"part:offal"}:
            return bool(source_parts - {"part:fat", "part:tail", "part:feet", "part:manufacturing"})
        return requested <= source_parts

    def state(self, raw):
        if not isinstance(raw, str) or not raw.strip() or normalize(raw) == "unknown":
            return "unknown"
        state = normalize(raw).replace(" ", "_")
        if f"state:{state}" in self.policy["facet_labels"]:
            return state
        matches = {
            code.removeprefix("state:") for phrase, code in self.terms.get(words(raw)[0], ())
            if words(raw) == phrase and code.startswith("state:")
        } if words(raw) else set()
        return next(iter(matches)) if len(matches) == 1 else "invalid"

    def resolve(self, query, state="unknown", context=""):
        state = self.state(state)
        if state == "invalid":
            return answer("needs_clarification", reason="Уточните состояние продукта.")
        return self._resolve_cached(normalize(query), state, context)

    def semantic_lookup(self, query, state):
        from app.infrastructure.nutrition.semantic_search import SemanticSearch

        with self._semantic_lock:
            if self._semantic_index is None:
                rows = [(gid, f'{g["name_en"]} / {g["name_ru"]}') for gid, g in self.groups.items()]
                self._semantic_index = SemanticSearch(rows)
            shortlist = self._semantic_index.search(query, limit=8)
        # Embedding similarity alone cannot prove identity. Require a single minor
        # spelling correction and retain all the other words, including modifiers.
        tokens = words(query)
        matches = {}
        for gid, _ in shortlist:
            for aliases in (self.groups[gid]["aliases_en"], self.groups[gid]["aliases_ru"]):
                for alias in json.loads(aliases):
                    term = words(alias)
                    if len(term) != 1 or len(term[0]) < 5:
                        continue
                    for i, token in enumerate(tokens):
                        if token == term[0] or SequenceMatcher(None, token, term[0]).ratio() < 0.84:
                            continue
                        corrected = " ".join((*tokens[:i], term[0], *tokens[i + 1:]))
                        for group, constraints in self.find_groups(corrected):
                            if group == gid:
                                matches[(group, constraints)] = self.select(group, constraints, state)
        alternatives = []
        for match in matches.values():
            if match["food_id"]:
                alternatives.append(match["food_id"])
            alternatives.extend(match["alternatives"])
        if alternatives:
            group_ids = {group for group, _ in matches}
            return answer("needs_clarification", next(iter(group_ids)) if len(group_ids) == 1 else None,
                          alternatives=alternatives, reason="Проверьте предложенное название продукта.")
        return answer("unresolved", reason="Группа не подтверждена.")

    def candidate(self, food_id):
        row = self.master[food_id]
        link = self.by_id[food_id]
        return {
            "food_id": food_id, "group_id": link["group_id"], "state": row["state"],
            "name_ru": row["display_name_ru"], "name_en": row["display_name_en"],
            "facets": sorted(link["facets"] | self.parts.get(food_id, set())),
        }

    def snapshot(self, match):
        fid = match["food_id"]
        row = self.master.get(fid)
        result = {
            **match, "version": self.version, "source": "nutrition_master.csv",
            "candidates": [self.candidate(x) for x in match["alternatives"]],
        }
        if row:
            result.update(
                profile=self.candidate(fid), source_id=row["source_id"], source_name=row["source_name"],
                per_100g={key: row[key] for key in self.fields},
                unconfirmed_zero_nutrients=json.loads(row["unconfirmed_zero_nutrients"]),
            )
        return result

    def select_match(self, name, state, *, choice=None, context=""):
        match = self.resolve(name, state, context)
        if choice and choice in match["alternatives"] and not match.get("requires_split"):
            profile = self.by_id[choice]
            group = profile["group_id"]
            compatible_groups = {gid for gid, _ in self.find_groups(name)} if match["group_id"] != group else {group}
            if group in compatible_groups:
                return answer("exact", group, profile, reason="Профиль выбран пользователем.")
        return match

    def match(self, name, state, *, choice=None, context=""):
        return self.snapshot(self.select_match(name, state, choice=choice, context=context))
