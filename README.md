# 🚀 Target Scraper

Target Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Target data for free.

## ✨ What Can I Get?

- 🛒 **Full details of 1M+ products** — price & sale price, UPC & DPCI, specs, highlights, images, videos, variants, ratings, shipping & return policy
- 🏬 **Live stock in any of 2,000+ Target stores** — units on the shelf (up to 10), aisle, pickup time, store hours, phone, address & services
- 🏷️ **800K+ deals & clearance** — sale price, regular price, savings, promotions, Circle offers and "Ends Saturday" sale notes
- ⭐ **Up to 2,550 reviews per product** — rating, text, photos, videos, verified purchases and brand replies, plus every question with its answers

## 🛒 Example: A Full Target Product

```json
{
  "tcin": "85978609",
  "title": "Apple AirPods Pro 3 Wireless Earbuds with Active Noise Cancellation",
  "link": "https://www.target.com/p/ap2022-true-wireless-bluetooth-headphones/-/A-85978609",
  "dpci": "057-10-8384",
  "upc": "195950543698",
  "brand": { "id": "5y3ej", "name": "Apple", "link": "https://www.target.com/b/apple/-/N-5y3ej" },
  "item_type": "Headphones",
  "image": "https://target.scene7.com/is/image/Target/GUEST_d1b8c229-751b-430b-a0fb-521d7777a784",
  "pricing": { "price": 199.99, "regular_price": 249.99, "currency": "USD", "price_type": "sale", "savings_amount": 50, "savings_percent": 20, "sale_note": "Ends Saturday" },
  "highlights": ["WORLD’S BEST IN-EAR ACTIVE NOISE CANCELLATION—Reduces up to 2x more unwanted noise than AirPods Pro…"],
  "specifications": [{ "name": "Weight", "value": "1.55 Ounces" }, { "name": "Product Model", "value": "Apple AirPods Pro 3" }],
  "badges": ["Bestseller", "Rarely returned"],
  "top_specs": ["Noise canceling", "True wireless", "USB-C"],
  "release_date": "2025-09-19",
  "purchase_limit": 2,
  "package": { "width": 3.18, "height": 1.77, "depth": 3.66, "dimension_unit": "inch", "weight": 0.3748, "weight_unit": "pound" },
  "returns": { "method": "Store Only", "days": 14, "days_for_circle_card_holders": 44 },
  "financing": [{ "provider": "Affirm", "message": "4 interest-free payments or as low as $19/mo", "minimum_amount": 50 }],
  "rating": { "average": 3.93, "count": 2689, "review_count": 979, "question_count": 182, "recommended_percent": 68 },
  "shipping": { "status": "in_stock", "is_available": true, "services": [{ "method": "standard", "earliest_delivery_date": "2026-12-07", "latest_delivery_date": "2026-12-09" }] },
  "protection_plan": { "tcin": "85689116", "title": "2 Year Premium Headphones Protection Plan ($.01-$499.99) - Allstate", "price": 29 },
  "category": { "id": "8ijm1", "name": "Wireless Earbuds" }
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Target Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/target-scraper
cd target-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Target answers your own connection, so no proxy is needed.

Running thousands of calls from one IP? Target's bot protection can refuse that IP for a while. Set `TARGET_PROXY=http://user:pass@host:port` and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?product=85978609"
```

```json
{
  "tcin": "85978609",
  "title": "Apple AirPods Pro 3 Wireless Earbuds with Active Noise Cancellation",
  "link": "https://www.target.com/p/ap2022-true-wireless-bluetooth-headphones/-/A-85978609",
  "dpci": "057-10-8384",
  "upc": "195950543698",
  "brand": { "id": "5y3ej", "name": "Apple", "link": "https://www.target.com/b/apple/-/N-5y3ej" },
  "item_type": "Headphones",
  "image": "https://target.scene7.com/is/image/Target/GUEST_d1b8c229-751b-430b-a0fb-521d7777a784",
  "pricing": { "price": 199.99, "regular_price": 249.99, "currency": "USD", "price_type": "sale", "savings_amount": 50, "savings_percent": 20, "sale_note": "Ends Saturday" },
  "specifications": [{ "name": "Weight", "value": "1.55 Ounces" }],
  "badges": ["Bestseller", "Rarely returned"],
  "top_specs": ["Noise canceling", "True wireless", "USB-C"],
  "release_date": "2025-09-19",
  "purchase_limit": 2,
  "returns": { "method": "Store Only", "days": 14, "days_for_circle_card_holders": 44 },
  "rating": { "average": 3.93, "count": 2689, "review_count": 979, "question_count": 182 },
  "shipping": { "status": "in_stock", "is_available": true, "services": [{ "method": "standard", "earliest_delivery_date": "2026-12-07", "latest_delivery_date": "2026-12-09" }] }
}
```

All 17 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

17 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | One product in full: price, UPC, specs, variants, shipping and returns |
| Search Suggestions | `/products/suggestions` | The search suggestions Target shows as you type |
| Search Products | `/products/search` | Products for any keyword, with 7 sorts, filters and a price range |
| Category Products / Brand Products | `/categories/products`, `/brands/products` | Every product of a category or a brand, filtered your way |
| Deals | `/deals/list` | Target's Top Deals and Clearance with savings and promotions |
| Product Reviews / Questions | `/products/reviews`, `/products/questions` | Reviews with photos and brand replies, questions with every answer |
| Store Stock | `/products/availability` | Units, pickup time and hours at the 20 stores nearest a ZIP |
| Bulk Products | `/products/bulk` | Up to 30 products with price, delivery dates and store stock |
| Barcode Lookup | `/products/lookup` | The product behind any UPC barcode or DPCI, in full |
| Seller Details / Products | `/sellers/details`, `/sellers/products` | A Target Plus seller's profile, contacts and every product |
| Categories | `/categories/list` | Target's departments and every category's subcategories |
| Search Stores / Store Details | `/stores/search`, `/stores/details` | Stores near any place, and one store in full |
| Store Directory | `/stores/list` | Every Target store, state by state |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/target-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=target-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/target-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=target-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://target-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/details",
    params={"product": "85978609"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Target Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/target-scraper-github-whatsapp)

[![Ask Us by Email about Target Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Target%20Scraper%20API&body=I%20need%20help%20using%20the%20Target%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/target-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/target-scraper)
