"""Target transport: plain curl_cffi with chrome TLS on the JSON calls
www.target.com's own pages make, plus one kind of page (the store
directory). No browser, no login, no cookie and no token: each call
carries the public key the site's pages carry in their config, and a
visitor id the client makes up. One session per request thread on the exit
config.TARGET_EXIT names (the server's own IP in production); a retryable
failure drops the session, and a call's last attempt rides
config.TARGET_FALLBACK_EXIT. Once the bot check refuses TARGET_EXIT, every
new session rides the fallback exit for config.TARGET_BLOCK_COOLDOWN
seconds, then goes back (the pod's own IP is refused on and off: passed at
2026-12-04 11:06 UTC, HTTP 435 on every surface at 11:11 and 11:13).

Upstreams (every surface answered on 2026-12-03):

  the product API   https://redsky.target.com/redsky_aggregations/v1/web
    plp_search_v2   one listing page of 24: keyword=<text> (a search; a UPC
                    or a DPCI as the keyword finds that one product),
                    category=<id> (a category, the deals page 4xw74, a
                    seller's facet id), brand_id=<id>. offset is capped at
                    1199 and count at 28 by the site. Unknown category /
                    brand / sort: 400 "Search request failed with bad
                    request". The online store (3991) as the store answers
                    206: the rows and prices, without the store's coupons.
    pdp_client_v1   one product in full. A variant's TCIN answers its
                    parent with every variant under `children`. Unknown
                    TCIN: 404 "No product found with tcin <x>".
    product_summary_with_fulfillment_v1
                    up to 30 TCINs: title, price, shipping and one
                    store's stock with the aisle. Unknown TCINs come back
                    as `errors`, the rest as rows (HTTP 206). Without a
                    store: shipping but no price; with the online store:
                    the price but no shipping.
    fiats_v1        one product's stock in the 20 stores nearest a ZIP
                    code. A parent TCIN answers {"data": {}}.
    taxonomy_subcategories_v1
                    a category and its direct subcategories (category_id=
                    root: the 67 departments). Unknown id: 404.
    nearby_stores_v1  up to 20 stores around a ZIP code, city or state.
                    A place the site cannot find: 404 {"data": {}}.
    store_location_v1 one store in full. Unknown number: 404 {"data": {}}.

  the review service   https://r2d2.target.com   (its own key)
    ratings_reviews_api/v1/summary   one page of reviews (size up to 50,
                    page up to 50, 0-based) with the product's statistics.
                    An unknown product answers an empty page.
    question-answers-api/v2/questions   one page of questions with their
                    answers (size up to 100).

  search suggestions   https://typeahead.target.com/search_box/v3/suggestions

  page data   https://cdui-orchestrations.target.com/cdui_orchestrations/v1/pages/seller
                    a seller page's modules; the seller's profile is one of
                    them. Unknown seller: 404 "Facet ID not found".

  pages   https://www.target.com/store-locator/store-directory[/<state>]
                    the states, or a state's cities and stores, in the
                    page's flight data.

The site's bot check (PerimeterX) refuses with HTTP 435 and a JSON body
naming its appId and blockScript; a new session on a new address passes.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  TargetUpstreamError   transport failure / 5xx / unexpected body     retryable
  TargetBlocked         435 / 401 / 403 / 429 / the bot check's body  retryable
  TargetBadRequest      the site rejected the parameters (400)        never retried
  TargetNotFound        unknown product / category / seller / store   never retried
"""
import secrets
import threading
import time
from urllib.parse import quote

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions
from target import refs

IMPERSONATE = "chrome"
API_TIMEOUT = 25
PAGE_TIMEOUT = 30

REDSKY = "https://redsky.target.com/redsky_aggregations/v1/web"
REVIEWS = "https://r2d2.target.com/ratings_reviews_api/v1/summary"
QUESTIONS = "https://r2d2.target.com/question-answers-api/v2/questions"
SUGGESTIONS = "https://typeahead.target.com/search_box/v3/suggestions"
SELLER_PAGE = "https://cdui-orchestrations.target.com/cdui_orchestrations/v1/pages/seller"

LISTING_PAGE_SIZE = 24          # the page's own count (the site refuses more than 28)
MAX_LISTING_OFFSET = 1199       # "Parameter 'offset' cannot be requested with more than 1199"
MAX_REVIEWS_SIZE = 50           # "reviewRequest.pageSize: Max page size is 50"
MAX_REVIEWS_PAGES = 51          # "reviewRequest.pageNumber: Max page number is 50" (0-based), however many reviews match
MAX_QUESTIONS_SIZE = 100        # "questionAnswerRequest.pageSize: Max page size is 100"
MAX_NEARBY_STORES = 20          # nearby_stores_v1 refuses a limit above 20; fiats_v1 serves 20 at most
SEARCH_ALL_CATEGORIES = "0|ALL|matchallpartial|all categories"      # the search box's own category value

