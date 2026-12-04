"""The /target/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the answers and on the small
lookups several endpoints share:

  target.place     what `store` and `zip` resolve to before a priced call:
                   the store's number and name (a store number the site
                   does not know is a 404 here; the product calls would
                   price it all the same)
  target.seller    a seller's page: sellers/details answers from it and
                   sellers/products reads the seller's listing id in it

Prices: without `store` or `zip` every product endpoint asks the site's
online store (3991), the price the site prints "when purchased online".
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import config
from cache import cached_call
from scraper_utils import fanout
from target import cache_config as ttl
from target import parsers, refs
from target.fetch import (LISTING_PAGE_SIZE, MAX_QUESTIONS_SIZE, MAX_REVIEWS_PAGES, MAX_REVIEWS_SIZE, TargetBadRequest,
                          TargetNotFound, TargetUpstreamError, fetch_availability, fetch_category, fetch_listing,
                          fetch_nearby_stores, fetch_product, fetch_questions, fetch_reviews, fetch_seller_page,
                          fetch_store, fetch_store_directory, fetch_suggestions, fetch_summaries)

SIDE_WORKERS = 8        # the second call of an answer that takes two (shipping beside a product, beside prices)

_SORT_NAMES = {token: name for name, token in refs.SORTS.items()}
_REVIEW_SORT_NAMES = {token: name for name, token in refs.REVIEW_SORTS.items()}
_QUESTION_SORT_NAMES = {token: name for name, token in refs.QUESTION_SORTS.items()}
_DEAL_NAMES = {"top_deals": "Top Deals", "clearance": "Clearance"}

_side_pool = None
_side_pool_lock = threading.Lock()


def _pool():
    """Long-lived workers for an answer's second call, so each keeps its
    own HTTP session between calls."""
    global _side_pool
    with _side_pool_lock:
        if _side_pool is None:
            _side_pool = ThreadPoolExecutor(max_workers=SIDE_WORKERS, thread_name_prefix="target-side")
        return _side_pool


def _hidden_prices():
    return bool(config.TARGET_SEE_PRICE_IN_CART_PRICES)


# ---- store / zip ---------------------------------------------------------------------

def _fetch_store_place(store):
    record = parsers.parse_store(fetch_store(store))
    return {"id": record["id"], "name": record["name"], "zip": None}


def _fetch_zip_place(zip_code):
    node = fetch_nearby_stores(zip_code, limit=1, radius=100)
    rows = parsers.parse_stores(node)
    if not rows:
        return None
    return {"id": rows[0]["id"], "name": rows[0]["name"], "zip": zip_code}


def _place(store=None, zip_code=None):
    """What prices the answer: {"id", "name", "zip"} of the asked store,
    or of the store nearest the asked ZIP code; None for the online price."""
    if store and store != refs.ONLINE_STORE_ID:
        return cached_call("target.place", {"store": store}, _fetch_store_place, ttl.PLACE_CACHE)
    if zip_code:
        place = cached_call("target.place", {"zip_code": zip_code}, _fetch_zip_place, ttl.PLACE_CACHE)
        if not place:
            raise ValueError(f"zip: the site finds no Target store within 100 miles of {zip_code}; "
                             "give a store number instead.")
        return place
    return None


def _quantity(value):
    """A store's stock count, unless the switch for it is off."""
    return value if config.TARGET_STOCK_UNITS else None


# ---- listings ------------------------------------------------------------------------

def _check_filters(listing, filters):
    """The site drops a filter id it does not have on the listing and
    answers the unfiltered page: say so instead."""
    if not filters:
        return
    applied = {f["id"] for f in listing["applied_filters"] if f["id"]}
    unknown = [f for f in filters if f not in applied]
    if unknown:
        raise ValueError(f"filters: {', '.join(unknown)} is not offered on this listing; use the `id` of an option "
                         "in the `facets` a result page returns.")


def _listing(data, *, page_path, keyword=None, category=None, brand=None, missing=None):
    """One listing page. `missing` names what the site's "bad request"
    means for this route (an id it does not know)."""
    place = _place(data.get("store"), data.get("zip"))
    page = data["page"]
    try:
        search = fetch_listing(
            page_path=page_path, keyword=keyword, category=category, brand=brand,
            offset=(page - 1) * LISTING_PAGE_SIZE, sort=data.get("sort"), facets=data.get("filters"),
            min_price=data.get("min_price"), max_price=data.get("max_price"),
            store=place["id"] if place else None, sponsored=bool(data.get("include_sponsored")))
    except TargetBadRequest as e:
        if missing:
            raise missing
        raise e
    listing = parsers.parse_listing(search, page, _hidden_prices())
    _check_filters(listing, data.get("filters"))
    sort = parsers.site_sort(search.get("search_response"))
    return {
        "store": place,
        "sort": _SORT_NAMES.get(sort, sort),
        "min_price": data.get("min_price"),
        "max_price": data.get("max_price"),
        **listing,
    }


