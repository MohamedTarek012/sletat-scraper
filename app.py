import datetime as dt
import altair as alt
import pandas as pd
import requests
import streamlit as st
from analytics import UNIQUE_SHEET, compare_hotels, price_spread, to_excel, unique_hotels
from column_order import column_order
from sletat_scraper import BASE, HEADERS, KEEP_COLUMNS, scrape, to_dataframe
from translator import add_english_columns

st.set_page_config(page_title="Competitors PKG’S Analysis", layout="wide")
st.title("Competitors PKG’S Analysis")


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch(method, params):
    r = requests.get(f"{BASE}/{method}", params=dict(params), headers=HEADERS, timeout=30)
    r.raise_for_status()
    result = next(v for k, v in r.json().items() if k.endswith("Result"))
    return {str(x["Name"]): x["Id"] for x in result["Data"]}


def lookup(method, **params):
    """Returns {name: id}. Empty dict if the endpoint doesn't answer."""
    try:
        return _fetch(method, tuple(sorted(params.items())))
    except Exception:
        return {}


def tourists_label(s):
    label = f"{s['adults']} adult{'s' if s['adults'] > 1 else ''}"
    if s["kids"]:
        label += " + children " + ", ".join(map(str, s["kids_ages"]))
    return label


FILTER_PREFIX = "flt_"
NO_FILTER = {"hotel_url", "offer_id", "price_raw", "col_47", "col_29", "col_34"}
ALWAYS_FILTER = {"stars", "meal", "operator_name"}  # shown even when all rows share one value


def reset_filters():
    for k in [k for k in st.session_state if str(k).startswith(FILTER_PREFIX)]:
        del st.session_state[k]


def filter_widgets(data, columns):
    """One filter per relevant column: a multiselect for categories, a range slider
    for numeric columns with many values. Returns {column: ("in", values) | ("range", lo, hi)}.
    Only builds widgets; the data itself is never changed here."""
    active = {}
    usable = []
    for c in columns:
        if c in NO_FILTER or c not in data:
            continue
        values = data[c].dropna()
        n = values.nunique()
        if (1 < n <= 500 or (pd.api.types.is_numeric_dtype(values) and n > 1)
                or (c in ALWAYS_FILTER and n)):
            usable.append(c)
    grid = st.columns(3)
    for i, c in enumerate(usable):
        key = FILTER_PREFIX + c
        values = data[c].dropna()
        with grid[i % 3]:
            if pd.api.types.is_numeric_dtype(values) and values.nunique() > 15:
                num = int if (values % 1 == 0).all() else float
                lo, hi = num(values.min()), num(values.max())
                if key in st.session_state:  # keep a stale range inside the data
                    a, b = st.session_state[key]
                    st.session_state[key] = (min(max(a, lo), hi), max(min(b, hi), lo))
                    a, b = st.slider(c, lo, hi, key=key)
                else:
                    a, b = st.slider(c, lo, hi, (lo, hi), key=key)
                if (a, b) != (lo, hi):
                    active[c] = ("range", a, b)
            else:
                options = sorted(values.unique().tolist(), key=str)
                if key in st.session_state:  # drop values that are not in this data
                    st.session_state[key] = [v for v in st.session_state[key] if v in options]
                picked = st.multiselect(c, options, key=key, placeholder="All")
                if picked:
                    active[c] = ("in", picked)
    return active


def apply_filters(df, active):
    mask = pd.Series(True, index=df.index)
    for c, rule in active.items():
        if c not in df:
            continue
        mask &= df[c].isin(rule[1]) if rule[0] == "in" else df[c].between(rule[1], rule[2])
    return df[mask]


def hotel_label(row):
    return f"{row['hotel_name']} ({row['stars']}) - {row['hotel_key'].removeprefix('id:')}"


def pick_one(label, options, default_id):
    if options:
        names = list(options)
        idx = next((i for i, n in enumerate(names) if options[n] == default_id), 0)
        return options[st.selectbox(label, names, index=idx)]
    return int(st.text_input(f"{label} (ID)", str(default_id)))


def pick_many(label, options, default_ids=()):
    if options:
        defaults = [n for n, i in options.items() if i in default_ids]
        return [options[n] for n in st.multiselect(label, list(options), default=defaults)]
    txt = st.text_input(f"{label} (IDs, comma separated)", ",".join(map(str, default_ids)))
    return [int(x) for x in txt.split(",") if x.strip()]


