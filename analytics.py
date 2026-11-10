"""Pure pandas logic: dedup to one row per hotel, hotel price comparison, Excel export.
No Streamlit here, so everything can be tested directly."""
import io

import pandas as pd

UNIQUE_SHEET = "Unique_Hotels_Lowest_Price"
UNIQUE_COLUMNS = [
    "tourists", "hotel_name", "hotel_id", "stars", "location", "lowest_price", "currency",
    "room_en", "room", "room_operator", "meal", "accommodation", "depart_date", "return_date",
    "nights", "operator_name", "offers", "valid_offers", "highest_price", "price_status",
    "hotel_url", "hotel_key",
]


def hotel_key(df):
    """hotel_id when present; otherwise name + stars + resort, so two different
    hotels with the same name are never merged."""
    def col(c):
        return df[c].astype(str) if c in df else pd.Series("", index=df.index)
    fallback = "name:" + col("hotel_name") + "|" + col("stars") + "|" + col("resort_id")
    if "hotel_id" not in df:
        return fallback
    ids = pd.to_numeric(df["hotel_id"], errors="coerce")
    return ("id:" + ids.astype("Int64").astype(str)).where(ids.notna(), fallback)


def valid_price(s):
    """Numeric and > 0, otherwise NaN."""
    p = pd.to_numeric(s, errors="coerce")
    return p.where(p > 0)


def unique_hotels(df):
    """One row per hotel (per tourists group when present): the offer with the
    lowest valid price. Hotels with no valid price are kept with an empty price
    and price_status = 'no valid price'. The input is not modified."""
    if df.empty:
        return pd.DataFrame(columns=[c for c in UNIQUE_COLUMNS if c != "tourists"])
    d = df.copy()
    d["hotel_key"] = hotel_key(d)
    d["lowest_price"] = valid_price(d["price"]) if "price" in d else float("nan")
    keys = (["tourists"] if "tourists" in d else []) + ["hotel_key"]
    g = d.groupby(keys, sort=False)
    stats = pd.DataFrame({
        "offers": g.size(),
        "valid_offers": g["lowest_price"].count(),
        "highest_price": g["lowest_price"].max(),
        "currencies": g["currency"].nunique() if "currency" in d else 1,
    })
    best = (d.sort_values("lowest_price", na_position="last", kind="stable")
             .drop_duplicates(keys).set_index(keys))
    best = best.drop(columns=[c for c in stats if c in best]).join(stats)
    best["price_status"] = "ok"
    best.loc[best["valid_offers"] == 0, "price_status"] = "no valid price"
    best.loc[best["currencies"] > 1, "price_status"] = "mixed currencies"
    out = best.reset_index().sort_values(keys[:-1] + ["lowest_price"], na_position="last")
    return out[[c for c in UNIQUE_COLUMNS if c in out]].reset_index(drop=True)


def compare_hotels(unique, base_key, other_keys):
    """Compare hotels (rows of unique_hotels) against a base hotel A:
        difference = price B - price A
        pct        = (price B - price A) / price A * 100
    Returns (table, warnings). A difference is only computed when both prices are
    valid and in the same currency; otherwise it stays empty with a note."""
    keys = [base_key] + [k for k in other_keys if k != base_key]
    rows = unique.set_index("hotel_key").loc[keys].reset_index()
    base = rows.iloc[0]
    a = base["lowest_price"]
    warnings = []
    for col, what in [("currency", "currencies"), ("tourists", "tourists"),
                      ("nights", "number of nights"), ("accommodation", "accommodation"),
                      ("meal", "meal plans"), ("depart_date", "departure dates")]:
        if col in rows and rows[col].astype(str).nunique() > 1:
            warnings.append(f"Hotels have different {what}: "
                            + ", ".join(map(str, rows[col].astype(str).unique())))

    diffs, pcts, notes = [], [], []
    for i, r in rows.iterrows():
        b = r["lowest_price"]
        if i == 0:
            note = "base (hotel A)" if pd.notna(a) else "base has no valid price"
            diffs.append(0.0 if pd.notna(a) else None); pcts.append(0.0 if pd.notna(a) else None)
        elif pd.isna(a) or pd.isna(b):
            note = "no valid price - not compared"
            diffs.append(None); pcts.append(None)
        elif r.get("currency") != base.get("currency"):
            note = "different currency - not compared"
            diffs.append(None); pcts.append(None)
        else:
            d = b - a
            p = d / a * 100
            note = ("same price" if d == 0 else
                    f"{abs(p):.1f}% {'cheaper' if d < 0 else 'more expensive'} than hotel A")
            diffs.append(d); pcts.append(p)
        notes.append(note)
    rows["price_difference"] = pd.to_numeric(pd.Series(diffs, dtype="object"), errors="coerce")
    rows["pct_difference"] = pd.to_numeric(pd.Series(pcts, dtype="object"), errors="coerce")
    rows["verdict"] = notes
    cols = ["hotel_name", "stars", "location", "lowest_price", "currency", "room_en", "meal",
            "nights", "depart_date", "tourists", "price_difference", "pct_difference", "verdict"]
    return rows[[c for c in cols if c in rows]], warnings


def price_spread(unique):
    """Hotels with a valid price, cheapest first, with % above the cheapest.
    Only the most common currency is kept so prices stay comparable."""
    ok = unique[unique["lowest_price"].notna()].copy()
    if ok.empty:
        return ok
    if "currency" in ok:
        ok = ok[ok["currency"] == ok["currency"].mode().iloc[0]]
    ok = ok.sort_values("lowest_price")
    cheapest = ok["lowest_price"].iloc[0]
    ok["above_cheapest"] = ok["lowest_price"] - cheapest
    ok["pct_above_cheapest"] = ok["above_cheapest"] / cheapest * 100
    return ok.reset_index(drop=True)


def to_excel(sheets):
    """{sheet name: DataFrame} -> .xlsx bytes. Sheet names are cut to Excel's 31 chars."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        for name, df in sheets.items():
            df.to_excel(xl, sheet_name=name[:31], index=False)
            ws = xl.sheets[name[:31]]
            ws.freeze_panes = "A2"
            for i, col in enumerate(df.columns, 1):
                width = max([len(str(col))] + [len(str(v)) for v in df[col].head(200)])
                ws.column_dimensions[ws.cell(1, i).column_letter].width = min(width + 2, 60)
    return buf.getvalue()
