"""Small, conservative ingredient screen. No nutrient inference or network calls."""

import re

from app.core.config import LOW_CONFIDENCE_THRESHOLD

# shellfish was shown as «Моллюски» in the original profile.
LABELS = {
    "dairy": "Молочные продукты",
    "milk_protein": "Молочный белок",
    "lactose": "Лактоза",
    "eggs": "Яйца",
    "peanuts": "Арахис",
    "tree_nuts": "Древесные орехи",
    "shellfish": "Моллюски",
    "crustaceans": "Ракообразные",
    "fish": "Рыба",
    "gluten": "Глютен",
    "wheat": "Пшеница",
    "sesame": "Кунжут",
    "soy": "Соя",
    "citrus": "Цитрусовые",
    "nightshades": "Паслёновые",
}
BASES = {
    "ingredient": "указанный продукт",
    "sauce": "соус или заправка",
    "breading": "панировка",
    "recipe": "возможный компонент блюда",
}
PROMPT = (
    """
Optional final JSON field possible_allergen_sources: up to 6 objects like {"category":"sesame","basis":"sauce"}.
Use only these categories: """
    + ",".join(LABELS)
    + """ (shellfish means molluscs only).
basis must be ingredient (visible or named), sauce, breading or recipe (plausible hidden source).
Only report evidence relevant to this dish. Never put guesses in ingredients, quantities or nutrition.
Prioritize complete meal JSON. Omit optional field if space is tight. No safety claims or advice."""
)
# Small set of audited v4 identities, also usable if display labels are edited.
FOOD_IDS = {
    "mm-pilot-6973": "tahini",
    "mm-pilot-5491": "tahini",
    "mm-pilot-0705": "salmon",
    "mm-pilot-7983": "shrimp",
    "mm-pilot-7356": "shrimp",
    "mm-food-3875": "tofu",
    "mm-food-1380": "squid",
    **{f"mm-pilot-{i}": "egg" for i in ("1323", "1813", "1085", "0689")},
}
PATTERNS = {
    "dairy": r"milk|dairy|gouda|cheddar|гауда|чеддер|cheese|cream|yogh?urt|kefir|whey|casein(?:ate)?|mozzarella|parmesan|молок[оа]|молочн\w*|сыр(?:а|ом|ный|ная|ные)?|творог\w*|сливк\w*|сливочн\w*|сметан\w*|сыворот\w*|казеин\w*|йогурт\w*|кефир\w*|пармезан|моцарелл\w*",
    "lactose": r"lactose|лактоз[аы]",
    "eggs": r"eggs?|yolks?|omelet(?:te)?|яйц\w*|яич\w*|желт(?:ок|к[аиу]|ков)|омлет\w*",
    "peanuts": r"peanuts?|groundnuts?|арахис\w*",
    "tree_nuts": r"almonds?|walnuts?|cashews?|hazelnuts?|pistachios?|pecans?|macadamia|миндал\w*|грецк\w+ орех\w*|фундук\w*|кешью|фисташ\w*|пекан\w*",
    "shellfish": r"mollus[ck]s?|clams?|oysters?|mussels?|squid|octopus|scallops?|моллюск\w*|кальмар\w*|мидии|мидий|мидия|устриц\w*|осьминог\w*|гребеш\w*",
    "crustaceans": r"crustaceans?|shrimps?|prawns?|crabs?|lobsters?|crayfish|кревет\w*|краб\w*|омар\w*|ракообразн\w*|раки",
    "fish": r"fish|salmon|cod|tuna|trout|anchov\w*|herring|sardines?|рыб\w*|лосос\w*|тун(?:ец|ца)|треск[аи]|форел\w*|семг\w*|сельд\w*|анчоус\w*",
    "wheat": r"wheat|spelt|durum|bulgur|пшениц\w*|пшенич\w*|полба|булгур\w*",
    "gluten": r"gluten|rye|barley|глютен\w*|рожь|ржан\w*|ячмен\w*",
    "soy": r"soy(?:a|beans?)?|tofu|tempeh|edamame|со[яи]|соев\w*|тофу|эдамаме",
    "sesame": r"sesame|tahin[ia]|кунжут\w*|тахин\w*|сезам\w*",
    "citrus": r"citrus|lemons?|limes?|grapefruit|oranges?|мандари\w*|апельсин\w*|лимон\w*|лайм\w*|грейпфрут\w*",
    "nightshades": r"tomato(?:es)?|potato(?:es)?|eggplants?|aubergines?|bell pepper|помидор\w*|томат\w*|картоф\w*|баклажан\w*|болгарск\w+ перец",
}
RULES = {key: re.compile(r"\b(?:" + pattern + r")\b") for key, pattern in PATTERNS.items()}


