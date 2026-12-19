"""Duplicate detection: the data redundancy removal algorithm.

Every incoming equipment record is put into exactly one category:

    INVALID             the form data is missing or badly formatted
    DUPLICATE           Asset ID and serial number both belong to the SAME
                        existing record, so this equipment is already registered
    CONFLICT            only one identifier matches an existing record, or the
                        two identifiers belong to two DIFFERENT records
    POSSIBLE_DUPLICATE  the identifiers are new, but equipment with a similar
                        manufacturer, model and name already exists. It might
                        be the same item typed differently, or a different
                        physical device of the same model (a false positive)
    UNIQUE              nothing matches, so it is safe to save

Steps, in order (the first one that applies decides the category):

    1. Validate      -> INVALID if any field is wrong
    2. Normalize     -> uppercase IDs, trim and collapse spaces (in clean_form)
    3. Exact check   -> look up the Asset ID and serial number in the database
                        (DUPLICATE or CONFLICT)
    4. Similarity    -> compare manufacturer, model and name with every record
                        (POSSIBLE_DUPLICATE, unless the user already reviewed
                        and confirmed these exact matches)
    5. Otherwise     -> UNIQUE

DUPLICATE and CONFLICT are always blocked: no confirmation can override the
Asset ID or serial-number rules, and the database UNIQUE constraints enforce
them a second time.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..extensions import db
from ..models import Equipment

UNIQUE = "unique"
DUPLICATE = "duplicate"
CONFLICT = "conflict"
POSSIBLE_DUPLICATE = "possible_duplicate"
INVALID = "invalid"

CATEGORY_LABELS = {
    UNIQUE: "Unique data",
    DUPLICATE: "Duplicate data",
    POSSIBLE_DUPLICATE: "Possible false positive",
    CONFLICT: "Conflicting data",
    INVALID: "Invalid data",
}

# Similarity settings (scores run from 0.0 = nothing alike to 1.0 = identical).
MODEL_MIN = 0.90         # models must be almost identical...
MANUFACTURER_MIN = 0.80  # ...and manufacturers very close
# Weighted score needed to flag a possible duplicate. 0.75 means an exact
# manufacturer + model match is always reviewed, whatever the free-text name
# says; the name only decides borderline cases with small typos.
OVERALL_MIN = 0.75
WEIGHTS = {"model": 0.40, "manufacturer": 0.35, "equipment_name": 0.25}

# Company suffixes ignored when comparing manufacturers ("Dell Inc." == "Dell").
COMPANY_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "llc", "corp",
                    "corporation", "co", "company", "plc", "gmbh"}


@dataclass
class Match:
    """An existing record that matched the incoming one."""
    equipment: Equipment
    score: float = 1.0      # similarity (1.0 for exact identifier matches)
    reason: str = ""


@dataclass
class Classification:
    category: str
    message: str
    matches: list = field(default_factory=list)
    errors: dict = field(default_factory=dict)

    @property
    def label(self):
        return CATEGORY_LABELS[self.category]

    @property
    def matched_ids(self):
        return [m.equipment.id for m in self.matches]

    @property
    def matched_asset_ids(self):
        return ", ".join(m.equipment.asset_id for m in self.matches)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def simplify(text):
    """Lowercase and keep only letters and digits.

    "Latitude-5440 ", "LATITUDE 5440" and "latitude5440" all become
    "latitude5440", so formatting differences never hide a match.
    """
    return re.sub(r"[^a-z0-9]", "", text.lower())


def simplify_manufacturer(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    words = [w for w in words if w not in COMPANY_SUFFIXES] or words
    return "".join(words)


def similarity(a, b):
    """How alike two simplified strings are, from 0.0 to 1.0."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def digits(text):
    """The numbers in a model name: "Latitude 5440" -> "5440"."""
    return "".join(re.findall(r"\d", text))


def similarity_scores(data, item):
    """Per-field similarity between incoming form data and an existing record."""
    return {
        "manufacturer": similarity(
            simplify_manufacturer(data["manufacturer"]), simplify_manufacturer(item.manufacturer)
        ),
        "model": similarity(simplify(data["model"]), simplify(item.model)),
        "equipment_name": similarity(simplify(data["equipment_name"]), simplify(item.equipment_name)),
    }


