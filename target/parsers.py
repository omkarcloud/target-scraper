"""Raw answers of www.target.com's own calls -> clean dicts. Pure
functions, no I/O; every parser tolerates a partial payload.

Fixtures (fixtures/, captured 2026-12-03 and 2026-12-04 from the site's
product API, review service, suggestion service, page API and store
directory pages, untrimmed unless the name says so):
  listing_*.json           plp_search_v2 answers: a keyword search (with
                           sponsored rows), a store's prices, filters, a
                           price range, a UPC as the keyword, a nonsense
                           word, a category, the deals and clearance
                           pages, a brand, a seller's products
  product_*.json           pdp_client_v1 answers: a stand-alone product, a
                           marketplace product, a parent with its variants
                           (asked by the parent and by a variant), a
                           collection, a grocery product
  summaries_*.json         product_summary_with_fulfillment_v1 answers
  availability_*.json      fiats_v1 answers
  reviews_*.json           review pages; questions_*.json question pages
  suggestions_*.json       search suggestions
  category_*.json          taxonomy_subcategories_v1 answers
  seller_*.json            a seller page's modules
  stores_*.json, store_*.json   nearby stores and single stores
  directory_*.html         store directory pages as the site serves them
                           (their flight data holds the list)
  error_*.json             the site's error bodies, the bot check's included

Shapes the endpoints share:
  * product row   parse_product_row: one product of a listing or a batch
  * product       parse_product: a product in full (the row's fields plus
                  description, specifications, variants...)
  * pricing       price = what is paid now, regular_price = before the
                  current saving. A product with variants has a price
                  range (price_min, price_max) instead of a price. A price
                  the site shows only in the cart is null, with the reason
                  in price_hidden_reason.
  * store         parse_store_row / parse_store: address, phone, hours
"""
import re

from scraper_utils import flight
from scraper_utils.dates import iso_day, iso_utc
from scraper_utils.text import clean, html_to_text, lower_snake, plain, text_list
from scraper_utils.values import amount, as_dict, as_list, count, first_float, g, num, number, rating, to_int
from target import refs

CURRENCY = "USD"

# item.relationship_type_code -> what the product is (the listing rows
# spell the code out: "Stand Alone", "Variation Child", ...)
KINDS = {
    "SA": "stand_alone",
    "VAP": "variation_parent",
    "VC": "variation_child",
    "COP": "collection_parent",
    "CC": "collection_child",
    "VBP": "virtual_bundle_parent",
    "VPC": "variation_parent_in_collection",
}
PARENT_KINDS = ("variation_parent", "collection_parent", "virtual_bundle_parent", "variation_parent_in_collection")

PRICE_TYPES = {"reg": "regular", "sale": "sale", "clearance": "clearance", "value bundle": "value_bundle"}

# ornaments that are not badges: the product's top specifications, sent as
# one text ("Noise canceling;True wireless;USB-C") in two layouts
_TOP_SPEC_ORNAMENTS = ("top_specs", "top_specs_with_pills")

_BULLET_RE = re.compile(r"^\s*<b>\s*(.*?)\s*:?\s*</b>\s*:?\s*(.*)$", re.I | re.S)


# ---- small pieces --------------------------------------------------------------------

def _flag(value):
    """A real bool as it is; a missing flag is false, as on the site."""
    return value if isinstance(value, bool) else False


def _status(value):
    """'LIMITED_STOCK_SEE_STORE' -> 'limited_stock_see_store'."""
    value = clean(value)
    return value.lower() if value else None


def _snake(value):
    """'verifiedPurchaser' / 'TARGET_STAFF_SUPPORT' -> 'verified_purchaser' / 'target_staff_support'."""
    return lower_snake(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value or ""))


def _money_text(value):
    """'$1,299.99' -> 1299.99; a text without a number -> None."""
    found = first_float(value) if isinstance(value, str) else None
    return amount(found) if found is not None else None


def _price_range(text):
    """'$6.29 - $16.79' -> (6.29, 16.79); anything else -> (None, None)."""
    parts = re.findall(r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)", text or "")
    if len(parts) != 2:
        return None, None
    return amount(num(parts[0])), amount(num(parts[1]))


def kind_of(item):
    return KINDS.get(clean(as_dict(item).get("relationship_type_code")) or "")


def parse_pricing(price, see_price_in_cart=False):
    """The pricing block of a row or a product.

    The site prints "See price in cart" for some products and still sends
    their price (hide_price). That price is left out unless
    `see_price_in_cart` is on (config.TARGET_SEE_PRICE_IN_CART_PRICES)."""
    price = as_dict(price)
    text = clean(price.get("formatted_current_price"))
    hidden = clean(price.get("hide_price"))
    current = amount(price.get("current_retail"))
    regular = amount(price.get("reg_retail"))
    regular_high = amount(price.get("reg_retail_max"))
    if regular is None:
        # a family's regular price comes as text alone: "$3.00", "$449.99 - $799.99"
        compared = clean(price.get("formatted_comparison_price"))
        range_low, range_high = _price_range(compared)
        regular = _money_text(compared) if range_low is None else range_low
        regular_high = range_high if regular_high is None else regular_high
    low = amount(price.get("current_retail_min"))
    high = amount(price.get("current_retail_max"))
    if current is None:
        range_low, range_high = _price_range(text)
        if range_low is None:
            # a family whose variants all cost the same prints the one price: "$6.00"
            range_low = range_high = _money_text(text)
        low = range_low if low is None else low
        high = range_high if high is None else high
    savings = amount(price.get("save_dollar"))
    percent = number(price.get("save_percent"))
    if hidden and not see_price_in_cart:
        current = low = high = savings = percent = None
    unit_price = _money_text(price.get("formatted_unit_price"))
    unit = clean(price.get("formatted_unit_price_suffix"))
    price_type = clean(price.get("mixed_current_price_type")) or clean(price.get("formatted_current_price_type"))
    location = price.get("location_id")
    return {
        "price": current,
        "regular_price": regular if regular is not None else current,
        "price_min": low,
        "price_max": high,
        "regular_price_max": regular_high,
        "currency": CURRENCY,
        "price_type": PRICE_TYPES.get(price_type, lower_snake(price_type)) if price_type else None,
        "savings_amount": savings or None,
        "savings_percent": percent or None,
        "unit_price": unit_price if not (hidden and not see_price_in_cart) else None,
        "unit_price_unit": unit.lstrip("/").strip() or None if unit else None,
        "bundle_value": _money_text(price.get("formatted_bundle_total_retail")),
        "price_text": text,
        "price_note": clean(price.get("price_handle")),
        "sale_note": clean(price.get("urgency")),                # "Ends Saturday"
        "is_price_hidden": bool(hidden),
        "price_hidden_reason": hidden.lower() if hidden else None,
        "has_sale_on_some_variants": _flag(price.get("display_was_now_select_items")),
        "store_id": str(location) if location not in (None, "") else None,
    }


def _secondary_ratings(rows, scaled=True):
    """secondary_averages -> [{name, value, out_of, summary}]. A product
    and its review statistics say what each score is out of ("sizing" is
    out of 3) and how the site reads it ("true to size"); a listing row
    sends the score alone (scaled=False)."""
    out = []
    for row in as_list(rows):
        name = clean(g(row, "label")) or clean(g(row, "id"))
        if not name:
            continue
        entry = {"name": name, "value": rating(g(row, "value"))}
        if scaled:
            entry.update({"out_of": to_int(g(row, "range")), "summary": clean(g(row, "selector_text"))})
        out.append(entry)
    return out


