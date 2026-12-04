"""Offline tests for target/parsers.py against the raw captures in
fixtures/ (taken 2026-12-03 and 2026-12-04, untrimmed; the large ones are
gzipped), plus the transport's reading of the site's error bodies.

    python -m pytest target/test_parsers.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from target import fetch, parsers  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def raw(name):
    """A fixture's text; a large capture is stored as <name>.gz."""
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return f.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def load(name):
    return json.loads(raw(name))


def listing(name, see_price_in_cart=False):
    return parsers.parse_listing(load(name)["data"]["search"], 1, see_price_in_cart)


def product(name, tcin=None, **kwargs):
    return parsers.parse_product(load(name)["data"]["product"], tcin, **kwargs)


def row(rows, tcin):
    return next(r for r in rows if r["tcin"] == tcin)


def keys_are_snake_case(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            assert key == key.lower() and " " not in key, f"{path}.{key}"
            keys_are_snake_case(item, f"{path}.{key}")
    elif isinstance(value, list):
        for item in value:
            keys_are_snake_case(item, path + "[]")


# ---- listings ------------------------------------------------------------------------

def test_search_page():
    page = listing("listing_search_coffee_store_3412.json")
    assert page["pagination"] == {"page": 1, "items_per_page": 24, "total_pages": 50, "total_count": 25205}
    assert [r["tcin"] for r in page["results"]][:4] == ["26400934", "17079185", "50883693", "13397813"]
    assert len(page["results"]) == 24 and not any(r["is_sponsored"] for r in page["results"])
    assert page["applied_filters"] == [] and page["breadcrumbs"] == []
    first = page["results"][0]
    assert first["title"] == "Starbucks Holiday Blend Medium Roast Ground Coffee - 10oz"
    assert first["link"] == "https://www.target.com/p/starbucks-holiday-blend-medium-roast-ground-coffee-10oz/-/A-26400934"
    assert first["kind"] == "stand_alone" and first["dpci"] == "231-10-0088"
    assert first["brand"] == {"id": "7w24v", "name": "Starbucks", "link": "https://www.target.com/b/starbucks/-/N-7w24v"}
    assert first["item_type"] == "Coffee" and first["category_id"] == "x2hqv" and first["parent_category_id"] == "4yi5p"
    assert first["image"] == "https://target.scene7.com/is/image/Target/GUEST_395e4e20-047e-4bd0-bf4b-901250bf9958"
    assert first["pricing"]["price"] == 14.39 and first["pricing"]["regular_price"] == 14.39
    assert first["pricing"]["currency"] == "USD" and first["pricing"]["price_type"] == "regular"
    assert first["pricing"]["unit_price"] == 1.44 and first["pricing"]["unit_price_unit"] == "ounce"
    assert first["pricing"]["store_id"] == "3412"                      # the store that priced the row
    assert first["rating"] == {"average": 4.34, "count": 573, "secondary_ratings": [
        {"name": "quality", "value": 3.78}, {"name": "taste", "value": 3.62}, {"name": "value", "value": 3.48}]}
    assert first["specifications"][:2] == [{"name": "Features", "value": "Limited Ingredients"},
                                           {"name": "Coffee Bean Type", "value": "Arabica Beans"}]
    assert first["is_snap_eligible"] is True and first["is_marketplace"] is False and first["parent"] is None
    keys_are_snake_case(page)


def test_search_facets_are_what_filters_takes():
    page = listing("listing_search_coffee_store_3412.json")
    assert len(page["facets"]) == 15
    deals = page["facets"][0]
    assert (deals["id"], deals["name"], deals["type"]) == ("d_deals", "Deals", "checkbox")
    assert deals["options"][:2] == [{"id": "akkos", "name": "All Deals", "value": "all deals"},
                                    {"id": "5tdv0", "name": "Sale", "value": "sale"}]


def test_applied_filters_echo_the_ids_asked_for():
    page = listing("listing_search_coffee_filters.json")
    assert page["pagination"]["total_count"] == 58 and page["pagination"]["total_pages"] == 3
    assert page["applied_filters"] == [
        {"facet_id": "d_deals", "facet": "Deals", "id": "5tdv0", "name": "Sale"},
        {"facet_id": "d_coffee_roast", "facet": "Roast Type", "id": "4yagy", "name": "Dark Roast"}]
    ranged = listing("listing_search_coffee_price_20_30.json")
    assert ranged["applied_filters"] == [{"facet_id": "d_pricerange", "facet": "price range", "id": None,
                                          "name": "$20 – $30"}]


def test_sponsored_rows_are_flagged():
    page = listing("listing_search_coffee_sponsored.json")
    assert len(page["results"]) == 30 and sum(r["is_sponsored"] for r in page["results"]) == 6


def test_a_store_brings_circle_offers():
    page = listing("listing_search_coffee_store_3412.json")
    offer = row(page["results"], "94462115")["circle_offers"]
    assert offer == [{"id": "88815991", "value": "$1 off", "description": "Coupon: $1 off",
                      "link": "https://www.target.com/circle/o/caf-bustelo/-/88815991"}]


def test_a_variant_row_names_its_family():
    page = listing("listing_search_coffee_store_3412.json")
    folgers = row(page["results"], "13397813")
    assert folgers["kind"] == "variation_child"
    parent = folgers["parent"]
    assert parent["tcin"] == "94500862" and parent["title"] == "Folgers Ground Coffee"
    assert parent["kind"] == "variation_parent"
    assert parent["link"] == "https://www.target.com/p/folgers-gourmet-supreme-ground-coffee/-/A-94500862"
    assert parent["pricing"]["price"] is None and parent["pricing"]["price_text"] == "$8.39 - $22.99"
    assert (parent["pricing"]["price_min"], parent["pricing"]["price_max"]) == (8.39, 22.99)
    assert parent["rating"]["average"] == 4.44 and parent["rating"]["count"] == 6893
    assert parent["options"] == [
        {"name": "Flavor", "values": ["Classic", "Black Silk", "Breakfast Blend", "Colombian", "Gourmet Supreme",
                                      "Half Caff"]},
        {"name": "Size", "values": ["9.6", "25.9", "33.7", "22.6"]}]
    assert parent["review_summary"]["sentiment"] == "positive"
    assert parent["review_summary"]["pros"][:2] == ["Rich aroma", "Easy brewing"]


def test_a_family_regular_price_range_is_read_from_its_text():
    page = listing("listing_brand_5y3ej.json")
    ipad = row(page["results"], "91122006")["parent"]
    assert ipad["pricing"]["price_text"] == "$399.99 - $749.99"
    assert (ipad["pricing"]["price_min"], ipad["pricing"]["price_max"]) == (399.99, 749.99)
    assert (ipad["pricing"]["regular_price"], ipad["pricing"]["regular_price_max"]) == (449.99, 799.99)
    assert ipad["pricing"]["price_type"] == "sale"
    # "none" is the site's word for a promotion without a threshold
    assert ipad["promotions"][0]["message"] == "Apple iPad (A16) 11-inch Wi-Fi 256GB (2025, 11th gen) on select items"
    assert ipad["promotions"][0]["threshold_type"] is None
    macbook = row(page["results"], "91122047")
    assert macbook["top_specs"] == ["128GB HDD", "12GB RAM", '13" Screen', "USB-C"]
    assert macbook["badges"] == ["600+ bought in last month"] and macbook["release_date"] == "2026-03-11"


def test_category_listing_has_breadcrumbs_and_related_links():
    page = listing("listing_category_4yi5p.json")
    assert page["pagination"]["total_count"] == 2065
    assert [c["id"] for c in page["breadcrumbs"]] == ["5xt1a", "5xt0r", "4yi5p"]
    assert page["breadcrumbs"][-1] == {"id": "4yi5p", "name": "Coffee", "link": "https://www.target.com/c/-/N-4yi5p"}
    assert len(page["related_searches"]) == 20 and len(page["related_categories"]) == 20
    assert page["related_searches"][0] == {"name": "coffee in a can",
                                           "link": "https://www.target.com/s?searchTerm=coffee%20in%20a%20can"}
    assert page["related_categories"][0] == {
        "name": "Cold Brew & Bottled Coffee",
        "link": "https://www.target.com/c/cold-brew-coffee-beverages-grocery/-/N-260b3"}


def test_deals_rows_carry_promotions_and_price_ranges():
    page = listing("listing_deals.json")
    assert page["breadcrumbs"] == [{"id": "4xw74", "name": "Deals", "link": "https://www.target.com/c/-/N-4xw74"}]
    assert sorted({r["kind"] for r in page["results"]}) == ["collection_child", "collection_parent", "stand_alone",
                                                            "variation_child"]
    candy = row(page["results"], "83023701")
    assert candy["promotions"] == [{
        "id": "654939956", "message": "Buy 1 get 1 25% off select chocolate candy", "type": "BOGO",
        "threshold_type": "quantity", "threshold_value": 1, "reward_type": "PercentageOff", "reward_value": 25,
        "channel": "online_and_store", "is_circle_offer": False}]
    collection = row(page["results"], "83252235")
    assert collection["kind"] == "collection_parent" and collection["pricing"]["price"] is None
    assert (collection["pricing"]["price_min"], collection["pricing"]["price_max"]) == (7.39, 19.99)
    assert collection["pricing"]["price_note"] == "When purchased online"


def test_see_price_in_cart_price_stays_out_unless_switched_on():
    """The site prints "See price in cart" and still sends the price: the
    parser leaves it out until config.TARGET_SEE_PRICE_IN_CART_PRICES is on."""
    hidden = row(listing("listing_clearance.json")["results"], "95271339")["pricing"]
    assert hidden["price"] is None and hidden["savings_amount"] is None and hidden["savings_percent"] is None
    assert hidden["is_price_hidden"] is True and hidden["price_hidden_reason"] == "see_price_in_cart"
    assert hidden["price_text"] == "See price in cart" and hidden["regular_price"] == 24.99
    shown = row(listing("listing_clearance.json", see_price_in_cart=True)["results"], "95271339")["pricing"]
    assert shown["price"] == 21.24 and shown["is_price_hidden"] is True
    assert sum(r["pricing"]["is_price_hidden"] for r in listing("listing_clearance.json")["results"]) == 3
    # a family's hidden price is its range: it stays out the same way
    family = {"hide_price": "SEE_PRICE_IN_CART", "formatted_current_price": "See price in cart",
              "current_retail_min": 35.0, "current_retail_max": 50.0}
    hidden = parsers.parse_pricing(family)
    assert (hidden["price"], hidden["price_min"], hidden["price_max"]) == (None, None, None)
    shown = parsers.parse_pricing(family, see_price_in_cart=True)
    assert (shown["price_min"], shown["price_max"]) == (35, 50) and shown["is_price_hidden"] is True


def test_seller_listing_rows_are_marketplace_rows():
    page = listing("listing_seller_wsiwk.json")
    assert page["applied_filters"] == [{"facet_id": "d_sellers_all", "facet": "Sold by", "id": "wsiwk",
                                        "name": "Alucset LLC"}]
    assert page["pagination"]["total_count"] == 9650
    first = page["results"][0]
    assert first["tcin"] == "1015651255" and first["dpci"] is None and first["is_marketplace"] is True
    assert all(r["seller_id"] for r in page["results"])
    assert first["pricing"]["price"] == 30.99 and first["pricing"]["regular_price"] == 42.99
    assert first["pricing"]["price_type"] == "sale" and first["pricing"]["savings_percent"] == 28


def test_barcode_search_answers_the_one_product():
    page = listing("listing_search_upc.json")
    assert page["pagination"]["total_count"] == 1 and [r["tcin"] for r in page["results"]] == ["85978609"]
    # a search the site cannot match falls back to its own suggestions, never to one row
    assert listing("listing_search_nonsense.json")["pagination"]["total_count"] == 200


def test_listing_of_an_empty_answer():
    page = parsers.parse_listing({}, 3)
    assert page["results"] == [] and page["facets"] == []
    assert page["pagination"] == {"page": 3, "items_per_page": 24, "total_pages": 0, "total_count": 0}


# ---- products/details ----------------------------------------------------------------

def test_product():
    p = product("product_85978609.json")
    assert p["tcin"] == "85978609" and p["kind"] == "stand_alone"
    assert p["title"] == "Apple AirPods Pro 3 Wireless Earbuds with Active Noise Cancellation"
    assert p["link"] == "https://www.target.com/p/ap2022-true-wireless-bluetooth-headphones/-/A-85978609"
    assert p["dpci"] == "057-10-8384" and p["upc"] == "195950543698"
    assert p["brand"] == {"id": "5y3ej", "name": "Apple", "link": "https://www.target.com/b/apple/-/N-5y3ej"}
    assert (p["item_type"], p["product_type"], p["department"]) == ("Headphones", "ELECTRONICS", "PORTABLE ELECTRONICS")
    assert len(p["images"]) == 9 and p["images"][0] == p["image"] and len(p["videos"]) == 2
    pricing = p["pricing"]
    assert (pricing["price"], pricing["regular_price"], pricing["price_type"]) == (199.99, 249.99, "sale")
    assert (pricing["savings_amount"], pricing["savings_percent"]) == (50, 20)
    assert pricing["sale_note"] == "Ends Saturday" and pricing["store_id"] == "3991"
    assert p["badges"] == ["Bestseller", "Rarely returned"]
    assert p["top_specs"] == ["Noise canceling", "True wireless", "USB-C"]
    assert len(p["specifications"]) == 15 and p["specifications"][0] == {"name": "Weight", "value": "1.55 Ounces"}
    assert len(p["highlights"]) == 8 and p["highlights"][0].startswith("WORLD’S BEST IN-EAR ACTIVE NOISE CANCELLATION")
    assert p["feature_badges"][0]["name"] == "Bluetooth" and len(p["feature_badges"]) == 4
    assert p["release_date"] == "2025-09-19" and p["origin"] == "Imported" and p["purchase_limit"] == 2
    assert p["package"] == {"width": 3.18, "height": 1.77, "depth": 3.66, "dimension_unit": "inch",
                            "weight": 0.3748, "weight_unit": "pound"}
    assert p["returns"]["days"] == 14 and p["returns"]["days_for_circle_card_holders"] == 44
    assert p["returns"]["method"] == "Store Only"
    assert p["shipping_policy"]["is_free_shipping"] is True
    assert "Alaska" in p["shipping_policy"]["excluded_destinations"]
    assert p["category"] == {"id": "8ijm1", "name": "Wireless Earbuds"}
    assert [c["id"] for c in p["breadcrumbs"]] == ["5xtg6", "5xteg", "fxg7i", "8ijm1"]
    assert p["rating"]["average"] == 3.93 and p["rating"]["count"] == 2688 and p["rating"]["review_count"] == 979
    assert p["rating"]["distribution"] == {"5": 1818, "4": 125, "3": 70, "2": 73, "1": 602}
    assert p["rating"]["secondary_ratings"][0] == {"name": "display", "value": 4.2, "out_of": 5, "summary": None}
    assert [f["provider"] for f in p["financing"]] == ["Affirm", "PayPal"]
    assert p["financing"][0]["message"] == "4 interest-free payments or as low as $19/mo"
    assert p["financing"][0]["terms_link"] == "https://www.affirm.com/lenders"
    assert p["related_products"] == [{"name": "AppleCare", "tcins": ["94971401"]}]
    plan = p["protection_plan"]
    assert plan["tcin"] == "85689116" and plan["price"] == 29 and plan["currency"] == "USD"
    assert plan["specifications"][0] == {"name": "Benefits", "value": "No Deductible, 24/7 Support, No Additional Cost"}
    assert p["seller"] is None and p["is_marketplace"] is False and p["is_add_on_item"] is False
    assert p["add_on_order_minimum"] is None             # every item carries the threshold; it applies to add-ons
    assert p["options"] is None and p["parent"] is None and p["variants"] == [] and p["variants_count"] == 0
    assert p["shipping"] is None and p["store"] is None  # they come from the summaries call
    keys_are_snake_case(p)


def test_product_with_a_store_reads_shipping_stock_and_aisle_from_the_summary():
    summary = load("summaries_store_3412_with_unknown.json")["data"]["product_summaries"][0]
    p = product("product_85978609_store_3412.json", summary=summary, with_store=True)
    assert p["pricing"]["price_note"] == "When purchased online"
    assert p["shipping"]["status"] == "in_stock" and p["shipping"]["is_available"] is True
    assert p["shipping"]["services"][0] == {"method": "standard", "order_by": "2026-12-04T18:00:00Z",
                                            "earliest_delivery_date": "2026-12-06",
                                            "latest_delivery_date": "2026-12-06", "is_two_day": False}
    store = p["store"]
    assert (store["store_id"], store["name"], store["quantity"]) == ("3412", "Chelsea 23rd and 8th", 10)
    assert store["in_store_status"] == "in_stock" and store["is_in_stock"] is True
    assert store["pickup_status"] == "in_stock" and store["pickup_date"] == "2026-12-03"
    assert store["pickup_ready_in_minutes"] == 120
    # without a store asked for, the same summary gives shipping alone
    assert product("product_85978609_store_3412.json", summary=summary)["store"] is None


def test_marketplace_product_names_its_seller():
    p = product("product_1016197882_marketplace.json")
    assert p["is_marketplace"] is True and p["dpci"] is None and p["upc"] == "783017790699"
    assert p["seller"] == {"id": "10032351", "name": "Alucset LLC",
                           "link": "https://www.target.com/sp/alucset-llc/-/N-10032351"}
    assert p["rating"]["average"] is None and p["rating"]["count"] == 0 and p["rating"]["distribution"] is None
    assert p["protection_plan"] is None and p["returns"]["days"] == 30


def test_a_variant_is_answered_as_itself_with_its_family_around_it():
    p = product("product_13376546_variation_child.json", "13376546")
    assert p["tcin"] == "13376546" and p["kind"] == "variation_child"
    assert p["title"] == "Folgers Classic Medium Roast Ground Coffee, 9.6oz"
    assert p["dpci"] == "231-10-0161" and p["upc"] == "025500304014"
    assert p["pricing"]["price"] == 8.39 and p["pricing"]["unit_price"] == 0.87
    assert p["options"] == [{"name": "Flavor", "value": "Classic"}, {"name": "Size", "value": "9.6"}]
    # what the site keeps on the family, not on each variant
    assert p["brand"]["name"] == "Folgers" and p["item_type"] == "Coffee" and p["product_type"] == "GROCERY"
    assert p["department"] == "BREAKFAST/WARM BEVERAGES"
    assert p["parent"]["tcin"] == "94500862" and p["parent"]["kind"] == "variation_parent"
    assert [o["name"] for o in p["variation_options"]] == ["Flavor", "Size"]
    assert p["variants_count"] == len(p["variants"]) == 9
    own = row(p["variants"], "13376546")
    assert own["options"] == p["options"] and own["pricing"]["price"] == 8.39 and own["upc"] == "025500304014"
    assert own["is_shipping_available"] is True and own["is_sold_out"] is False
    assert p["ingredients"] == "COFFEE." and p["disclaimer"]["type"] == "Grocery Disclaimer"
    keys_are_snake_case(p)


def test_the_family_is_answered_when_its_own_tcin_is_asked():
    p = product("product_13376546_variation_child.json", "94500862")
    assert p["tcin"] == "94500862" and p["kind"] == "variation_parent" and p["options"] is None
    assert p["variants_count"] == 9 and p["pricing"]["price"] is None
    assert (p["pricing"]["price_min"], p["pricing"]["price_max"]) == (8.39, 19.39)


def test_clothing_variant_has_fit_rating_size_chart_and_looks():
    p = product("product_95211613_clothing_variant.json", "95211613")
    assert p["title"] == "Women's Low-Rise Pull-On Shorts - Wild Fable™ Olive Green Striped S"
    assert [o["name"] for o in p["options"]] == ["Color", "Size"]
    assert p["options"][1] == {"name": "Size", "value": "S"}
    assert (p["pricing"]["price"], p["pricing"]["regular_price"], p["pricing"]["price_type"]) == (6, 12, "clearance")
    assert p["size_chart_link"].endswith("/women-clothing/wild-fable/women-clothing.html")
    assert {"name": "sizing", "value": 2.02, "out_of": 3, "summary": "true to size"} in p["rating"]["secondary_ratings"]
    assert {"name": "Shop the look", "tcins": ["94493142", "95227129"]} in p["related_products"]
    assert p["variants_count"] == len(p["variants"]) > 100
    gone = row(p["variants"], "94958774")
    assert gone["is_discontinued"] is True and gone["is_shipping_available"] is False
    assert gone["options"] == [{"name": "Color", "value": "Bayshore Blue Sour Cream Striped"},
                               {"name": "Size", "value": "XXS"}]


def test_a_family_with_one_price_has_it_as_both_ends_of_its_range():
    """Every variant costs the same, so the site prints one price for the
    family ("$6.00") and sends current_retail_min alone."""
    pricing = product("product_95211613_clothing_variant.json")["pricing"]
    assert pricing["price"] is None and pricing["price_text"] == "$6.00"
    assert (pricing["price_min"], pricing["price_max"]) == (6, 6)
    assert (pricing["regular_price"], pricing["regular_price_max"]) == (12, 12)


def test_category_id_is_the_last_breadcrumb_and_never_the_parents():
    node = load("product_85978609.json")["data"]["product"]
    assert node["category"]["parent_category_id"] == "fxg7i"            # "Earbuds", the category above
    assert parsers.parse_product(node)["category"] == {"id": "8ijm1", "name": "Wireless Earbuds"}
    bare = {**node, "category": {k: v for k, v in node["category"].items() if k != "breadcrumbs"}}
    assert parsers.parse_product(bare)["category"] == {"id": None, "name": "Wireless Earbuds"}


def test_collection_lists_its_products():
    p = product("product_83252235_collection.json")
    assert p["kind"] == "collection_parent" and p["title"] == "The Honey Pot Co. Collection"
    assert p["pricing"]["price"] is None and p["pricing"]["price_text"] == "$5.99 - $19.99"
    assert (p["pricing"]["price_min"], p["pricing"]["price_max"]) == (5.99, 19.99)
    assert p["variants_count"] == 49 and p["variation_options"] == []
    first = p["variants"][0]
    assert first["tcin"] == "51130593" and first["options"] == [] and first["pricing"]["price"] == 9.89
    assert first["upc"] == "850021589431"


def test_grocery_product():
    p = product("product_17079185_grocery.json")
    assert p["pricing"]["price"] == 9.99 and p["pricing"]["regular_price"] == 10.79
    assert p["pricing"]["savings_amount"] == 0.8 and p["pricing"]["unit_price_unit"] == "ounce"
    assert p["badges"] == ["Highly rated"] and p["returns"]["days"] == 90
    assert p["nutrition_warning"] == "WARNING: OPENING THIS BAG MAY CAUSE SPONTANEOUS GOOD CHEER"


def test_unknown_variant_of_a_family_falls_back_to_the_family():
    p = product("product_13376546_variation_child.json", "99999999")
    assert p["tcin"] == "94500862"


# ---- products/bulk -------------------------------------------------------------------

def test_summary_with_a_store():
    rows = load("summaries_store_3412_with_unknown.json")["data"]["product_summaries"]
    first = parsers.parse_summary(rows[0])
    assert first["tcin"] == "85978609" and first["kind"] == "stand_alone" and first["item_type"] == "Headphones"
    assert first["pricing"]["price"] == 249.99 and first["badges"] == ["Bestseller", "Rarely returned"]
    assert first["shipping"]["services"][0]["earliest_delivery_date"] == "2026-12-06"
    assert first["store"]["store_id"] == "3412" and first["store"]["quantity"] == 10
    assert first["store"]["is_in_stock"] is True
    child = parsers.parse_summary(rows[1])
    assert child["kind"] == "variation_child" and child["parent"]["kind"] == "variation_parent"
    keys_are_snake_case(first)


def test_summary_priced_online_has_no_stock_and_no_store_no_price():
    online = parsers.parse_summary(load("summaries_online_store.json")["data"]["product_summaries"][0])
    assert online["pricing"]["price"] == 249.99 and online["shipping"] is None and online["store"] is None
    bare_row = load("summaries_no_store.json")["data"]["product_summaries"][0]
    bare = parsers.parse_summary(bare_row)
    assert bare["pricing"] is None and bare["shipping"]["is_available"] is True and bare["is_sold_out"] is False
    # the two halves of a call without a store: the online price, the storeless row's shipping
    both = parsers.parse_summary(load("summaries_online_store.json")["data"]["product_summaries"][0], bare_row)
    assert both["pricing"]["price"] == 249.99
    assert both["shipping"]["services"][0]["earliest_delivery_date"] == "2026-12-07"
    assert both["is_sold_out"] is False


def test_summary_out_of_stock_at_the_store():
    rows = load("summaries_30.json")["data"]["product_summaries"]
    assert len(rows) == 30
    first = parsers.parse_summary(rows[0])
    assert first["tcin"] == "26400934" and first["store"]["quantity"] == 0
    assert first["store"]["in_store_status"] == "out_of_stock" and first["store"]["is_in_stock"] is False
    assert first["store"]["pickup_date"] is None


# ---- products/availability -----------------------------------------------------------

def test_availability():
    a = parsers.parse_availability(load("availability_85978609_10011.json")["data"]["fulfillment_fiats"])
    assert (a["tcin"], a["dpci"], a["kind"], a["release_date"]) == ("85978609", "057-10-8384", "stand_alone",
                                                                     "2025-09-19")
    assert len(a["stores"]) == 20 and [s["store_id"] for s in a["stores"]][:3] == ["3412", "3380", "3277"]
    first = a["stores"][0]
    assert first["name"] == "Chelsea 23rd and 8th" and first["distance_miles"] == 0.32
    assert first["link"] == "https://www.target.com/sl/chelsea-23rd-and-8th/3412"
    assert first["address"] == {"line1": "258 8th Ave", "city": "New York", "state": "New York", "state_code": "NY",
                                "postal_code": "10011-1619", "country_code": "US"}
    assert first["quantity"] == 10 and first["is_in_stock"] is True and first["in_store_status"] == "in_stock"
    assert first["pickup_status"] == "in_stock" and first["pickup_ready_in_minutes"] == 120
    assert first["curbside_status"] == "unavailable"
    assert first["hours_today"] == {"date": "2026-12-03", "day": "Thursday", "is_open": True,
                                    "periods": [{"opens_at": "07:00", "closes_at": "23:59"}]}
    distances = [s["distance_miles"] for s in a["stores"]]
    assert distances == sorted(distances)
    keys_are_snake_case(a)


def test_availability_near_a_zip_without_stores_and_of_a_family(monkeypatch):
    # a ZIP code no store is near: the product, and no stores
    unplaced = parsers.parse_availability(load("availability_unplaced.json")["data"]["fulfillment_fiats"])
    assert unplaced["tcin"] == "85978609" and unplaced["dpci"] == "057-10-8384" and unplaced["stores"] == []
    # a family of variants has no stock of its own: the site answers no node, the transport None
    monkeypatch.setattr(fetch, "_redsky", lambda *a, **k: (200, load("availability_parent.json")))
    assert fetch.fetch_availability("94500862", "10011") is None
    monkeypatch.setattr(fetch, "_redsky", lambda *a, **k: (206, load("error_availability_not_found.json")))
    with pytest.raises(fetch.TargetNotFound):
        fetch.fetch_availability("99999999", "10011")


# ---- reviews -------------------------------------------------------------------------

def test_reviews():
    r = parsers.parse_reviews(load("reviews_85978609.json"), 1, 50)
    assert r["pagination"] == {"page": 1, "items_per_page": 50, "total_pages": 20, "total_count": 971}
    stats = r["statistics"]
    assert stats["average"] == 3.93 and stats["count"] == 2674 and stats["review_count"] == 971
    assert stats["distribution"] == {"5": 1812, "4": 123, "3": 70, "2": 73, "1": 596}
    assert stats["positive_percent"] == 74 and stats["recommended_percent"] == 68
    assert stats["with_photos_count"] == 60 and stats["with_videos_count"] == 3
    assert stats["secondary_ratings"][0] == {"name": "display", "value": 4.2, "out_of": 5, "summary": None}
    assert r["topics"][:2] == [{"name": "battery life", "sentiment": "positive", "positive_percent": 66},
                               {"name": "sound quality", "sentiment": "positive", "positive_percent": 93.7}]
    first = r["reviews"][0]
    assert first["id"] == "e9f85141-09f2-471d-8a71-8fb7df2398a9" and first["tcin"] == "85978609"
    assert (first["rating"], first["title"], first["text"], first["author"]) == (5, "I love it so much",
                                                                                  "Amazing product", "Fran")
    assert first["submitted_at"] == "2026-12-03T02:40:28Z" and first["modified_at"] == "2026-12-03T04:34:29Z"
    assert first["is_verified_purchase"] is True and first["is_recommended"] is True
    assert first["source"] == "targetcom" and first["badges"] == ["verified_purchaser"]
    assert first["secondary_ratings"][0] == {"name": "display", "value": 5}
    keys_are_snake_case(r)


def test_syndicated_review_names_its_source_and_carries_the_brand_reply():
    r = parsers.parse_reviews(load("reviews_13397813_syndicated.json"), 1, 50)
    first = r["reviews"][0]
    assert first["is_syndicated"] is True and first["source"] == "folgerscoffee.com"
    assert first["source_logo"].startswith("https://photos-us.bazaarvoice.com/photo/")
    assert first["is_recommended"] is None                      # the reviewer did not say
    replied = next(v for v in r["reviews"] if v["responses"])
    assert replied["id"] == "9bea60f8-73e5-483d-aa37-76b720d0bed4"
    assert replied["responses"][0]["name"] == "Consumer Relations"
    assert replied["responses"][0]["submitted_at"] == "2026-11-25T21:20:29Z"
    assert replied["responses"][0]["text"].startswith("Thank you for your sharing your experience with us.")
    assert r["statistics"]["incentivized_count"] == 117


def test_review_photos_videos_and_topics():
    r = parsers.parse_reviews(load("reviews_with_photos.json"), 1, 50)
    assert r["pagination"]["total_count"] == 60 and all(v["photos"] for v in r["reviews"])
    filmed = next(v for v in r["reviews"] if v["videos"])
    assert filmed["id"] == "a2bd17d3-8ded-4fc3-afa4-00285735b5db" and len(filmed["photos"]) == 2
    assert filmed["videos"] == [{
        "link": "https://target.scene7.com/is/content/Target/GUEST_e64b6080-f7b7-40be-9390-a3491ce2ea4f",
        "thumbnail": "https://target.scene7.com/is/image/Target/GUEST_e64b6080-f7b7-40be-9390-a3491ce2ea4f",
        "captions_link": "https://target.scene7.com/is/content/Target/daps/10132025/"
                         "GUEST_f4f8484f-b908-420a-aeeb-2cf83bd2df0c.vtt"}]
    assert filmed["topics"] == ["sound quality", "comfort"]


def test_reviews_filtered_past_the_end_and_of_an_unknown_product():
    low = parsers.parse_reviews(load("reviews_rating_1_2.json"), 1, 50)
    assert low["pagination"]["total_count"] == 292 and {v["rating"] for v in low["reviews"]} <= {1, 2}
    past = parsers.parse_reviews(load("reviews_past_end.json"), 30, 50)
    assert past["reviews"] == [] and past["pagination"]["total_pages"] == 20 and past["statistics"]["count"] == 2674
    unknown = parsers.parse_reviews(load("reviews_unknown_product.json"), 1, 50)
    assert unknown["reviews"] == [] and unknown["topics"] == []
    assert unknown["pagination"] == {"page": 1, "items_per_page": 50, "total_pages": 0, "total_count": 0}
    assert unknown["statistics"]["average"] is None and unknown["statistics"]["count"] == 0


def test_reviews_total_pages_stops_at_the_pages_the_service_serves(monkeypatch):
    """The service counts every page (83 for a product with 4,130 reviews)
    and refuses a page number above 50 (error_reviews_page.json, asked for
    page 82): the pages answered stop where the `page` param does."""
    payload = load("reviews_85978609.json")
    payload["reviews"].update({"total_results": 4130, "total_pages": 83})
    assert parsers.parse_reviews(payload, 1, 50)["pagination"]["total_pages"] == 83
    capped = parsers.parse_reviews(payload, 51, 50, max_pages=51)["pagination"]
    assert capped == {"page": 51, "items_per_page": 50, "total_pages": 51, "total_count": 4130}
    assert parsers.parse_reviews(load("reviews_85978609.json"), 1, 50, max_pages=51)["pagination"]["total_pages"] == 20
    from target import api, schemas
    assert fetch.MAX_REVIEWS_PAGES == schemas.MAX_REVIEWS_PAGE
    monkeypatch.setattr(api, "fetch_reviews", lambda *a, **k: payload)
    answer = api._products_reviews("94500862", 51, "most_recent", None, False, False, None)
    assert answer["pagination"]["total_pages"] == 51 and answer["pagination"]["total_count"] == 4130


# ---- questions -----------------------------------------------------------------------

def test_questions():
    q = parsers.parse_questions(load("questions_85978609.json"), 1, 100)
    assert q["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 2, "total_count": 180}
    assert len(q["questions"]) == 100
    asked = next(x for x in q["questions"] if x["id"] == "2b9bbad6-0e45-4cec-ab69-530f2ce87c69")
    assert asked["text"] == "How does the live translation work?" and asked["author"] == "MC"
    assert asked["submitted_at"] == "2025-09-19T03:47:11Z" and asked["tcins"] == ["85978609"]
    assert "author_badges" not in asked                    # the site sends badges for an answer's author alone
    assert "helpful_count" not in asked                    # nor votes for a question (0 on every one)
    assert asked["answers_count"] == len(asked["answers"]) == 4
    answer = asked["answers"][0]
    assert answer["id"] == "c02c371e-d187-4286-8d26-1736c0457f59" and answer["author"] == "Daequan"
    assert answer["text"].startswith("Live translation requires IOS 26 or above")
    assert (answer["helpful_count"], answer["unhelpful_count"]) == (50, 5) and answer["author_badges"] == []
    badges = {b for x in q["questions"] for a in x["answers"] for b in a["author_badges"]}
    assert badges and all(b == b.lower() and " " not in b for b in badges)
    keys_are_snake_case(q)
    empty = parsers.parse_questions(load("questions_unknown_product.json"), 1, 100)
    assert empty["questions"] == [] and empty["pagination"]["total_count"] == 0


# ---- suggestions ---------------------------------------------------------------------

def test_suggestions():
    s = parsers.parse_suggestions(load("suggestions_coff.json"))
    assert [x["term"] for x in s] == ["coffee", "coffee maker", "coffee creamer", "coffee pods", "coffee mug",
                                     "coffee grinder", "coffee filters", "coffee pot",
                                     "coffee pods for nespresso vertuo", "coffee table"]
    assert s[0]["link"] == "https://www.target.com/s?searchTerm=coffee"
    assert s[0]["refinements"][0] == {"kind": "facet", "group": "Type", "id": "z1o3y", "name": "Ground Coffee"}
    assert s[1] == {"term": "coffee maker", "link": "https://www.target.com/s?searchTerm=coffee%20maker",
                    "refinements": []}
    assert parsers.parse_suggestions({}) == []


# ---- categories ----------------------------------------------------------------------

def test_category():
    c = parsers.parse_category(load("category_4yi5p.json")["data"]["related_categories"])
    assert (c["id"], c["name"], c["parent_id"]) == ("4yi5p", "Coffee", "5xt0r")
    assert c["link"] == "https://www.target.com/c/coffee-beverages-grocery/-/N-4yi5p"
    assert c["image"].startswith("https://target.scene7.com/is/image/Target/GUEST_")
    assert c["subcategories_count"] == len(c["subcategories"]) == 20
    assert c["subcategories"][0]["id"] == "et8po" and c["subcategories"][0]["name"] == "New In Coffee"
    assert c["subcategories"][0]["link"] == "https://www.target.com/c/new-in-coffee/-/N-et8po"


def test_category_tree_top_and_leaves():
    top = parsers.parse_category(load("category_root.json")["data"]["related_categories"])
    assert top["id"] == "root" and top["parent_id"] is None and top["subcategories_count"] == 67
    assert top["subcategories"][0]["id"] == "55r1x" and top["subcategories"][0]["name"] == "Beauty"
    assert all(child["parent_id"] is None for child in top["subcategories"])
    leaf = parsers.parse_category(load("category_leaf.json")["data"]["related_categories"])
    assert leaf["id"] == "et8po" and leaf["subcategories"] == []
    # the site's "No Results Found" placeholder child is no subcategory
    hollow = parsers.parse_category(load("category_no_results_child.json")["data"]["related_categories"])
    assert hollow["id"] == "5xsxf" and hollow["subcategories_count"] == 0


# ---- sellers -------------------------------------------------------------------------

def test_seller():
    module = parsers.seller_module(load("seller_10032351.json"))
    s = parsers.parse_seller(module)
    assert (s["id"], s["name"], s["legal_name"]) == ("10032351", "Alucset LLC", "Alucset LLC")
    assert s["link"] == "https://www.target.com/sp/alucset-llc/-/N-10032351"
    assert s["description"].startswith("We are a specialized supplier focusing on large home furniture products")
    assert s["listing_id"] == "wsiwk"                      # the facet its listing is filtered by
    assert "<" not in json.dumps(s)
    keys_are_snake_case(s)


def test_seller_contact_can_be_switched_off():
    module = parsers.seller_module(load("seller_10032351.json"))
    shown, hidden = parsers.parse_seller(module), parsers.parse_seller(module, with_contact=False)
    assert shown["email"] and "@" in shown["email"] and shown["address"]
    assert (hidden["email"], hidden["phone"], hidden["address"]) == (None, None, None)
    assert {k: v for k, v in hidden.items() if k not in ("email", "phone", "address")} == \
           {k: v for k, v in shown.items() if k not in ("email", "phone", "address")}


def test_seller_page_without_a_seller_module():
    assert parsers.seller_module({}) is None
    assert parsers.seller_module(load("error_seller_not_found.json")) is None


# ---- stores --------------------------------------------------------------------------

def test_stores_near_a_place():
    stores = parsers.parse_stores(load("stores_near_10001.json")["data"]["nearby_stores"])
    assert len(stores) == 20 and [s["id"] for s in stores][:5] == ["3412", "3277", "3385", "3268", "3380"]
    first = stores[0]
    assert first["name"] == "Chelsea 23rd and 8th" and first["status"] == "open" and first["distance_miles"] == 0.37
    assert first["link"] == "https://www.target.com/sl/chelsea-23rd-and-8th/3412" and first["phone"] == "646-720-0024"
    assert first["address"] == {"line1": "258 8th Ave", "city": "New York", "state": "New York", "state_code": "NY",
                                "postal_code": "10011-1619", "country_code": "US"}
    assert first["timezone"] == "America/New_York"
    assert first["hours"][0] == {"date": "2026-12-03", "day": "Thursday", "is_open": True,
                                 "periods": [{"opens_at": "07:00", "closes_at": "23:59"}]}
    nearest = parsers.parse_stores(load("stores_nearest_10011.json")["data"]["nearby_stores"])
    assert len(nearest) == 1 and nearest[0]["id"] == "3412"
    assert parsers.parse_stores(None) == []
    assert load("stores_unplaced.json") == {"data": {}}      # a place the site cannot find: no node at all


def test_store():
    s = parsers.parse_store(load("store_3412.json")["data"]["store"])
    assert (s["id"], s["name"], s["status"], s["phone"]) == ("3412", "Chelsea 23rd and 8th", "open", "646-720-0024")
    assert s["address"] == {"line1": "258 8th Ave", "city": "New York", "county": "New York", "state": "New York",
                            "state_code": "NY", "postal_code": "10011-1619", "country_code": "US"}
    assert (s["latitude"], s["longitude"], s["timezone"]) == (40.745412, -73.998103, "America/New_York")
    assert (s["format"], s["building_area_sqft"], s["floors"]) == ("TargetExpress", 25579, 2)
    assert {"name": "CVS pharmacy", "since": "2024-10-09"} in s["services"]
    assert {"service": "CVS pharmacy", "type": "voice", "number": "212-479-5190"} in s["phones"]
    assert len(s["hours"]) == 14
    assert s["hours"][0] == {"date": "2026-12-03", "day": "Thursday", "is_open": True, "event": "Wk1 Christmas",
                             "periods": [{"opens_at": "07:00", "closes_at": "23:59"}]}
    assert [h["service"] for h in s["service_hours"]] == ["CVS pharmacy", "Beer", "Adult Bev PU"]
    keys_are_snake_case(s)


def test_store_directory():
    states = parsers.parse_directory_states(parsers.directory_list(raw("directory_states.html")))
    assert len(states) == 50 and all(s["code"] for s in states)
    assert states[0] == {"code": "AL", "name": "Alabama",
                         "link": "https://www.target.com/store-locator/store-directory/alabama"}
    california = parsers.parse_directory_stores(parsers.directory_list(raw("directory_california.html")), "CA")
    assert len(california) == 324 and len({s["city"] for s in california}) == 215
    assert california[0] == {"id": "2829", "name": "Alameda", "city": "Alameda", "state_code": "CA",
                             "link": "https://www.target.com/sl/alameda/2829"}
    assert len({s["id"] for s in california}) == 324
    vermont = parsers.parse_directory_stores(parsers.directory_list(raw("directory_vermont.html")), "VT")
    assert vermont == [{"id": "3306", "name": "South Burlington", "city": "South Burlington", "state_code": "VT",
                        "link": "https://www.target.com/sl/south-burlington/3306"}]
    assert parsers.parse_directory_stores(parsers.directory_list(raw("directory_unknown_state.html")), "ZZ") == []


# ---- the transport's reading of the site's answers ------------------------------------

class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text

    def json(self):
        return json.loads(self.text)


def read(status, name):
    return fetch._read(_Resp(status, raw(name)), "the call", None)


def test_bot_check_is_a_block():
    with pytest.raises(fetch.TargetBlocked) as e:
        read(435, "error_bot_check.json")
    assert "bot check" in str(e.value)
    with pytest.raises(fetch.TargetBlocked):                 # its body under any status
        read(200, "error_bot_check.json")
    with pytest.raises(fetch.TargetBlocked) as e:
        read(401, "error_invalid_key.json")
    assert "Invalid Key" in str(e.value)
    for status in (403, 429):
        with pytest.raises(fetch.TargetBlocked):
            fetch._read(_Resp(status, "<html>denied</html>"), "the call", None)
    with pytest.raises(fetch.TargetBlocked):                 # a page where JSON was expected
        fetch._read(_Resp(200, "<!doctype html><title>Target</title>"), "the call", None)
    with pytest.raises(fetch.TargetUpstreamError) as e:
        fetch._read(_Resp(503, "busy"), "the call", None)
    assert not isinstance(e.value, fetch.TargetBlocked)


@pytest.mark.parametrize("name, error", [
    ("error_listing_bad_request.json", fetch.TargetBadRequest),
    ("error_listing_offset.json", fetch.TargetBadRequest),
    ("error_summaries_too_many.json", fetch.TargetBadRequest),
    ("error_store_bad_id.json", fetch.TargetBadRequest),
    ("error_reviews_page.json", fetch.TargetBadRequest),
    ("error_questions_sort.json", fetch.TargetBadRequest),
])
def test_the_sites_refusal_of_an_input_is_a_bad_request(name, error):
    with pytest.raises(error) as e:
        read(400, name)
    assert str(e.value) and "{" not in str(e.value)          # the site's own message, never its JSON


@pytest.mark.parametrize("name", ["error_product_not_found.json", "error_availability_not_found.json",
                                  "error_category_not_found.json", "store_unknown.json"])
def test_the_sites_404_is_not_found(name):
    with pytest.raises(fetch.TargetNotFound) as e:
        read(404, name)
    assert str(e.value)
    with pytest.raises(fetch.TargetNotFound) as e:
        fetch._read(_Resp(404, raw(name)), "the call", "No product found with TCIN 1")
    assert str(e.value) == "No product found with TCIN 1"


def test_partial_and_whole_answers_pass():
    status, payload = read(206, "summaries_store_3412_with_unknown.json")
    assert status == 206 and len(payload["data"]["product_summaries"]) == 4
    assert fetch.error_messages(payload) == ["No product found with tcin 99999999"]
    status, payload = read(200, "suggestions_coff.json")
    assert status == 200 and "suggestions" in payload


def test_error_messages_of_each_service():
    assert fetch.error_messages({"errors": [{"message": " a "}, {"reason": "b"}, {}, "x"]}) == ["a", "b"]
    assert fetch.error_messages({"_embedded": {"errors": [{"message": "page too far"}]}}) == ["page too far"]
    assert fetch.error_messages({"type": "NOT_FOUND", "message": "no such page"}) == ["no such page"]
    assert fetch.error_messages({"data": {}}) == [] and fetch.error_messages(None) == []
    assert fetch.error_messages(load("error_invalid_key.json")) == ["Invalid Key", "no API key found in request"]


def test_retry_drops_the_session_and_stops_at_not_found(monkeypatch):
    dropped, calls = [], []
    monkeypatch.setattr(fetch.config, "MAX_RETRIES", 3)
    monkeypatch.setattr(fetch.config, "RETRY_BACKOFF", 0)
    monkeypatch.setattr(fetch, "_drop_session", lambda: dropped.append(1))

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise fetch.TargetBlocked("HTTP 435")
        return "ok"
    assert fetch._retrying(flaky) == "ok" and len(calls) == 3 and len(dropped) == 2

    calls.clear()

    def missing():
        calls.append(1)
        raise fetch.TargetNotFound("No product found with TCIN 1")
    with pytest.raises(fetch.TargetNotFound):
        fetch._retrying(missing)
    assert len(calls) == 1


def test_a_refusal_of_the_own_ip_sends_new_sessions_to_the_fallback_for_the_cooldown(monkeypatch, capsys):
    monkeypatch.setattr(fetch.config, "TARGET_EXIT", "direct")
    monkeypatch.setattr(fetch.config, "TARGET_FALLBACK_EXIT", "datacenter:isp")
    monkeypatch.setattr(fetch.config, "TARGET_BLOCK_COOLDOWN", 900)
    monkeypatch.setattr(fetch, "_fallback_until", 0.0)
    monkeypatch.setattr(fetch._local, "last_try", False, raising=False)
    monkeypatch.setattr(fetch._local, "exit", "direct", raising=False)
    now = [1_000_000.0]
    monkeypatch.setattr(fetch.time, "time", lambda: now[0])
    assert fetch._exit() == "direct"
    with pytest.raises(fetch.TargetBlocked):
        read(435, "error_bot_check.json")
    assert fetch._exit() == "datacenter:isp"
    assert "refused direct (HTTP 435)" in capsys.readouterr().out
    # a refusal on the fallback itself does not stretch the cooldown
    monkeypatch.setattr(fetch._local, "exit", "datacenter:isp", raising=False)
    now[0] += 600
    with pytest.raises(fetch.TargetBlocked):
        read(435, "error_bot_check.json")
    now[0] += 301
    assert fetch._exit() == "direct"                      # the cooldown is over: back on the own IP
    assert capsys.readouterr().out == ""


def test_a_wrong_key_is_no_refusal_of_the_exit(monkeypatch):
    monkeypatch.setattr(fetch.config, "TARGET_EXIT", "direct")
    monkeypatch.setattr(fetch.config, "TARGET_FALLBACK_EXIT", "datacenter:isp")
    monkeypatch.setattr(fetch, "_fallback_until", 0.0)
    monkeypatch.setattr(fetch._local, "last_try", False, raising=False)
    monkeypatch.setattr(fetch._local, "exit", "direct", raising=False)
    with pytest.raises(fetch.TargetBlocked):
        read(401, "error_invalid_key.json")
    assert fetch._exit() == "direct"
    with pytest.raises(fetch.TargetBlocked):
        fetch._read(_Resp(429, '{"message": "Too Many Requests"}'), "the call", None)
    assert fetch._exit() == "datacenter:isp"


def test_the_last_attempt_rides_the_fallback_exit(monkeypatch):
    monkeypatch.setattr(fetch, "_fallback_until", 0.0)
    monkeypatch.setattr(fetch.config, "TARGET_EXIT", "direct")
    monkeypatch.setattr(fetch.config, "TARGET_FALLBACK_EXIT", "datacenter:isp")
    monkeypatch.setattr(fetch._local, "last_try", False, raising=False)
    assert fetch._exit() == "direct"
    monkeypatch.setattr(fetch._local, "last_try", True, raising=False)
    assert fetch._exit() == "datacenter:isp"
    monkeypatch.setattr(fetch.config, "TARGET_FALLBACK_EXIT", None)
    assert fetch._exit() == "direct"
