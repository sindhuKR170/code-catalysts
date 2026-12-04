"""
Rule-based complaint classifier for category, urgency, urgency reason,
and department routing.

To extend the classification rules:
1. Add keywords/phrases to CATEGORY_RULES or URGENCY_RULES below.
2. Add or adjust department names in DEPARTMENT_MAP.
"""

import os

# Configurable thresholds for repeated-complaint area escalation
def get_classification_config():
    """Return configurable time window and repeated-complaint thresholds."""
    def _int_env(name, default):
        raw = (os.getenv(name) or "").strip()
        try:
            val = int(raw)
            return val if val > 0 else default
        except ValueError:
            return default

    return {
        "window_days": _int_env("REPEATED_COMPLAINT_WINDOW_DAYS", 7),
        "medium_threshold": _int_env("REPEATED_MEDIUM_THRESHOLD", 3),
        "high_threshold": _int_env("REPEATED_HIGH_THRESHOLD", 5),
    }


DEPARTMENT_MAP = {
    "Water": "Water Department",
    "Electricity": "Electricity Department",
    "Road": "Road Maintenance Department",
    "Healthcare": "Health Department",
    "Sanitation": "Sanitation Department",
    "Other": "General Administration",
}

CATEGORY_RULES = {
    "Water": [
        "water",
        "water leak",
        "water leakage",
        "water supply",
        "no water",
        "drinking water",
        "pipeline burst",
        "pipe burst",
        "leakage",
        "leaking",
        "pipe",
        "pipeline",
        "tap",
        "borewell",
        "tanker",
        "flooding",
        "dirty water",
        "contaminated water",
        "ನೀರು",
        "ನೀರಿನ",
        "ಪೈಪ್",
        "ಸೋರಿಕೆ",
        "पानी",
        "जल",
        "पाइप",
        "தண்ணீர்",
        "குழாய்",
        "నీరు",
        "నీటి",
        "పైపు",
    ],
    "Electricity": [
        "electricity",
        "electric",
        "electric wire",
        "fallen wire",
        "live wire",
        "power",
        "power cut",
        "power failure",
        "outage",
        "blackout",
        "voltage",
        "transformer",
        "wire",
        "cable",
        "pole",
        "meter",
        "streetlight",
        "street light",
        "streetlights",
        "short circuit",
        "spark",
        "sparks",
        "shock",
        "electrocution",
        "current",
        "ವಿದ್ಯುತ್",
        "ಕರೆಂಟ್",
        "ತಂತಿ",
        "बिजली",
        "करंट",
        "ट्रांसफार्मर",
        "तार",
        "மின்சாரம்",
        "கரண்ட்",
        "కరెంట్",
        "విద్యుత్",
    ],
    "Road": [
        "road",
        "pothole",
        "potholes",
        "street",
        "highway",
        "footpath",
        "sidewalk",
        "bridge",
        "traffic",
        "signal",
        "speed breaker",
        "damaged road",
        "broken road",
        "dangerous road",
        "road collapse",
        "open manhole",
        "asphalt",
        "accident",
        "ರಸ್ತೆ",
        "ಗುಂಡಿ",
        "ಸಂಚಾರ",
        "सड़क",
        "गड्ढा",
        "रास्ता",
        "சாலை",
        "குழி",
        "రోడ్డు",
        "గుంత",
    ],
    "Healthcare": [
        "hospital",
        "clinic",
        "doctor",
        "nurse",
        "medicine",
        "medicines",
        "ambulance",
        "health",
        "healthcare",
        "medical",
        "medical emergency",
        "patient",
        "injury",
        "injured",
        "fever",
        "emergency ward",
        "vaccination",
        "pharmacy",
        "ಆಸ್ಪತ್ರೆ",
        "ವೈದ್ಯರು",
        "ಔಷಧಿ",
        "अस्पताल",
        "डॉक्टर",
        "दवा",
        "மருத்துவமனை",
        "மருந்து",
        "ఆసుపత్రి",
        "వైద్యుడు",
        "మందులు",
    ],
    "Sanitation": [
        "garbage",
        "garbage collection",
        "trash",
        "waste",
        "rubbish",
        "drain",
        "drainage",
        "sewage",
        "sewer",
        "dustbin",
        "cleaning",
        "cleanliness",
        "sanitation",
        "dirty",
        "foul smell",
        "mosquito",
        "toilet",
        "ಕಸ",
        "ಚರಂಡಿ",
        "ಸ್ವಚ್ಛತೆ",
        "कचरा",
        "नाली",
        "गंदगी",
        "குப்பை",
        "சாக்கடை",
        "చెత్త",
        "డ్రైనేజీ",
    ],
}