def parse_rating(node):
    """ratings_and_reviews -> the rating block. A product without reviews
    has no such node on the site: average null, counts 0."""
    stats = as_dict(g(node, "statistics"))
    block = as_dict(stats.get("rating"))
    total = count(block.get("count")) or 0
    distribution = as_dict(block.get("distribution"))
    return {
        "average": rating(block.get("average")) if total else None,
        "count": total,
        "review_count": count(stats.get("review_count")) if "review_count" in stats else None,
        "question_count": count(stats.get("question_count")) if "question_count" in stats else None,
        "distribution": ({str(star): count(distribution.get(f"rating{star}", distribution.get(str(star)))) or 0
                          for star in (5, 4, 3, 2, 1)} if distribution else None),
        "recommended_percent": number(stats.get("recommended_percentage")) if total else None,
        "recommended_count": count(stats.get("recommended_count")) if "recommended_count" in stats else None,
        "not_recommended_count": count(stats.get("not_recommended_count")) if "not_recommended_count" in stats else None,
        "secondary_ratings": _secondary_ratings(block.get("secondary_averages")),
    }


def _row_rating(node):
    block = as_dict(g(node, "statistics", "rating"))
    total = count(block.get("count")) or 0
    return {
        "average": rating(block.get("average")) if total else None,
        "count": total,
        "secondary_ratings": _secondary_ratings(block.get("secondary_averages"), scaled=False),
    }


def _brand(item):
    brand = as_dict(as_dict(item).get("primary_brand"))
    name = clean(brand.get("name"))
    if not name and not brand.get("linking_id"):
        return None
    return {
        "id": clean(brand.get("linking_id")),
        "name": name,
        "link": refs.absolute_link(brand.get("canonical_url")) or refs.brand_link(clean(brand.get("linking_id"))),
    }


def _images(item):
    """(the main image, every image with the main one first)."""
    info = as_dict(g(item, "enrichment", "image_info"))
    main = clean(g(info, "primary_image", "url"))
    others = [clean(g(i, "url")) for i in as_list(info.get("alternate_images"))]
    images = text_list([main, *others])
    return main or (images[0] if images else None), images


def _videos(item):
    out = []
    for video in as_list(g(item, "enrichment", "videos")):
        files = [f for f in as_list(g(video, "video_files")) if clean(g(f, "video_url"))]
        if not files:
            continue
        best = max(files, key=lambda f: to_int(g(f, "video_height_pixels")) or 0)
        captions = as_list(g(video, "video_captions"))
        out.append({
            "title": clean(g(video, "video_title")),
            "link": clean(best.get("video_url")),
            "type": clean(best.get("mime_type")),
            "height": to_int(best.get("video_height_pixels")),
            "length_seconds": to_int(g(video, "video_length_seconds")),
            "poster": clean(g(video, "video_poster_image")),
            "captions_link": clean(g(captions[0], "caption_url")) if captions else None,
        })
    return out


def _highlights(item):
    return text_list([plain(b) for b in as_list(g(item, "product_description", "soft_bullets", "bullets"))])


def parse_specifications(bullets):
    """bullet_descriptions ("<B>Weight:</B> 1.55 Ounces") -> [{name,
    value}]; a bullet without a bold name keeps its text as the value."""
    out = []
    for bullet in as_list(bullets):
        if not isinstance(bullet, str) or not bullet.strip():
            continue
        match = _BULLET_RE.match(bullet)
        name, value = (plain(match.group(1)), plain(match.group(2))) if match else (None, plain(bullet))
        if name or value:
            out.append({"name": name, "value": value})
    return out


def _badges(node, item):
    """What the site pins on a product ("Bestseller", "Highly rated", "Only
    At Target"), each once."""
    labels = [clean(g(c, "display")) for c in as_list(as_dict(node).get("desirability_cues"))]
    labels += [clean(g(o, "display")) for o in as_list(as_dict(node).get("ornaments"))
               if g(o, "ornament") not in _TOP_SPEC_ORNAMENTS]
    labels += [clean(r) for r in as_list(as_dict(item).get("ribbons")) if isinstance(r, str)]
    return text_list(labels)


def _top_specs(node):
    for ornament in as_list(as_dict(node).get("ornaments")):
        if g(ornament, "ornament") in _TOP_SPEC_ORNAMENTS:
            return text_list((clean(g(ornament, "display")) or "").split(";"))
    return []


def _threshold(value):
    """A promotion's threshold_type; the site writes "none" for a
    promotion without one."""
    value = clean(value)
    return None if not value or value.lower() == "none" else value


def _promotions(node):
    out = []
    for promo in as_list(as_dict(node).get("promotions")):
        if not isinstance(promo, dict):
            continue
        out.append({
            "id": clean(promo.get("promotion_id")),
            "message": clean(promo.get("plp_message")) or clean(promo.get("pdp_message")),
            "type": clean(promo.get("promotion_class")),
            "threshold_type": _threshold(promo.get("threshold_type")),
            "threshold_value": number(promo.get("threshold_value")),
            "reward_type": clean(promo.get("reward_type")),
            "reward_value": number(promo.get("reward_value")),
            "channel": clean(promo.get("channel")),
            "is_circle_offer": _flag(promo.get("circle_offer")),
        })
    return out


def _circle_offers(node):
    out = []
    for offer in as_list(g(node, "circle_offers", "circle_offer_details")):
        if not isinstance(offer, dict):
            continue
        out.append({
            "id": clean(offer.get("id")),
            "value": clean(offer.get("value")),
            "description": clean(g(offer, "message", "short_description")),
            "link": refs.absolute_link(offer.get("offer_url")),
        })
    return out


def _review_summary(node):
    summary = as_dict(as_dict(node).get("review_summarization"))
    if not summary:
        return None
    texts = [clean(g(s, "value")) for s in as_list(summary.get("overall_summary"))]
    return {
        "sentiment": clean(summary.get("overall_sentiment")),
        "highlight": clean(summary.get("highlighted_pros")),
        "summary": " ".join(t for t in texts if t) or None,
        "pros": text_list([clean(p) for p in as_list(summary.get("pros"))]),
        "cons": text_list([clean(c) for c in as_list(summary.get("cons"))]),
    }


def _wellness(item):
    out = []
    for badge in as_list(as_dict(item).get("wellness_merchandise_attributes")):
        name = clean(g(badge, "value_name"))
        if name:
            out.append({"name": name, "description": clean(g(badge, "wellness_description")),
                        "image": clean(g(badge, "badge_url"))})
    return out


def _seller(item):
    """The Target Plus partner that sells a marketplace product; None for
    a product Target sells itself."""
    vendor = next((v for v in as_list(as_dict(item).get("product_vendors")) if isinstance(v, dict)), None)
    if not vendor:
        return None
    seller_id = clean(vendor.get("id"))
    return {
        "id": seller_id,
        "name": clean(vendor.get("vendor_name")),
        "link": refs.absolute_link(vendor.get("uri")) or refs.seller_link(seller_id),
    }


