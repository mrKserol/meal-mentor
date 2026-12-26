"""Bilingual group and profile selection for the v3 nutrition catalog."""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict

import unicodedata


def normalize(text: str) -> str:
    result = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    result = re.sub(r"[’‘ʼ]", "'", result)
    result = re.sub(r"(?<=\d),(?=\d)", ".", result)
    result = re.sub(r"[-‐‑–—]+", " ", result)
    return " ".join(result.split())


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))

COOKED = {"cooked", "boiled", "baked", "fried", "grilled", "roasted", "poached", "sauteed",
          "pan_browned", "broiled", "steamed", "pan_broiled", "stewed", "braised"}
STARCH_BOILED_EQUIVALENCE = {"mm-group-rice", "mm-group-rice-noodles"}
GROUP_NEUTRAL = {
    "mm-group-lettuce": {"leaves", "leaf", "листовой", "листья"},
    "mm-group-chicken-breast": {"meat", "мясо"},
}
NORMAL_DEFAULTS = {
    ("mm-group-rice", "dry"): "4730",
    ("mm-group-rice", "cooked"): "6636",
    ("mm-group-rice", "boiled"): "6636",
    ("mm-group-lettuce", "raw"): "1176",
    ("mm-group-lettuce", "unknown"): "1176",
}
COMPOSITION_DEFAULTS = {
    ("mm-group-tuna", "variety:light_tuna", "medium:water"): "4523",
    ("mm-group-tuna", "variety:light_tuna", "medium:oil"): "3588",
    ("mm-group-butter", "salt:added"): "490",
    ("mm-group-butter", "salt:no_added"): "158",
}


def words(text):
    return tuple(re.findall(r"[^\W_]+(?:\.\d+)?%?", normalize(text)))


def equivalent_state(request, actual, gid):
    if request == "unknown" or request == actual or request == "cooked" and actual in COOKED:
        return True
    if request == "boiled" and actual == "cooked" and gid in STARCH_BOILED_EQUIVALENCE:
        return True
    return (request, actual) in {("raw", "unroasted"), ("canned", "pickled")}


def state_agrees(left, right, gid):
    return equivalent_state(left, right, gid) or equivalent_state(right, left, gid)


def answer(status, group=None, profile=None, *, alternatives=(), reason=""):
    return {
        "status": status, "group_id": group,
        "food_id": profile["food_id"] if profile else None, "state": profile["state"] if profile else None,
        "alternatives": list(dict.fromkeys(alternatives)), "editable": status == "estimated", "reason": reason,
    }