# Ordered from highest severity to lowest severity.
# Phrases are checked carefully so routine complaints (e.g., garbage collection delay)
# stay LOW rather than being misclassified as HIGH.
URGENCY_RULES = {
    "High": [
        "fallen wire",
        "electric wire fallen",
        "wire has fallen",
        "fallen on the road",
        "fallen on road",
        "hanging wire",
        "snapped wire",
        "broken electric wire",
        "wire fallen",
        "live wire",
        "electric shock",
        "electrocution",
        "short circuit",
        "spark",
        "sparks",
        "fire",
        "pipeline burst",
        "pipe burst",
        "main pipe burst",
        "burst",
        "flooding",
        "flooded",
        "medical emergency",
        "hospital emergency",
        "serious medical",
        "ambulance",
        "unconscious",
        "heart attack",
        "severe bleeding",
        "life threatening",
        "public safety",
        "dangerous road",
        "road collapse",
        "bridge collapse",
        "open manhole",
        "accident",
        "gas leak",
        "emergency",
        "urgent",
        "urgently",
        "immediate attention",
        "immediately",
        "critical",
        "danger",
        "dangerous",
        "severe",
        "outbreak",
        "ತುರ್ತು",
        "ಅಪಾಯ",
        "आपातकाल",
        "तुरंत",
        "खतरा",
        "அவசர",
        "అత్యవసర",
    ],
    "Medium": [
        "no water supply",
        "no water",
        "water supply",
        "water shortage",
        "water leak",
        "water leakage",
        "leaking",
        "leakage",
        "leak",
        "low pressure",
        "contaminated water",
        "dirty water",
        "streetlight",
        "streetlights",
        "street light",
        "damaged road",
        "broken road",
        "pothole",
        "potholes",
        "drainage",
        "blocked drain",
        "clogged drain",
        "sewage",
        "overflow",
        "overflowing",
        "power failure",
        "power cut",
        "electricity interruption",
        "interruption",
        "no power",
        "no electricity",
        "voltage",
        "transformer",
        "not working",
        "not available",
        "damaged",
        "broken",
        "irregular",
        "ಸೋರಿಕೆ",
        "ಹಾನಿ",
    ],
    "Low": [
        "garbage collection delay",
        "collection delay",
        "garbage",
        "dustbin",
        "trash",
        "waste",
        "rubbish",
        "cleaning",
        "sweep",
        "minor",
        "minor maintenance",
        "maintenance request",
        "maintenance",
        "routine",
        "trim",
        "paint",
        "schedule",
        "slow",
        "request",
        "inquiry",
        "suggestion",
        "delay",
        "ಕಸ",
        "कचरा",
        "குப்பை",
        "చెత్త",
    ],
}


SENSITIVE_LOCATION_KEYWORDS = (
    "hospital",
    "clinic",
    "school",
    "college",
    "highway",
    "main road",
    "bridge",
    "substation",
    "transformer",
    "railway",
    "bus stand",
)


def _find_matches(text, keywords):
    """Return unique keywords found in the normalized text (longest first)."""
    found = []
    for kw in sorted(keywords, key=len, reverse=True):
        if kw in text:
            found.append(kw)
    return found


