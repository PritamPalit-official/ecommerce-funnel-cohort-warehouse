"""Configuration and schema constants mirroring bigquery-public-data.thelook_ecommerce."""

SEED: int = 42
SESSION_TIMEOUT_MINS: int = 30
COHORT_HORIZON_MONTHS: int = 12

N_USERS: int = 15_000
N_PRODUCTS: int = 600
N_SESSIONS: int = 45_000

TRAFFIC_SOURCES = ("Search", "Organic", "Email", "Facebook", "Display")
TRAFFIC_PROBS = (0.42, 0.22, 0.14, 0.14, 0.08)

BROWSERS = ("Chrome", "Safari", "Chrome Mobile", "Safari Mobile", "Firefox")
BROWSER_PROBS = (0.34, 0.16, 0.24, 0.18, 0.08)

CATEGORIES = ("Jeans", "Outerwear & Coats", "Tops & Tees", "Active", "Accessories", "Footwear")
COUNTRIES = ("United States", "Brasil", "United Kingdom", "China", "Germany", "India")
