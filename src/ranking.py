"""Scenario logic. Gold holds the baseline points, and UI changes are read-only."""
import math

CRITERIA = {
    "demand_pts": ("Population", 35), "income_pts": ("Income", 10),
    "gap_pts": ("Competitor gap", 20), "separation_pts": ("Walmart separation", 20),
    "access_pts": ("Road access", 15),
}
DEFAULT = {k: v[1] for k, v in CRITERIA.items()}
PALETTE = ["#443983", "#31688E", "#218C8D", "#45B87C", "#A4DA50", "#FFE36A"]
BREAKS = [0, 40, 50, 60, 70, 80]


def color(score):
    code = PALETTE[sum(score >= b for b in BREAKS)-1]
    return [int(code[i:i+2], 16) for i in (1, 3, 5)]


def rerank(sites, weights):
    total = sum(weights.values())
    if total <= 0 or any(w < 0 for w in weights.values()):
        raise ValueError("Use at least one positive weight and no negative weights.")
    ranked = []
    for site in sites:
        points = {key: site[key] * (weights[key] / DEFAULT[key]) * (100 / total)
                  for key in DEFAULT}
        score = site["score"] if weights == DEFAULT else min(100.0, sum(points.values()))
        ranked.append({**site, **points, "score": score})
    return sorted(ranked, key=lambda row: (-row["score"], row["h3_id"]))


def distance_km(a, b):
    lat1, lat2 = map(math.radians, (a["lat"], b["lat"]))
    dx = math.radians(a["lon"]-b["lon"])
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dx/2)**2
    return 12742.0 * math.asin(math.sqrt(min(h, 1.0)))


def shortlist(ranked, spacing_km):
    result = []
    for row in ranked:
        if all(distance_km(row, prev) >= spacing_km for prev in result):
            result.append({**row, "rank": len(result)+1})
            if len(result) == 10:
                break
    return result