def _products_search(**data):
    category = data.get("category")
    missing = ValueError(f"category: the site has no category with id {category}.") if category else None
    return {
        "query": data["query"],
        "category_id": category,
        **_listing(data, page_path=refs.search_path(data["query"]), keyword=data["query"], category=category,
                   missing=missing),
    }


def products_search(**data):
    return cached_call("target.search", data, _products_search, ttl.LISTING_CACHE)


def _categories_products(**data):
    category = data["category"]
    listing = _listing(data, page_path=refs.category_path(category), category=category,
                       missing=TargetNotFound(f"No category found with id {category}"))
    crumbs = listing["breadcrumbs"]
    name = crumbs[-1]["name"] if crumbs and crumbs[-1]["id"] == category else None
    return {"category": {"id": category, "name": name, "link": refs.category_link(category)}, **listing}


def categories_products(**data):
    return cached_call("target.category_products", data, _categories_products, ttl.LISTING_CACHE)


def _brands_products(**data):
    brand = data["brand"]
    listing = _listing(data, page_path=refs.brand_path(brand), brand=brand,
                       missing=TargetNotFound(f"No brand found with id {brand}"))
    name = next((r["brand"]["name"] for r in listing["results"] if (r.get("brand") or {}).get("id") == brand), None)
    return {"brand": {"id": brand, "name": name, "link": refs.brand_link(brand)}, **listing}


def brands_products(**data):
    return cached_call("target.brand_products", data, _brands_products, ttl.LISTING_CACHE)


def _deals_list(**data):
    category = refs.DEAL_TYPES[data["type"]]
    listing = _listing(data, page_path=refs.category_path(category), category=category)
    return {"type": data["type"], "name": _DEAL_NAMES[data["type"]], "link": refs.category_link(category), **listing}


def deals_list(**data):
    return cached_call("target.deals", data, _deals_list, ttl.LISTING_CACHE)


# ---- sellers -------------------------------------------------------------------------

def _fetch_seller(seller):
    data = parsers.seller_module(fetch_seller_page(seller))
    if not data:
        raise TargetNotFound(f"No seller found with id {seller}")
    return parsers.parse_seller(data, with_contact=True)


def _seller(seller):
    return cached_call("target.seller", {"seller": seller}, _fetch_seller, ttl.SELLER_CACHE)


def sellers_details(seller):
    record = dict(_seller(seller))
    if not config.TARGET_SELLER_CONTACT:
        record.update({"email": None, "phone": None, "address": None})
    return record


def _sellers_products(**data):
    seller = _seller(data["seller"])
    if not seller["listing_id"]:
        raise TargetUpstreamError(f"seller {data['seller']} has no listing id on its page")
    listing = _listing(data, page_path=refs.seller_path(data["seller"]), category=seller["listing_id"],
                       missing=TargetNotFound(f"No products found for seller {data['seller']}"))
    listing.pop("breadcrumbs", None)
    return {"seller": {"id": seller["id"], "name": seller["name"], "link": seller["link"]}, **listing}


def sellers_products(**data):
    return cached_call("target.seller_products", data, _sellers_products, ttl.LISTING_CACHE)


# ---- products/details, products/lookup -----------------------------------------------

def _summary_of(tcin, store, zip_code):
    """The product's own summary row (shipping, the store's stock), or
    None: a parent has none of its own, and the product is answered
    without it when the call fails."""
    rows, _ = fetch_summaries([tcin], store, zip_code, priced=False)
    return next((r for r in rows if str(r.get("tcin")) == tcin), None)


def _product(tcin, place):
    store = place["id"] if place else None
    zip_code = place["zip"] if place else None
    raw, summary = fanout.on_pool_caller_first(_pool(), [
        partial(fetch_product, tcin, store),
        fanout.soft(partial(_summary_of, tcin, store, zip_code), None, (TargetUpstreamError, TargetBadRequest)),
    ])
    record = parsers.parse_product(raw, tcin, _hidden_prices(), summary=summary, with_store=bool(store))
    if record["store"]:
        record["store"]["quantity"] = _quantity(record["store"]["quantity"])
    return record


