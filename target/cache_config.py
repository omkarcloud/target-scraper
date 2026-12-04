"""Cache TTL per /target/* surface (cache.py, keyed on the validated params)."""
from datetime import timedelta

# products/search, categories/products, brands/products, deals/list,
# sellers/products: prices and the order of a listing move through the day
LISTING_CACHE = timedelta(minutes=30)
# products/details and products/lookup: price, and whether it ships
PRODUCT_CACHE = timedelta(minutes=30)
# products/bulk and products/availability: a store's stock count, which
# moves with every sale
STOCK_CACHE = timedelta(minutes=10)
# products/reviews and products/questions pages: a popular product gains a
# few reviews a day; the review service stamps its own statistics hourly
REVIEWS_CACHE = timedelta(hours=3)
QUESTIONS_CACHE = timedelta(hours=6)
# products/suggestions: follow what shoppers search, slowly
SUGGESTIONS_CACHE = timedelta(hours=12)
# categories/list: the category tree moves with merchandising changes
CATEGORIES_CACHE = timedelta(hours=24)
# sellers/details, and the listing id a seller's products are read with
SELLER_CACHE = timedelta(hours=24)
# stores/search and stores/details: the answer carries the opening hours of
# the coming days, by date, so it must not outlive the day by much
STORES_CACHE = timedelta(hours=3)
# stores/list: a state's stores change when one opens or closes
DIRECTORY_CACHE = timedelta(hours=24)
# the store nearest a ZIP code, and a store number's name (what `zip` and
# `store` resolve to before a priced call)
PLACE_CACHE = timedelta(days=7)
