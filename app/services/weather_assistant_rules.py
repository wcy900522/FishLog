"""Product thresholds for recreational fishing from land or shore.

Wind reference: WMO Beaufort scale (force 5 begins at 29 km/h, force 6 at
39 km/h). Gust, temperature, rain, visibility and pressure cutoffs are
conservative product prompts, not warning criteria or safe operating limits.
UV thresholds follow the WHO UVI guidance; lightning always overrides comfort.
"""

HOUR = 3600
FORECAST_HOURS = 12
PRESSURE_HOURS = 3
MAX_DATA_AGE = 15 * 60
MAX_CURRENT_AGE = HOUR
MAX_FALLBACK_MODEL_AGE = 12 * HOUR

PRECIP_DISPLAY_PROBABILITY = 30
PRECIP_CAUTION_PROBABILITY = 60
PRECIP_CAUTION_HOURLY_MM = 2.5
PRECIP_DANGER_HOURLY_MM = 10
WIND_CAUTION_KMH = 29
WIND_DANGER_KMH = 50
GUST_CAUTION_KMH = 35
GUST_DANGER_KMH = 60
COLD_CAUTION_C = 0
COLD_DANGER_C = -20
HEAT_CAUTION_C = 32
HEAT_DANGER_C = 40
VISIBILITY_CAUTION_M = 1000
VISIBILITY_DANGER_M = 200
PRESSURE_STEADY_HPA = 0.5
PRESSURE_CAUTION_HPA = 3
UV_PROTECTION = 3
UV_STRONG = 6
UV_AVOID_MIDDAY = 8
UV_EXTREME = 11

# Exclusive upper limits. The final band starts at 30 °C.
CLOTHING_BANDS = ((-10, 'freezing'), (0, 'cold'), (10, 'cool'),
                  (18, 'mild'), (25, 'warm'), (30, 'hot'))