def _products_details(product, store, zip):
    place = _place(store, zip)
    return {**_product(product, place), "priced_at": place}


def products_details(**data):
    return cached_call("target.details", data, _products_details, ttl.PRODUCT_CACHE)


def _lookup_tcin(code, place):
    """The TCIN the site's search finds for a UPC or a DPCI, or None."""
    search = fetch_listing(page_path=refs.search_path(code), keyword=code, store=place["id"] if place else None)
    rows = [r for r in search.get("products") or [] if isinstance(r, dict)]
    if refs.DPCI_RE.match(code):
        return next((str(r.get("tcin")) for r in rows if (r.get("item") or {}).get("dpci") == code), None)
    # a barcode the site knows answers exactly its product; one it does not
    # know answers nothing, or a page of products that only resemble the digits
    total = ((search.get("search_response") or {}).get("metadata") or {}).get("total_results")
    return str(rows[0].get("tcin")) if total == 1 and len(rows) == 1 and rows[0].get("tcin") else None


def _products_lookup(code, store, zip):
    place = _place(store, zip)
    tcin = _lookup_tcin(code, place)
    kind = "DPCI" if refs.DPCI_RE.match(code) else "UPC"
    if not tcin:
        raise TargetNotFound(f"No product found with {kind} {code}")
    record = _product(tcin, place)
    return {"code": code, "code_type": kind.lower(), **record, "priced_at": place}


def products_lookup(**data):
    return cached_call("target.lookup", data, _products_lookup, ttl.PRODUCT_CACHE)


# ---- products/bulk -------------------------------------------------------------------

def _products_bulk(products, store, zip):
    place = _place(store, zip)
    shipping = {}
    if place:
        rows, unknown = fetch_summaries(products, place["id"], place["zip"])
    else:
        # the online store prices a product but answers no shipping; the
        # call without a store answers shipping but no price
        (rows, unknown), side = fanout.on_pool_caller_first(_pool(), [
            partial(fetch_summaries, products, None, None, True),
            fanout.soft(partial(fetch_summaries, products, None, None, False), ([], []),
                        (TargetUpstreamError, TargetBadRequest)),
        ])
        shipping = {str(r.get("tcin")): r for r in side[0]}
    found, used = [], set()
    for tcin in products:
        # a parent's TCIN is answered with one of its variants, which names the parent
        row = next((r for r in rows if str(r.get("tcin")) == tcin), None) or next(
            (r for r in rows if str((r.get("parent") or {}).get("tcin")) == tcin and id(r) not in used), None)
        if row is None:
            continue
        used.add(id(row))
        record = parsers.parse_summary(row, shipping.get(str(row.get("tcin"))), _hidden_prices())
        if not place:
            record["store"] = None
        elif record["store"]:
            record["store"]["quantity"] = _quantity(record["store"]["quantity"])
        found.append({"requested_tcin": tcin, **record})
    asked = {r["requested_tcin"] for r in found}
    return {
        "priced_at": place,
        "requested_count": len(products),
        "found_count": len(found),
        "not_found": [t for t in products if t not in asked],
        "products": found,
    }


def products_bulk(**data):
    return cached_call("target.bulk", data, _products_bulk, ttl.STOCK_CACHE)


# ---- products/availability -----------------------------------------------------------

def _products_availability(product, zip):
    # fiats answers a ZIP code it cannot place with far-away stores: the
    # store finder is asked first, and says so
    if not cached_call("target.place", {"zip_code": zip}, _fetch_zip_place, ttl.PLACE_CACHE):
        raise ValueError(f"zip: the site finds no Target store within 100 miles of {zip}.")
    node = fetch_availability(product, zip)
    if node is None:
        raise ValueError(f"product: {product} has variants and no stock of its own; give one variant's TCIN "
                         "(the `variants` of products/details).")
    record = parsers.parse_availability(node)
    for store in record["stores"]:
        store["quantity"] = _quantity(store["quantity"])
    in_stock = [s for s in record["stores"] if s["is_in_stock"]]
    return {
        "tcin": record["tcin"] or product,
        "dpci": record["dpci"],
        "link": refs.product_link(record["tcin"] or product),
        "zip": zip,
        "release_date": record["release_date"],
        "stores_count": len(record["stores"]),
        "in_stock_stores_count": len(in_stock),
        "stores": record["stores"],
    }


def products_availability(**data):
    return cached_call("target.availability", data, _products_availability, ttl.STOCK_CACHE)


# ---- products/reviews, products/questions --------------------------------------------

