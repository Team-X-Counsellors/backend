"""Make typed text comparable with the crisis phrases."""
import re
import unicodedata

# Phones type a curly apostrophe by default; the phrase lists use a straight one.
_APOSTROPHES = str.maketrans({c: "'" for c in '\u2018\u2019\u201b\u02bc\u2032\u00b4`'})


def normalise(text):
    text = unicodedata.normalize('NFKC', text.translate(_APOSTROPHES)).lower()
    return re.sub(r'\s+', ' ', text)
