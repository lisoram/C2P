"""
The glossary: machining and drawing terms in simple words. A term found here is explained
with this wording; no definition holds a number, so none can be quoted as the drawing's.
Another term the model may explain in its own words, said to be a general explanation.
"""

from app.services.assistant.core import Fact, Found, Lookup

TERMS: dict[str, str] = {
    "tolerance": "How much a size is allowed to differ from the number on the drawing.",
    "general tolerance": "The tolerance for every size that has none written next to it.",
    "fit": "A letter and number code, such as H7, that sets how tight or loose two mating "
    "parts are.",
    "it grade": "How exact a size must be. A lower grade is tighter, a higher one looser.",
    "ra": "Surface roughness: how smooth a surface must be. A lower value is smoother.",
    "surface finish": "How smooth a surface must be after machining.",
    "gd&t": "Symbols that control a part's shape and position, not only its sizes.",
    "datum": "A face, line or point on the part that other measurements are taken from.",
    "flatness": "How flat a surface must be.",
    "straightness": "How straight a line or axis must be.",
    "circularity": "How close to a true circle a cross-section must be.",
    "cylindricity": "How close to a true cylinder a whole round surface must be.",
    "parallelism": "How parallel a face or axis must be to a datum.",
    "perpendicularity": "How close to a right angle a face or axis must be to a datum.",
    "angularity": "How close to its stated angle a face or axis must be to a datum.",
    "position": "How far a feature, such as a hole, may be from its exact place.",
    "concentricity": "How well two round features share the same centre.",
    "symmetry": "How evenly a feature sits about a centre line or plane.",
    "runout": "How much a round surface wobbles when the part is turned.",
    "profile": "How closely a line or surface must follow its drawn shape.",
    "chamfer": "A small slanted edge in place of a sharp corner.",
    "counterbore": "A wider flat-bottomed step at the top of a hole, usually to hide a bolt head.",
    "countersink": "A cone-shaped opening at the top of a hole, usually for a flat screw head.",
    "bore": "A hole made or finished to an accurate size.",
    "thread pitch": "The distance from one thread ridge to the next.",
    "tpi": "Threads per inch: how many thread ridges fit in one inch.",
    "reference dimension": "A size given only for information. It is not inspected.",
    "basic dimension": "The exact theoretical size or place. Its tolerance comes from a "
    "GD&T frame.",
    "heat treatment": "Heating and cooling the metal to change its hardness or strength.",
    "hardness": "How much the material resists being dented or scratched.",
    "stock": "The raw piece of material the part is cut from.",
    "feature": "One shape to be machined, such as a hole, a slot or a flat face.",
}

# other ways of writing a term
ALSO = {
    "gdt": "gd&t",
    "gd and t": "gd&t",
    "roughness": "ra",
    "surface roughness": "ra",
    "it": "it grade",
    "pitch": "thread pitch",
    "threads per inch": "tpi",
    "location tolerance": "position",
    "circular runout": "runout",
    "total runout": "runout",
    "profile of line": "profile",
    "profile of surface": "profile",
    "round bar": "stock",
}


def _key(term: str) -> str:
    key = " ".join(term.lower().replace("_", " ").split())
    key = ALSO.get(key, key)
    if key not in TERMS and key.endswith("s") and key[:-1] in TERMS:
        key = key[:-1]
    return key


async def _explain(args: dict) -> Found:
    term = str(args.get("term") or "").strip()[:60]
    if not term:
        return Found(error="term is needed")
    meaning = TERMS.get(_key(term))
    if meaning is None:
        return Found([Fact(
            f'The glossary has no entry for "{term}". It may be explained in general words, '
            "without numbers, saying that this is a general explanation."
        )])  # fmt: skip
    return Found([Fact(f"{_key(term)}: {meaning}")])


EXPLAIN_TERM = Lookup(
    "explain_term",
    "The meaning of a machining or drawing term (e.g. datum, H7 fit, Ra, counterbore) in "
    "simple words.",
    {
        "type": "object",
        "properties": {"term": {"type": "string", "description": "The term"}},
        "required": ["term"],
    },
    _explain,
    lambda a: f'the term "{str(a.get("term", ""))[:60]}"',
)
