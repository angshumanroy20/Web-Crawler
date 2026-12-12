"""
Validated WCAG 2.0 / 2.1 / 2.2 Success Criterion Registry & Principle Classifier.
Strictly maps validated numeric WCAG criteria to POUR principles and levels.
Never guesses principle classifications for missing, invalid, or non-standard criteria (e.g. 'HTML', 'ARIA', 'N/A').
"""
import re

PRINCIPLES = ("Perceivable", "Operable", "Understandable", "Robust")

# Complete WCAG 2.0 + 2.1 + 2.2 Success Criteria Registry (criterion -> (title, level, slug))
WCAG_CRITERIA_REGISTRY = {
    # 1. Perceivable
    "1.1.1": ("Non-text Content", "WCAG A", "non-text-content"),
    "1.2.1": ("Audio-only and Video-only (Prerecorded)", "WCAG A", "audio-only-and-video-only-prerecorded"),
    "1.2.2": ("Captions (Prerecorded)", "WCAG A", "captions-prerecorded"),
    "1.2.3": ("Audio Description or Media Alternative (Prerecorded)", "WCAG A", "audio-description-or-media-alternative-prerecorded"),
    "1.2.4": ("Captions (Live)", "WCAG AA", "captions-live"),
    "1.2.5": ("Audio Description (Prerecorded)", "WCAG AA", "audio-description-prerecorded"),
    "1.2.6": ("Sign Language (Prerecorded)", "WCAG AAA", "sign-language-prerecorded"),
    "1.2.7": ("Extended Audio Description (Prerecorded)", "WCAG AAA", "extended-audio-description-prerecorded"),
    "1.2.8": ("Media Alternative (Prerecorded)", "WCAG AAA", "media-alternative-prerecorded"),
    "1.2.9": ("Audio-only (Live)", "WCAG AAA", "audio-only-live"),
    "1.3.1": ("Info and Relationships", "WCAG A", "info-and-relationships"),
    "1.3.2": ("Meaningful Sequence", "WCAG A", "meaningful-sequence"),
    "1.3.3": ("Sensory Characteristics", "WCAG A", "sensory-characteristics"),
    "1.3.4": ("Orientation", "WCAG AA", "orientation"),
    "1.3.5": ("Identify Input Purpose", "WCAG AA", "identify-input-purpose"),
    "1.3.6": ("Identify Purpose", "WCAG AAA", "identify-purpose"),
    "1.4.1": ("Use of Color", "WCAG A", "use-of-color"),
    "1.4.2": ("Audio Control", "WCAG A", "audio-control"),
    "1.4.3": ("Contrast (Minimum)", "WCAG AA", "contrast-minimum"),
    "1.4.4": ("Resize Text", "WCAG AA", "resize-text"),
    "1.4.5": ("Images of Text", "WCAG AA", "images-of-text"),
    "1.4.6": ("Contrast (Enhanced)", "WCAG AAA", "contrast-enhanced"),
    "1.4.7": ("Low or No Background Audio", "WCAG AAA", "low-or-no-background-audio"),
    "1.4.8": ("Visual Presentation", "WCAG AAA", "visual-presentation"),
    "1.4.9": ("Images of Text (No Exception)", "WCAG AAA", "images-of-text-no-exception"),
    "1.4.10": ("Reflow", "WCAG AA", "reflow"),
    "1.4.11": ("Non-text Contrast", "WCAG AA", "non-text-contrast"),
    "1.4.12": ("Text Spacing", "WCAG AA", "text-spacing"),
    "1.4.13": ("Content on Hover or Focus", "WCAG AA", "content-on-hover-or-focus"),
    # 2. Operable
    "2.1.1": ("Keyboard", "WCAG A", "keyboard"),
    "2.1.2": ("No Keyboard Trap", "WCAG A", "no-keyboard-trap"),
    "2.1.3": ("Keyboard (No Exception)", "WCAG AAA", "keyboard-no-exception"),
    "2.1.4": ("Character Key Shortcuts", "WCAG A", "character-key-shortcuts"),
    "2.2.1": ("Timing Adjustable", "WCAG A", "timing-adjustable"),
    "2.2.2": ("Pause, Stop, Hide", "WCAG A", "pause-stop-hide"),
    "2.2.3": ("No Timing", "WCAG AAA", "no-timing"),
    "2.2.4": ("Interruptions", "WCAG AAA", "interruptions"),
    "2.2.5": ("Re-authenticating", "WCAG AAA", "re-authenticating"),
    "2.2.6": ("Timeouts", "WCAG AAA", "timeouts"),
    "2.3.1": ("Three Flashes or Below Threshold", "WCAG A", "three-flashes-or-below-threshold"),
    "2.3.2": ("Three Flashes", "WCAG AAA", "three-flashes"),
    "2.3.3": ("Animation from Interactions", "WCAG AAA", "animation-from-interactions"),
    "2.4.1": ("Bypass Blocks", "WCAG A", "bypass-blocks"),
    "2.4.2": ("Page Titled", "WCAG A", "page-titled"),
    "2.4.3": ("Focus Order", "WCAG A", "focus-order"),
    "2.4.4": ("Link Purpose (In Context)", "WCAG A", "link-purpose-in-context"),
    "2.4.5": ("Multiple Ways", "WCAG AA", "multiple-ways"),
    "2.4.6": ("Headings and Labels", "WCAG AA", "headings-and-labels"),
    "2.4.7": ("Focus Visible", "WCAG AA", "focus-visible"),
    "2.4.8": ("Location", "WCAG AAA", "location"),
    "2.4.9": ("Link Purpose (Link Only)", "WCAG AAA", "link-purpose-link-only"),
    "2.4.10": ("Section Headings", "WCAG AAA", "section-headings"),
    "2.4.11": ("Focus Not Obscured (Minimum)", "WCAG AA", "focus-not-obscured-minimum"),
    "2.4.12": ("Focus Not Obscured (Enhanced)", "WCAG AAA", "focus-not-obscured-enhanced"),
    "2.4.13": ("Focus Appearance", "WCAG AAA", "focus-appearance"),
    "2.5.1": ("Pointer Gestures", "WCAG A", "pointer-gestures"),
    "2.5.2": ("Pointer Cancellation", "WCAG A", "pointer-cancellation"),
    "2.5.3": ("Label in Name", "WCAG A", "label-in-name"),
    "2.5.4": ("Motion Actuation", "WCAG A", "motion-actuation"),
    "2.5.5": ("Target Size (Enhanced)", "WCAG AAA", "target-size-enhanced"),
    "2.5.6": ("Concurrent Input Mechanisms", "WCAG AAA", "concurrent-input-mechanisms"),
    "2.5.7": ("Dragging Movements", "WCAG AA", "dragging-movements"),
    "2.5.8": ("Target Size (Minimum)", "WCAG AA", "target-size-minimum"),
    # 3. Understandable
    "3.1.1": ("Language of Page", "WCAG A", "language-of-page"),
    "3.1.2": ("Language of Parts", "WCAG AA", "language-of-parts"),
    "3.1.3": ("Unusual Words", "WCAG AAA", "unusual-words"),
    "3.1.4": ("Abbreviations", "WCAG AAA", "abbreviations"),
    "3.1.5": ("Reading Level", "WCAG AAA", "reading-level"),
    "3.1.6": ("Pronunciation", "WCAG AAA", "pronunciation"),
    "3.2.1": ("On Focus", "WCAG A", "on-focus"),
    "3.2.2": ("On Input", "WCAG A", "on-input"),
    "3.2.3": ("Consistent Navigation", "WCAG AA", "consistent-navigation"),
    "3.2.4": ("Consistent Identification", "WCAG AA", "consistent-identification"),
    "3.2.5": ("Change on Request", "WCAG AAA", "change-on-request"),
    "3.2.6": ("Consistent Help", "WCAG A", "consistent-help"),
    "3.3.1": ("Error Identification", "WCAG A", "error-identification"),
    "3.3.2": ("Labels or Instructions", "WCAG A", "labels-or-instructions"),
    "3.3.3": ("Error Suggestion", "WCAG AA", "error-suggestion"),
    "3.3.4": ("Error Prevention (Legal, Financial, Data)", "WCAG AA", "error-prevention-legal-financial-data"),
    "3.3.5": ("Help", "WCAG AAA", "help"),
    "3.3.6": ("Error Prevention (All)", "WCAG AAA", "error-prevention-all"),
    "3.3.7": ("Redundant Entry", "WCAG A", "redundant-entry"),
    "3.3.8": ("Accessible Authentication (Minimum)", "WCAG AA", "accessible-authentication-minimum"),
    "3.3.9": ("Accessible Authentication (Enhanced)", "WCAG AAA", "accessible-authentication-enhanced"),
    # 4. Robust
    "4.1.1": ("Parsing", "WCAG A", "parsing"),
    "4.1.2": ("Name, Role, Value", "WCAG A", "name-role-value"),
    "4.1.3": ("Status Messages", "WCAG AA", "status-messages"),
}

