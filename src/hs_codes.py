"""Реестр HS-кодов для алюминиевого производства.

Каждый код описывает: название (EN/RU), категорию в цепочке,
роль в производстве алюминия и приоритет для аналитики снабжения.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HSCode:
    code: str
    name_en: str
    name_ru: str
    category: str
    role: str
    priority: int  # 1 = критичный, 5 = вспомогательный


# ── Сырьё (Upstream) ──────────────────────────────────────────────

BAUXITE = HSCode(
    code="260600",
    name_en="Aluminium ores and concentrates",
    name_ru="Бокситы и алюминиевые руды",
    category="raw_material",
    role="Основное сырьё; ~90% мирового алюминия из бокситов. География: Гвинея, Австралия, Бразилия",
    priority=1,
)

ALUMINA_CALCINED = HSCode(
    code="281810",
    name_en="Artificial corundum (calcined alumina)",
    name_ru="Кальцинированный глинозем (искусственный корунд)",
    category="raw_material",
    role="Промежуточный продукт; перерабатывается в электролизёрах в алюминий",
    priority=1,
)

ALUMINA_OTHER = HSCode(
    code="281820",
    name_en="Other aluminium oxides",
    name_ru="Другие оксиды алюминия",
    category="raw_material",
    role="Технический глинозем для спецприменений",
    priority=3,
)

ALUMINIUM_HYDROXIDE = HSCode(
    code="283691",
    name_en="Aluminium hydroxide",
    name_ru="Гидроксид алюминия",
    category="raw_material",
    role="Промежуточный продукт процесса Байера; кальцинируется до глинозема",
    priority=3,
)

# ── Плавленые добавки (Smelter chemicals) ─────────────────────────

ALUMINIUM_FLUORIDE = HSCode(
    code="282612",
    name_en="Aluminium fluorides",
    name_ru="Фториды алюминия",
    category="smelter_chemical",
    role="Снижает температуру электролитической ванны, улучшает электропроводность. Критичная добавка",
    priority=1,
)

CRYOLITE = HSCode(
    code="282630",
    name_en="Sodium hexafluoroaluminate (synthetic cryolite)",
    name_ru="Натрий гексафторалюминат (синтетический криолит)",
    category="smelter_chemical",
    role="Растворяет Al2O3 в электролитической ванне. Расход 2-3 кг/тонну Al",
    priority=1,
)

SODIUM_ALUMINATE = HSCode(
    code="283990",
    name_en="Sodium aluminate",
    name_ru="Натриевый алюминат",
    category="smelter_chemical",
    role="Флокулянт в процессе Байера",
    priority=4,
)

# ── Углеродные материалы для анодов ──────────────────────────────

PETCOKE_NONCALCINED = HSCode(
    code="271311",
    name_en="Petroleum coke, non-calcined",
    name_ru="Нефтяной кокс, некальцинированный",
    category="anode_material",
    role="Основной углеродный материал для анодов (Soderberg/prebaked)",
    priority=2,
)

PETCOKE_CALCINED = HSCode(
    code="271312",
    name_en="Petroleum coke, calcined",
    name_ru="Нефтяной кокс, кальцинированный",
    category="anode_material",
    role="Предкальцинированный; ключевойコスト-драйвер для преформованных анодов",
    priority=2,
)

COAL_TAR_PITCH = HSCode(
    code="270810",
    name_en="Pitch (coal tar pitch)",
    name_ru="Пек каменноугольный",
    category="anode_material",
    role="Связующее для анодных блоков",
    priority=2,
)

GRAPHITE_ARTIFICIAL = HSCode(
    code="380110",
    name_en="Artificial graphite",
    name_ru="Искусственный графит",
    category="anode_material",
    role="Электроды дуговых печей; катодные блоки",
    priority=3,
)

CARBON_OTHER = HSCode(
    code="380190",
    name_en="Other carbonaceous articles",
    name_ru="Другие углеродные изделия",
    category="anode_material",
    role="Анодные блоки, катодная облицовка",
    priority=4,
)

# ── Химикаты для переработки бокситов ─────────────────────────────

CAUSTIC_SODA_SOLID = HSCode(
    code="281511",
    name_en="Sodium hydroxide, solid (caustic soda)",
    name_ru="Едкий натр твёрдый (каустическая сода)",
    category="refinery_chemical",
    role="Основной реагент процесса Байера; ~3-4 т NaOH на тонну Al2O3",
    priority=2,
)

CAUSTIC_SODA_LIQUID = HSCode(
    code="281512",
    name_en="Sodium hydroxide, in aqueous solution",
    name_ru="Едкий натр в водном растворе",
    category="refinery_chemical",
    role="Жидкая каустическая сода для Байера",
    priority=3,
)

LIMESTONE = HSCode(
    code="252100",
    name_en="Limestone flux",
    name_ru="Известняковый флюс",
    category="refinery_chemical",
    role="Нейтрализация избытка щёлочи в процессе Байера",
    priority=4,
)

QUICKLIME = HSCode(
    code="252210",
    name_en="Quicklime",
    name_ru="Негашеная известь",
    category="refinery_chemical",
    role="Управление pH при осаждении красного шлама",
    priority=4,
)

# ── Лом и вторичный алюминий ──────────────────────────────────────

ALUMINIUM_SCRAP = HSCode(
    code="760200",
    name_en="Aluminium waste and scrap",
    name_ru="Алюминиевые отходы и лом",
    category="secondary",
    role="Корм для вторичного плавильного производства; растущая доля рынка",
    priority=2,
)

PRIMARY_ALUMINIUM = HSCode(
    code="760110",
    name_en="Unwrought aluminium, non-alloyed",
    name_ru="Алюминий необработанный нелегированный",
    category="secondary",
    role="Продукт первичного плавления; бенчмарк LME",
    priority=1,
)

ALUMINIUM_ALLOYS = HSCode(
    code="760120",
    name_en="Unwrought aluminium alloys",
    name_ru="Алюминиевые сплавы необработанные",
    category="secondary",
    role="Легированный металл для проката",
    priority=2,
)

# ── Индекс для быстрого доступа ───────────────────────────────────

ALL_CODES: dict[str, HSCode] = {
    c.code: c for c in [
        BAUXITE,
        ALUMINA_CALCINED,
        ALUMINA_OTHER,
        ALUMINIUM_HYDROXIDE,
        ALUMINIUM_FLUORIDE,
        CRYOLITE,
        SODIUM_ALUMINATE,
        PETCOKE_NONCALCINED,
        PETCOKE_CALCINED,
        COAL_TAR_PITCH,
        GRAPHITE_ARTIFICIAL,
        CARBON_OTHER,
        CAUSTIC_SODA_SOLID,
        CAUSTIC_SODA_LIQUID,
        LIMESTONE,
        QUICKLIME,
        ALUMINIUM_SCRAP,
        PRIMARY_ALUMINIUM,
        ALUMINIUM_ALLOYS,
    ]
}

# Предустановленные наборы для типичных сценариев
PRESETS: dict[str, list[str]] = {
    "smelter_full": [
        "260600", "281810", "282612", "282630", "271312", "270810",
        "281511", "760200", "760110", "380110",
    ],
    "smelter_chemicals": [
        "282612", "282630", "281511", "281512", "283990",
    ],
    "anode_materials": [
        "271311", "271312", "270810", "380110", "380190",
    ],
    "upstream": [
        "260600", "281810", "281820", "283691",
    ],
    "secondary": [
        "760200", "760110", "760120",
    ],
    "all": list(ALL_CODES.keys()),
}


def resolve_codes(codes: list[str] | str | None) -> list[HSCode]:
    """Разрешить список строк/пресет в список HSCode.

    Принимает:
    - None или "all" → все коды
    - Имя пресета (например "smelter_full") → набор из пресета
    - Список HS-кодов (например ["282612", "260600"]) → соответствующие HSCode
    """
    if codes is None or codes == "all":
        return list(ALL_CODES.values())

    if isinstance(codes, str):
        if codes in PRESETS:
            return [ALL_CODES[c] for c in PRESETS[codes]]
        codes = [codes]

    result: list[HSCode] = []
    for c in codes:
        c_clean = c.strip().replace(".", "")
        if c_clean in ALL_CODES:
            result.append(ALL_CODES[c_clean])
        else:
            raise ValueError(f"Неизвестный HS-код: {c}. Доступные: {sorted(ALL_CODES.keys())}")
    return result


def list_categories() -> dict[str, list[HSCode]]:
    """Сгруппировать все коды по категориям."""
    cats: dict[str, list[HSCode]] = {}
    for c in ALL_CODES.values():
        cats.setdefault(c.category, []).append(c)
    return cats