# What the page's scripts send with a JSON call (samples/calls/*redsky*.request.json):
# the session adds user-agent, sec-ch-ua*, accept-language and accept-encoding itself.
API_HEADERS = {
    "accept": "application/json",
    "origin": refs.SITE,
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
}

# What the browser sends when it opens a page (samples/pages/*.request.json).
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,"
               "*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}

BLOCK_STATUS = 435              # the bot check's own refusal status


class TargetUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class TargetBlocked(TargetUpstreamError, Blocked):
    """The bot check's refusal (435), 401 / 403 / 429, or a page where
    JSON was expected — retryable on a new session."""


class TargetBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class TargetNotFound(NotFound):
    """No such product, category, brand, seller or store — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()


# Until when every new session rides config.TARGET_FALLBACK_EXIT: set when
# the bot check refuses config.TARGET_EXIT (one value for the process).
_fallback_until = 0.0


def _exit():
    """The exit this attempt rides: config.TARGET_EXIT, and
    config.TARGET_FALLBACK_EXIT (when one is set) on a call's last attempt
    and while a block's cooldown runs."""
    fallback = config.TARGET_FALLBACK_EXIT
    if fallback and (getattr(_local, "last_try", False) or time.time() < _fallback_until):
        return fallback
    return config.TARGET_EXIT


def _note_refusal(status):
    """The bot check refused this thread's session: when it rode
    config.TARGET_EXIT, new sessions ride the fallback exit for
    config.TARGET_BLOCK_COOLDOWN seconds (a line in the log says so once)."""
    global _fallback_until
    fallback = config.TARGET_FALLBACK_EXIT
    if not fallback or fallback == config.TARGET_EXIT or getattr(_local, "exit", None) != config.TARGET_EXIT:
        return
    now = time.time()
    if now >= _fallback_until:
        print(f"target: the bot check refused {config.TARGET_EXIT} (HTTP {status}); new sessions ride "
              f"{fallback} for {config.TARGET_BLOCK_COOLDOWN} s")
    _fallback_until = now + config.TARGET_BLOCK_COOLDOWN


def _new_visitor_id():
    """A visitor id shaped like the ones the site's pages make up (32 hex
    digits, upper case). Any value is accepted; a call without one is a 400."""
    return ("01" + secrets.token_hex(5) + "0200" + secrets.token_hex(8)).upper()


def _session():
    wanted = _exit()
    if getattr(_local, "exit", None) != wanted:
        sessions.drop(_local)
        _local.exit = wanted

    def build():
        _local.visitor_id = _new_visitor_id()
        return egress.exit_session(wanted, impersonate=IMPERSONATE)
    return sessions.thread_session(_local, build)


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only TargetUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once.
    The last attempt is flagged (`_local.last_try`), so its session rides
    the fallback exit."""
    return retry.run_flagged(fn, config, TargetUpstreamError, lambda e: _drop_session(), _local, flag="last_try")


# ---- one request ---------------------------------------------------------------------

def error_messages(payload):
    """Every message of an answer's error list: the product API's
    {"errors": [{message}]}, the review service's {"_embedded": {"errors":
    [{message}]}} and the page API's {"type", "message"}."""
    if not isinstance(payload, dict):
        return []
    errors = payload.get("errors")
    if not isinstance(errors, list):
        embedded = payload.get("_embedded")
        errors = embedded.get("errors") if isinstance(embedded, dict) else None
    messages = [str(e.get("message") or e.get("reason") or "").strip() for e in errors or [] if isinstance(e, dict)]
    messages = [m for m in messages if m]
    # the edge's own refusal names itself beside its list: "Invalid Key", then the reason
    top = payload.get("message").strip() if isinstance(payload.get("message"), str) else ""
    if top and top not in messages:
        messages.insert(0, top)
    return messages


def _is_bot_check(payload):
    return isinstance(payload, dict) and "appId" in payload and "blockScript" in payload


