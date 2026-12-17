# Reading prices on store websites

Checked in Chrome on 2026-12-06. Open pages in the user's browser (Claude in Chrome preferred, else
the desktop app's built-in browser), read them, and save with `gs.py prices add-many`.
Prefer the batch route first (`gs.py web snippet` + `web pick`, see SKILL.md); use these page-by-page
notes for sites the snippet can't read (`!nodata`) and for unclear items.
Look only: never add to cart, sign in, or change anything in the user's account. Some of these
sites already hold the user's cart; leave it alone.

| Chain | Search URL | Store-specific? | Notes |
| --- | --- | --- | --- |
| No Frills | `https://www.nofrills.ca/en/search?search-bar=<words>` | Yes | Header shows the selected store, e.g. "LUCIANO'S NOFRILLS TORONTO". A bot check page may flash first: wait 3 s. |
| Loblaws / Superstore | same pattern on loblaws.ca / realcanadiansuperstore.ca | Yes | Same site platform as No Frills. |
| Walmart | `https://www.walmart.ca/en/search?q=<words>` | Mostly national | Price text appears as `current price $7.96` and `$1.99/100g`. |
| Metro | `https://www.metro.ca/en/online-grocery/search?filter=<words>` | Regional | Sale shows `Regular price $11.59 ea.` then the sale price. |
| Food Basics | `https://www.foodbasics.ca/search?filter=<words>` | Regional | Same layout as Metro. |
| FreshCo | none | | No online prices: use flyers and receipts. |
| Costco | costco.ca | | Online prices differ from the warehouse: use receipts. |

## How to read a results page

1. Wait about 3 s after loading, then read the text (`get_page_text`). If it comes back empty
   (No Frills), run this in the page to list the first tiles:

   ```js
   [...document.querySelectorAll('h3')].slice(0, 30).map(h => { let x = h;
     for (let i = 0; i < 10 && x.parentElement; i++) { x = x.parentElement;
       if (/\$\d+\.\d\d(?!\/)/.test(x.innerText.replace(/\$[\d.]+\/100g/g, ''))) break; }
     return x.innerText.replace(/\n+/g, ' | ').slice(0, 200); }).join('\n')
   ```
2. On No Frills, check the store in the header. If it isn't the user's store, tell them once and
   ask them to pick it (Store locator > Select location); don't switch it silently.
3. From the tiles, pick:
   - the **same** product the user buys (same brand and size) if it's there;
   - otherwise up to 2 **similar** ones the user would accept (same group, brand rule allows it),
     preferring the cheapest per 100 g / L.
   Skip sponsored tiles that don't match, and different foods (peanut butter is not butter).
4. Record sale price and regular price when both show ("sale: $4.99, formerly: $6.00";
   "Regular price $7.99 ea. $4.99 ea."). Note the package size.
5. Weighed produce and meat: record the per-kg price with `"per_kg": true`
   (convert $/lb x 2.2046).

## JSON for `gs.py prices add-many`

```json
[{"item": "old cheddar", "banner": "nofrills", "name": "Armstrong Old Cheddar Cheese 400 g",
  "price": 4.99, "regular_price": 6.00, "size_value": 400, "size_unit": "g", "match": "same",
  "url": "https://www.nofrills.ca/en/search?search-bar=armstrong%20old%20cheddar"}]
```
