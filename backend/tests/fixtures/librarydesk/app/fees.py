"""Late-fee rules: the first 3 late days are free, then Rs 5 for every late day after that."""
GRACE_DAYS = 3
FEE_PER_DAY = 5


def late_fee(days_late: int) -> int:
    if days_late > GRACE_DAYS:
        return 0
    return (days_late - GRACE_DAYS) * FEE_PER_DAY