def _read(resp, label, not_found):
    """A response -> (status, decoded JSON object), or the site's failure
    as one of this module's errors. 200 and 206 (a partial answer: data
    plus an error list) pass."""
    status = resp.status_code
    try:
        payload = resp.json()
    except Exception:
        payload = None
    if status == BLOCK_STATUS or _is_bot_check(payload):
        _note_refusal(status)
        raise TargetBlocked(f"the site's bot check refused {label} (HTTP {status})")
    if status == 429:
        _note_refusal(status)
    if status in (401, 403, 429):
        detail = "; ".join(error_messages(payload))[:120]
        raise TargetBlocked(f"HTTP {status} for {label}" + (f": {detail}" if detail else ""))
    if not isinstance(payload, dict):
        if status >= 500:
            raise TargetUpstreamError(f"HTTP {status} for {label}")
        raise TargetBlocked(f"non-JSON answer for {label} (HTTP {status}): {resp.text[:120]!r}")
    if status in (200, 206):
        return status, payload
    message = "; ".join(error_messages(payload))[:300]
    if status == 404:
        raise TargetNotFound(not_found or message or f"{label} not found")
    if status == 400:
        raise TargetBadRequest(message or f"the site rejected {label}")
    raise TargetUpstreamError(f"HTTP {status} for {label}" + (f": {message}" if message else ""))


def _get(url, params, label, *, referer, not_found=None, timeout=API_TIMEOUT):
    """GET a JSON call -> (status, payload). `params` may be a function of
    the visitor id, which belongs to the session that sends the call."""
    def once():
        sess = _session()
        query = params(_local.visitor_id) if callable(params) else params
        headers = {**API_HEADERS, "referer": refs.SITE + referer}
        try:
            resp = sess.get(url, params=query, headers=headers, timeout=timeout)
        except Exception as e:
            raise TargetUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        return _read(resp, label, not_found)
    return _retrying(once)


def _redsky(name, params, label, *, page, not_found=None):
    """One call of the product API: the page's key, a visitor id, the
    channel and the page the call is made from go with every one."""
    def query(visitor_id):
        return {"key": config.TARGET_API_KEY, **params, "visitor_id": visitor_id, "channel": "WEB", "page": page}
    return _get(f"{REDSKY}/{name}", query, label, referer=page, not_found=not_found)


def _data(payload, key, label):
    node = (payload.get("data") or {}).get(key) if isinstance(payload.get("data"), dict) else None
    if not isinstance(node, dict):
        detail = "; ".join(error_messages(payload))[:200]
        raise TargetUpstreamError(f"{label} answered no {key}" + (f": {detail}" if detail else ""))
    return node


# ---- listings ------------------------------------------------------------------------

def fetch_listing(*, page_path, keyword=None, category=None, brand=None, offset=0, sort=None, facets=None,
                  min_price=None, max_price=None, store=None, sponsored=False):
    """One listing page -> the answer's `search` node (search_response +
    products). `store` prices the rows; without one the online store does,
    whose answer is a 206 that only lacks the store's coupons."""
    store = store or refs.ONLINE_STORE_ID
    params = {}
    if keyword is not None:
        params["keyword"] = keyword
    if category:
        params["category"] = category
    if brand:
        params["brand_id"] = brand
    params.update({
        "count": LISTING_PAGE_SIZE,
        "default_purchasability_filter": "true",
        "include_sponsored": "true" if sponsored else "false",
        "include_review_summarization": "true",
        "offset": offset,
        "platform": "desktop",
        "pricing_store_id": store,
        "spellcheck": "true",
        "store_ids": store,
        "include_dmc_dmr": "true",
    })
    if keyword is not None:
        params["new_search"] = "true"
    if sort:
        params["sort_by"] = sort
    if facets:
        params["faceted_value"] = "Z".join(facets)
    if min_price is not None:
        params["min_price"] = min_price
    if max_price is not None:
        params["max_price"] = max_price
    label = f"listing {keyword or category or brand!r}"
    _, payload = _redsky("plp_search_v2", params, label, page=page_path)
    search = _data(payload, "search", label)
    if not isinstance(search.get("search_response"), dict):
        raise TargetUpstreamError(f"{label} answered no search_response")
    return search


# ---- products ------------------------------------------------------------------------

def fetch_product(tcin, store=None):
    """One product in full (a variant's TCIN answers its parent, with the
    variants under `children` and their options under
    `variation_hierarchy`). Unknown TCIN -> NotFound."""
    params = {
        "tcin": tcin,
        "is_bot": "false",
        "pricing_store_id": store or refs.ONLINE_STORE_ID,
        "has_pricing_store_id": "true",
        "has_financing_options": "true",
        "include_obsolete": "true",
        "skip_personalized": "true",
        "skip_variation_hierarchy": "false",
    }
    if store:
        params["store_id"] = store
    label = f"product {tcin}"
    _, payload = _redsky("pdp_client_v1", params, label, page=refs.product_path(tcin),
                         not_found=f"No product found with TCIN {tcin}")
    product = _data(payload, "product", label)
    if not product.get("tcin"):
        raise TargetUpstreamError(f"{label} answered no tcin")
    return product