_PRINCIPLE_BY_PREFIX = {
    "1": "Perceivable",
    "2": "Operable",
    "3": "Understandable",
    "4": "Robust",
}

_VALID_CRIT_RE = re.compile(r"^\d+\.\d+\.\d+$")


def parse_criteria_tokens(raw_criteria):
    """
    Splits raw criteria string into (validated_criteria, non_standard_tokens).
    Example: '2.4.4, 4.1.2' -> (['2.4.4', '4.1.2'], [])
             'HTML'         -> ([], ['HTML'])
             'N/A'          -> ([], [])
    """
    if not raw_criteria:
        return [], []
    validated = []
    non_standard = []
    for tok in str(raw_criteria).split(","):
        c = tok.strip()
        if not c or c.upper() == "N/A":
            continue
        if c in WCAG_CRITERIA_REGISTRY:
            if c not in validated:
                validated.append(c)
        elif _VALID_CRIT_RE.match(c) and c.split(".")[0] in _PRINCIPLE_BY_PREFIX:
            # Validated WCAG numeric format
            if c not in validated:
                validated.append(c)
        else:
            if c not in non_standard:
                non_standard.append(c)
    return validated, non_standard


def get_criterion_info(criterion):
    """Returns canonical metadata for a single validated WCAG criterion, or None."""
    c = (criterion or "").strip()
    if c in WCAG_CRITERIA_REGISTRY:
        title, level, slug = WCAG_CRITERIA_REGISTRY[c]
        principle = _PRINCIPLE_BY_PREFIX[c.split(".")[0]]
        return {
            "criterion": c,
            "title": title,
            "level": level,
            "principle": principle,
            "w3c_url": f"https://www.w3.org/WAI/WCAG22/Understanding/{slug}.html",
        }
    if _VALID_CRIT_RE.match(c) and c.split(".")[0] in _PRINCIPLE_BY_PREFIX:
        return {
            "criterion": c,
            "title": f"WCAG Criterion {c}",
            "level": "Unknown",
            "principle": _PRINCIPLE_BY_PREFIX[c.split(".")[0]],
            "w3c_url": "",
        }
    return None


