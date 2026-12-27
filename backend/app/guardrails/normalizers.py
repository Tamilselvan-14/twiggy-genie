from typing import Iterable, List, Set

ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "cashews": "tree_nut",
    "almonds": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "shell fish": "shellfish",
    "shell_fish": "shellfish",
    "crab": "shellfish",
    "shrimps": "shellfish",
    "cashew": "tree_nut",
    "almond": "tree_nut",
    "walnut": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "shellfish": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
    "shrimp": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
}

ALLOWED_DIETS = {"veg", "nonveg", "jain", "eggetarian"}

CITY_FALLBACK_COORDS = {
    "Bengaluru": (12.9716, 77.5946),
    "Chennai": (13.0827, 80.2707),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Mumbai": (19.0760, 72.8777),
    "Pune": (18.5204, 73.8567),
}


def normalize_allergen(raw: str) -> str:
    cleaned = raw.strip().lower().replace("-", "_")
    return ALLERGEN_ALIASES.get(cleaned, cleaned)


def normalize_allergens(allergens: Iterable[str] | None) -> List[str]:
    if not allergens:
        return []
    seen: Set[str] = set()
    result: List[str] = []
    for item in allergens:
        if not isinstance(item, str) or not item.strip():
            continue
        if item.strip().lower() in {"nut", "nuts"} and "peanut" not in seen:
            # The unqualified term may include both catalogue categories.
            seen.add("peanut")
            result.append("peanut")
        norm = normalize_allergen(item)
        if norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def normalize_city(city: str | None) -> str:
    if not city:
        return "Bengaluru"
    c = city.strip().lower()
    mapping = {
        "bangalore": "Bengaluru",
        "bengaluru": "Bengaluru",
        "chennai": "Chennai",
        "madras": "Chennai",
        "delhi": "Delhi",
        "new delhi": "Delhi",
        "hyderabad": "Hyderabad",
        "mumbai": "Mumbai",
        "bombay": "Mumbai",
        "pune": "Pune",
    }
    return mapping.get(c, city.strip().title())


def mentioned_allergens(message: str) -> Set[str]:
    """Collect explicit exclusions, including coordinated lists in either direction."""
    import re

    text = message.casefold().replace("tree-nut", "tree nut")
    names = sorted(ALLERGEN_ALIASES, key=len, reverse=True)
    name = r"\b(?:" + "|".join(map(re.escape, names)) + r")\b"
    separator = r"[\s,/&+]*(?:(?:and|or|nor|aur|ya)\b[\s,/&+]*)?"
    # Tokenize names once, then inspect adjacent words. Never treat arbitrary
    # text between two ingredients as a list separator.
    matches = list(re.finditer(name, text))
    excluded = set()
    start = 0
    for index, match in enumerate(matches):
        if index + 1 < len(matches):
            between = text[match.end():matches[index+1].start()]
            if between and re.fullmatch(separator, between):
                continue
        first = matches[start]
        before = text[:first.start()]
        after = text[match.end():]
        if (re.search(r"\b(?:no|without|avoid|exclude|allergic to|allergy to|allergies|free of|free from|bina)\s*[:\-]?\s*$", before)
                or re.match(r"(?:[\s-]+free\b|\s+(?:allerg(?:y|ies)|venam|vendam|nahi)\b)", after)):
            excluded.update(normalize_allergens(m.group() for m in matches[start:index+1]))
        start = index+1
    return excluded
