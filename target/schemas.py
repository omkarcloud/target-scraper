"""Marshmallow request schemas for every /target/* route.

ONE param per input (never a sibling `url` / `id` pair):

    product    a TCIN (85978609) OR a target.com product link
    products   up to 30 of those, comma-separated
    category   a category id (4yi5p) OR a target.com category link
    brand      a brand id (5y3ej) OR a target.com brand link
    seller     a seller id (10032351) OR a target.com seller link
    store      a store number (3412) OR a target.com store link
    state      a state's name (New York), code (NY) or store-directory link
    code       a UPC barcode or a DPCI

Prices: without `store` or `zip` a product is priced as the site prices it
"when purchased online". `store` asks for one store's price (and stock);
`zip` picks the store nearest that ZIP code. Giving both is refused.

The listing routes share page, sort, `filters` (the ids of the facet
options a result page returns), a price range and include_sponsored. The
site serves 24 products per page and 50 pages per listing.
"""
from marshmallow import ValidationError, validates_schema

from schema_fields import (BaseSchema, ChoiceField, CommaListField, Flag, LimitField, PageField, PositiveInt, Price,
                           QueryField, RefField, StrippedString)
from scraper_utils.schema import max_length as _max_length
from target import refs

MAX_LISTING_PAGE = 50       # offset is capped at 1199 by the site: 50 pages of 24
MAX_REVIEWS_PAGE = 51       # the review service numbers pages 0 to 50
MAX_QUESTIONS_PAGE = 100
MAX_STORES = 20             # the site refuses a limit above 20
MAX_RADIUS = 500
MAX_PLACE_LENGTH = 80


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class ProductsRefField(RefField):
    """'85978609, 17079185, <link>' -> the TCINs, in order, repeats dropped."""
    resolver = staticmethod(refs.resolve_products)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class BrandRefField(RefField):
    resolver = staticmethod(refs.resolve_brand)


class SellerRefField(RefField):
    resolver = staticmethod(refs.resolve_seller)


class StoreRefField(RefField):
    resolver = staticmethod(refs.resolve_store)


class StateRefField(RefField):
    resolver = staticmethod(refs.resolve_state)


class CodeRefField(RefField):
    resolver = staticmethod(refs.resolve_code)


class FiltersField(RefField):
    """'5tdv0, 4yagy' -> the facet option ids."""
    resolver = staticmethod(refs.resolve_filters)


class ZipField(StrippedString):
    """A US ZIP code, 5 digits (a ZIP+4 keeps its first five)."""

    def __init__(self, **kwargs):
        if not kwargs.get("required"):
            kwargs.setdefault("required", False)
            kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        value = value.split("-", 1)[0].strip()
        if not refs.ZIP_RE.match(value):
            raise ValidationError("A US ZIP code has 5 digits (10001).")
        return value


def _store_field():
    return StoreRefField(required=False, load_default=None,
                         metadata={"description": "price (and stock) at this store: a store number (3412) or a "
                                                  "target.com store link; without it, the online price"})


def _zip_field():
    return ZipField(metadata={"description": "price (and stock) at the store nearest this ZIP code (10001); "
                                             "use it instead of store"})


def _page_field(max_page=MAX_LISTING_PAGE, per_page=24):
    return PageField(max_page=max_page, metadata={"description": f"page number, from 1 ({per_page} per page, "
                                                                 f"up to page {max_page})"})


def _one_place(data):
    """`store` and `zip` both name the store that prices the answer."""
    if data.get("store") and data.get("zip"):
        raise ValidationError("Give store or zip, not both.", field_name="zip")


def _price_range(data):
    low, high = data.get("min_price"), data.get("max_price")
    if low is not None and high is not None and low > high:
        raise ValidationError("min_price is above max_price.", field_name="min_price")


class _PlaceSchema(BaseSchema):
    store = _store_field()
    zip = _zip_field()

    @validates_schema
    def _check_place(self, data, **kwargs):
        _one_place(data)


# ---- listings ------------------------------------------------------------------------

class _ListingSchema(_PlaceSchema):
    page = _page_field()
    sort = ChoiceField(dict(refs.BROWSE_SORTS),
                       metadata={"description": "featured, price_low, price_high, top_rated, best_selling or newest; "
                                                "without it, the site's own order for the listing"})
    filters = FiltersField(required=False, load_default=None,
                           metadata={"description": "comma-separated ids of facet options from the `facets` a result "
                                                    "page returns (5tdv0,4yagy)"})
    min_price = Price(metadata={"description": "lowest price, in US dollars"})
    max_price = Price(metadata={"description": "highest price, in US dollars"})
    include_sponsored = Flag(load_default=False,
                             metadata={"description": "true adds the sponsored products the site mixes into the page "
                                                      "(flagged is_sponsored)"})

    @validates_schema
    def _check_prices(self, data, **kwargs):
        _price_range(data)