def _identity(node, item):
    tcin = clean(as_dict(node).get("tcin"))
    return {
        "tcin": tcin,
        "title": clean(g(item, "product_description", "title")),
        "link": clean(g(item, "enrichment", "buy_url")) or refs.product_link(tcin),
    }


def _themes(parent):
    """A parent's options as the listing shows them: [{name, values}]."""
    out = []
    for theme in as_list(g(parent, "variation_summary", "themes")):
        name = clean(g(theme, "name"))
        if not name:
            continue
        out.append({"name": name, "values": text_list([clean(g(s, "value")) for s in as_list(g(theme, "swatches"))])})
    return out


def _row_parent(parent, see_price_in_cart):
    """The product a variant row belongs to: what the listing card shows
    for the whole family (its price range, its rating, its options)."""
    parent = as_dict(parent)
    if not parent.get("tcin"):
        return None
    item = as_dict(parent.get("item"))
    image, _ = _images(item)
    pricing = parse_pricing(parent.get("price"), see_price_in_cart) if parent.get("price") else None
    return {
        **_identity(parent, item),
        "kind": kind_of(item),
        "image": image,
        "pricing": pricing,
        "rating": _row_rating(parent.get("ratings_and_reviews")) if "ratings_and_reviews" in parent else None,
        "promotions": _promotions(parent),
        "options": _themes(parent),
        "review_summary": _review_summary(parent),
    }


# ---- listings ------------------------------------------------------------------------

def parse_product_row(row, see_price_in_cart=False):
    """One product of a listing (search, category, brand, deals, seller)
    or of a batch."""
    row = as_dict(row)
    item = as_dict(row.get("item"))
    image, images = _images(item)
    rules = as_dict(item.get("eligibility_rules"))
    return {
        **_identity(row, item),
        "kind": kind_of(item),
        "dpci": clean(item.get("dpci")),
        "brand": _brand(item),
        "item_type": clean(g(item, "product_classification", "item_type", "name")),
        "category_id": clean(g(row, "category", "category_id")),
        "parent_category_id": clean(g(row, "category", "parent_category_id")),
        "image": image,
        "images": images,
        "videos": text_list([clean(g(f, "video_url")) for v in as_list(g(item, "enrichment", "videos"))
                             for f in as_list(g(v, "video_files"))]),
        "pricing": parse_pricing(row.get("price"), see_price_in_cart),
        "rating": _row_rating(row.get("ratings_and_reviews")),
        "badges": _badges(row, item),
        "top_specs": _top_specs(row),
        "promotions": _promotions(row),
        "circle_offers": _circle_offers(row),
        "highlights": _highlights(item),
        "specifications": parse_specifications(g(item, "product_description", "bullet_descriptions")),
        "feature_badges": _wellness(item),
        "release_date": iso_day(g(item, "mmbv_content", "street_date")),
        "review_summary": _review_summary(row),
        "seller_id": clean(g(_seller(item), "id")),
        "is_sponsored": _flag(row.get("is_sponsored_sku")),
        "is_marketplace": _flag(g(item, "fulfillment", "is_marketplace")),
        "is_snap_eligible": _flag(g(item, "compliance", "is_snap_eligible")),
        "is_limited_time_offer": _flag(item.get("is_limited_time_offer")),
        "is_selling_fast": _flag(g(row, "fast_selling", "fast_selling")),
        "is_add_on_item": _flag(g(rules, "add_on", "is_active")),
        "is_same_day_delivery_eligible": _flag(g(rules, "scheduled_delivery", "is_active")),
        "has_3d_model": bool(as_dict(row.get("cgi_asset")).get("formats")),
        "parent": _row_parent(row.get("parent"), see_price_in_cart),
    }


def _facet_option(option):
    name = plain(g(option, "display_name"))
    option_id = clean(g(option, "id"))
    value = clean(g(option, "value"))
    if not name and not option_id:
        return None
    return {"id": option_id, "name": name, "value": value}


def parse_facets(response):
    """facet_list -> [{id, name, type, options}]. An option's `id` goes
    into the `filters` param; a Category option has no id: its `value` is
    a category id, for the `category` param."""
    out = []
    for facet in as_list(as_dict(response).get("facet_list")):
        if not isinstance(facet, dict):
            continue
        options = [o for o in (_facet_option(o) for o in as_list(facet.get("options"))) if o]
        out.append({
            "id": clean(facet.get("facet_id")),
            "name": plain(facet.get("display_name")),
            "type": clean(facet.get("type")),
            "options": options,
        })
    return out


def parse_applied_filters(response):
    """bread_box_list -> the filters the site applied: [{facet_id, facet,
    id, name}] (a price range has no id)."""
    out = []
    for box in as_list(as_dict(response).get("bread_box_list")):
        for value in as_list(g(box, "values")):
            out.append({
                "facet_id": clean(g(box, "facet_id")),
                "facet": plain(g(box, "display_name")),
                "id": clean(g(value, "id")),
                "name": plain(g(value, "label")),
            })
    return out


def _listing_breadcrumbs(response):
    out = []
    for crumb in as_list(g(as_list(as_dict(response).get("bread_crumb_list")), 0, "values")):
        category = clean(g(crumb, "category_id"))
        if category:
            out.append({"id": category, "name": plain(g(crumb, "label")), "link": refs.category_link(category)})
    return out


def _related_links(rows, link_of):
    out = []
    for row in as_list(rows):
        name = clean(g(row, "title"))
        if name:
            out.append({"name": name, "link": link_of(row)})
    return out


def site_sort(response):
    """The sort the site answered in, as its own sort_by value."""
    return clean(g(response, "metadata", "sort_by"))


