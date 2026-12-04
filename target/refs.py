"""Reference resolvers, link builders and the choice tables for /target/*.

ONE param per input: `product` accepts a TCIN OR any target.com product
link; `category` a category id OR a category link; `brand` a brand id OR a
brand link; `seller` a seller id OR a seller link; `store` a store number
OR a store link. Resolvers raise ValueError with a user-facing message
(RefField turns it into a 400).

Identifier shapes (www.target.com, 2026-12-03):
  * product   the TCIN, digits only (85978609, 1016197882): the number
              after "A-" in a product link (/p/<slug>/-/A-<tcin>). A link
              to one variant of a product carries the variant's TCIN in
              ?preselect=<tcin>; that one is taken.
  * category  a short lower-case id (4yi5p, 5xt1a): the text after "N-" in
              a category link (/c/<slug>/-/N-<id>). A link with filters on
              it writes them after the id, each behind a "Z"
              (N-4yi5pZ5tdv0): the id is the part before the first "Z".
  * brand     the same kind of id (5y3ej, q643leyl61j), from /b/<slug>/-/N-<id>.
  * seller    a Target Plus partner number (10032351), from /sp/<slug>/-/N-<id>.
  * store     the store number (3412), the last segment of a store link
              (/sl/<slug>/<number>). 3991 is the site's online store: it
              prices a product "when purchased online" and has no page.
  * code      a UPC / EAN barcode (12 to 14 digits) or a DPCI, Target's
              own department-class-item number (057-10-8384).
"""
import re
from urllib.parse import parse_qs, quote, unquote, urlparse

SITE = "https://www.target.com"
HOSTS = ("target.com",)

TCIN_RE = re.compile(r"^[0-9]{5,12}$")
NODE_ID_RE = re.compile(r"^[a-z0-9]{3,16}$")
SELLER_ID_RE = re.compile(r"^[0-9]{4,12}$")
STORE_ID_RE = re.compile(r"^[0-9]{1,5}$")
ZIP_RE = re.compile(r"^[0-9]{5}$")
DPCI_RE = re.compile(r"^[0-9]{3}-[0-9]{2}-[0-9]{4}$")
BARCODE_RE = re.compile(r"^[0-9]{12,14}$")

ONLINE_STORE_ID = "3991"        # the site's own id for "when purchased online" (the page's config, 2026-12-03)
MAX_BULK_PRODUCTS = 30          # the site's own cap: "Tcins cannot be more than 30" (2026-12-03)
MAX_FILTERS = 12

_PRODUCT_HELP = ("Must be a Target TCIN (85978609) or a target.com product link "
                 "(https://www.target.com/p/-/A-85978609).")
_CATEGORY_HELP = ("Must be a category id (4yi5p) or a target.com category link "
                  "(https://www.target.com/c/coffee-beverages-grocery/-/N-4yi5p).")
_BRAND_HELP = "Must be a brand id (5y3ej) or a target.com brand link (https://www.target.com/b/apple/-/N-5y3ej)."
_SELLER_HELP = ("Must be a seller id (10032351) or a target.com seller link "
                "(https://www.target.com/sp/alucset-llc/-/N-10032351).")
_STORE_HELP = ("Must be a Target store number (3412) or a target.com store link "
               "(https://www.target.com/sl/chelsea-23rd-and-8th/3412).")
_CODE_HELP = "Must be a UPC barcode (12 to 14 digits: 195950543698) or a DPCI (057-10-8384)."


def _site_url(value):
    """A target.com link or a bare site path -> its parsed URL (None when
    the value is neither); a link to another host raises ValueError."""
    if value.startswith("/") and not value.startswith("//"):
        return urlparse(SITE + value)
    if not value.startswith(("http://", "https://", "//", "www.target.com/", "target.com/")):
        return None
    url = value
    if url.startswith("//"):
        url = "https:" + url
    elif not url.startswith("http"):
        url = "https://" + url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ValueError("Must be a target.com link.")
    return parsed


def _node_id(path, marker):
    """The id after "N-" in a /<marker>/<slug>/-/N-<id> path, without the
    filters a link may carry behind it (N-<id>Z<filter>Z<filter>)."""
    if not path.startswith(f"/{marker}/"):
        return None
    match = re.search(r"/N-([A-Za-z0-9]+)/?$", path)
    return match.group(1).split("Z", 1)[0] if match else None