def is_similar(data, item):
    """Return the weighted score if the records look like the same kind of
    equipment, otherwise None.

    Model numbers must match exactly ("Latitude 5440" is not "Latitude 5450"),
    but small typos in the words are tolerated ("Lattitude 5440").
    """
    if digits(data["model"]) != digits(item.model):
        return None
    scores = similarity_scores(data, item)
    if scores["model"] < MODEL_MIN or scores["manufacturer"] < MANUFACTURER_MIN:
        return None
    overall = sum(scores[name] * weight for name, weight in WEIGHTS.items())
    return overall if overall >= OVERALL_MIN else None


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------

def describe(item):
    return f"{item.asset_id} ({item.manufacturer} {item.model}, serial {item.serial_number})"


def check_identifiers(asset_id, serial_number, exclude_id=None):
    """Step 3: exact Asset ID / serial number check.

    Returns a DUPLICATE or CONFLICT Classification, or None if both
    identifiers are free. exclude_id skips the record being edited.
    """
    def find(column, value):
        query = Equipment.query.filter(column == value)
        if exclude_id is not None:
            query = query.filter(Equipment.id != exclude_id)
        return query.first()

    by_asset = find(Equipment.asset_id, asset_id)
    by_serial = find(Equipment.serial_number, serial_number)

    if by_asset is None and by_serial is None:
        return None

    if by_asset is not None and by_asset is by_serial:
        return Classification(
            DUPLICATE,
            f"This equipment is already registered as {describe(by_asset)}. "
            "It was not saved again.",
            [Match(by_asset, 1.0, "Same Asset ID and serial number")],
        )

    matches, problems = [], []
    if by_asset is not None:
        matches.append(Match(by_asset, 1.0, "Same Asset ID, different serial number"))
        problems.append(
            f"Asset ID {asset_id} already belongs to {describe(by_asset)}"
        )
    if by_serial is not None:
        matches.append(Match(by_serial, 1.0, "Same serial number, different Asset ID"))
        problems.append(
            f"serial number {serial_number} is already registered under {describe(by_serial)}"
        )
    message = "; ".join(problems) + ". Check the identifiers. Nothing was saved."
    return Classification(CONFLICT, message[0].upper() + message[1:], matches)


def find_similar(data, exclude_id=None):
    """Step 4: records with a similar manufacturer, model and name, best first.

    Only the four columns needed for the comparison are read for every
    record; full records are loaded just for the few that match.
    """
    query = db.session.query(
        Equipment.id, Equipment.manufacturer, Equipment.model, Equipment.equipment_name
    )
    if exclude_id is not None:
        query = query.filter(Equipment.id != exclude_id)

    scores = {}
    for row in query:
        score = is_similar(data, row)
        if score is not None:
            scores[row.id] = score
    if not scores:
        return []

    items = Equipment.query.filter(Equipment.id.in_(list(scores))).all()
    matches = [Match(item, scores[item.id], "Similar manufacturer, model and name") for item in items]
    matches.sort(key=lambda m: (-m.score, m.equipment.asset_id))
    return matches


def classify(data, errors, reviewed_ids=()):
    """Run the full algorithm on cleaned form data.

    reviewed_ids are the record IDs the user has already compared and
    confirmed as different equipment. If the similar records found now are
    all in that list, the user's confirmation stands. If a new similar record
    appeared in the meantime, the user is asked to review again.
    """
    if errors:
        return Classification(
            INVALID, "Some fields are missing or invalid. Please correct the highlighted fields.",
            errors=errors,
        )

    blocked = check_identifiers(data["asset_id"], data["serial_number"])
    if blocked:
        return blocked

    similar = find_similar(data)
    reviewed = set(reviewed_ids)
    unreviewed = [m for m in similar if m.equipment.id not in reviewed]
    if unreviewed:
        count = len(similar)
        return Classification(
            POSSIBLE_DUPLICATE,
            f"{count} existing item{'s' if count != 1 else ''} with a similar manufacturer, "
            "model and name found. If this is a different physical device, confirm it "
            "below. Its Asset ID and serial number are new.",
            similar,
        )

    if similar:
        return Classification(
            UNIQUE,
            "Verified as separate equipment after review of "
            f"{len(similar)} similar item{'s' if len(similar) != 1 else ''}.",
            similar,
        )
    return Classification(UNIQUE, "No matching Asset ID, serial number or similar equipment found.")