def classify_finding_principles(validated_criteria):
    """
    Determines the POUR principles for a list of validated WCAG criteria.
    Never guesses when criteria are empty or invalid: returns ['Unclassified'] if none valid.
    """
    principles = []
    for c in validated_criteria:
        info = get_criterion_info(c)
        if info and info["principle"] not in principles:
            principles.append(info["principle"])
    return principles if principles else ["Unclassified"]


def infer_wcag_version(standards_checked, validated_criteria=None):
    """Infers highest WCAG standard version checked from axe tags / criteria."""
    tags = {str(t).lower() for t in (standards_checked or [])}
    crit_set = set(validated_criteria or [])
    if any("wcag22" in t for t in tags) or crit_set & {"2.4.11", "2.4.12", "2.4.13", "2.5.7", "2.5.8", "3.2.6", "3.3.7", "3.3.8", "3.3.9"}:
        return "WCAG 2.2"
    if any("wcag21" in t for t in tags) or crit_set & {"1.3.4", "1.3.5", "1.3.6", "1.4.10", "1.4.11", "1.4.12", "1.4.13", "2.1.4", "2.5.1", "2.5.2", "2.5.3", "2.5.4", "4.1.3"}:
        return "WCAG 2.1"
    if tags or crit_set:
        return "WCAG 2.0"
    return "Unknown"

