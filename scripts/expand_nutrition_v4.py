"""Append reviewed generic source profiles to the flat v4 catalog.

No nutrition values are edited or inferred. Re-run safely; existing IDs and
rows are retained. The source and audited master are immutable inputs.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/nutrition.csv"
MASTER = ROOT / "data/nutrition_v3/nutrition_master.csv"
CATALOG = ROOT / "data/nutrition_v4/nutrition_v4.csv"
SOURCE_SHA = "996b089a1d6f937168c4bceba89d16348fee13b7ed3a7aaae0207def1d19e80e"
MASTER_SHA = "23aef56b77f569271cea3c4b96b348101dcd2b766ea590ce92aea8f3046066af"

# source ID | distinct food key | state | Russian label | English label | RU aliases | EN aliases
ADDITIONS = """
54|tomato_orange|raw|Помидор оранжевый свежий|Fresh orange tomato|оранжевый помидор;помидор оранжевый;оранжевые помидоры|orange tomato;orange tomatoes
55|tomato_yellow|raw|Помидор жёлтый свежий|Fresh yellow tomato|жёлтый помидор;помидор жёлтый;жёлтые помидоры;томаты жёлтые|yellow tomato;yellow tomatoes
133|tomato_green|raw|Помидор зелёный свежий|Fresh green tomato|зелёный помидор;помидор зелёный;зелёные помидоры|green tomato;green tomatoes
1720|cilantro|raw|Кинза свежая|Fresh cilantro leaves|кинза;кориандр;листья кориандра;зелень кориандра|cilantro;coriander;coriander leaves;fresh coriander
745|cilantro_dried|dry|Листья кориандра сушёные|Dried coriander leaves|кориандр;кинза сушёная;сушёная кинза|coriander;dried cilantro;dried coriander leaves
1357|coriander_seed|dry|Кориандр семена|Coriander seeds|кориандр;семена кориандра;кориандр молотый|coriander;coriander seed;ground coriander
2860|dressing_oil_vinegar|as_sold|Заправка из масла и уксуса|Homemade oil and vinegar salad dressing|заправка;салатная заправка;масляно-уксусная заправка;заправка из масла и уксуса|salad dressing;oil and vinegar dressing;vinaigrette
3332|dressing_caesar|as_sold|Заправка Цезарь обычная|Regular Caesar dressing|заправка;салатная заправка;заправка цезарь;соус цезарь|salad dressing;caesar dressing;caesar sauce
1760|dressing_caesar_nonfat|as_sold|Заправка Цезарь обезжиренная|Fat-free Caesar dressing|заправка;салатная заправка;обезжиренный соус цезарь|salad dressing;fat free caesar dressing
2319|dressing_honey_mustard|as_sold|Заправка медово-горчичная обычная|Regular honey mustard dressing|заправка;салатная заправка;медово-горчичная заправка;медово-горчичный соус|salad dressing;honey mustard dressing
5207|dressing_honey_mustard_light|as_sold|Заправка медово-горчичная низкокалорийная|Reduced-calorie honey mustard dressing|заправка;салатная заправка;медово-горчичная заправка низкокалорийная|salad dressing;reduced calorie honey mustard dressing
4166|dressing_italian|as_sold|Заправка итальянская обычная|Regular Italian dressing|заправка;салатная заправка;итальянская заправка|salad dressing;italian dressing
3020|dressing_italian_nonfat|as_sold|Заправка итальянская обезжиренная|Fat-free Italian dressing|заправка;салатная заправка;обезжиренная итальянская заправка|salad dressing;fat free italian dressing
2102|dressing_ranch|as_sold|Заправка ранч обычная|Regular ranch dressing|заправка;салатная заправка;соус ранч|salad dressing;ranch dressing
2952|dressing_ranch_light|as_sold|Заправка ранч сниженной жирности|Reduced-fat ranch dressing|заправка;салатная заправка;ранч сниженной жирности|salad dressing;reduced fat ranch dressing
4194|dressing_thousand_island|as_sold|Заправка Тысяча островов|Regular thousand island dressing|заправка;салатная заправка;соус тысяча островов|salad dressing;thousand island dressing
6217|dressing_blue_cheese|as_sold|Заправка с голубым сыром|Regular blue cheese dressing|заправка;салатная заправка;заправка с голубым сыром|salad dressing;blue cheese dressing
3913|dressing_sesame|as_sold|Заправка кунжутная|Regular sesame dressing|заправка;салатная заправка;кунжутная заправка|salad dressing;sesame dressing
1662|dressing_russian|as_sold|Американская заправка «рашн»|Russian-style salad dressing|заправка;салатная заправка;соус рашн|salad dressing;russian dressing
1238|chocolate_milk|as_sold|Шоколад молочный|Milk chocolate|молочный шоколад|milk chocolate
1161|chocolate_white|as_sold|Шоколад белый|White chocolate|белый шоколад|white chocolate
831|chocolate_semisweet|as_sold|Шоколад полусладкий|Semisweet chocolate|полусладкий шоколад|semisweet chocolate;semi-sweet chocolate
1191|chocolate_sweet|as_sold|Шоколад сладкий|Sweet chocolate|сладкий шоколад|sweet chocolate
2426|chocolate_dark_45_59|as_sold|Шоколад тёмный 45–59%|Dark chocolate 45-59% cocoa|тёмный шоколад 45-59%|dark chocolate 45-59%
2564|chocolate_dark_60_69|as_sold|Шоколад тёмный 60–69%|Dark chocolate 60-69% cocoa|тёмный шоколад 60-69%|dark chocolate 60-69%
6668|muffin_plain|baked|Кекс классический на молоке 2%|Plain muffin made with 2% milk|кекс;маффин;кекс классический|muffin;plain muffin
6285|muffin_blueberry|baked|Кекс с черникой на молоке 2%|Blueberry muffin made with 2% milk|кекс;маффин;кекс с черникой;черничный маффин|muffin;blueberry muffin
6133|cake_pound|baked|Кекс сливочный (масляный)|Butter pound cake|кекс;сливочный кекс;масляный кекс|cake;pound cake;butter pound cake
1463|cake_sponge|baked|Бисквит без крема|Plain sponge cake|бисквит;бисквит без крема|cake;sponge cake
4796|cake_vanilla_frosted|baked|Торт бисквитный с ванильной глазурью|Yellow cake with vanilla frosting|торт;торт с ванильной глазурью|cake;yellow cake with vanilla frosting
7079|cake_chocolate_frosted|baked|Торт шоколадный с глазурью|Chocolate cake with chocolate frosting|торт;торт шоколадный с глазурью;шоколадный торт с глазурью|cake;chocolate cake with chocolate frosting
5361|cake_chocolate_plain|baked|Шоколадный бисквит без глазури|Chocolate cake without frosting|бисквит шоколадный;шоколадный бисквит без глазури|cake;chocolate cake without frosting
2245|cake_fruit|baked|Кекс фруктовый|Fruitcake|кекс;кекс фруктовый;фруктовый кекс|cake;fruitcake
7191|hamburger_vegetables|prepared|Гамбургер с одной котлетой, овощами и соусом|Single regular hamburger with vegetables and condiments|бургер;гамбургер;гамбургер с овощами|burger;hamburger;hamburger with vegetables
7065|cheeseburger_vegetables|prepared|Чизбургер с одной котлетой, овощами и соусом|Single regular cheeseburger with vegetables and condiments|бургер;чизбургер;чизбургер с овощами|burger;cheeseburger;cheeseburger with vegetables
4353|hamburger_plain|prepared|Гамбургер с одной котлетой без добавок|Single plain regular hamburger|бургер;гамбургер;гамбургер без добавок|burger;hamburger;plain hamburger
5307|cheeseburger_plain|prepared|Чизбургер с одной котлетой без добавок|Single plain regular cheeseburger|бургер;чизбургер;чизбургер без добавок|burger;cheeseburger;plain cheeseburger
4731|potato_fries|fried|Картофель фри на растительном масле|French fries fried in vegetable oil|картофель фри;картошка фри;фри|french fries;potato fries;fries
2631|potato_hashbrown|fried|Хашбраун домашний (тёртый жареный картофель)|Home-prepared hash browns|хашбраун;хашбраун домашний;картофель хашбраун|hash browns;hash brown;homemade hash browns
6469|chicken_breast_skin|roasted|Куриная грудка запечённая с кожей|Roasted chicken breast with skin|куриная грудка с кожей|chicken breast with skin
6564|chicken_breast_skin|stewed|Куриная грудка тушёная с кожей|Stewed chicken breast with skin|куриная грудка с кожей|chicken breast with skin
5728|chicken_thigh|stewed|Куриное бедро тушёное без кожи|Stewed chicken thigh meat only|куриное бедро;куриное бедро тушёное без кожи|chicken thigh;skinless stewed chicken thigh
6528|chicken_thigh_skin|roasted|Куриное бедро запечённое с кожей|Roasted chicken thigh with skin|куриное бедро с кожей|chicken thigh with skin
6638|chicken_thigh_skin|stewed|Куриное бедро тушёное с кожей|Stewed chicken thigh with skin|куриное бедро с кожей|chicken thigh with skin
7137|chicken_drumstick|roasted|Куриная голень запечённая без кожи|Roasted chicken drumstick meat only|голень без кожи;куриная голень без кожи|chicken drumstick meat only
6622|chicken_drumstick|stewed|Куриная голень тушёная без кожи|Stewed chicken drumstick meat only|голень без кожи;куриная голень без кожи|chicken drumstick meat only
6276|chicken_drumstick_skin|stewed|Куриная голень тушёная с кожей|Stewed chicken drumstick with skin|голень с кожей;куриная голень с кожей|chicken drumstick skin on;chicken drumstick with skin
340|frankfurter_generic|as_sold|Сосиски мясные (как продаются)|Meat frankfurter as sold|сосиски;сосиска;сосиски мясные;сосиски мясные как продаются|sausage;sausages;frankfurter;frankfurters;meat frankfurter
1118|frankfurter_generic|cooked|Сосиски мясные разогретые|Heated meat frankfurter|сосиски;сосиска;сосиски мясные;сосиски готовые;сосиски разогретые|sausage;sausages;frankfurter;frankfurters;meat frankfurter;heated frankfurter
4006|frankfurter_generic|boiled|Сосиски варёные из мяса и птицы|Boiled meat and poultry frankfurter|сосиски;сосиска;сосиски мясные;сосиски варёные|sausage;sausages;frankfurter;frankfurters;meat frankfurter;boiled frankfurter
3837|frankfurter_generic|grilled|Сосиски на гриле из мяса и птицы|Grilled meat and poultry frankfurter|сосиски;сосиска;сосиски мясные;сосиски на гриле|sausage;sausages;frankfurter;frankfurters;meat frankfurter;grilled frankfurter
140|frankfurter_chicken|as_sold|Сосиски куриные|Chicken frankfurter|куриные сосиски;сосиски куриные|chicken frankfurter;chicken sausages;chicken sausage
210|frankfurter_turkey|as_sold|Сосиски из индейки|Turkey frankfurter|сосиски из индейки;индюшачьи сосиски|turkey frankfurter;turkey sausage;turkey sausages
329|frankfurter_pork|as_sold|Сосиски свиные|Pork frankfurter|свиные сосиски;сосиски свиные|pork frankfurter;pork sausage;pork sausages
901|frankfurter_beef|as_sold|Сосиски говяжьи неразогретые|Unheated beef frankfurter|говяжьи сосиски;сосиски говяжьи|beef frankfurter;beef sausages;beef sausage
1119|frankfurter_beef|cooked|Сосиски говяжьи разогретые|Heated beef frankfurter|говяжьи сосиски;сосиски говяжьи|beef frankfurter;beef sausages;beef sausage
71|frankfurter_meatless|as_sold|Сосиски без мяса|Meatless frankfurter|сосиски без мяса;вегетарианские сосиски|meatless frankfurter;meatless sausage;vegetarian sausage
1053|frankfurter_beef_lowfat|as_sold|Сосиски говяжьи сниженной жирности|Low-fat beef frankfurter|сосиски говяжьи нежирные|low fat beef frankfurter
2224|frankfurter_lowfat|as_sold|Сосиски из мяса и птицы сниженной жирности|Low-fat meat and poultry frankfurter|сосиски нежирные;сосиски сниженной жирности|low fat frankfurter
""".strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def packed(values):
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def main():
    assert sha(SOURCE) == SOURCE_SHA and sha(MASTER) == MASTER_SHA
    source = {r[""]: r for r in read(SOURCE)}
    master = {r["source_id"]: r for r in read(MASTER)}
    rows = read(CATALOG)
    columns = list(rows[0])
    fields = columns[columns.index("calories"):]
    assert len(fields) == 74
    existing = {r["source_id"]: r for r in rows}
    # A generic cheese label is an explicitly marked estimate based on Gouda.
    # Preserve the specific profile and all its nutrient values.
    gouda = existing["567"]
    assert gouda["food_key"] == "gouda" and gouda["food_id"] == master["567"]["food_id"]
    updated_aliases = False
    for field, aliases in (("aliases_ru", ["сыр"]), ("aliases_en", ["cheese"]),
                           ("typical_aliases", ["сыр", "cheese"])):
        terms = json.loads(gouda[field])
        for alias in aliases:
            if alias not in terms:
                terms.append(alias)
                updated_aliases = True
        gouda[field] = packed(terms)
    # Reviewed generic aliases: existing source rows only, one flat catalog.
    beef_aliases = ["ground beef", "beef mince", "minced beef", "говяжий фарш", "фарш говяжий"]
    generic_defaults = {
        "4045": beef_aliases, "3043": beef_aliases, "6383": beef_aliases,
        "7262": ["milk", "cow milk", "молоко", "коровье молоко"],
        "2678": ["cottage cheese", "зернёный творог"],
        "6668": ["muffin", "маффин", "кекс"],
    }
    for sid in ("3042", "3043", "3121", "6343", "6383", "4045"):
        row = existing[sid]
        for field, aliases in (("aliases_ru", beef_aliases[3:]), ("aliases_en", beef_aliases[:3])):
            value = packed(list(dict.fromkeys(json.loads(row[field]) + aliases)))
            updated_aliases |= row[field] != value
            row[field] = value
        value = packed(generic_defaults.get(sid, []))
        updated_aliases |= row["typical_aliases"] != value
        row["typical_aliases"] = value
    for sid in ("7262", "2678", "6668"):
        if sid in existing:
            value = packed(generic_defaults[sid])
            updated_aliases |= existing[sid]["typical_aliases"] != value
            existing[sid]["typical_aliases"] = value
    keys = {(r["food_key"], r["state"]) for r in rows}
    added = []
    for line in ADDITIONS.splitlines():
        sid, key, state, ru, en, ru_aliases, en_aliases = line.split("|")
        src, audited = source[sid], master[sid]
        assert audited["tier"] in {"Core", "Extended"} and audited["search_scope"] == "general" and not audited["brand"]
        assert src["serving_size"] == "100 g" and all(src[f] == audited[f] for f in fields)
        if sid in existing:
            assert existing[sid]["food_id"] == audited["food_id"]
            assert all(existing[sid][f] == src[f] for f in fields)
            continue
        zeros = [f for f in fields if f != "calories" and src[f].strip() == "0"]
        # Match the approved v4 quality policy for unitless zero and unusual vitamin-A unit.
        assert float(src["calories"]) > 0
        flags = ["unitless_zero_unconfirmed"] if zeros else []
        if src["vitamin_a"].endswith(" mcg"):
            flags.append("vitamin_a_mcg_in_IU_column")
        served = key.startswith("tomato_") or key in {"cilantro", "cilantro_dried", "coriander_seed"}
        row = dict(food_id=audited["food_id"], food_key=key, name_ru=ru, name_en=en,
                   aliases_ru=packed(ru_aliases.split(";")), aliases_en=packed(en_aliases.split(";")),
                   state=state, is_default=int((key, state) not in keys), source_id=sid,
                   source_name=src["name"], source="data/nutrition.csv", basis_g=100,
                   typical_aliases=packed(["сосиски", "сосиска", "сосиски мясные", "sausage", "sausages",
                                           "frankfurter", "frankfurters", "meat frankfurter"]
                                          + (["сосиски готовые"] if state == "cooked" else []))
                   if key == "frankfurter_generic" else packed(generic_defaults.get(sid, [])), as_served_ingredient=int(served),
                   unconfirmed_zero_nutrients=packed(zeros), quality_flags=packed(flags),
                   **{f: src[f] for f in fields})
        added.append(row)
        keys.add((key, state))
    assert len({r["food_id"] for r in [*rows, *added]}) == len(rows) + len(added)
    for row in rows:
        assert all(row[field] == source[row["source_id"]][field] for field in fields)
    if updated_aliases:
        # Only reviewed alias metadata changes; all source cells stay unchanged.
        with CATALOG.open("w", encoding="utf-8-sig", newline="") as stream:
            table = csv.DictWriter(stream, fieldnames=columns)
            table.writeheader()
            table.writerows([*rows, *added])
    elif added:
        with CATALOG.open("a", encoding="utf-8", newline="") as stream:
            csv.DictWriter(stream, fieldnames=columns).writerows(added)
    print(f"Added {len(added)} profiles; total {len(rows)+len(added)}; SHA-256 {sha(CATALOG)}")


if __name__ == "__main__":
    main()