def fetch_summaries(tcins, store=None, zip_code=None, priced=True):
    """Up to 30 products' summary rows -> (rows, the TCINs the site does
    not know). With a store: its price, its stock and aisle, and shipping.
    Without one: `priced` asks the online store's price (no shipping comes
    with it), else shipping alone."""
    params = {"tcins": ",".join(tcins)}
    if store:
        params.update({"store_id": store, "required_store_id": store})
        if zip_code:
            params["zip"] = zip_code
    elif priced:
        params.update({"store_id": refs.ONLINE_STORE_ID, "required_store_id": refs.ONLINE_STORE_ID})
    params.update({"paid_membership": "false", "base_membership": "false", "card_membership": "false",
                   "skip_price_promo": "false"})
    label = f"products {','.join(tcins)[:60]}"
    try:
        _, payload = _redsky("product_summary_with_fulfillment_v1", params, label, page=refs.product_path(tcins[0]))
    except TargetNotFound:
        return [], list(tcins)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    rows = data.get("product_summaries")
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    unknown = []
    for message in error_messages(payload):
        if message.startswith("No product found with tcin "):
            unknown.append(message.rsplit(" ", 1)[-1])
    if not rows and not unknown:
        raise TargetUpstreamError(f"{label} answered no rows: {'; '.join(error_messages(payload))[:200]}")
    return rows, unknown


def fetch_availability(tcin, zip_code):
    """One product's stock in the stores nearest a ZIP code -> the
    `fulfillment_fiats` node, or None for a TCIN that has no stock of its
    own (a parent of variants). Unknown TCIN -> NotFound."""
    params = {"tcin": tcin, "nearby": zip_code, "radius": 50, "limit": MAX_NEARBY_STORES,
              "include_only_available_stores": "false", "requested_quantity": 1}
    label = f"availability {tcin}"
    _, payload = _redsky("fiats_v1", params, label, page=refs.product_path(tcin),
                         not_found=f"No product found with TCIN {tcin}")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    node = data.get("fulfillment_fiats")
    if isinstance(node, dict):
        return node
    for message in error_messages(payload):
        if message.startswith("No product found"):
            raise TargetNotFound(f"No product found with TCIN {tcin}")
    return None


def fetch_reviews(tcin, page, size, sort, ratings=None, verified_only=False, with_photos=False, topic=None):
    """One page of a product's reviews with its review statistics (page is
    1-based here, 0-based upstream). A product without reviews, and one the
    service does not know, answer an empty page."""
    # the query is written out: the service wants a literal comma between
    # two ratings and takes an encoded one as a single unknown value
    query = [("key", config.TARGET_REVIEWS_KEY),
             ("hasOnlyPhotos", "true" if with_photos else "false"),
             ("includes", "reviews,reviewsWithPhotos,entities,metadata,statistics"),
             ("page", max(page - 1, 0)),
             ("entity", topic or ""),
             ("reviewedId", tcin),
             ("reviewType", "PRODUCT"),
             ("size", min(size, MAX_REVIEWS_SIZE)),
             ("sortBy", sort),
             ("verifiedOnly", "true" if verified_only else "false")]
    url = REVIEWS + "?" + "&".join(f"{k}={quote(str(v), safe='')}" for k, v in query)
    if ratings:
        url += "&ratingFilter=" + ",".join(f"rating_{r}" for r in ratings)
    label = f"reviews {tcin}"
    _, payload = _get(url, None, label, referer=refs.product_path(tcin))
    if not isinstance(payload.get("reviews"), dict):
        raise TargetUpstreamError(f"{label} answered no reviews: {str(payload)[:160]!r}")
    return payload


def fetch_questions(tcin, page, size, sort):
    """One page of a product's questions with their answers (1-based here)."""
    params = {"key": config.TARGET_REVIEWS_KEY, "questionedId": tcin, "type": "product", "page": max(page - 1, 0),
              "size": min(size, MAX_QUESTIONS_SIZE), "sortBy": sort}
    label = f"questions {tcin}"
    _, payload = _get(QUESTIONS, params, label, referer=refs.product_path(tcin))
    if not isinstance(payload.get("results"), list):
        raise TargetUpstreamError(f"{label} answered no results: {str(payload)[:160]!r}")
    return payload