def _must_exist(tcin):
    """The review and Q&A services answer an unknown product like one
    nobody has written about: ask the product API whether it exists."""
    try:
        rows, unknown = fetch_summaries([tcin], None, None, priced=False)
    except TargetUpstreamError:
        return
    if tcin in unknown and not rows:
        raise TargetNotFound(f"No product found with TCIN {tcin}")


def _products_reviews(product, page, sort, rating, verified_only, with_photos, topic):
    ratings = sorted(int(r) for r in rating) if rating else None
    payload = fetch_reviews(product, page, MAX_REVIEWS_SIZE, sort, ratings, verified_only, with_photos, topic)
    parsed = parsers.parse_reviews(payload, page, MAX_REVIEWS_SIZE, MAX_REVIEWS_PAGES)
    if not parsed["statistics"]["count"] and not parsed["reviews"]:
        _must_exist(product)
    names = [t["name"] for t in parsed["topics"]]
    if topic and names and topic.casefold() not in {n.casefold() for n in names}:
        raise ValueError(f"topic: reviews of this product have no topic {topic!r}; its topics are {', '.join(names)}.")
    return {
        "tcin": product,
        "link": refs.product_link(product),
        "sort": _REVIEW_SORT_NAMES.get(sort, sort),
        "filters": {"ratings": ratings, "is_verified_purchase": bool(verified_only),
                    "has_photos": bool(with_photos), "topic": topic},
        **parsed,
    }


def products_reviews(**data):
    return cached_call("target.reviews", data, _products_reviews, ttl.REVIEWS_CACHE)


def _products_questions(product, page, sort):
    parsed = parsers.parse_questions(fetch_questions(product, page, MAX_QUESTIONS_SIZE, sort), page, MAX_QUESTIONS_SIZE)
    if not parsed["pagination"]["total_count"]:
        _must_exist(product)
    return {
        "tcin": product,
        "link": refs.product_link(product),
        "sort": _QUESTION_SORT_NAMES.get(sort, sort),
        **parsed,
    }


def products_questions(**data):
    return cached_call("target.questions", data, _products_questions, ttl.QUESTIONS_CACHE)


# ---- products/suggestions ------------------------------------------------------------

def _products_suggestions(query):
    rows = parsers.parse_suggestions(fetch_suggestions(query))
    return {"query": query, "count": len(rows), "suggestions": rows}


def products_suggestions(**data):
    return cached_call("target.suggestions", data, _products_suggestions, ttl.SUGGESTIONS_CACHE)


# ---- categories/list -----------------------------------------------------------------

def _categories_list(category):
    record = parsers.parse_category(fetch_category(category or "root"))
    if not category:
        record.update({"id": None, "name": "All categories", "link": refs.SITE + "/c/shop-all-categories/-/N-5xsxf"})
    return record


def categories_list(**data):
    return cached_call("target.categories", data, _categories_list, ttl.CATEGORIES_CACHE)


# ---- stores --------------------------------------------------------------------------

def _stores_search(place, radius, limit):
    node = fetch_nearby_stores(place, limit=limit, radius=radius)
    if node is None:
        raise TargetNotFound(f"The site finds no Target store within {radius} miles of {place!r}: give a ZIP code, "
                             "a city with its state (Austin, TX) or a wider radius.")
    stores = parsers.parse_stores(node)[:limit]
    return {"place": place, "radius_miles": radius, "count": len(stores), "stores": stores}


def stores_search(**data):
    return cached_call("target.stores_search", data, _stores_search, ttl.STORES_CACHE)


def _stores_details(store):
    return parsers.parse_store(fetch_store(store))


def stores_details(**data):
    return cached_call("target.store", data, _stores_details, ttl.STORES_CACHE)


def _stores_list(state):
    if not state:
        listing = parsers.directory_list(fetch_store_directory())
        states = parsers.parse_directory_states(listing)
        if not states:
            raise TargetUpstreamError("the store directory page lists no states")
        return {"state": None, "states_count": len(states), "states": states}
    name = refs.STATES[state]
    slug = refs.state_slug(name)
    listing = parsers.directory_list(fetch_store_directory(slug))
    if listing is None:
        raise TargetUpstreamError(f"the store directory page of {name} carries no list")
    stores = parsers.parse_directory_stores(listing, state)
    return {
        "state": {"code": state, "name": name, "link": refs.SITE + refs.state_directory_path(slug)},
        "cities_count": len({s["city"] for s in stores}),
        "stores_count": len(stores),
        "stores": stores,
    }


def stores_list(**data):
    return cached_call("target.stores_list", data, _stores_list, ttl.DIRECTORY_CACHE)