def parse_listing(search, page, see_price_in_cart=False):
    """A plp_search_v2 `search` node -> rows, facets and the page's numbers.

    total_count is the site's own count of matches; it serves 1,200 of
    them at most (total_pages stops at 50)."""
    search = as_dict(search)
    response = as_dict(search.get("search_response"))
    meta = as_dict(response.get("metadata"))
    rows = [parse_product_row(p, see_price_in_cart) for p in as_list(search.get("products")) if isinstance(p, dict)]
    per_page = to_int(meta.get("count")) or 24
    total = count(meta.get("total_results")) or 0
    pages = count(meta.get("total_pages"))
    if pages is None:
        pages = -(-total // per_page) if total else 0
    return {
        "results": rows,
        "facets": parse_facets(response),
        "applied_filters": parse_applied_filters(response),
        "breadcrumbs": _listing_breadcrumbs(response),
        # the "Related searches" and "Related categories" links under the grid
        "related_searches": _related_links(g(search, "search_recommendations", "related_queries"),
                                           lambda row: refs.SITE + refs.search_path(clean(g(row, "title")))),
        "related_categories": _related_links(g(search, "search_recommendations", "related_categories"),
                                             lambda row: refs.absolute_link(g(row, "url"))),
        "pagination": {"page": page, "items_per_page": per_page, "total_pages": pages, "total_count": total},
    }


# ---- products/details ----------------------------------------------------------------

def variant_options(product):
    """variation_hierarchy -> {tcin: {option name: value}} for every
    variant ("Flavor": "Classic", "Size": "9.6"), for the parsers here."""
    out = {}

    def walk(nodes, path):
        for node in as_list(nodes):
            if not isinstance(node, dict):
                continue
            name, value = clean(node.get("name")), clean(node.get("value"))
            here = {**path, name: value} if name else dict(path)
            if node.get("tcin"):
                out[str(node["tcin"])] = here
            walk(node.get("variation_hierarchy"), here)

    walk(as_dict(product).get("variation_hierarchy"), {})
    return out


def variant_availability(product):
    """variation_hierarchy -> {tcin: its availability flags} (the site
    sends them when the call names no store, or a real one)."""
    out = {}

    def walk(nodes):
        for node in as_list(nodes):
            if not isinstance(node, dict):
                continue
            if node.get("tcin") and isinstance(node.get("availability"), dict):
                out[str(node["tcin"])] = node["availability"]
            walk(node.get("variation_hierarchy"))

    walk(as_dict(product).get("variation_hierarchy"))
    return out


def _option_rows(chosen):
    """{option name: value} -> [{name, value}] in the site's order."""
    return [{"name": name, "value": value} for name, value in as_dict(chosen).items()]


def _option_themes(options):
    """{tcin: {name: value}} -> [{name, values}] in the site's order."""
    themes = {}
    for chosen in options.values():
        for name, value in chosen.items():
            values = themes.setdefault(name, [])
            if value and value not in values:
                values.append(value)
    return [{"name": name, "values": values} for name, values in themes.items()]


def _breadcrumbs(product):
    out = []
    for crumb in as_list(g(product, "category", "breadcrumbs")):
        category = clean(g(crumb, "category_id"))
        if category and category != "root":
            out.append({"id": category, "name": clean(g(crumb, "name")),
                        "link": refs.absolute_link(g(crumb, "canonical_url"))})
    return out


def _package(item):
    box = as_dict(as_dict(item).get("package_dimensions"))
    if not box:
        return None
    unit = clean(box.get("dimension_unit_of_measure"))
    weight_unit = clean(box.get("weight_unit_of_measure"))
    return {
        "width": number(box.get("width")),
        "height": number(box.get("height")),
        "depth": number(box.get("depth")),
        "dimension_unit": unit.lower() if unit else None,
        "weight": number(box.get("weight")),
        "weight_unit": weight_unit.lower() if weight_unit else None,
    }


def _returns(item):
    item = as_dict(item)
    days = {clean(g(p, "user_type")): to_int(g(p, "day_count"))
            for p in as_list(g(item, "enrichment", "return_policies"))}
    return {
        "method": clean(item.get("return_method")),
        "message": clean(item.get("formatted_return_method")),
        "policy": clean(item.get("return_policies_guest_message")),
        "policy_link": clean(item.get("return_policy_url")),
        "days": days.get("regular_guest"),
        "days_for_circle_card_holders": days.get("best_guest"),
    }


def _shipping(node, item):
    fulfillment = as_dict(as_dict(item).get("fulfillment"))
    return {
        "is_free_shipping": _flag(g(node, "free_shipping", "enabled")),
        "is_gift_wrap_eligible": _flag(fulfillment.get("is_gift_wrap_eligible")),
        "excluded_destinations": text_list([clean(c) for c in as_list(fulfillment.get("shipping_exclusion_codes"))]),
        "po_box_note": clean(fulfillment.get("po_box_prohibited_message")),
    }


def _protection_plan(product):
    plan = as_dict(as_dict(product).get("esp"))
    if not plan.get("tcin"):
        return None
    tcin = clean(plan.get("tcin"))
    return {
        "tcin": tcin,
        "title": clean(g(plan, "product_description", "title")),
        "link": refs.product_link(tcin),
        "price": _money_text(g(plan, "price", "formatted_current_price")),
        "currency": CURRENCY,
        "specifications": parse_specifications(g(plan, "product_description", "bullet_descriptions")),
    }


def _financing(product):
    out = []
    for provider in as_list(g(product, "financing_options", "providers")):
        if not isinstance(provider, dict):
            continue
        terms = []
        for term in as_list(provider.get("finance_terms")):
            terms.append({
                "amount": amount(g(term, "amount")),
                "installment_amount": amount(g(term, "installment_amount")),
                "installment_count": to_int(g(term, "installment_count")),
                "installment_interval": clean(g(term, "installment_interval")),
                "billing_frequency": clean(g(term, "billing_frequency")),
                "apr": number(g(term, "apr")),
                "interest_amount": amount(g(term, "interest_amount")),
            })
        out.append({
            "provider": clean(provider.get("finance_provider")),
            "title": clean(provider.get("finance_header")) or clean(provider.get("financing_cell_header")),
            "message": plain(provider.get("finance_message")) or plain(provider.get("financing_cell_body")),
            "minimum_amount": amount(provider.get("finance_minimum_loan_amount")),
            "terms_link": _external_link(provider.get("financing_terms_url")),
            "is_eligible": _flag(provider.get("is_finance_eligible")),
            "terms": terms,
        })
    return out


def _external_link(value):
    """'www.affirm.com/lenders' -> 'https://www.affirm.com/lenders'."""
    value = clean(value)
    if not value:
        return None
    return value if value.startswith(("http://", "https://")) else "https://" + value.lstrip("/")


def _snake_tree(value):
    """A nested node as it is, strings cleaned: for the drug facts panel,
    whose keys are already snake_case."""
    if isinstance(value, dict):
        return {k: _snake_tree(v) for k, v in value.items() if k != "__typename"}
    if isinstance(value, list):
        return [_snake_tree(v) for v in value]
    if isinstance(value, str):
        return clean(value)
    return value


def _models_3d(node):
    formats = as_dict(g(node, "cgi_asset", "formats"))
    links = {kind: clean(link) for kind, link in formats.items() if clean(link)}
    return links or None


def _warnings(item):
    return text_list([clean(g(w, "message")) for w in as_list(as_dict(item).get("choking_hazard"))])


def _related(item):
    out = []
    for group in as_list(g(item, "commerce", "groups")):
        tcins = text_list([clean(g(d, "tcin")) for d in as_list(g(group, "details"))])
        if tcins:
            out.append({"name": clean(g(group, "group_type_name")), "tcins": tcins})
    look = text_list([clean(t) for t in as_list(as_dict(item).get("shop_the_look")) if isinstance(t, (str, int))])
    if look:
        out.append({"name": "Shop the look", "tcins": look})
    return out


def _variant_row(child, options, availability, with_store, see_price_in_cart):
    item = as_dict(child.get("item"))
    image, _ = _images(item)
    flags = availability.get(str(child.get("tcin")))

    def flag(key):
        return flags.get(key) if flags and isinstance(flags.get(key), bool) else None
    return {
        **_identity(child, item),
        "options": _option_rows(options.get(str(child.get("tcin")))),
        "dpci": clean(item.get("dpci")),
        "upc": clean(item.get("primary_barcode")),
        "image": image,
        "pricing": parse_pricing(child.get("price"), see_price_in_cart),
        "is_shipping_available": flag("is_shipping_available"),
        "is_available_at_store": flag("is_primary_store_available") if with_store else None,
        "is_sold_out": flag("is_sold_out"),
        "is_discontinued": _flag(child.get("is_obsolete")),
    }


def _product_fields(node, item, see_price_in_cart):
    """What a product node says about itself (a stand-alone product, a
    parent, or one variant inside `children`)."""
    image, images = _images(item)
    nutrition = as_dict(g(item, "enrichment", "nutrition_facts"))
    disclaimer = as_dict(item.get("disclaimer"))
    rules = as_dict(item.get("eligibility_rules"))
    description = as_dict(item.get("product_description"))
    return {
        **_identity(node, item),
        "kind": kind_of(item),
        "dpci": clean(item.get("dpci")),
        "upc": clean(item.get("primary_barcode")),
        "brand": _brand(item),
        "item_type": clean(g(item, "product_classification", "item_type", "name")),
        "product_type": clean(g(item, "product_classification", "product_type_name")),
        "department": clean(g(item, "merchandise_classification", "department_name")),
        "image": image,
        "images": images,
        "videos": _videos(item),
        "models_3d": _models_3d(node),
        "pricing": parse_pricing(node.get("price"), see_price_in_cart),
        "description": html_to_text(description.get("downstream_description")),
        "highlights": _highlights(item),
        "specifications": parse_specifications(description.get("bullet_descriptions")),
        "badges": _badges(node, item),
        "top_specs": _top_specs(node),
        "feature_badges": _wellness(item),
        "release_date": iso_day(g(item, "mmbv_content", "street_date")),
        "origin": clean(g(item, "handling", "import_designation_description")),
        "package": _package(item),
        "purchase_limit": to_int(g(item, "fulfillment", "purchase_limit")),
        "shipping_policy": _shipping(node, item),
        "returns": _returns(item),
        "seller": _seller(item),
        "ingredients": clean(nutrition.get("ingredients")),
        "nutrition_warning": clean(nutrition.get("warning")),
        "drug_facts": _snake_tree(g(item, "enrichment", "drug_facts")) or None,
        "warnings": _warnings(item),
        "disclaimer": ({"type": clean(disclaimer.get("type")), "text": clean(disclaimer.get("description"))}
                       if disclaimer else None),
        "size_chart_link": clean(g(item, "enrichment", "size_chart_fragment_url")),
        "financing": _financing(node),
        "related_products": _related(item),
        "is_marketplace": _flag(g(item, "fulfillment", "is_marketplace")),
        "is_limited_time_offer": _flag(item.get("is_limited_time_offer")),
        "is_hazardous_material": _flag(g(item, "environmental_segmentation", "is_hazardous_material")),
        "is_add_on_item": _flag(g(rules, "add_on", "is_active")),
        # every item carries the threshold; it applies to an add-on item alone
        "add_on_order_minimum": (amount(item.get("cart_add_on_threshold"))
                                 if _flag(g(rules, "add_on", "is_active")) else None),
        "is_same_day_delivery_eligible": _flag(g(rules, "scheduled_delivery", "is_active")),
        "is_shipping_eligible": _flag(g(rules, "ship_to_guest", "is_active")),
        "is_discontinued": _flag(node.get("is_obsolete")),
    }


def parse_product(product, tcin=None, see_price_in_cart=False, summary=None, with_store=False):
    """A pdp_client_v1 `product` node -> the product asked for.

    The site answers a variant's TCIN with its parent and every variant
    under `children`. The answer here is the product of `tcin`: for a
    variant its own title, price, barcode, images and options, with the
    family's category and rating (the site shows those per family) and
    `parent` naming the family. `variants` lists every variant of the
    family with its options, price and barcode; a variant's full record
    is its own details call.

    `summary` is the product's row of the summary call (shipping, and the
    asked store's stock); `with_store` says the call named a real store,
    so the variants' store flags mean that store."""
    product = as_dict(product)
    children = [c for c in as_list(product.get("children")) if isinstance(c, dict)]
    options = variant_options(product)
    wanted = str(tcin) if tcin else str(product.get("tcin") or "")
    child = next((c for c in children if str(c.get("tcin")) == wanted), None)
    node = child if child is not None else product
    item = as_dict(node.get("item"))
    parent_item = as_dict(product.get("item"))
    fields = _product_fields(node, item, see_price_in_cart)
    if child is not None:
        # what the site keeps on the family, not on each variant
        fields["brand"] = fields["brand"] or _brand(parent_item)
        fields["item_type"] = fields["item_type"] or clean(g(parent_item, "product_classification", "item_type", "name"))
        fields["product_type"] = (fields["product_type"]
                                  or clean(g(parent_item, "product_classification", "product_type_name")))
        fields["department"] = fields["department"] or clean(g(parent_item, "merchandise_classification", "department_name"))
        fields["protection_plan"] = _protection_plan(product)
        fields["models_3d"] = fields["models_3d"] or _models_3d(product)
        fields["size_chart_link"] = fields["size_chart_link"] or clean(g(parent_item, "enrichment", "size_chart_fragment_url"))
        fields["returns"]["policy"] = fields["returns"]["policy"] or clean(parent_item.get("return_policies_guest_message"))
        fields["returns"]["policy_link"] = fields["returns"]["policy_link"] or clean(parent_item.get("return_policy_url"))
        parent = {**_identity(product, parent_item), "kind": kind_of(parent_item)}
    else:
        fields["protection_plan"] = _protection_plan(product)
        parent = None
    availability = variant_availability(product)
    variants = [_variant_row(c, options, availability, with_store, see_price_in_cart) for c in children]
    fulfillment = as_dict(as_dict(summary).get("fulfillment"))
    category_name = clean(g(product, "category", "name"))
    crumbs = _breadcrumbs(product)
    return {
        **fields,
        # category.parent_category_id is the id of the category above this one, never its own
        "category": ({"id": crumbs[-1]["id"] if crumbs else None,
                      "name": category_name} if category_name or crumbs else None),
        "breadcrumbs": crumbs,
        "rating": parse_rating(product.get("ratings_and_reviews")),
        "review_photos": text_list([clean(p) for p in as_list(g(product, "ratings_and_reviews", "photos"))]),
        "shipping": parse_shipping(fulfillment),
        "store": parse_store_stock(fulfillment, as_dict(summary).get("store_positions")) if with_store else None,
        "promotions": _promotions(summary),
        "options": _option_rows(options.get(wanted)) if child is not None else None,
        "parent": parent,
        "variation_options": _option_themes(options),
        "variants_count": len(variants),
        "variants": variants,
    }


# ---- products/bulk -------------------------------------------------------------------

def parse_shipping(fulfillment):
    """shipping_options of a summary row -> whether it ships, and how fast."""
    options = as_dict(as_dict(fulfillment).get("shipping_options"))
    if not options:
        return None
    status = _status(options.get("availability_status"))
    services = []
    for service in as_list(options.get("services")):
        services.append({
            "method": _status(g(service, "shipping_method_id")),
            "order_by": iso_utc(g(service, "cutoff")),
            "earliest_delivery_date": iso_day(g(service, "min_delivery_date")),
            "latest_delivery_date": iso_day(g(service, "max_delivery_date")),
            "is_two_day": _flag(g(service, "is_two_day_shipping")),
        })
    return {
        "status": status,
        "is_available": None if status is None else status in ("in_stock", "limited_stock", "pre_order_sellable"),
        "services": services,
    }


def _fulfillment_status(node, key):
    return _status(g(node, key, "availability_status"))


def parse_store_stock(fulfillment, positions=None):
    """store_options of a summary row -> the asked store's stock, with the
    aisle the product stands in when the site gives one."""
    option = next((o for o in as_list(as_dict(fulfillment).get("store_options")) if isinstance(o, dict)), None)
    if not option:
        return None
    place = next((p for p in as_list(positions) if isinstance(p, dict)), None)
    in_store = _fulfillment_status(option, "in_store_only")
    aisle = None
    if place:
        block, number_ = clean(place.get("block")), place.get("aisle")
        aisle = {
            "label": f"{block or ''}{number_ if number_ is not None else ''}" or None,
            "block": block,
            "aisle": to_int(number_),
            "floor": clean(place.get("floor")),
        }
    return {
        "store_id": clean(option.get("location_id")),
        "name": clean(g(option, "store", "location_name")),
        "quantity": count(to_int(option.get("location_available_to_promise_quantity"))),
        "in_store_status": in_store,
        "pickup_status": _fulfillment_status(option, "order_pickup"),
        "pickup_date": iso_day(g(option, "order_pickup", "pickup_date")),
        "pickup_ready_in_minutes": to_int(g(option, "order_pickup", "guest_pick_sla")),
        "ship_to_store_status": _fulfillment_status(option, "ship_to_store"),
        "is_in_stock": None if in_store is None else in_store in ("in_stock", "limited_stock_see_store"),
        "aisle": aisle,
    }


def parse_summary(row, shipping_row=None, see_price_in_cart=False):
    """One product_summary_with_fulfillment_v1 row -> a batch row: title,
    price, shipping and (with a store) that store's stock. `shipping_row`
    is the same product's row of the call made without a store, which is
    where shipping comes from when the price comes from the online store."""
    row = as_dict(row)
    item = as_dict(row.get("item"))
    fulfillment = as_dict(row.get("fulfillment")) or as_dict(as_dict(shipping_row).get("fulfillment"))
    parent = as_dict(row.get("parent"))
    parent_item = as_dict(parent.get("item"))
    return {
        **_identity(row, item),
        "kind": kind_of(item),
        "item_type": clean(g(item, "product_classification", "item_type", "name")),
        "pricing": parse_pricing(row.get("price"), see_price_in_cart) if row.get("price") else None,
        "promotions": _promotions(row),
        "badges": _badges(row, item),
        "top_specs": _top_specs(row),
        "shipping": parse_shipping(fulfillment),
        "store": parse_store_stock(fulfillment, row.get("store_positions")),
        "seller_id": clean(g(_seller(item), "id")),
        "is_marketplace": _flag(g(item, "fulfillment", "is_marketplace")),
        "is_free_shipping": _flag(g(row, "free_shipping", "enabled")),
        "is_sold_out": _flag(fulfillment.get("sold_out")) if fulfillment else None,
        "is_out_of_stock_in_all_stores": (_flag(fulfillment.get("is_out_of_stock_in_all_store_locations"))
                                          if "is_out_of_stock_in_all_store_locations" in fulfillment else None),
        "is_limited_time_offer": _flag(item.get("is_limited_time_offer")),
        "parent": ({**_identity(parent, parent_item), "kind": kind_of(parent_item)} if parent.get("tcin") else None),
    }


# ---- products/availability -----------------------------------------------------------

def _address(node, with_county=False):
    """mailing_address -> the store's address. One store's own answer
    carries the county (with_county); the lists of stores never do."""
    address = as_dict(as_dict(node).get("mailing_address"))
    if not address:
        return None
    region = clean(address.get("region"))
    state = clean(address.get("state"))
    return {
        "line1": clean(address.get("address_line1")),
        "city": clean(address.get("city")),
        **({"county": clean(address.get("county"))} if with_county else {}),
        "state": state,
        "state_code": region if region and len(region) == 2 else _state_code(state),
        "postal_code": clean(address.get("postal_code")),
        "country_code": clean(address.get("country_code")) or "US",
    }


def _state_code(name):
    for code, state in refs.STATES.items():
        if state == name:
            return code
    return "DC" if name == "District of Columbia" else None


def parse_availability(node):
    """A fiats_v1 `fulfillment_fiats` node -> the product's stock in each
    of the stores nearest the ZIP code, nearest first."""
    node = as_dict(node)
    stores = []
    for place in as_list(node.get("locations")):
        if not isinstance(place, dict):
            continue
        store = as_dict(place.get("store"))
        store_id = clean(place.get("location_id")) or clean(store.get("store_id"))
        name = clean(store.get("location_name"))
        pickup = as_dict(place.get("order_pickup"))
        in_store = _fulfillment_status(place, "in_store_only")
        stores.append({
            "store_id": store_id,
            "name": name,
            "link": refs.store_link(store_id, name),
            "distance_miles": number(place.get("distance")),
            "phone": clean(store.get("main_voice_phone_number")),
            "address": _address(store),
            "quantity": count(to_int(place.get("location_available_to_promise_quantity"))),
            "is_in_stock": None if in_store is None else in_store in ("in_stock", "limited_stock_see_store"),
            "in_store_status": in_store,
            "pickup_status": _status(pickup.get("availability_status")),
            "pickup_date": iso_day(pickup.get("pickup_date")),
            "pickup_ready_in_minutes": to_int(pickup.get("guest_pick_sla")),
            "curbside_status": _fulfillment_status(place, "curbside"),
            "ship_to_store_status": _fulfillment_status(place, "ship_to_store"),
            "hours_today": _day(g(store, "rolling_operating_hours", "main_hours", "days", 0), with_event=False),
        })
    release = iso_day(node.get("street_date"))
    return {
        "tcin": clean(node.get("product_id")) or clean(g(node, "product", "tcin")),
        "dpci": clean(g(node, "product", "item", "dpci")),
        "kind": kind_of(g(node, "product", "item")),
        "release_date": release,
        "stores": stores,
    }


# ---- reviews / questions -------------------------------------------------------------

def parse_review_statistics(payload):
    """The statistics of a reviews answer (an unknown product has zeros)."""
    stats = as_dict(as_dict(payload).get("statistics"))
    block = as_dict(stats.get("rating"))
    total = count(block.get("count")) or 0
    distribution = as_dict(block.get("distribution"))
    return {
        "average": rating(block.get("average")) if total else None,
        "count": total,
        "review_count": count(stats.get("review_count")) or 0,
        "question_count": count(stats.get("question_count")) or 0,
        "distribution": {str(star): count(distribution.get(str(star))) or 0 for star in (5, 4, 3, 2, 1)},
        "positive_percent": number(block.get("positive_percentage")) if total else None,
        "recommended_percent": number(stats.get("recommended_percentage")) if total else None,
        "recommended_count": count(stats.get("recommended_count")) or 0,
        "not_recommended_count": count(stats.get("not_recommended_count")) or 0,
        "with_photos_count": count(stats.get("reviews_with_images_count")) or 0,
        "with_videos_count": count(stats.get("reviews_with_videos_count")) or 0,
        "incentivized_count": count(stats.get("incentivized_count")) or 0,
        "secondary_ratings": _secondary_ratings(block.get("secondary_averages")),
        "calculated_at": iso_utc(stats.get("calculated_at")),
    }


def parse_review_topics(payload):
    """What reviewers talk about, each with its sentiment; a name goes
    into the `topic` param."""
    payload = as_dict(payload)
    sentiments = {clean(g(e, "entity_id")): e for e in as_list(payload.get("entities_with_sentiment"))}
    names = text_list([clean(e) for e in as_list(payload.get("entities")) if isinstance(e, str)])
    names += [n for n in sentiments if n and n not in names]
    out = []
    for name in names:
        sentiment = clean(g(sentiments.get(name), "overall_sentiment"))
        out.append({"name": name, "sentiment": sentiment.lower() if sentiment else None,
                    "positive_percent": number(g(sentiments.get(name), "positive_percent"))})
    return out


def parse_review(review):
    review = as_dict(review)
    feedback = as_dict(review.get("feedback"))
    secondary = as_dict(review.get("SecondaryRatings"))
    order = [k for k in as_list(review.get("SecondaryRatingsOrder")) if k in secondary] or list(secondary)
    source = as_dict(review.get("SyndicationSource"))
    responses = []
    for response in as_list(review.get("ClientResponses")):
        if clean(g(response, "text")):
            responses.append({"name": clean(g(response, "name")), "text": clean(g(response, "text")),
                              "submitted_at": iso_utc(g(response, "submitted_at"))})
    videos = []
    for video in as_list(review.get("videos")):
        if clean(g(video, "url")):
            videos.append({"link": clean(g(video, "url")), "thumbnail": clean(g(video, "thumbnail")),
                           "captions_link": clean(g(video, "caption"))})
    return {
        "id": clean(review.get("id")),
        "tcin": clean(review.get("Tcin")),
        "rating": to_int(review.get("Rating")),
        "title": clean(review.get("title")),
        "text": clean(review.get("text")),
        "submitted_at": iso_utc(review.get("submitted_at")),
        "modified_at": iso_utc(review.get("modified_at")),
        "author": clean(g(review, "author", "nickname")),
        "is_verified_purchase": _flag(review.get("is_verified")),
        "is_recommended": review.get("is_recommended") if isinstance(review.get("is_recommended"), bool) else None,
        "is_incentivized": _flag(review.get("is_incentivized")),
        "is_syndicated": _flag(review.get("is_syndicated")),
        "source": clean(source.get("name")) or clean(review.get("SourceClient")),
        "source_logo": clean(source.get("logo")),
        "helpful_count": count(feedback.get("helpful")) or 0,
        "unhelpful_count": count(feedback.get("unhelpful")) or 0,
        "secondary_ratings": [{"name": clean(g(secondary[k], "Label")) or clean(k),
                               "value": number(g(secondary[k], "Value"))} for k in order],
        "topics": text_list([clean(g(e, "entity_id")) for e in as_list(review.get("Entities"))]),
        "badges": text_list([_snake(b) for b in as_list(review.get("BadgesOrder")) if isinstance(b, str)]),
        "photos": text_list([clean(p) for p in as_list(review.get("photos")) if isinstance(p, str)]),
        "videos": videos,
        "responses": responses,
    }


def parse_reviews(payload, page, size, max_pages=None):
    """A ratings_reviews_api answer -> statistics, topics, one page of
    reviews. The service counts every page of the matching reviews and
    serves the first `max_pages` of them per sort and filter: total_pages
    stops there (total_count stays the service's own count)."""
    payload = as_dict(payload)
    block = as_dict(payload.get("reviews"))
    total = count(block.get("total_results")) or 0
    pages = count(block.get("total_pages"))
    if pages is None:
        pages = -(-total // size) if total else 0
    if max_pages is not None:
        pages = min(pages, max_pages)
    return {
        "statistics": parse_review_statistics(payload),
        "topics": parse_review_topics(payload),
        "reviews": [parse_review(r) for r in as_list(block.get("results")) if isinstance(r, dict)],
        "pagination": {"page": page, "items_per_page": size, "total_pages": pages, "total_count": total},
    }


def _answer_author(node):
    """An answer's author and badges ("brand_representative"); the site
    sends no badges for the author of a question."""
    author = as_dict(as_dict(node).get("author"))
    return {
        "author": clean(author.get("nickname")),
        "author_badges": text_list([_snake(b) for b in as_list(author.get("badges")) if isinstance(b, str)]),
    }


def parse_question(question):
    question = as_dict(question)
    answers = []
    for answer in as_list(question.get("answers")):
        if not isinstance(answer, dict):
            continue
        answers.append({
            "id": clean(answer.get("id")),
            "text": clean(answer.get("text")),
            **_answer_author(answer),
            "submitted_at": iso_utc(answer.get("submitted_at")),
            "modified_at": iso_utc(answer.get("modified_at")),
            "helpful_count": count(g(answer, "feedback", "helpful")) or 0,
            "unhelpful_count": count(g(answer, "feedback", "unhelpful")) or 0,
            "is_syndicated": _flag(answer.get("is_syndicated")),
        })
    return {
        "id": clean(question.get("id")),
        "text": clean(question.get("text")),
        "author": clean(g(question, "author", "nickname")),
        "submitted_at": iso_utc(question.get("submitted_at")),
        "modified_at": iso_utc(question.get("modified_at")),
        "is_syndicated": _flag(question.get("is_syndicated")),
        "tcins": text_list([clean(t) for t in as_list(question.get("tcins"))]),
        "answers_count": len(answers),
        "answers": answers,
    }


def parse_questions(payload, page, size):
    payload = as_dict(payload)
    total = count(payload.get("total_results")) or 0
    pages = count(payload.get("total_pages"))
    if pages is None:
        pages = -(-total // size) if total else 0
    return {
        "questions": [parse_question(q) for q in as_list(payload.get("results")) if isinstance(q, dict)],
        "pagination": {"page": page, "items_per_page": size, "total_pages": pages, "total_count": total},
    }


# ---- suggestions ---------------------------------------------------------------------

def parse_suggestions(payload):
    """Search suggestions, best first. The first ones may carry filters
    the site offers for the term (a type, a brand, a category)."""
    out = []
    for row in as_list(as_dict(payload).get("suggestions")):
        term = clean(g(row, "label"))
        if not term:
            continue
        refinements = []
        for group in as_list(g(row, "sub_results")):
            for value in as_list(g(group, "values")):
                name = clean(g(value, "name"))
                if name:
                    refinements.append({
                        "kind": clean(g(group, "suggestion_type")),
                        "group": clean(g(group, "facet_type")),
                        "id": clean(g(value, "id")),
                        "name": name,
                    })
        out.append({"term": term, "link": refs.SITE + refs.search_path(term), "refinements": refinements})
    return out


# ---- categories ----------------------------------------------------------------------

_NO_RESULTS_CATEGORY = "No Results Found"       # the placeholder child of a category without subcategories


def _category(node):
    node = as_dict(node)
    category = clean(node.get("category_id"))
    parent = clean(node.get("parent_category_id"))
    return {
        "id": category,
        "name": clean(node.get("name")),
        "link": refs.absolute_link(node.get("canonical_url")) or refs.category_link(category),
        "parent_id": parent if parent and parent != "root" else None,
        "image": clean(node.get("image_url")),
    }


def parse_category(node):
    """A taxonomy `related_categories` node -> the category and its direct
    subcategories."""
    node = as_dict(node)
    children = [_category(c) for c in as_list(node.get("children"))
                if isinstance(c, dict) and clean(c.get("name")) != _NO_RESULTS_CATEGORY]
    children = [c for c in children if c["id"]]
    return {**_category(node.get("category")), "subcategories_count": len(children), "subcategories": children}


# ---- sellers -------------------------------------------------------------------------

def seller_module(payload):
    """The seller-profile module of a seller page's answer, or None."""
    for zone in as_list(g(payload, "layout", "zones")):
        for group in as_list(g(zone, "module_groups")):
            for module in as_list(g(group, "modules")):
                if g(module, "module_type") == "ListingPageSellerInfo" and isinstance(g(module, "module_data"), dict):
                    return module["module_data"]
    return None


def parse_seller(data, with_contact=True):
    """A seller's profile (the page's Details, Contact and Policies tabs).
    `with_contact` False leaves the email, phone and street address out."""
    data = as_dict(data)
    content = as_dict(data.get("content"))
    address = as_dict(data.get("primary_address"))
    seller_id = clean(data.get("partner_id"))
    name = clean(data.get("display_name"))
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "-"
    return {
        "id": seller_id,
        "name": name,
        "legal_name": clean(data.get("legal_business_name")),
        "link": f"{refs.SITE}/sp/{slug}/-/N-{seller_id}" if seller_id else None,
        "description": html_to_text(data.get("description")),
        "logo": clean(data.get("logo_image")),
        "banner": clean(data.get("header_image")),
        "joined_at": iso_utc(data.get("created_date")),
        "email": clean(data.get("guest_services_email")) if with_contact else None,
        "phone": clean(data.get("contact_phone_number")) if with_contact else None,
        "address": ({
            "line1": clean(address.get("address1")),
            "line2": clean(address.get("address2")),
            "city": clean(address.get("city")),
            "state_code": clean(address.get("state")),
            "postal_code": clean(address.get("postal_code")),
            "country_code": clean(address.get("country_code")),
        } if address and with_contact else None),
        "is_manufacturer": _flag(data.get("is_manufacturer_of_consumer_product")),
        "is_importer": _flag(data.get("is_importer_of_consumer_product")),
        "is_reseller": _flag(data.get("is_reseller_of_consumer_product")),
        "policies": {
            "contact": html_to_text(content.get("contact_policy")),
            "shipping": html_to_text(content.get("shipping_options")),
            "returns": html_to_text(content.get("return_policy")),
            "returns_note": clean(data.get("extra_return_info")),
            "privacy": html_to_text(data.get("privacy_policy")),
            "about_partners": html_to_text(content.get("partner_definition")),
        },
        "listing_id": clean(data.get("facet_id")),
    }


# ---- stores --------------------------------------------------------------------------

def _clock(value):
    """'07:00:00' -> '07:00'."""
    value = clean(value)
    return value[:5] if value and re.match(r"^\d{2}:\d{2}", value) else None


def _day(day, with_event=True):
    """One day of a store's hours. One store's own answer names the day's
    event ("Wk1 Christmas"); the lists of stores never do (with_event=False)."""
    day = as_dict(day)
    if not day:
        return None
    periods = [{"opens_at": _clock(g(h, "begin_time")), "closes_at": _clock(g(h, "end_time"))}
               for h in as_list(day.get("hours")) if isinstance(h, dict)]
    return {
        "date": iso_day(day.get("date")),
        "day": clean(day.get("day_name")),
        "is_open": day.get("is_open") if isinstance(day.get("is_open"), bool) else bool(periods),
        **({"event": clean(day.get("event_name"))} if with_event else {}),
        "periods": periods,
    }


def _days(node, with_event=True):
    return [d for d in (_day(day, with_event) for day in as_list(g(node, "days"))) if d]


def _store_identity(store):
    store_id = clean(store.get("store_id"))
    name = clean(store.get("location_name"))
    status = clean(store.get("status"))
    return {
        "id": store_id,
        "name": name,
        "link": refs.store_link(store_id, name),
        "status": status.lower() if status else None,
    }


def parse_store_row(store):
    """One store of a nearby-stores answer."""
    store = as_dict(store)
    return {
        **_store_identity(store),
        "distance_miles": number(store.get("distance")),
        "phone": clean(store.get("main_voice_phone_number")),
        "address": _address(store),
        "timezone": clean(g(store, "geographic_specifications", "iso_time_zone_code")),
        "hours": _days(g(store, "rolling_operating_hours", "main_hours"), with_event=False),
    }


def parse_stores(node):
    return [parse_store_row(s) for s in as_list(as_dict(node).get("stores")) if isinstance(s, dict)]


def parse_store(store):
    """A store_location_v1 `store` node -> the store in full."""
    store = as_dict(store)
    geo = as_dict(store.get("geographic_specifications"))
    building = as_dict(store.get("physical_specifications"))
    hours = as_dict(store.get("rolling_operating_hours"))
    services = []
    for capability in as_list(store.get("capabilities")):
        name = clean(g(capability, "capability_name")) or clean(g(capability, "capability_code"))
        if name:
            services.append({"name": name, "since": iso_day(g(capability, "effective_date"))})
    phones = []
    for contact in as_list(store.get("contact_information")):
        number_ = clean(g(contact, "telephone_number"))
        if number_:
            kind = clean(g(contact, "telephone_type"))
            phones.append({"service": clean(g(contact, "capability")), "type": kind.lower() if kind else None,
                           "number": number_})
    service_hours = []
    for block in as_list(hours.get("capability_hours")):
        name = clean(g(block, "capability_code"))
        if name:
            service_hours.append({"service": name, "hours": _days(block)})
    return {
        **_store_identity(store),
        "phone": clean(store.get("main_voice_phone_number")),
        "address": _address(store, with_county=True),
        "latitude": num(geo.get("latitude")),
        "longitude": num(geo.get("longitude")),
        "timezone": clean(geo.get("iso_time_zone_code")),
        "format": clean(building.get("format")),
        "building_area_sqft": to_int(building.get("total_building_area")),
        "floors": to_int(building.get("merchandise_level")),
        "services": services,
        "phones": phones,
        "hours": _days(hours.get("main_hours")),
        "service_hours": service_hours,
    }


def directory_list(html):
    """The list a store directory page shows, out of its flight data:
    {list_type "STATES" | "CITIES", section_title, items}. None for a page
    without one."""
    hits = flight.props_with(flight.rows(html), "list_type", "items")
    return hits[0] if hits else None


def parse_directory_states(listing):
    out = []
    for item in as_list(as_dict(listing).get("items")):
        name = clean(g(item, "state_name")) or clean(g(item, "name"))
        if name:
            out.append({"code": _state_code(name), "name": name, "link": refs.absolute_link(g(item, "href"))})
    return out


def parse_directory_stores(listing, state_code=None):
    """A state's page -> every store, by city: [{id, name, city,
    state_code, link}]. A city with one store links straight to it (the
    store carries the city's name); a city with several lists them."""
    out = []
    for item in as_list(as_dict(listing).get("items")):
        city = clean(g(item, "city_name")) or clean(g(item, "name"))
        stores = [s for s in as_list(g(item, "stores")) if isinstance(s, dict)]
        if not stores:
            stores = [{"store_id": None, "store_name": clean(g(item, "name")), "href": g(item, "href")}]
        for store in stores:
            href = clean(store.get("href"))
            store_id = clean(store.get("store_id"))
            if not store_id and href:
                match = re.search(r"/([0-9]+)/?$", href)
                store_id = match.group(1) if match else None
            if not store_id:
                continue
            out.append({"id": store_id, "name": clean(store.get("store_name")), "city": city,
                        "state_code": state_code, "link": refs.absolute_link(href)})
    return out