def fetch_suggestions(term):
    params = {"channel": "web", "ctgryVal": SEARCH_ALL_CATEGORIES, "q": term, "key": config.TARGET_API_KEY}
    label = f"suggestions {term!r}"
    _, payload = _get(SUGGESTIONS, params, label, referer="/")
    if not isinstance(payload.get("suggestions"), list):
        raise TargetUpstreamError(f"{label} answered no suggestions: {str(payload)[:160]!r}")
    return payload


# ---- categories ----------------------------------------------------------------------

def fetch_category(category):
    """A category with its direct subcategories ("root": the departments).
    Unknown id -> NotFound."""
    label = f"category {category}"
    _, payload = _redsky("taxonomy_subcategories_v1", {"category_id": category}, label,
                         page=refs.category_path(category), not_found=f"No category found with id {category}")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    node = data.get("related_categories")
    if not isinstance(node, dict) or not isinstance(node.get("category"), dict):
        if any(m.startswith("No category found") for m in error_messages(payload)):
            raise TargetNotFound(f"No category found with id {category}")
        raise TargetUpstreamError(f"{label} answered no category: {str(payload)[:160]!r}")
    return node


# ---- sellers -------------------------------------------------------------------------

def fetch_seller_page(seller):
    """A seller page's modules (the page API's answer). Unknown seller -> NotFound."""
    path = refs.seller_path(seller)

    def query(visitor_id):
        return {
            "key": config.TARGET_API_KEY, "platform": "WEB", "privacy_do_not_sell": "false",
            "targeted_advertising_opt_out": "false", "device_type": "DESKTOP", "sapphire_channel": "WEB",
            "sapphire_page": path, "channel": "WEB", "page": path, "visitor_id": visitor_id,
            "store_id": refs.ONLINE_STORE_ID, "has_pending_inputs": "false", "count": LISTING_PAGE_SIZE,
            "default_purchasability_filter": "false", "offset": 0, "spellcheck": "true", "linking_id": seller,
            "is_seo_bot": "false", "include_data_source_modules": "false",
        }
    label = f"seller {seller}"
    _, payload = _get(SELLER_PAGE, query, label, referer=path, not_found=f"No seller found with id {seller}")
    if not isinstance(payload.get("layout"), dict):
        raise TargetUpstreamError(f"{label} answered no layout: {str(payload)[:160]!r}")
    return payload


# ---- stores --------------------------------------------------------------------------

def fetch_nearby_stores(place, limit=MAX_NEARBY_STORES, radius=100):
    """Up to 20 stores around a ZIP code, a city or a state -> the
    `nearby_stores` node, or None when the site cannot place the text."""
    params = {"limit": min(limit, MAX_NEARBY_STORES), "within": radius, "place": place}
    label = f"stores near {place!r}"
    try:
        _, payload = _redsky("nearby_stores_v1", params, label, page="/store-locator/find-stores")
    except TargetNotFound:
        return None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    node = data.get("nearby_stores")
    return node if isinstance(node, dict) else None


def fetch_store(store):
    """One store in full. Unknown number -> NotFound."""
    label = f"store {store}"
    missing = f"No store found with number {store}"
    _, payload = _redsky("store_location_v1", {"store_id": store}, label, page=refs.store_path(store),
                         not_found=missing)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    node = data.get("store")
    if not isinstance(node, dict) or not node.get("store_id"):
        raise TargetNotFound(missing)
    return node


def fetch_store_directory(slug=None):
    """The store directory page of a state (or, without one, of the
    country) -> its HTML."""
    url = refs.SITE + refs.state_directory_path(slug)
    label = f"store directory {slug or 'states'}"

    def once():
        try:
            resp = _session().get(url, headers=PAGE_HEADERS, timeout=PAGE_TIMEOUT)
        except Exception as e:
            raise TargetUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        status = resp.status_code
        if status in (BLOCK_STATUS, 429):
            _note_refusal(status)
        if status == BLOCK_STATUS or status in (401, 403, 429):
            raise TargetBlocked(f"HTTP {status} for {label}")
        if status == 404:
            raise TargetNotFound(f"{label} not found")
        if status != 200:
            raise TargetUpstreamError(f"HTTP {status} for {label}")
        text = resp.text
        if "self.__next_f.push" not in text:
            raise TargetBlocked(f"{label} answered a page without its data ({len(text)} bytes)")
        return text
    return _retrying(once)