class ProductsSearchSchema(_ListingSchema):
    query = QueryField(metadata={"description": "search keywords"})
    sort = ChoiceField(dict(refs.SORTS),
                       metadata={"description": "relevance, featured, price_low, price_high, top_rated, best_selling "
                                                "or newest; without it, relevance"})
    category = CategoryRefField(required=False, load_default=None,
                                metadata={"description": "search inside this category: a category id or link"})


class CategoriesProductsSchema(_ListingSchema):
    category = CategoryRefField(metadata={"description": "category id (4yi5p) or a target.com category link"})


class BrandsProductsSchema(_ListingSchema):
    brand = BrandRefField(metadata={"description": "brand id (5y3ej) or a target.com brand link"})


class SellersProductsSchema(_ListingSchema):
    seller = SellerRefField(metadata={"description": "seller id (10032351) or a target.com seller link"})


class DealsListSchema(_ListingSchema):
    type = ChoiceField(list(refs.DEAL_TYPES), load_default="top_deals",
                       metadata={"description": "top_deals (the site's Top Deals page) or clearance"})


# ---- products ------------------------------------------------------------------------

class ProductsLookupSchema(_PlaceSchema):
    code = CodeRefField(metadata={"description": "a UPC barcode (195950543698) or a DPCI (057-10-8384)"})


class ProductsDetailsSchema(_PlaceSchema):
    product = ProductRefField(metadata={"description": "TCIN (85978609) or a target.com product link"})


class ProductsBulkSchema(_PlaceSchema):
    products = ProductsRefField(metadata={"description": "up to 30 TCINs or product links, comma-separated"})


class ProductsAvailabilitySchema(BaseSchema):
    product = ProductRefField(metadata={"description": "TCIN (85978609) or a target.com product link; for a product "
                                                       "with variants, one variant's TCIN"})
    zip = ZipField(required=True, metadata={"description": "ZIP code (10001): the 20 nearest stores are answered"})


class ProductsReviewsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "TCIN (85978609) or a target.com product link"})
    page = _page_field(MAX_REVIEWS_PAGE, per_page=50)
    sort = ChoiceField(dict(refs.REVIEW_SORTS), load_default=refs.REVIEW_SORTS["newest"],
                       metadata={"description": "newest, most_helpful, highest_rating or lowest_rating"})
    rating = CommaListField(allowed=("1", "2", "3", "4", "5"), max_items=5,
                            metadata={"description": "only reviews with these star ratings, comma-separated (1,2)"})
    verified_only = Flag(load_default=False, metadata={"description": "true: only reviews of verified purchases"})
    with_photos = Flag(load_default=False, metadata={"description": "true: only reviews with photos"})
    topic = StrippedString(load_default=None, validate=_max_length(60),
                           metadata={"description": "only reviews about this topic, a name from the answer's "
                                                    "`topics` (battery life)"})


class ProductsQuestionsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "TCIN (85978609) or a target.com product link"})
    page = _page_field(MAX_QUESTIONS_PAGE, per_page=100)
    sort = ChoiceField(dict(refs.QUESTION_SORTS), load_default=refs.QUESTION_SORTS["most_answers"],
                       metadata={"description": "most_answers, newest, recently_answered or fewest_answers"})


class ProductsSuggestionsSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the start of a search term"})


# ---- categories / sellers ------------------------------------------------------------

class CategoriesListSchema(BaseSchema):
    category = CategoryRefField(required=False, load_default=None,
                                metadata={"description": "a category id or link: answers its subcategories; without "
                                                         "it, the site's departments"})


class SellersDetailsSchema(BaseSchema):
    seller = SellerRefField(metadata={"description": "seller id (10032351) or a target.com seller link"})


# ---- stores --------------------------------------------------------------------------

class StoresSearchSchema(BaseSchema):
    place = QueryField(max_length=MAX_PLACE_LENGTH,
                       metadata={"description": "a ZIP code (10001), a city (Chicago), a city and state (Austin, TX) "
                                                "or a state code (VT)"})
    radius = PositiveInt(max_value=MAX_RADIUS, load_default=100,
                         metadata={"description": "search radius in miles (default 100, up to 500)"})
    limit = LimitField(default=MAX_STORES, max_size=MAX_STORES,
                       metadata={"description": "stores to return, nearest first (up to 20)"})


class StoresDetailsSchema(BaseSchema):
    store = StoreRefField(metadata={"description": "store number (3412) or a target.com store link"})


class StoresListSchema(BaseSchema):
    state = StateRefField(required=False, load_default=None,
                          metadata={"description": "a state's name (New York) or code (NY): answers every store in "
                                                   "it; without it, the states"})
