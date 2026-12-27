import math
from typing import Optional

from backend.app.config import get_settings
from backend.app.guardrails.normalizers import CITY_FALLBACK_COORDS


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two lat/lng points."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def calculate_travel_minutes(
    rest_lat: float,
    rest_lng: float,
    user_lat: Optional[float],
    user_lng: Optional[float],
    city: str,
) -> int:
    """
    Deterministic travel time using Haversine distance and configurable delivery speed.
    Falls back to city center coordinates if user coordinates are not set.
    Minimum 5 minutes for rider dispatch/last-mile handoff.
    """
    settings = get_settings()
    if user_lat is None or user_lng is None:
        user_lat, user_lng = CITY_FALLBACK_COORDS.get(city, (12.9716, 77.5946))

    distance_km = haversine_km(rest_lat, rest_lng, user_lat, user_lng)
    travel_mins = round((distance_km / max(settings.DELIVERY_SPEED_KMH, 1.0)) * 60)
    return max(5, travel_mins)


def calculate_eta_minutes(
    prep_minutes: int,
    rest_lat: float,
    rest_lng: float,
    user_lat: Optional[float],
    user_lng: Optional[float],
    city: str,
) -> int:
    return prep_minutes + calculate_travel_minutes(
        rest_lat, rest_lng, user_lat, user_lng, city
    )
