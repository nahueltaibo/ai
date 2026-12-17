# Receipt formats

## No Frills / Loblaw banners (Loblaws, Superstore, Zehrs, Fortinos, Independent)
- Department headers: `21-GROCERY`, `22-DAIRY`, `23-FROZEN`, `24-BULK FOOD`, `27-PRODUCE`,
  `31-MEATS`, `32-SEAFOOD`, `34-BAKERY COMMERCIAL`, `35-DELI`, `39-PERSONAL CARE`.
- Item: 11-digit UPC (no check digit), short name, tax flag, price. `MRJ` = no HST, `HMRJ` = HST.
- Multi-buy: `(2)06038314162 NN SCO POTATO CR HMRJ` then `2 @ $2.00   4.00`.
- Weighed: 4-digit PLU, name, then `0.570 kg @ $1.52/kg   0.87`.
- Counter items: 7-digit codes like `2150960 FR MEAT COUNTER Q 6.53`, no weight shown.
- `Member Pricing -0.25` under an item is a PC Optimum member discount.
- `In-Store Offers 2000 Pts` = points earned on the item above (1,000 pts = $1).
- Date line `DateTime: 26/12/05 17:36:04` is YY/MM/DD.
- Common prefixes: `PC` President's Choice, `NN` No Name, `FM` Farmer's Market, `LIFE` Life Brand.
- Seen abbreviations: ARMS = Armstrong, LASL = La Salteña, HGLR = High Liner, SNSD = Sensodyne,
  MSTRO = Maestro, TGTBU = Too Good To Be Untrue, TOST = Tostitos, STRD = Starburst,
  TOV GH = tomatoes on the vine (greenhouse), PTO YLW FLESH = yellow flesh potatoes.

## Others (fill in as receipts arrive)
- Food Basics / Metro: item lines usually show full-ish names and a `/kg` line for produce.
- Walmart: `ST#` store number on top; item lines carry a 12-digit UPC and a tax letter.
- Costco: item number (not UPC) + short name; instant savings appear as a separate negative line
  with the item number followed by `/`.