def candidates(value):
    if not isinstance(value, list):
        return None
    clean = []
    for row in value[:12]:
        if not isinstance(row, dict) or row.keys() != {"category", "basis"}:
            continue
        key, basis = row["category"], row["basis"]
        if (
            isinstance(key, str)
            and isinstance(basis, str)
            and key in LABELS
            and basis in BASES
            and row not in clean
        ):
            clean.append(row)
        if len(clean) == 6:
            break
    return clean if clean or not value else None


def match(text):
    text = re.sub(r"[_-]+", " ", text.casefold().replace("ё", "е"))
    lactose_free = bool(re.search(r"lactose free|безлактоз|без лактоз", text))
    text = re.sub(
        r"\b(?:almond|oat|soy|rice|coconut|cashew) (?:milk|cream|cheese)\b", lambda m: m[0].split()[0], text
    )
    text = re.sub(r"\b(соевое|овсяное|миндальное|рисовое|кокосовое|растительное) молоко\b", r"\1", text)
    text = re.sub(r"\b(gluten free|без глютена|dairy free|lactose free)\b", "", text)
    found = {k for k, rx in RULES.items() if rx.search(text)}
    possible = set()
    if "dairy" in found:
        found.add("milk_protein")
        if not lactose_free:
            possible.add("lactose")
    if "wheat" in found:
        found.add("gluten")
    if re.search(r"\b(bread|breading|хлеб\w*|паниров\w*)\b", text):
        possible.update(("wheat", "gluten"))
    if re.search(r"\b(mayonnaise|mayo|майонез\w*)\b", text):
        possible.add("eggs")
    if re.search(r"\b(сливочн\w+ заправк\w*|creamy dressing)\b", text):
        found.difference_update(("dairy", "milk_protein"))
        possible.update(("dairy", "milk_protein"))
    if re.search(r"\b(морепродукт\w*|seafood|shellfish)\b", text):
        possible.update(("shellfish", "crustaceans"))
    unknown = bool(re.search(r"\b(соус\w*|заправк\w*|sauce|dressing|unknown|неизвестн\w*|смесь|mix)\b", text))
    return found, possible, unknown


def report(selected, ingredients, sources):
    likely, possible = {}, {}
    uncertain = not ingredients
    for name, item in ingredients.items():
        item = item if isinstance(item, dict) else {}
        match_info = item.get("nutrition_match") or {}
        if not isinstance(match_info, dict):
            match_info = {}
        title = item.get("ingredient_name")
        if not isinstance(title, str) or not title.strip():
            title = name
        identity = FOOD_IDS.get(str(match_info.get("food_id"))) or match_info.get("food_key") or ""
        # A nutrient estimate can be based on a different product.
        if match_info.get("status") in ("needs_clarification", "estimated"):
            uncertain = True
            identity = ""
        found, maybe, unknown = match(f"{title} {identity}")
        uncertain |= unknown
        label = match_info.get("display_name_ru") if identity else None
        label = label if isinstance(label, str) and label.strip() else title
        # Do not echo arbitrary claims from free-form product names in the notice.
        if len(label) > 80 or re.search(
            r"безопас|можно есть|нет аллерген|аллергенов нет|safe|allergen.free", label, re.I
        ):
            label = "строка состава"
        for key in found:
            likely.setdefault(key, label)
        for key in maybe:
            possible.setdefault(key, label)
    for row in sources or []:
        # A model hint alone is never evidence of presence.
        possible.setdefault(row["category"], BASES[row["basis"]])
    warnings = []
    for key in LABELS:
        if key in selected and (key in likely or key in possible):
            warnings.append(
                dict(
                    category=key,
                    label=LABELS[key],
                    level="likely" if key in likely else "possible",
                    source=likely.get(key) or possible.get(key),
                )
            )
    return dict(warnings=warnings, limited=sources is None, uncertain=uncertain)


def enabled(user):
    return bool(user.allergen_check_enabled and user.allergens)


def review(user, payload, *, removed_ingredients=()):
    # Personal matches stay out of the operation cache and the model context.
    result = dict(payload)
    sources = candidates(result.pop("possible_allergen_sources", None))
    if result.get("status") != "success":
        return result
    if sources is not None:
        removed = set()
        for name in removed_ingredients:
            found, possible, _ = match(name)
            removed.update(found | possible)
        sources = [s for s in sources if s["basis"] != "ingredient" or s["category"] not in removed]
        result["possible_allergen_sources"] = sources
    if not enabled(user):
        return result
    result["allergen_review"] = report(
        {a.allergen_key for a in user.allergens}, result.get("ingredients", {}), sources
    )
    confidence = result.get("confidence")
    if result.get("nutrition_complete") is False or (
        isinstance(confidence, (int, float)) and confidence < LOW_CONFIDENCE_THRESHOLD
    ):
        result["allergen_review"]["uncertain"] = True
    return result
