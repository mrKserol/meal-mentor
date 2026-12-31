"""Standard-library resolver for the single nutrition_v4.csv catalog."""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

COOKED = frozenset({"cooked", "boiled", "baked", "fried", "grilled", "roasted", "poached",
                    "sauteed", "pan_browned", "broiled", "steamed", "pan_broiled", "stewed", "braised"})
DRY_OR_RAW = frozenset({"dry", "raw", "freeze_dried", "unroasted", "frozen"})
COOKED_PREFERENCE = ("cooked", "roasted", "boiled", "stewed", "baked", "steamed", "grilled",
                     "fried", "sauteed", "poached", "pan_browned", "broiled", "pan_broiled", "braised")
PREPARED_CONTEXTS = {"prepared_dish", "ready_dish", "dish", "prepared"}
GRAIN_KEYS = {"rice_white", "rice_brown", "rice_white_short", "rice_noodles", "buckwheat", "pasta",
              "quinoa", "bulgur", "couscous", "barley_pearl", "millet", "oat_grain", "oat_flakes", "chickpea"}
GROUND_BEEF_KEYS = {'ground_beef', 'ground_beef_10', 'ground_beef_15', 'ground_beef_20'}
PROXIES = {
    ("date", "dry"): ("as_sold", "Финики в обычном товарном виде по исходному каталогу; "
                                      "степень сушки не уточнена."),
    ("frankfurter_generic", "fried"): ("grilled", "Сосиски на гриле из мяса и птицы; "
                                      "при жарке на сковороде количество масла может отличаться."),
    ("frankfurter_generic", "baked"): ("grilled", "Сосиски из мяса и птицы на гриле вместо запекания; "
                                      "калорийность зависит от влаги и добавленного масла."),
    ("chicken_meat", "boiled"): ("stewed", "Тушёное куриное мясо без кожи; влажный нагрев близок к варке. "
                                  "Часть тушки и состав отвара не уточнены."),
    ("salmon_atlantic_farmed", "baked"): ("cooked", "Фермерский атлантический лосось, приготовленный сухим жаром; "
                                           "запекание отдельно не указано."),
    ("salmon_atlantic_wild", "baked"): ("cooked", "Дикий атлантический лосось, приготовленный сухим жаром; "
                                         "запекание отдельно не указано."),
    ("pumpkin", "baked"): ("boiled", "Тыква того же вида продукта, без соли; варка вместо запекания. "
                            "При запекании влажность и КБЖУ на 100 г могут отличаться."),
    ("carrot", "baked"): ("boiled", "Морковь без соли; варка вместо запекания. "
                           "При запекании влажность и КБЖУ на 100 г могут отличаться."),
    ("zucchini", "baked"): ("boiled", "Тот же кабачок цукини с кожурой, без соли; варка вместо запекания. "
                             "При запекании влажность и КБЖУ на 100 г могут отличаться."),
    ("chicken_breast", "boiled"): ("stewed", "Грудка без кожи, приготовленная влажным нагревом; "
                                    "профиль тушёной грудки используется как оценка для варёной."),
    ("chicken_leg_skin", "boiled"): ("stewed", "Окорочок с кожей после влажного нагрева; "
                                      "тушёный профиль используется как оценка для варёного."),
}
PREPARATIONS = {
    "raw": "raw;fresh;сырой;сырая;сырое;сырые;свежий;свежая;свежее;свежие",
    "dry": "dry;uncooked;dried;сухой;сухая;сухое;сухие;сушеный;сушеная;сушеные",
    "cooked": "cooked;приготовленный;приготовленная;приготовленное;готовый;готовая",
    "boiled": "boiled;hard boiled;вареный;вареная;вареное;вареные;отварной;отварная;вкрутую",
    "baked": "baked;запеченный;запеченная;запеченные;печеный;печеная",
    "roasted": "roasted",
    "fried": "fried;жареный;жареная;жареное;жареные",
    "grilled": "grilled;на гриле",
    "stewed": "stewed;тушеный;тушеная;тушеное",
    "smoked": "smoked;копченый;копченая;копченое",
    "canned": "canned;консервированный;консервированная;консервированное;консервированные",
    "pickled": "pickled;маринованный;маринованная;маринованные",
    "poached": "poached;пашот",
}
# Small reviewed inflections. No blanket stemming across unrelated foods.
INFLECTIONS = {
    "моркови": "морковь", "морковью": "морковь", "кабачка": "кабачок", "кабачки": "кабачок",
    "тыкву": "тыква", "тыквы": "тыква", "клубники": "клубника", "клубнику": "клубника",
    "петрушку": "петрушка", "петрушки": "петрушка", "укропа": "укроп",
    "гречки": "гречка", "гречку": "гречка", "риса": "рис", "грудку": "грудка",
    "грудки": "грудка", "картофеля": "картофель", "яйца": "яйцо", "огурца": "огурец",
    "помидора": "помидор", "молока": "молоко", "shrimps": "shrimp",
    "carrots": "carrot", "cucumbers": "cucumber", "zucchinis": "zucchini",
}
# Composition tokens cannot be changed by fuzzy comparison.
PROTECTED = frozenset(
    "no not without free low light whole zero regular diet salt sugar oil water brown white black red green "
    "fat skim skin skinless cream milk rice cocoa cola chicken beef pork liver tongue feet kidney breast "
    "egg rice white cocoa no без не соль соли сахар сахара масло масле вода воде белый бурый красный зеленый "
    "жир кожа кожей кожи мяса грудка куриная говяжий индейки молоко кола зеро печень лапы язык".split()
)


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    text = re.sub(r"[^\w.%]+", " ", text, flags=re.UNICODE)
    return " ".join(INFLECTIONS.get(word, word) for word in text.split())


