"""Helpers shared by the individual searchers."""

# (DOI prefix, publisher label, substring identifying it in a venue name)
PUBLISHERS = (
    ("10.1109", "IEEE", "ieee"),
    ("10.1145", "ACM", "acm"),
    ("10.1007", "Springer", "springer"),
    ("10.1016", "Elsevier", "elsevier"),
)


def join_authors(names: list[str]) -> str:
    """First three names, followed by 'et al.' when there are more."""
    result = ", ".join(names[:3])
    if len(names) > 3:
        result += " et al."
    return result