def classify_complaint(
    english_text,
    original_text="",
    translation_available=True,
    location="",
    previous_similar_count=0,
):
    """
    Classify a complaint dynamically using:
    - Complaint content (English translation + regional text)
    - Location sensitivity (e.g., school, hospital, highway)
    - Previous complaint records in the same category/location

    If translation is unavailable (`translation_available=False`), classification relies
    on regional-script keyword rules; if no reliable keywords match, it marks the
    complaint for manual review (`needs_manual_review=True`).
    """
    english_norm = (english_text or "").strip().lower()
    original_norm = (original_text or "").strip().lower()
    location_norm = (location or "").strip().lower()
    combined = f"{english_norm} {original_norm}".strip()

    best_category = "Other"
    best_score = 0
    best_matches = []

    for category, keywords in CATEGORY_RULES.items():
        matches = _find_matches(combined, keywords)
        if matches:
            score = sum(2 if " " in m else 1 for m in matches)
            if score > best_score:
                best_score = score
                best_category = category
                best_matches = matches

    high_matches = _find_matches(combined, URGENCY_RULES["High"])
    medium_matches = _find_matches(combined, URGENCY_RULES["Medium"])
    low_matches = _find_matches(combined, URGENCY_RULES["Low"])

    needs_manual_review = False

    if not translation_available and not english_norm and not (
        best_matches or high_matches or medium_matches or low_matches
    ):
        urgency = "Medium"
        urgency_matches = []
        needs_manual_review = True
        urgency_reason = (
            "Translation unavailable and no reliable regional-language rule matched; "
            "flagged for manual admin review."
        )
    elif high_matches:
        urgency = "High"
        urgency_matches = high_matches
        urgency_reason = (
            "Classified as HIGH urgency due to immediate safety/emergency indicators: "
            + ", ".join(high_matches[:4])
            + "."
        )
    elif low_matches and not medium_matches:
        urgency = "Low"
        urgency_matches = low_matches
        urgency_reason = (
            "Classified as LOW urgency because the description indicates a routine "
            "service or minor maintenance issue ("
            + ", ".join(low_matches[:4])
            + ")."
        )
    elif medium_matches:
        # Handle sanitation garbage delay cleanly if only generic words matched
        if (
            best_category == "Sanitation"
            and any(w in combined for w in ("garbage", "dustbin", "trash", "waste"))
            and any(w in combined for w in ("delay", "not cleared", "late", "collection"))
            and not any(w in combined for w in ("sewage", "drain", "overflow", "blocked"))
        ):
            urgency = "Low"
            urgency_matches = low_matches or medium_matches
            urgency_reason = (
                "Classified as LOW urgency because the complaint describes a routine "
                "garbage collection delay rather than a hazardous overflow."
            )
        else:
            urgency = "Medium"
            urgency_matches = medium_matches
            urgency_reason = (
                "Classified as MEDIUM urgency due to service disruption or infrastructure "
                "repair indicators: "
                + ", ".join(medium_matches[:4])
                + "."
            )
    elif low_matches:
        urgency = "Low"
        urgency_matches = low_matches
        urgency_reason = (
            "Classified as LOW urgency based on routine request keywords: "
            + ", ".join(low_matches[:4])
            + "."
        )
    elif best_category in ("Healthcare", "Electricity", "Water", "Road"):
        urgency = "Medium"
        urgency_matches = []
        urgency_reason = (
            f"Classified as MEDIUM urgency by default for {best_category} service disruptions "
            "with no immediate hazard keywords detected."
        )
    else:
        urgency = "Low"
        urgency_matches = []
        urgency_reason = (
            "Classified as LOW urgency because no urgent hazard or disruption keywords were detected."
        )

    # Base urgency before repeated-area escalation
    original_urgency = urgency

    # Consider real location sensitivity and previous complaint history dynamically
    config = get_classification_config()
    window_days = config["window_days"]
    medium_threshold = config["medium_threshold"]
    high_threshold = config["high_threshold"]

    context_notes = []
    sensitive_hits = [loc for loc in SENSITIVE_LOCATION_KEYWORDS if loc in location_norm]
    if sensitive_hits and urgency == "Medium" and best_category in ("Electricity", "Road", "Water", "Healthcare"):
        urgency = "High"
        original_urgency = "High"
        context_notes.append(
            f"elevated to HIGH due to sensitive public location ({', '.join(sensitive_hits[:2])})"
        )
    elif sensitive_hits and urgency == "Low":
        urgency = "Medium"
        original_urgency = "Medium"
        context_notes.append(
            f"elevated to MEDIUM due to sensitive public location ({', '.join(sensitive_hits[:2])})"
        )

    loc_label = (location or "").strip() or "this locality"
    similar_count = max(0, int(previous_similar_count or 0))

    if similar_count >= high_threshold and urgency != "High":
        prev_level = urgency
        urgency = "High"
        urgency_reason = (
            f"HIGH priority: {similar_count} similar {best_category} complaints reported in "
            f"{loc_label} during the last {window_days} days (escalated from {prev_level.upper()})."
        )
    elif similar_count >= medium_threshold and urgency == "Low":
        urgency = "Medium"
        urgency_reason = (
            f"MEDIUM priority: {similar_count} similar {best_category} complaints reported in "
            f"{loc_label} during the last {window_days} days (escalated from LOW)."
        )
    else:
        if similar_count > 0:
            context_notes.append(
                f"{similar_count} similar {best_category} complaint(s) reported in {loc_label} during the last {window_days} days"
            )
        if context_notes:
            urgency_reason = f"{urgency_reason} Context: {'; '.join(context_notes)}."

    return {
        "category": best_category,
        "original_urgency": original_urgency,
        "urgency": urgency,
        "similar_complaints_count": similar_count,
        "window_days": window_days,
        "urgency_reason": urgency_reason,
        "needs_manual_review": needs_manual_review,
        "assigned_department": DEPARTMENT_MAP.get(
            best_category, "General Administration"
        ),
        "matched_keywords": list(dict.fromkeys(best_matches + urgency_matches)),
    }