with st.sidebar:
    st.header("Search")
    city_from = pick_one("From", lookup("GetDepartCities"), 832)
    country = pick_one("Country", lookup("GetCountries", townFromId=city_from), 40)
    resorts = pick_many("Resorts (empty = all)", lookup("GetCities", countryId=country))
    hotels = pick_many(
        "Hotels (empty = all)",
        lookup("GetHotels", countryId=country, towns=",".join(map(str, resorts)),
               stars="", filter="", all=-1),
    )
    operators = pick_many(
        "Operators (empty = all)",
        lookup("GetTourOperators", townFromId=city_from, countryId=country),
    )

    today = dt.date.today()
    date_from = st.date_input("Depart from", today + dt.timedelta(days=10))
    date_to = st.date_input("Depart to", today + dt.timedelta(days=18))
    c1, c2 = st.columns(2)
    nights_min = c1.number_input("Nights min", 1, 30, 7)
    nights_max = c2.number_input("Nights max", 1, 30, 7)
    # tourists picker, like sletat.ru: adults counter + tap an age to add a child
    st.session_state.setdefault("adults", 2)
    kids_ages = st.session_state.setdefault("kids_ages", [])
    adults = st.session_state["adults"]
    label = f"{adults} adult{'s' if adults > 1 else ''}"
    if kids_ages:
        label += f", {len(kids_ages)} child{'ren' if len(kids_ages) > 1 else ''}"
    with st.popover(f"Tourists: {label}", width="stretch"):
        st.number_input("Adults", 1, 6, key="adults")
        for i, age in enumerate(kids_ages):
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
            c1.write(f"Child {i + 1}: {age} {'year' if age == 1 else 'years'}")
            c2.button("✕", key=f"del_kid_{i}", on_click=kids_ages.pop, args=(i,))
        if len(kids_ages) < 3:
            st.markdown("**Add child** — choose age")
            grid = st.columns(2)
            for age in range(18):
                grid[age % 2].button(
                    f"{age} {'year' if age == 1 else 'years'}", key=f"add_kid_{age}",
                    on_click=kids_ages.append, args=(age,), width="stretch",
                )
    kids = len(kids_ages)
    currency = st.selectbox("Currency", ["USD", "EUR", "RUB"])
    mode = st.radio("Rows", ["One per hotel", "All tours"])
    compare = st.checkbox(
        "Compare without / with children", disabled=not kids_ages,
        help="Runs the search twice: adults only, and adults with the children above.",
    )
    go = st.button("Search", type="primary", width="stretch")

if go:
    search = {
        "country_id": country, "city_from_id": city_from,
        "resorts": resorts, "hotels": hotels, "operators": operators,
        "nights_min": int(nights_min), "nights_max": int(nights_max),
        "date_from": date_from.strftime("%d/%m/%Y"),
        "date_to": date_to.strftime("%d/%m/%Y"),
        "adults": int(adults), "kids": int(kids), "kids_ages": [int(x) for x in kids_ages], "currency": currency,
        "group_by": "hotelsPopularity" if mode == "One per hotel" else "",
    }
    searches = {"With children" if kids else "Results": search}
    if compare and kids:
        searches = {"Without children": {**search, "kids": 0, "kids_ages": []},
                    "With children": search}
    results, untranslated = {}, 0
    try:
        for name, s in searches.items():
            with st.spinner(f"Loading tours: {name.lower()}..."):
                df = to_dataframe(scrape(s), s)
            with st.spinner("Translating room names..."):
                df, failed = add_english_columns(df)
            untranslated += failed
            if not df.empty:
                df.insert(0, "tourists", tourists_label(s))
            results[name] = df
        st.session_state["results"] = results
        reset_filters()  # old filter values may not exist in the new data
        if untranslated:
            st.toast(f"{untranslated} names could not be translated and are shown in Russian.",
                     icon=":material/translate:")
    except Exception as e:
        st.error(f"Request failed: {e}")

results = st.session_state.get("results")
if results is None:
    st.info("Choose your filters on the left and press Search.")
elif all(df.empty for df in results.values()):
    st.warning("No results for these filters.")
