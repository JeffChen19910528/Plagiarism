"""N-gram fingerprint similarity using the Winnowing algorithm.

Winnowing is the same underlying technique used by MOSS and similar to
what Turnitin applies internally.  It works in three steps:
  1. Normalize text → character k-grams → hash each k-gram
  2. Slide a window of size w; keep the minimum hash per window
  3. The resulting set of hashes is the document "fingerprint"

Two documents share a fingerprint hash only when they share the exact
same k-character sequence, so even paraphrased sentences with identical
phrases will be caught.

Complexity
----------
The uploaded paper is fingerprinted ONCE (`SourceFingerprint`) together with an
inverted index {hash -> source paragraphs}.  Comparing a candidate then costs
O(candidate length + shared postings), instead of re-fingerprinting the source
and testing every (paragraph × candidate window) pair for every candidate.
"""

import re
import unicodedata
import zlib
from collections import Counter
from dataclasses import dataclass, field

# Winnowing parameters
# Smaller k catches more overlaps in short texts (abstracts ~300 words).
# Larger k is more precise but misses paraphrased phrases.
CHAR_K   = 8    # k-gram length (chars): 8-char sequences (e.g. "federate")
WORD_K   = 3    # word n-gram length: 3-word sequences
WIN_SIZE = 4    # sliding window size for hash selection

_PUNCT_RE = re.compile(r"[^\w\s一-鿿]")      # keep CJK + alphanumeric
_SPACE_RE = re.compile(r"\s+")
_PARA_RE  = re.compile(r"\n{2,}|(?<=[。！？\.!?])\n")
_SENT_RE  = re.compile(r"(?<=[。！？\.!?])\s+")


@dataclass
class MatchedSegment:
    source_paragraph: str      # paragraph from the uploaded paper
    candidate_snippet: str     # matching text from the candidate paper
    overlap_score: float       # Jaccard similarity of this pair (0-100)
    paragraph_index: int       # 0-based index in source paragraphs


@dataclass
class FingerprintResult:
    score: float                              # overall fingerprint similarity 0-100
    matched_segments: list[MatchedSegment] = field(default_factory=list)

    @property
    def has_matches(self) -> bool:
        return len(self.matched_segments) > 0


class SourceFingerprint:
    """Pre-computed fingerprint of the uploaded paper, reused for every candidate."""

    def __init__(self, text: str):
        self.full = _fingerprint(text)
        self.paragraphs = _split_paragraphs(text)
        self._sizes: list[int] = []
        self._index: dict[int, list[int]] = {}
        for idx, para in enumerate(self.paragraphs):
            fp = _fingerprint(para)
            self._sizes.append(len(fp))
            for h in fp:
                self._index.setdefault(h, []).append(idx)

    def compare(
        self,
        candidate_text: str,
        min_score: float = 0.01,   # minimum Jaccard to report (lower = more sensitive)
        top_n: int = 5,            # max matched paragraphs to return
    ) -> FingerprintResult:
        score = _jaccard(self.full, _fingerprint(candidate_text)) * 100

        best: dict[int, tuple[float, str]] = {}
        index = self._index
        for window in _sentence_windows(candidate_text):
            window_fp = _fingerprint(window)
            shared: Counter[int] = Counter()
            for h in window_fp:
                postings = index.get(h)
                if postings:
                    shared.update(postings)
            for idx, inter in shared.items():
                j = inter / (self._sizes[idx] + len(window_fp) - inter)
                if j >= min_score and (idx not in best or j > best[idx][0]):
                    best[idx] = (j, window)

        matches = [
            MatchedSegment(
                source_paragraph=self.paragraphs[idx][:300],
                candidate_snippet=best[idx][1][:300],
                overlap_score=round(best[idx][0] * 100, 1),
                paragraph_index=idx,
            )
            for idx in sorted(best)
        ]
        matches.sort(key=lambda m: m.overlap_score, reverse=True)
        return FingerprintResult(score=round(score, 1), matched_segments=matches[:top_n])


def compute_fingerprint(source_text: str, candidate_text: str) -> FingerprintResult:
    """One-off comparison.  Prefer SourceFingerprint when scoring many candidates."""
    return SourceFingerprint(source_text).compare(candidate_text)


# ── Winnowing internals ────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    """Lowercase, remove punctuation, collapse whitespace."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = _PUNCT_RE.sub("", text)
    return _SPACE_RE.sub(" ", text).strip()


def _hash_list(items: list[str]) -> list[int]:
    # crc32 rather than hash(): the built-in is salted per process, which made
    # the same document score differently after every restart.
    return [zlib.crc32(s.encode("utf-8", "surrogatepass")) for s in items]


def _winnow(hashes: list[int], w: int = WIN_SIZE) -> set[int]:
    """Select the minimum hash in each sliding window."""
    if len(hashes) < w:
        return set(hashes)
    return set(map(min, *(hashes[i:] for i in range(w))))


def _fingerprint(text: str) -> set[int]:
    """Combined char k-gram + word n-gram fingerprint."""
    norm = _normalize(text)
    words = norm.split()
    char_grams = [norm[i: i + CHAR_K] for i in range(len(norm) - CHAR_K + 1)]
    word_grams = [" ".join(words[i: i + WORD_K]) for i in range(len(words) - WORD_K + 1)]
    return _winnow(_hash_list(char_grams)) | _winnow(_hash_list(word_grams))


def _jaccard(fp1: set[int], fp2: set[int]) -> float:
    if not fp1 or not fp2:
        return 0.0
    inter = len(fp1 & fp2)
    return inter / (len(fp1) + len(fp2) - inter)


# ── Paragraph-level matching ───────────────────────────────────────────────────

def _split_paragraphs(text: str, min_chars: int = 40) -> list[str]:
    """Split text into meaningful paragraphs."""
    # Split on blank lines or sentence-ending punctuation followed by newline
    result: list[str] = []
    buf: list[str] = []
    size = 0
    for part in _PARA_RE.split(text):
        part = part.strip()
        if not part:
            continue
        size += len(part) + (1 if buf else 0)
        buf.append(part)
        if size >= min_chars:
            result.append(" ".join(buf))
            buf, size = [], 0
    return result


def _sentence_windows(text: str, window: int = 3) -> list[str]:
    """Sliding windows of `window` sentences for the candidate text."""
    sents = [s.strip() for s in _SENT_RE.split(text.strip())]
    sents = [s for s in sents if len(s) > 10]
    if len(sents) <= window:
        return [text]
    return [" ".join(sents[i: i + window]) for i in range(len(sents) - window + 1)]