PREP_TOKENS = sorted(
    [(tuple(normalize(term).split()), state) for state, terms in PREPARATIONS.items() for term in terms.split(";")],
    key=lambda item: -len(item[0]),
)


def split_state(term):
    words = term.split()
    remaining, states = [], set()
    index = 0
    while index < len(words):
        match = next(((parts, state) for parts, state in PREP_TOKENS
                      if tuple(words[index:index + len(parts)]) == parts), None)
        if match:
            parts, state = match
            states.add(state)
            index += len(parts)
        else:
            remaining.append(words[index])
            index += 1
    return " ".join(remaining), states


def context_prepared(context):
    if isinstance(context, dict):
        return bool(context.get("prepared_dish")) or context.get("kind") in PREPARED_CONTEXTS
    return context in PREPARED_CONTEXTS


def one_edit(left, right):
    if left == right or abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        diff = [i for i, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and left[diff[0]] == right[diff[1]] and left[diff[1]] == right[diff[0]])
    short, long = sorted((left, right), key=len)
    start = next((i for i, pair in enumerate(zip(short, long)) if pair[0] != pair[1]), len(short))
    return short[start:] == long[start + 1:]


def simple_fuzzy(term, alias):
    a, b = term.split(), alias.split()
    if len(a) != len(b):
        return 0
    changes = [(u, v) for u, v in zip(a, b) if u != v]
    if len(changes) != 1:
        return 0
    left, right = changes[0]
    if (min(len(left), len(right)) < 5 or left in PROTECTED or right in PROTECTED
            or not left.isalpha() or not right.isalpha()
            or bool(re.search("[а-я]", left)) != bool(re.search("[а-я]", right))
            or not one_edit(left, right)):
        return 0
    ratio = SequenceMatcher(None, term, alias, autojunk=False).ratio()
    return ratio if ratio >= .90 else 0


def answer(status, reason, row=None, candidates=()):
    return {
        "food_id": row["food_id"] if row else None,
        "status": status, "reason": reason, "candidates": list(dict.fromkeys(candidates)),
        "food_key": row["food_key"] if row else None,
        "source_state": row["state"] if row else None,
    }


def ids(rows, exclude=None):
    return [row["food_id"] for row in rows if row["food_id"] != exclude]


