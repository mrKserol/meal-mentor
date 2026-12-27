"""Short display labels for common v4 products, including historical snapshots."""

PRODUCTS = {
    "rice_white": ("Рис белый", 0),
    "zucchini": ("Кабачок", 0),
    "potato": ("Картофель", 0),
    "pumpkin": ("Тыква", 1),
    "carrot": ("Морковь", 1),
    "chicken_meat": ("Куриное мясо", 2),
    "chicken_breast": ("Куриная грудка", 1),
    "chicken_leg_skin": ("Куриный окорочок с кожей", 0),
    "salmon_atlantic_farmed": ("Лосось атлантический фермерский", 0),
    "salmon_atlantic_wild": ("Лосось атлантический дикий", 0),
}
STATES = {
    "raw": ("сырой", "сырая", "сырое", "сырому", "сырой"),
    "dry": ("сухой", "сухая", "сухое", "сухому", "сухой"),
    "boiled": ("варёный", "варёная", "варёное", "варёному", "варёной"),
    "baked": ("запечённый", "запечённая", "запечённое", "запечённому", "запечённой"),
    "fried": ("жареный", "жареная", "жареное", "жареному", "жареной"),
    "stewed": ("тушёный", "тушёная", "тушёное", "тушёному", "тушёной"),
    "canned": ("консервированный", "консервированная", "консервированное", "консервированному", "консервированной"),
    "cooked": ("готовый", "готовая", "готовое", "готовому", "готовой"),
}


def display_state(food_key, state):
    if state == "roasted":
        return "baked"
    if food_key == "rice_white" and state == "cooked":
        return "boiled"
    return state


def labels(food_key, requested, source, source_name, status, requested_name=None):
    product = PRODUCTS.get(food_key)
    if not product:
        if status == "estimated" and requested not in (None, "unknown", source):
            title = requested_name if requested_name and any("а" <= ch <= "я" or ch == "ё" for ch in requested_name.casefold()) else source_name
            return title, f"оценка по профилю «{source_name}»"
        return source_name, None
    title, gender = product
    requested = display_state(food_key, requested)
    source = display_state(food_key, source)
    adjective = STATES.get(requested, STATES.get(source))
    name = f"{title} {adjective[gender]}" if adjective else title
    if status == "estimated" and requested in STATES and source in STATES and requested != source:
        return name, f"оценка по {STATES[source][4 if gender == 1 else 3]}"
    return name, None
