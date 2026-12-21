def score(health, days_to_renewal):
    return "at risk" if health < 60 and days_to_renewal <= 90 else "ok"
