"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from target import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # One product in full (Apple AirPods Pro 3): price, sale price, UPC, specs,
    # images, variants, rating, shipping and return policy.
    save("products_details.json", run(schemas.ProductsDetailsSchema, api.products_details, product='85978609'))

    # The search suggestions Target shows as you type "nint".
    save("products_suggestions.json", run(schemas.ProductsSuggestionsSchema, api.products_suggestions, query='nint'))

    # The first page of a LEGO search: 24 products with price, rating, badges, plus the filters.
    save("products_search.json", run(schemas.ProductsSearchSchema, api.products_search, query='lego'))