class GroupIndex:
    def __init__(self, path, *, semantic=None):
        self.semantic = semantic
        groups = read_csv(path / "nutrition_search_index.csv")
        self.groups = {row["group_id"]: row for row in groups}
        if len(self.groups) != len(groups) or "" in self.groups:
            raise ValueError("Duplicate or empty nutrition group ID")
        self.by_id = {}
        self.members = defaultdict(list)
        for link in read_csv(path / "food_group_mapping.csv"):
            if link["food_id"] in self.by_id or not link["food_id"] or link["group_id"] not in self.groups:
                raise ValueError("Invalid nutrition group mapping")
            link["facets"] = set(json.loads(link["facets"]))
            self.members[link["group_id"]].append(link)
            self.by_id[link["food_id"]] = link
        self.policy = json.loads((path / "food_group_policy.json").read_text())
        self.lexicon = defaultdict(list)
        for group in self.groups.values():
            gid = group["group_id"]
            for term in json.loads(group["aliases_en"]) + json.loads(group["aliases_ru"]):
                tokens = words(term)
                self.lexicon[tokens[0]].append((tokens, gid))
        self.terms = defaultdict(list)
        for code, phrases in self.policy["facet_phrases"].items():
            for phrase in phrases:
                tokens = words(phrase)
                self.terms[tokens[0]].append((tokens, code))
        for matches in self.terms.values():
            matches.sort(key=lambda item: (-len(item[0]), item[1]))

    def curated(self, query, state, context):
        exact = self.policy["curated_rules"].get(normalize(query), ())
        ranked = []
        for rule in exact:
            if rule["context"] and rule["context"] != context:
                continue
            states = rule["states"]
            if state in states:
                score = 2
            elif "any_compatible" in states and equivalent_state(state, rule["state"], rule["group_id"]):
                score = 1
            elif state == "unknown" and rule["food_id"] and rule["priority"] == 15:
                score = 0
            else:
                continue
            ranked.append(((rule["priority"], bool(rule["context"]), score), rule))
        if not ranked:
            return None
        threshold = max(rank for rank, _ in ranked)
        chosen = [rule for rank, rule in ranked if rank == threshold]
        signatures = {(rule["status"], rule["group_id"], rule["food_id"]) for rule in chosen}
        if len(signatures) > 1:
            parents = {rule["group_id"] for rule in chosen}
            return answer("needs_clarification", next(iter(parents)) if len(parents) == 1 else None,
                          alternatives=[rule["food_id"] for rule in chosen if rule["food_id"]],
                          reason="Для этого алиаса есть несколько профилей.")
        rule = chosen[0]
        result = answer(rule["status"], rule["group_id"], self.by_id.get(rule["food_id"]),
                        alternatives=rule["alternatives"], reason=rule["reason"])
        if rule["reason_code"] == "split_required":
            result["requires_split"] = True
        return result

    def parse_modifiers(self, tokens, gid):
        codes = set()
        index = 0
        while index < len(tokens):
            token = tokens[index]
            qty = re.fullmatch(r"(\d+(?:\.\d+)?)(%)?", token)
            if qty and (qty[2] or index + 1 < len(tokens) and tokens[index + 1] in {
                "percent", "процент", "процента", "процентов"
            }):
                codes.add(f"fat_percent:{float(qty[1]):g}")
                index += 1 if qty[2] else 2
                continue
            match = next(
                ((phrase, code) for phrase, code in self.terms.get(token, ())
                 if tokens[index:index + len(phrase)] == phrase), None
            )
            if match:
                phrase, code = match
                codes.add(code)
                index += len(phrase)
            elif gid == "mm-group-cola" and token in {"zero", "зеро"}:
                codes.add("sugar:sugar_free")
                index += 1
            elif token in GROUP_NEUTRAL.get(gid, ()):
                index += 1
            else:
                return None
        return codes

    def find_groups(self, query):
        tokens = words(query)
        candidates = []
        for start, token in enumerate(tokens):
            for alias, gid in self.lexicon.get(token, ()):
                if tokens[start:start + len(alias)] != alias:
                    continue
                remaining = tokens[:start] + tokens[start + len(alias):]
                codes = self.parse_modifiers(remaining, gid)
                if codes is None or (
                    "form:beverage" in codes and self.groups[gid]["category"] != "beverage"
                ):
                    continue
                if gid == "mm-group-lettuce" and "romaine" in alias:
                    codes.add("variety:romaine")
                candidates.append((len(alias), gid, frozenset(codes)))
        if not candidates:
            return []
        best = max(length for length, _, _ in candidates)
        return sorted({(gid, codes) for length, gid, codes in candidates if length == best},
                      key=lambda pair: (pair[0], sorted(pair[1])))

    def select(self, gid, constraints, state):
        inferred_states = {code.split(":")[1] for code in constraints if code.startswith("state:")}
        hard = "method:hard_boiled" in constraints
        if hard:
            inferred_states.add("boiled")
        requested = sorted(inferred_states | ({state} if state != "unknown" else set()))
        if len(requested) > 1 and set(requested) <= COOKED:
            requested = [value for value in requested if value != "cooked"]
        if len(requested) > 1 and any(not state_agrees(requested[0], other, gid) for other in requested[1:]):
            return answer("needs_clarification", gid, reason="Состояние в названии расходится с параметром запроса.")
        selected_state = requested[0] if requested else "unknown"
        modifiers = set(constraints) - {"form:plain"}
        modifiers = {code for code in modifiers if not code.startswith("state:")}
        candidates = self.compatible_members(gid, selected_state, modifiers)
        if gid == "mm-group-rice" and "grain:parboiled" not in modifiers:
            candidates = [p for p in candidates if "grain:parboiled" not in p["facets"]]
        ids = [row["food_id"] for row in candidates]
        if len(candidates) == 1:
            return answer("exact", gid, candidates[0], reason="Выбран единственный профиль с указанными признаками.")
        if not candidates:
            return answer("unresolved", gid, reason="Для группы не найден профиль с таким сочетанием признаков.")
        source_id = NORMAL_DEFAULTS.get((gid, selected_state))
        if not source_id:
            for (group, *required), representative in COMPOSITION_DEFAULTS.items():
                if group == gid and set(required) <= modifiers:
                    source_id = representative
                    break
        default = next((p for p in candidates if p["source_id"] == source_id), None)
        if default is not None:
            return answer("estimated", gid, default, alternatives=[fid for fid in ids if fid != default["food_id"]],
                          reason="Типовой профиль среди совместимых вариантов. Состав и обработку можно уточнить.")
        return answer("needs_clarification", gid, alternatives=ids,
                      reason="Для выбора профиля нужно уточнить состояние, состав или другой отличающий признак.")

    def compatible_members(self, gid, state, modifiers):
        return [
            profile for profile in self.members[gid]
            if equivalent_state(state, profile["state"], gid) and modifiers <= profile["facets"]
        ]

    def resolve(self, query, state="unknown", context=""):
        fixed = self.curated(query, state, context)
        if fixed is not None:
            return fixed
        matches = self.find_groups(query)
        if not matches:
            if self.semantic:
                return self.semantic(query, state)
            return answer("unresolved", reason="Группа не подтверждена.")
        if len(matches) > 1:
            alternatives = []
            for group_id, constraints in matches:
                match = self.select(group_id, constraints, state)
                alternatives.extend(match["alternatives"])
                if match["food_id"]:
                    alternatives.append(match["food_id"])
            return answer("needs_clarification", alternatives=alternatives,
                          reason="Подходят несколько групп или трактовок признаков.")
        gid, constraints = matches[0]
        return self.select(gid, constraints, state)