class Catalog:
    def __init__(self, path):
        with Path(path).open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        self.rows = {row["food_id"]: row for row in rows}
        self.index = defaultdict(dict)
        for row in rows:
            row["typical"] = set(map(normalize, json.loads(row["typical_aliases"])))
            terms = (row["name_en"], row["name_ru"], *json.loads(row["aliases_en"]), *json.loads(row["aliases_ru"]))
            for term in terms:
                self.index[normalize(term)][row["food_id"]] = row

    def fuzzy(self, term):
        scored = [(simple_fuzzy(term, alias), alias) for alias in self.index]
        scored = sorted(((value, alias) for value, alias in scored if value), reverse=True)
        if not scored:
            return "", []
        best, alias = scored[0]
        closest = [other for score, other in scored if best - score < .035]
        keys = {row["food_key"] for other in closest for row in self.index[other].values()}
        if len(closest) > 1 and len(keys) > 1:
            return "", list({r["food_id"]: r for other in closest for r in self.index[other].values()}.values())
        return alias, []

    def resolve(self, name, state="unknown", context=None):
        if not isinstance(name, str) or not name.strip():
            return answer("unresolved", "Пустое название.")
        term = normalize(name)
        base, described = split_state(term)
        state = (state or "unknown").strip().casefold()
        state = {"uncooked": "dry", "fresh": "raw", "": "unknown"}.get(state, state)
        matched = term if term in self.index else base if base in self.index else ""
        fuzzy = False
        if not matched:
            if not base:
                return answer("unresolved", "Указано состояние без названия продукта.")
            matched, rivals = self.fuzzy(base)
            if rivals:
                return answer("needs_clarification", "Несколько похожих названий. Уточните продукт.", candidates=ids(rivals))
            if not matched:
                return answer("unresolved", "Название с таким составом или вариантом отсутствует в каталоге.")
            fuzzy = True
        profiles = list(self.index[matched].values())
        keys = {row["food_key"] for row in profiles}
        if keys <= GRAIN_KEYS and "raw" in described:
            described = described - {"raw"} | {"dry"}
        if keys <= GRAIN_KEYS and state == "raw":
            state = "dry"
        wanted = described | ({state} if state != "unknown" else set())
        if len(wanted) > 1 and wanted <= COOKED:
            wanted.discard("cooked")
        if wanted == {"baked", "roasted"}:
            wanted = {"baked"}
        if len(wanted) > 1:
            return answer("needs_clarification", "Состояние в названии расходится с указанным состоянием.",
                          candidates=ids(profiles))
        requested = next(iter(wanted), "unknown")
        prepared = context_prepared(context)
        available = profiles
        note = ""
        if requested == "unknown":
            if prepared:
                as_served = [row for row in profiles if row.get("as_served_ingredient") == "1"]
                if as_served:
                    available = as_served
                else:
                    available = [row for row in profiles if row["state"] not in DRY_OR_RAW]
                if not available:
                    return answer("needs_clarification", "Для готового блюда нужно подтвердить сырое или сухое состояние.",
                                  candidates=ids(profiles))
        elif requested == "cooked":
            available = [row for row in profiles if row["state"] in COOKED]
            if not available and keys == {"tomato_sauce"}:
                available = [row for row in profiles if row["state"] == "canned"]
                note = "Для готового томатного соуса использован консервированный томатный соус без добавок."
        else:
            available = [row for row in profiles if row["state"] == requested]
            if not available:
                other, note = self.close_state(requested, keys)
                available = [row for row in profiles if row["state"] == other]
        if not available:
            return answer("unresolved", "Для этого продукта нет подтверждённого профиля с таким состоянием.",
                          candidates=ids(profiles))
        # A generic alias may designate a reviewed representative even when
        # variants have distinct food keys. Never use an arbitrary candidate,
        # and never bypass the state filter above or a manual ambiguity.
        chosen = None
        if prepared and not fuzzy and len({row["food_key"] for row in available}) > 1:
            typical_rows = [row for row in available if matched in row["typical"]]
            if len(typical_rows) == 1:
                chosen = typical_rows[0]
            elif requested in {"unknown", "cooked"}:
                for method in COOKED_PREFERENCE:
                    candidates = [row for row in typical_rows if row["state"] == method]
                    if len(candidates) == 1:
                        chosen = candidates[0]
                        break
                    if candidates:
                        break
        if chosen is None:
            chosen = self.select(available, requested, prepared)
        if chosen is None:
            return answer("needs_clarification", "У доступных профилей различаются состояние или состав.",
                          candidates=ids(available))
        if fuzzy:
            note = f"Опечатка в названии. Совпало «{matched}». " + note
        typical = matched in chosen["typical"]
        if not note and typical and chosen["food_key"] == "cola_diet":
            note = ("Универсальная низкокалорийная газировка типа колы или перечной газировки "
                    "с аспартамом, 2 ккал и 0 г сахаров по исходнику. Рецептура конкретного бренда неизвестна.")
        if not note and typical and chosen["food_key"] == "cola_regular" and matched in {"coca cola", "кока кола"}:
            note = "Типовой профиль сахарной колы. Состав конкретного бренда неизвестен."
        if not note and (typical or len(available) > 1 or requested == "cooked" and chosen["state"] != "cooked"):
            note = "Выбран типовой профиль по названию и состоянию; сорт, состав или метод можно уточнить."
        if not note and requested == "unknown" and prepared:
            if chosen.get("as_served_ingredient") == "1" and len(profiles) > 1:
                note = "В блюде использована типовая свежая или сухая форма ингредиента."
            elif chosen["state"] in COOKED and len(profiles) > 1:
                note = "В контексте готового блюда выбран приготовленный профиль."
        return answer("estimated" if note else "exact", note or "Совпали название и состояние профиля.",
                      chosen, ids(available, exclude=chosen["food_id"]))

    @staticmethod
    def close_state(requested, keys):
        if requested in {"baked", "roasted"}:
            if len(keys) == 1:
                key = next(iter(keys))
                if (key, "baked") in PROXIES:
                    return PROXIES[key, "baked"]
            return ("roasted" if requested == "baked" else "baked",
                    "Тот же продукт после сухого нагрева; способ в исходной записи указан иначе.")
        if len(keys) == 1 and (next(iter(keys)), requested) in PROXIES:
            return PROXIES[next(iter(keys)), requested]
        if requested == "fried" and keys <= GROUND_BEEF_KEYS:
            return "pan_browned", "Говяжий фарш обжарен на сковороде; добавленное масло отдельно."
        if requested == "boiled" and keys <= GRAIN_KEYS:
            return "cooked", "Готовый профиль точно той же крупы или пасты; метод варки отдельно не подписан."
        if requested == "raw":
            return "unroasted", "Обычные необжаренные орехи по исходнику."
        if requested == "canned":
            return "pickled", "Готовый маринованный продукт в заливке."
        return "", ""

    @staticmethod
    def select(rows, requested, prepared):
        if len(rows) == 1:
            return rows[0]
        if len({row["food_key"] for row in rows}) > 1:
            return None
        if requested == "unknown":
            if rows[0]["food_key"] == "egg" and not prepared:
                return next((row for row in rows if row["state"] == "raw"), None)
            served = [row for row in rows if row.get("as_served_ingredient") == "1"]
            if prepared and served:
                for state in ("raw", "unroasted", "dry", "as_sold"):
                    matches = [row for row in served if row["state"] == state and row["is_default"] == "1"]
                    if len(matches) == 1:
                        return matches[0]
            if not prepared and len({row["state"] for row in rows}) > 1:
                return None
        defaults = [row for row in rows if row["is_default"] == "1"]
        if len(defaults) == 1:
            return defaults[0]
        if requested == "cooked" or requested == "unknown" and prepared:
            for state in COOKED_PREFERENCE:
                matches = [row for row in defaults if row["state"] == state]
                if len(matches) == 1:
                    return matches[0]
        return None