def resolve_product(value):
    """TCIN or product link -> the TCIN."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        path = unquote(parsed.path or "")
        preselect = (parse_qs(parsed.query).get("preselect") or [""])[0].strip()
        match = re.search(r"/A-([0-9]+)/?$", path) if path.startswith("/p/") else None
        tcin = preselect if TCIN_RE.match(preselect) and match else (match.group(1) if match else "")
        if TCIN_RE.match(tcin):
            return tcin
        raise ValueError(_PRODUCT_HELP)
    if value[:2].upper() == "A-":
        value = value[2:]
    if TCIN_RE.match(value):
        return value
    raise ValueError(_PRODUCT_HELP)


def resolve_products(value):
    """'85978609, 17079185, <link>' -> the TCINs in the order given, repeats
    dropped. At most MAX_BULK_PRODUCTS (the site's own cap)."""
    tcins = []
    for raw in str(value or "").split(","):
        item = raw.strip()
        if not item:
            continue
        tcin = resolve_product(item)
        if tcin not in tcins:
            tcins.append(tcin)
    if not tcins:
        raise ValueError(_PRODUCT_HELP)
    if len(tcins) > MAX_BULK_PRODUCTS:
        raise ValueError(f"At most {MAX_BULK_PRODUCTS} products per call.")
    return tcins


def _resolve_node(value, marker, help_text):
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        node = _node_id(unquote(parsed.path or ""), marker)
        if node and NODE_ID_RE.match(node):
            return node
        raise ValueError(help_text)
    if value[:2] == "N-":
        value = value[2:]
    if NODE_ID_RE.match(value):
        return value
    raise ValueError(help_text)


def resolve_category(value):
    """Category id or category link -> the category id."""
    return _resolve_node(value, "c", _CATEGORY_HELP)


def resolve_brand(value):
    """Brand id or brand link -> the brand id."""
    return _resolve_node(value, "b", _BRAND_HELP)


def resolve_seller(value):
    """Seller id or seller link -> the seller (Target Plus partner) id."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        node = _node_id(unquote(parsed.path or ""), "sp")
        if node and SELLER_ID_RE.match(node):
            return node
        raise ValueError(_SELLER_HELP)
    if value[:2] == "N-":
        value = value[2:]
    if SELLER_ID_RE.match(value):
        return value
    raise ValueError(_SELLER_HELP)


def resolve_store(value):
    """Store number or store link -> the store number, without leading zeros."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is not None:
        match = re.search(r"^/sl/[^/]+/([0-9]+)/?$", unquote(parsed.path or ""))
        number = match.group(1) if match else ""
    else:
        number = value
    if not STORE_ID_RE.match(number) or not number.strip("0"):
        raise ValueError(_STORE_HELP)
    return number.lstrip("0")


def resolve_code(value):
    """A UPC / EAN barcode or a DPCI, as the site's search takes it.
    "057108384" (a DPCI without its dashes) gets them back."""
    value = re.sub(r"\s+", "", value or "")
    if DPCI_RE.match(value):
        return value
    if re.match(r"^[0-9]{9}$", value):
        return f"{value[:3]}-{value[3:5]}-{value[5:]}"
    digits = value.replace("-", "")
    if BARCODE_RE.match(digits) and value.count("-") <= 3:
        return digits
    raise ValueError(_CODE_HELP)


def same_barcode(a, b):
    """True when two barcodes are the same number, however many leading
    zeros each is written with (a UPC-A inside an EAN-13 or a GTIN-14)."""
    a, b = str(a or "").lstrip("0"), str(b or "").lstrip("0")
    return bool(a) and a == b


def resolve_filters(value):
    """'5tdv0, 4yagy' -> the facet option ids, in order, repeats dropped."""
    ids = []
    for raw in re.split(r"[,Z]", str(value or "")):
        item = raw.strip()
        if not item:
            continue
        if not NODE_ID_RE.match(item):
            raise ValueError(f"'{item}' is not a filter id; use the `id` of an option in the `facets` a "
                             "result page returns (5tdv0).")
        if item not in ids:
            ids.append(item)
    if not ids:
        return None
    if len(ids) > MAX_FILTERS:
        raise ValueError(f"At most {MAX_FILTERS} filters.")
    return ids


# ---- links -------------------------------------------------------------------

def absolute_link(href):
    """A path the site returns ("/c/coffee/-/N-4yi5p"), a host-first link
    ("www.target.com/sp/...") or an absolute URL -> an absolute https link."""
    if not href or not isinstance(href, str):
        return None
    href = href.strip()
    if not href:
        return None
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("http://"):
        return "https://" + href[7:]
    if href.startswith("https://"):
        return href
    if href.startswith(("www.target.com", "target.com")):
        return "https://" + href
    return SITE + "/" + href.lstrip("/")


def product_path(tcin):
    return f"/p/-/A-{tcin}"


def product_link(tcin):
    return SITE + product_path(tcin) if tcin else None


def category_path(category):
    return f"/c/-/N-{category}"


def category_link(category):
    return SITE + category_path(category) if category else None


def brand_path(brand):
    return f"/b/-/N-{brand}"


def brand_link(brand):
    return SITE + brand_path(brand) if brand else None


def seller_path(seller):
    return f"/sp/-/N-{seller}"


def seller_link(seller):
    return SITE + seller_path(seller) if seller else None


def store_path(store):
    return f"/sl/-/{store}"


def store_link(store, name=None):
    if not store:
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "-"
    return f"{SITE}/sl/{slug}/{store}"


def search_path(query):
    return "/s?searchTerm=" + quote(query or "", safe="")


def state_directory_path(slug=None):
    return "/store-locator/store-directory" + (f"/{slug}" if slug else "")


# ---- choice tables ------------------------------------------------------------

# public sort name -> the site's sort_by value (the `sort_options` of every
# listing answer on 2026-12-03; an unknown value is refused with HTTP 400)
SORTS = {
    "relevance": "relevance",
    "featured": "Featured",
    "price_low": "PriceLow",
    "price_high": "PriceHigh",
    "top_rated": "RatingHigh",
    "best_selling": "bestselling",
    "newest": "newest",
}

# The sorts of a listing without a keyword (a category, a brand, the deals, a
# seller's products): relevance is left out. With sort_by=relevance the site
# counts only the 24 rows of the first page there (2026-12-04: Video Games 24
# instead of 7,317, Apple 24 instead of 214); without a sort it answers in its
# own order, featured or best_selling.
BROWSE_SORTS = {name: token for name, token in SORTS.items() if name != "relevance"}

# public deal type -> the category id of the site's page (2026-12-03: Top
# Deals /c/top-deals/-/N-4xw74, Clearance /c/clearance/-/N-5q0ga)
DEAL_TYPES = {
    "top_deals": "4xw74",
    "clearance": "5q0ga",
}

# public review sort -> the review service's sortBy (the four the page
# offers; the service takes anything else as most_recent without saying so)
REVIEW_SORTS = {
    "newest": "most_recent",
    "most_helpful": "helpfulness_desc",
    "highest_rating": "highest_rating",
    "lowest_rating": "lowest_rating",
}

# public question sort -> the Q&A service's sortBy (its own enum, read from
# the 400 it answers an unknown value with, 2026-12-03). MOST_HELPFUL is left
# out: no question carries a helpful vote (0 of 165 questions of two products,
# 2026-12-04), so it answers the newest order.
QUESTION_SORTS = {
    "most_answers": "MOST_ANSWERS",
    "newest": "MOST_RECENT",
    "recently_answered": "MOST_RECENT_ANSWERS",
    "fewest_answers": "FEWEST_ANSWERS",
}

# The states of the site's store directory (/store-locator/store-directory,
# 2026-12-03: 50 states), by postal code -> (name, the directory's slug).
STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}
_STATE_HELP = "Must be a US state: its name (New York), its two-letter code (NY) or a store-directory link."


def state_slug(name):
    """'New York' -> 'new-york', the way the store directory writes it."""
    return re.sub(r"[^a-z]+", "-", (name or "").lower()).strip("-")


_STATE_CODES = {state_slug(name): code for code, name in STATES.items()}


def resolve_state(value):
    """A state's name, two-letter code or store-directory link -> its code."""
    value = " ".join((value or "").split())
    parsed = _site_url(value)
    if parsed is not None:
        match = re.search(r"^/store-locator/store-directory/([a-z-]+)/?$", unquote(parsed.path or "").lower())
        slug = match.group(1) if match else ""
    else:
        if value.upper() in STATES:
            return value.upper()
        slug = state_slug(value)
    code = _STATE_CODES.get(slug)
    if not code:
        raise ValueError(_STATE_HELP)
    return code
