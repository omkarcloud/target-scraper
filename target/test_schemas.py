"""Offline tests for the /target/* request schemas and the reference
resolvers.

    python -m pytest target/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schema_fields import load_query  # noqa: E402
from target import refs, schemas  # noqa: E402

PRODUCT_LINK = "https://www.target.com/p/ap2022-true-wireless-bluetooth-headphones/-/A-85978609"


def errors(schema, query):
    with pytest.raises(ValidationError) as e:
        schema().load(query)
    return e.value.normalized_messages()


# ---- refs ----------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("85978609", "85978609"),
    (" 85978609 ", "85978609"),
    ("A-85978609", "85978609"),
    (PRODUCT_LINK, "85978609"),
    ("www.target.com/p/-/A-85978609", "85978609"),
    ("/p/-/A-85978609", "85978609"),
    # the variant a family's link has selected is the product meant
    ("https://www.target.com/p/x/-/A-94500862?preselect=13376546#lnk=sametab", "13376546"),
])
def test_resolve_product(value, expected):
    assert refs.resolve_product(value) == expected


@pytest.mark.parametrize("value", ["abc", "123", "https://www.amazon.com/dp/B0", "", None,
                                   "https://www.target.com/c/coffee/-/N-4yi5p"])
def test_resolve_product_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_product(value)


def test_resolve_products():
    assert refs.resolve_products("85978609, 17079185") == ["85978609", "17079185"]
    assert refs.resolve_products("85978609,,85978609," + PRODUCT_LINK) == ["85978609"]
    with pytest.raises(ValueError) as e:
        refs.resolve_products(",".join(str(10000000 + i) for i in range(refs.MAX_BULK_PRODUCTS + 1)))
    assert str(e.value) == "At most 30 products per call."
    assert len(refs.resolve_products(",".join(str(10000000 + i) for i in range(refs.MAX_BULK_PRODUCTS)))) == 30
    with pytest.raises(ValueError):
        refs.resolve_products("85978609,abc")


@pytest.mark.parametrize("value, expected", [
    ("4yi5p", "4yi5p"),
    ("https://www.target.com/c/coffee-beverages-grocery/-/N-4yi5p", "4yi5p"),
    ("https://www.target.com/c/coffee/-/N-4yi5pZ5tdv0", "4yi5p"),          # a link with a filter applied
    ("/c/-/N-4yi5p", "4yi5p"),
    ("N-4yi5p", "4yi5p"),
])
def test_resolve_category(value, expected):
    assert refs.resolve_category(value) == expected


def test_resolve_category_brand_and_seller_refuse_each_others_links():
    with pytest.raises(ValueError):
        refs.resolve_category("https://www.target.com/b/apple/-/N-5y3ej")
    with pytest.raises(ValueError):
        refs.resolve_category("Coffee!")
    with pytest.raises(ValueError):
        refs.resolve_brand("https://www.target.com/c/coffee/-/N-4yi5p")
    with pytest.raises(ValueError):
        refs.resolve_seller("abc")
    assert refs.resolve_brand("https://www.target.com/b/apple/-/N-5y3ej") == "5y3ej"
    assert refs.resolve_brand("q643leciu8o") == "q643leciu8o"
    assert refs.resolve_seller("https://www.target.com/sp/alucset-llc/-/N-10032351") == "10032351"
    assert refs.resolve_seller("https://www.target.com/sp/-/N-10032351?x=1") == "10032351"


@pytest.mark.parametrize("value, expected", [
    ("3412", "3412"),
    ("https://www.target.com/sl/chelsea-23rd-and-8th/3412", "3412"),
    ("www.target.com/sl/x/3412?ref=1", "3412"),
])
def test_resolve_store(value, expected):
    assert refs.resolve_store(value) == expected


@pytest.mark.parametrize("value", ["T3412", "0", "99999999", "chelsea"])
def test_resolve_store_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_store(value)


def test_resolve_code():
    assert refs.resolve_code("195950543698") == "195950543698"
    assert refs.resolve_code("0195950543698") == "0195950543698"
    assert refs.resolve_code("057-10-8384") == "057-10-8384"
    assert refs.resolve_code("057108384") == "057-10-8384"            # a DPCI typed without its dashes
    assert refs.resolve_code("057 10 8384") == "057-10-8384"
    for bad in ("12345", "abc", ""):
        with pytest.raises(ValueError):
            refs.resolve_code(bad)
    assert refs.same_barcode("195950543698", "0195950543698")         # UPC-A inside an EAN-13
    assert not refs.same_barcode("195950543698", "195950543699")


def test_resolve_filters():
    assert refs.resolve_filters("5tdv0,4yagy") == ["5tdv0", "4yagy"]
    assert refs.resolve_filters("5tdv0Z4yagy") == ["5tdv0", "4yagy"]  # as the site's own links join them
    assert refs.resolve_filters(" 5tdv0 , 4yagy ,5tdv0") == ["5tdv0", "4yagy"]
    with pytest.raises(ValueError):
        refs.resolve_filters("bad id!")
    with pytest.raises(ValueError) as e:
        refs.resolve_filters(",".join(f"5tdv{i:02d}" for i in range(refs.MAX_FILTERS + 1)))
    assert str(e.value) == "At most 12 filters."


@pytest.mark.parametrize("value", ["NY", "ny", "New York", " new york ",
                                   "https://www.target.com/store-locator/store-directory/new-york"])
def test_resolve_state(value):
    assert refs.resolve_state(value) == "NY"


@pytest.mark.parametrize("value", ["ZZ", "Narnia", "Puerto Rico", ""])
def test_resolve_state_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_state(value)


def test_links():
    assert refs.product_link("85978609") == "https://www.target.com/p/-/A-85978609"
    assert refs.category_link("4yi5p") == "https://www.target.com/c/-/N-4yi5p"
    assert refs.brand_link("5y3ej") == "https://www.target.com/b/-/N-5y3ej"
    assert refs.seller_link("10032351") == "https://www.target.com/sp/-/N-10032351"
    assert refs.store_link("3412", "Chelsea 23rd and 8th") == "https://www.target.com/sl/chelsea-23rd-and-8th/3412"
    assert refs.store_link("3412", None) == "https://www.target.com/sl/-/3412"
    assert refs.search_path("a b&c") == "/s?searchTerm=a%20b%26c"
    assert refs.absolute_link("/c/x") == "https://www.target.com/c/x"
    assert refs.absolute_link("www.target.com/sp/x") == "https://www.target.com/sp/x"
    assert refs.absolute_link("//target.scene7.com/a") == "https://target.scene7.com/a"
    assert refs.absolute_link(None) is None
    # every link a resolver takes is one the builders make
    assert refs.resolve_product(refs.product_link("85978609")) == "85978609"
    assert refs.resolve_category(refs.category_link("4yi5p")) == "4yi5p"
    assert refs.resolve_brand(refs.brand_link("5y3ej")) == "5y3ej"
    assert refs.resolve_seller(refs.seller_link("10032351")) == "10032351"
    assert refs.resolve_store(refs.store_link("3412", "Chelsea 23rd and 8th")) == "3412"
    assert refs.resolve_state(refs.SITE + refs.state_directory_path(refs.state_slug(refs.STATES["NY"]))) == "NY"


def test_sort_tables_name_the_sites_own_values():
    assert refs.SORTS == {"relevance": "relevance", "featured": "Featured", "price_low": "PriceLow",
                          "price_high": "PriceHigh", "top_rated": "RatingHigh", "best_selling": "bestselling",
                          "newest": "newest"}
    assert refs.BROWSE_SORTS == {k: v for k, v in refs.SORTS.items() if k != "relevance"}
    assert refs.DEAL_TYPES == {"top_deals": "4xw74", "clearance": "5q0ga"}
    assert refs.REVIEW_SORTS["newest"] == "most_recent" and refs.QUESTION_SORTS["most_answers"] == "MOST_ANSWERS"
    assert len(refs.STATES) == 50


# ---- listings ------------------------------------------------------------------------

def test_search_defaults():
    assert schemas.ProductsSearchSchema().load({"query": " coffee "}) == {
        "query": "coffee", "category": None, "store": None, "zip": None, "page": 1, "sort": None, "filters": None,
        "min_price": None, "max_price": None, "include_sponsored": False}


def test_search_with_everything():
    data = schemas.ProductsSearchSchema().load({
        "query": "coffee", "sort": "price_low", "filters": "5tdv0,4yagy", "min_price": "20", "max_price": "30",
        "include_sponsored": "true", "zip": "10001-1234", "page": "2",
        "category": "https://www.target.com/c/coffee/-/N-4yi5p"})
    assert data["sort"] == "PriceLow" and data["filters"] == ["5tdv0", "4yagy"]
    assert (data["min_price"], data["max_price"]) == (20, 30)
    assert data["include_sponsored"] is True and data["zip"] == "10001" and data["page"] == 2
    assert data["category"] == "4yi5p"
    assert schemas.ProductsSearchSchema().load({
        "query": "coffee", "store": "https://www.target.com/sl/chelsea-23rd-and-8th/3412"})["store"] == "3412"


@pytest.mark.parametrize("query, field", [
    ({}, "query"),
    ({"query": "coffee", "sort": "bogus"}, "sort"),
    ({"query": "coffee", "filters": "bad id!"}, "filters"),
    ({"query": "coffee", "store": "3412", "zip": "10001"}, "zip"),
    ({"query": "coffee", "min_price": "30", "max_price": "20"}, "min_price"),
    ({"query": "coffee", "page": "51"}, "page"),
    ({"query": "coffee", "page": "0"}, "page"),
    ({"query": "coffee", "zip": "abc"}, "zip"),
    ({"query": "coffee", "store": "chelsea"}, "store"),
    ({"query": "coffee", "category": "Coffee!"}, "category"),
    ({"query": "coffee", "nope": "1"}, "nope"),
])
def test_search_refuses(query, field):
    assert field in errors(schemas.ProductsSearchSchema, query)


def test_a_refusal_names_its_field_in_the_400_body():
    data, body = load_query(schemas.ProductsSearchSchema, {"query": "coffee", "store": "3412", "zip": "10001"})
    assert data is None and body["error"] == "Invalid parameters: zip: Give store or zip, not both."
    data, body = load_query(schemas.ProductsSearchSchema, {"query": "coffee", "sort": "bogus"})
    assert "relevance, featured, price_low, price_high, top_rated, best_selling, newest" in body["error"]


@pytest.mark.parametrize("schema, key, value, resolved", [
    (schemas.CategoriesProductsSchema, "category", "https://www.target.com/c/coffee-beverages-grocery/-/N-4yi5p", "4yi5p"),
    (schemas.BrandsProductsSchema, "brand", "https://www.target.com/b/apple/-/N-5y3ej", "5y3ej"),
    (schemas.SellersProductsSchema, "seller", "https://www.target.com/sp/alucset-llc/-/N-10032351", "10032351"),
])
def test_the_other_listings_take_their_own_ref_and_the_shared_params(schema, key, value, resolved):
    data = schema().load({key: value, "page": "3", "sort": "newest", "zip": "10001"})
    assert data[key] == resolved and data["page"] == 3 and data["sort"] == "newest" and data["zip"] == "10001"
    assert key in errors(schema, {})
    assert "page" in errors(schema, {key: value, "page": "51"})
    # relevance needs a keyword: on these listings the site would count one page of 24
    assert errors(schema, {key: value, "sort": "relevance"}) == {"sort": [
        "Must be one of: featured, price_low, price_high, top_rated, best_selling, newest."]}


def test_deals():
    assert schemas.DealsListSchema().load({})["type"] == "top_deals"
    assert "sort" in errors(schemas.DealsListSchema, {"sort": "relevance"})
    assert schemas.ProductsSearchSchema().load({"query": "lego", "sort": "relevance"})["sort"] == "relevance"
    assert schemas.DealsListSchema().load({"type": "clearance", "page": "2"})["type"] == "clearance"
    assert errors(schemas.DealsListSchema, {"type": "x"}) == {"type": ["Must be one of: top_deals, clearance."]}


# ---- products ------------------------------------------------------------------------

def test_lookup_details_and_bulk():
    assert schemas.ProductsLookupSchema().load({"code": "057108384"}) == {"code": "057-10-8384", "store": None,
                                                                         "zip": None}
    assert "code" in errors(schemas.ProductsLookupSchema, {"code": "12345"})
    assert schemas.ProductsDetailsSchema().load({"product": PRODUCT_LINK, "store": "3412"}) == {
        "product": "85978609", "store": "3412", "zip": None}
    assert "product" in errors(schemas.ProductsDetailsSchema, {"product": "abc"})
    assert "zip" in errors(schemas.ProductsDetailsSchema, {"product": "85978609", "store": "3412", "zip": "10001"})
    assert schemas.ProductsBulkSchema().load({"products": "85978609, https://www.target.com/p/-/A-17079185"}) == {
        "products": ["85978609", "17079185"], "store": None, "zip": None}
    too_many = ",".join(str(10000000 + i) for i in range(31))
    assert errors(schemas.ProductsBulkSchema, {"products": too_many}) == {"products": ["At most 30 products per call."]}
    assert "products" in errors(schemas.ProductsBulkSchema, {})


def test_availability_needs_a_zip():
    assert schemas.ProductsAvailabilitySchema().load({"product": "85978609", "zip": "10011"}) == {
        "product": "85978609", "zip": "10011"}
    assert errors(schemas.ProductsAvailabilitySchema, {"product": "85978609"}) == {
        "zip": ["Missing data for required field."]}
    assert "zip" in errors(schemas.ProductsAvailabilitySchema, {"product": "85978609", "zip": "1001"})
    assert "store" in errors(schemas.ProductsAvailabilitySchema, {"product": "85978609", "zip": "10011",
                                                                   "store": "3412"})


def test_reviews():
    assert schemas.ProductsReviewsSchema().load({"product": "85978609"}) == {
        "product": "85978609", "page": 1, "sort": "most_recent", "rating": None, "verified_only": False,
        "with_photos": False, "topic": None}
    data = schemas.ProductsReviewsSchema().load({
        "product": "85978609", "rating": "2,1", "verified_only": "true", "with_photos": "1",
        "topic": " battery life ", "sort": "most_helpful", "page": "51"})
    assert data["rating"] == ["2", "1"] and data["verified_only"] is True and data["with_photos"] is True
    assert data["topic"] == "battery life" and data["sort"] == "helpfulness_desc" and data["page"] == 51
    assert "rating" in errors(schemas.ProductsReviewsSchema, {"product": "85978609", "rating": "6"})
    assert "page" in errors(schemas.ProductsReviewsSchema, {"product": "85978609", "page": "52"})
    assert "sort" in errors(schemas.ProductsReviewsSchema, {"product": "85978609", "sort": "bogus"})
    assert "topic" in errors(schemas.ProductsReviewsSchema, {"product": "85978609", "topic": "x" * 61})


def test_questions_and_suggestions():
    assert schemas.ProductsQuestionsSchema().load({"product": "85978609"}) == {
        "product": "85978609", "page": 1, "sort": "MOST_ANSWERS"}
    assert schemas.ProductsQuestionsSchema().load({"product": "85978609", "sort": "newest"})["sort"] == "MOST_RECENT"
    assert "page" in errors(schemas.ProductsQuestionsSchema, {"product": "85978609", "page": "101"})
    # no question carries a helpful vote on the site: most_helpful would answer the newest order
    assert "sort" in errors(schemas.ProductsQuestionsSchema, {"product": "85978609", "sort": "most_helpful"})
    assert schemas.ProductsSuggestionsSchema().load({"query": "coff"}) == {"query": "coff"}
    assert "query" in errors(schemas.ProductsSuggestionsSchema, {})
    assert "query" in errors(schemas.ProductsSuggestionsSchema, {"query": "x" * 101})


# ---- categories / sellers / stores -----------------------------------------------------

def test_categories_and_sellers():
    assert schemas.CategoriesListSchema().load({}) == {"category": None}
    assert schemas.CategoriesListSchema().load({"category": "N-4yi5p"}) == {"category": "4yi5p"}
    assert schemas.SellersDetailsSchema().load(
        {"seller": "https://www.target.com/sp/alucset-llc/-/N-10032351"}) == {"seller": "10032351"}
    assert "seller" in errors(schemas.SellersDetailsSchema, {})


def test_stores():
    assert schemas.StoresSearchSchema().load({"place": "10001"}) == {"place": "10001", "radius": 100, "limit": 20}
    assert schemas.StoresSearchSchema().load({"place": "Chicago", "radius": "25", "limit": "5"}) == {
        "place": "Chicago", "radius": 25, "limit": 5}
    assert "radius" in errors(schemas.StoresSearchSchema, {"place": "Austin, TX", "radius": "501"})
    assert "limit" in errors(schemas.StoresSearchSchema, {"place": "x", "limit": "21"})
    assert "place" in errors(schemas.StoresSearchSchema, {})
    assert "place" in errors(schemas.StoresSearchSchema, {"place": "x" * 81})
    assert schemas.StoresDetailsSchema().load({"store": "3412"}) == {"store": "3412"}
    assert "store" in errors(schemas.StoresDetailsSchema, {"store": "T3412"})
    assert schemas.StoresListSchema().load({}) == {"state": None}
    assert schemas.StoresListSchema().load({"state": "new york"}) == {"state": "NY"}
    assert "state" in errors(schemas.StoresListSchema, {"state": "Narnia"})