else:
    full = {n: df for n, df in results.items() if not df.empty}
    first = next(iter(full.values()))
    dates = f"{first['depart_from'].iloc[0]}_{first['depart_to'].iloc[0]}"
    all_cols = list(dict.fromkeys(c for df in full.values() for c in df.columns))
    defaults = (["tourists"] if len(results) > 1 else []) + KEEP_COLUMNS
    # the chosen columns (and their order) live in session state, so a custom order
    # survives reruns and new searches; columns missing from new data are dropped
    picked_cols = st.session_state.get("columns")
    if picked_cols is None or (picked_cols and not any(c in all_cols for c in picked_cols)):
        picked_cols = [c for c in defaults if c in all_cols]
    st.session_state["columns"] = [c for c in picked_cols if c in all_cols]
    cols = st.multiselect("Columns (empty = all)", all_cols, key="columns")
    column_order("columns")
    # ---- filters: built from the loaded data, applied to a view; the data stays intact ----
    total = sum(len(df) for df in full.values())
    with st.expander("Filters", icon=":material/filter_list:", expanded=True):
        active = filter_widgets(pd.concat(full.values(), ignore_index=True),
                                cols or [c for c in defaults if c in all_cols])
        info_col, reset_col = st.columns([3, 1], vertical_alignment="center")
        reset_col.button("Reset all filters", icon=":material/filter_alt_off:", on_click=reset_filters,
                         disabled=not active, width="stretch")
    filtered = {n: apply_filters(df, active) for n, df in full.items()}
    shown = sum(len(df) for df in filtered.values())
    info_col.caption(f"Showing {shown} of {total} rows"
                     + (f" - {len(active)} filter{'s' if len(active) > 1 else ''} active" if active
                        else ". Pick values above to filter; clear one with its ✕."))

    views = {n: df[[c for c in cols if c in df.columns]] if cols else df
             for n, df in filtered.items()}
    if len(views) > 1:
        views["Together"] = pd.concat(views.values(), ignore_index=True)

    uniques = {n: unique_hotels(df) for n, df in filtered.items()}
    unique_all = pd.concat(uniques.values(), ignore_index=True)
    # same custom order for the unique-hotels sheet: chosen columns first (price -> lowest_price)
    first_cols = [{"price": "lowest_price"}.get(c, c) for c in cols]
    unique_all = unique_all[[c for c in first_cols if c in unique_all]
                            + [c for c in unique_all if c not in first_cols]]

    prices = None
    if len(full) > 1:
        # cheapest price per hotel + room + meal in each data set, side by side;
        # only rooms found in both data sets are compared
        keys = ["hotel_name", "room_en", "meal"]
        prices = pd.concat(
            [df.groupby(keys)["price"].min().rename(f"price {n.lower()}")
             for n, df in filtered.items()], axis=1, join="inner",
        )
        prices["difference"] = prices.iloc[:, -1] - prices.iloc[:, 0]

    def build_excel():  # runs only when the Excel button is clicked
        sheets = dict(views)
        if prices is not None and not prices.empty:
            sheets["Price_Comparison"] = prices.reset_index()
        sheets[UNIQUE_SHEET] = unique_all.drop(columns="hotel_key")
        return to_excel(sheets)

    # download buttons at the top: each data set alone, all together, or everything in Excel
    dl_cols = st.columns(len(views) + 1)
    for col, (name, view) in zip(dl_cols, views.items()):
        col.download_button(
            f"Download {name.lower()} ({len(view)} rows)",
            view.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"Competitors_PKGS_Analysis_{name.replace(' ', '_')}_{dates}.csv",
            mime="text/csv", width="stretch",
        )
    dl_cols[-1].download_button(
        "Download Excel (all sheets)", build_excel, icon=":material/table_view:",
        file_name=f"Competitors_PKGS_Analysis_{dates}.xlsx", type="primary",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch",
    )

    for name, df in results.items():
        if df.empty:
            st.warning(f"No results: {name.lower()}.")
    extra = ["Unique hotels", "Price analytics", "Compare hotels"]
    tabs = st.tabs(list(views) + (["Price comparison"] if prices is not None else []) + extra)
    for tab, view in zip(tabs, views.values()):
        tab.dataframe(view, width="stretch", hide_index=True, alt="Tours matching the filters")
    if prices is not None:
        with tabs[len(views)]:
            if prices.empty:
                st.info("No room appears in both data sets. "
                        "Try Rows = All tours to get every room of each hotel.")
            else:
                st.caption(f"{len(prices)} rooms found in both data sets")
                st.dataframe(prices.reset_index(), width="stretch", hide_index=True)
    tab_unique, tab_charts, tab_compare = tabs[-3:]
    money = st.column_config.NumberColumn(format="%,.0f")
    pct = st.column_config.NumberColumn(format="%+.1f%%")

    def pick_set(key):
        """Analytics compare hotels inside one data set, so occupancy is the same."""
        names = list(uniques)
        if len(names) == 1:
            return names[0]
        return st.segmented_control("Data set", names, default=names[0], key=key) or names[0]

    with tab_unique:
        st.caption(f"{len(unique_all)} unique hotels - the offer with the lowest valid price for each "
                   "hotel (by hotel ID). Same as the Excel sheet " + UNIQUE_SHEET + ".")
        st.dataframe(
            unique_all, width="stretch", hide_index=True, alt="One row per hotel with its lowest price",
            column_config={"lowest_price": money, "highest_price": money, "hotel_key": None,
                           "hotel_url": st.column_config.LinkColumn("hotel_url")},
        )

    with tab_charts:
        spread = price_spread(uniques[pick_set("charts_set")])
        if spread.empty:
            st.info("No hotel with a valid price in this data set.")
        else:
            cur = spread["currency"].iloc[0] if "currency" in spread else ""
            low, high = spread.iloc[0], spread.iloc[-1]
            with st.container(horizontal=True):
                st.metric(f"Cheapest: {low['hotel_name']}", f"{low['lowest_price']:,.0f} {cur}",
                          border=True)
                st.metric(f"Most expensive: {high['hotel_name']}", f"{high['lowest_price']:,.0f} {cur}",
                          delta=f"{high['pct_above_cheapest']:+.1f}% vs cheapest", delta_color="inverse",
                          border=True)
                st.metric("Median lowest price", f"{spread['lowest_price'].median():,.0f} {cur}",
                          border=True)
            spread["hotel"] = spread.apply(hotel_label, axis=1)
            spread["label"] = spread["pct_above_cheapest"].map(
                lambda p: "cheapest" if p == 0 else f"+{p:.1f}%")
            base = alt.Chart(spread).encode(
                y=alt.Y("hotel:N", sort=alt.SortField("lowest_price"), title=None),
                x=alt.X("lowest_price:Q", title=f"Lowest price ({cur})"),
                tooltip=[alt.Tooltip("hotel_name", title="Hotel"), "stars", "location",
                         alt.Tooltip("room_en", title="Room"),
                         alt.Tooltip("lowest_price", title="Lowest price", format=",.0f"),
                         alt.Tooltip("above_cheapest", title="Above cheapest", format=",.0f"),
                         alt.Tooltip("pct_above_cheapest", title="% above cheapest", format="+.1f")],
            )
            chart = (base.mark_bar(cornerRadiusEnd=3).encode(color=alt.Color("stars:N", title="Stars"))
                     + base.mark_text(align="left", dx=4).encode(text="label"))
            st.altair_chart(chart.properties(height=max(160, 28 * len(spread))), width="stretch",
                            alt="Lowest price per hotel with percentage above the cheapest hotel")
            st.dataframe(
                spread[["hotel_name", "stars", "location", "room_en", "lowest_price", "currency",
                        "above_cheapest", "pct_above_cheapest"]],
                width="stretch", hide_index=True, alt="Hotels ranked by lowest price",
                column_config={"lowest_price": money, "above_cheapest": money, "pct_above_cheapest": pct},
            )

    with tab_compare:
        unique = uniques[pick_set("compare_set")]
        labels = {hotel_label(r): r["hotel_key"] for r in unique.to_dict("records")}
        if "compare_hotels" in st.session_state:  # drop hotels not in this data set
            st.session_state["compare_hotels"] = [
                h for h in st.session_state["compare_hotels"] if h in labels]
        picked = st.multiselect("Hotels to compare (two or more)", list(labels), key="compare_hotels",
                                placeholder="Choose hotels")
        if len(picked) < 2:
            st.info("Pick at least two hotels to compare them.")
        else:
            if st.session_state.get("compare_base") not in picked:
                st.session_state.pop("compare_base", None)
            base_label = st.selectbox("Hotel A (the base for the difference)", picked,
                                      key="compare_base")
            table, warnings = compare_hotels(unique, labels[base_label], [labels[p] for p in picked])
            for w in warnings:
                st.warning(w, icon=":material/warning:")
            st.caption("Percentage difference = (price of hotel B - price of hotel A) / "
                       "price of hotel A × 100")
            ok = table[table["pct_difference"].notna()]
            if len(ok) > 1:
                best = ok.loc[ok["lowest_price"].idxmin()]
                if best["pct_difference"] < 0:
                    st.success(f"Cheapest: {best['hotel_name']} - "
                               f"{abs(best['price_difference']):,.0f} {best['currency']} "
                               f"({abs(best['pct_difference']):.1f}%) cheaper than {table.iloc[0]['hotel_name']}.")
                else:
                    st.success(f"Hotel A ({table.iloc[0]['hotel_name']}) is the cheapest of the selection.")
            st.dataframe(table, width="stretch", hide_index=True, alt="Selected hotels compared to hotel A",
                         column_config={"lowest_price": money, "price_difference": money,
                                        "pct_difference": pct})
            if len(ok) > 1:
                bars = alt.Chart(ok.iloc[1:].assign(hotel=ok["hotel_name"])).mark_bar().encode(
                    x=alt.X("pct_difference:Q", title="% difference vs hotel A"),
                    y=alt.Y("hotel:N", sort="x", title=None),
                    color=alt.condition("datum.pct_difference < 0", alt.value("#2e9e5b"),
                                        alt.value("#d9534f")),
                    tooltip=["hotel_name", alt.Tooltip("lowest_price", format=",.0f"),
                             alt.Tooltip("price_difference", format="+,.0f"),
                             alt.Tooltip("pct_difference", format="+.1f"), "verdict"],
                )
                st.altair_chart(bars.properties(height=max(120, 32 * (len(ok) - 1))), width="stretch",
                                alt="Percentage price difference of each hotel versus hotel A")

st.divider()
st.caption("Developed by Mo")
