def select(eligible: tuple[str, ...]) -> str | None:
    """Fixture policy only. The caller supplies eligible deployment IDs."""
    return min(eligible, default=None)
