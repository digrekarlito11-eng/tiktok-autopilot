"""Select an auditable caption quote; never substitute a stock hook."""
import math
import re
from collections import Counter

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_STOP = set("a à au aux avec ce ces ça dans de des du elle en est et il je la le les leur lui mais me moi ne nos notre nous on ou par pas pour que quel qui se ses si son sur ta te tes toi ton tu un une vos votre vous y amen donc bien fait".split())
_DEPENDENT = re.compile(r"^(?:et|mais|donc|alors|parce que|car|tandis que|puisque)\b", re.I)


def words(text):
    return _WORD.findall(text.casefold())


def meaningful(text):
    return [word for word in words(text) if len(word) > 2 and word not in _STOP]


def choose_evidence(clip, used):
    """Rank complete sentences by recurring words in the actual clip window."""
    try:
        start = float(clip["start"])
        end = min(float(clip["end"]), start + float(clip["duration"]))
        if not (math.isfinite(start) and math.isfinite(end) and start < end):
            return None
    except (KeyError, ValueError, TypeError):
        return None
    cues = []
    for cue in clip.get("segments") or []:
        try:
            a, b = float(cue["start"]), float(cue["end"])
            value = cue["text"]
        except (KeyError, ValueError, TypeError):
            continue
        if not isinstance(value, str) or not start - .011 <= a < b <= end + .011:
            continue
        value = " ".join(value.split())
        if value:
            cues.append((a, b, value))
    cues.sort(key=lambda cue: (cue[0], cue[1]))
    if not cues:
        return None

    frequency = Counter()
    candidates = []
    pending = ""
    first = previous_end = None
    for a, b, value in cues:
        # An uncertain fragment at a gap/cut is not a candidate.
        if previous_end is not None and (a < previous_end - .05 or a > previous_end + 2):
            pending = ""
            first = None
        if first is None:
            first = a
        pending = (pending + " " + value).strip()
        while (match := re.search(r"[.!?](?![.!?])(?=\s|$)", pending)):
            quote = pending[:match.end()]
            pending = pending[match.end():].lstrip()
            terms = meaningful(quote)
            frequency.update(set(terms))
            key = " ".join(words(quote))
            # Keep whole sentences to preserve their negation and qualifiers.
            if (4 <= len(words(quote)) <= 15 and 18 <= len(quote) <= 96
                    and len(set(terms)) >= 2 and not _DEPENDENT.match(quote)
                    and not re.search(r"\d|\.\.\.|…", quote) and key not in used):
                candidates.append((quote, first, b, terms, key))
            first = a if pending else None
        previous_end = b
    if not candidates:
        return None

    # Presence in several complete sentences wins over a one-off catchy word.
    def rank(candidate):
        terms = set(candidate[3])
        recurrence = sum(max(0, frequency[t] - 1) for t in terms) / len(terms)
        return (recurrence, -abs(len(words(candidate[0])) - 8), -candidate[1])

    quote, first, last, _, key = max(candidates, key=rank)
    return {"quote": quote, "start": first, "end": last, "key": key}


def ground_package(package, clip, used):
    evidence = choose_evidence(clip, used)
    if evidence is None:
        return None
    quote = evidence["quote"]
    cta = "Quel passage te parle dans cet extrait ?"
    hashtags = package["hashtags"]
    caption = f"📖 « {quote} »\n{cta}"
    return dict(package, hook_banner=quote, caption=caption, cta=cta,
                full_post_text=f"{caption}\n\n{' '.join(hashtags)}",
                hook_evidence=evidence)
