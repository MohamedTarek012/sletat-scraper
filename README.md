# Competitors PKG'S Analysis

**A web app that collects competitor tour-package prices from [sletat.ru](https://sletat.ru) and delivers clean, analysis-ready data in about 3 minutes.**

**Freelance project for [Pickalbatros Hotels](https://www.pickalbatros.com).** Built with Python, pandas and Streamlit.

**[▶ Open the live app](https://mohamedtarek012-sletat-scraper-app-fxj25x.streamlit.app/)**

![Column picker, drag-and-drop column order and filters](docs/search-and-filters.jpg)

![Results table with English room names and Excel download](docs/results.jpg)

---

## The problem

Pickalbatros Hotels' data team tracks what competitor hotels charge in tour packages sold on the Russian market: hotel, room type, meal plan, dates, number of travellers and price. The data comes from sletat.ru, a Russian aggregator that collects offers from many tour operators.

Collecting this data by hand was slow and painful:

- Every combination of hotel, dates and travellers had to be searched on the website and copied out offer by offer.
- One hotel can return dozens of rows (different rooms, dates, operators), so the team had to clean out duplicates by hand to find the real lowest price.
- Room names are in Russian, so they had to be translated before anyone could compare them.
- Comparing prices *with* and *without* children meant running every search twice and matching the results manually.

Data collection took most of the team's time. Very little was left for the actual analysis.

## The solution

A self-service web app. The analyst picks the search filters, clicks **Search**, and gets a clean dataset in about **3 minutes**, ready to plug into the team's business logic. For example, a single search in the screenshot above collected **19,561 offers**.

| Before | After |
|---|---|
| Manual search and copy-paste, offer by offer | One search covers every hotel, date and operator in the window |
| Duplicates removed by hand | One row per hotel with its lowest valid price, generated automatically |
| Room names in Russian | English room and resort names, with the original Russian kept |
| Two separate searches for families | "Without / with children" comparison in one click |
| Data scattered in different files | One Excel file with all sheets, or CSV per data set |

## Features

**Data collection**
- Search by departure city, country, resorts, hotels, tour operators, date window, nights, adults, and children with their ages.
- Dropdown options are loaded live from the source, so new hotels and operators show up automatically.
- Handles the source's asynchronous search: starts the search, waits until all operators have answered, then reads every results page.

**Data cleaning**
- **Unique hotels sheet** (`Unique_Hotels_Lowest_Price`): one row per hotel with its lowest valid price.
- **Russian → English translation** of room and resort names, cached so each text is translated once.

**Analysis**
- **Column filters**: multi-select for categories (stars, meal, hotel, room…) and a range slider for price. Filters combine and reset in one click.
- **Price analytics**: cheapest, most expensive and median hotel price, plus an interactive chart showing how far each hotel is above the cheapest.
- **Hotel comparison tool**: pick two or more hotels, choose a base hotel A, and see the price difference and percentage difference for each one.
- **With / without children**: runs both searches and compares prices per hotel, room and meal plan side by side.

**Export**
- Excel file with every data set, the price comparison and the unique-hotels sheet.
- CSV per data set.
- Drag-and-drop column order. The table, CSV and Excel all follow the same order.

## How it works

```mermaid
flowchart LR
    A[Analyst picks filters] --> B[sletat.ru API<br/>start search]
    B --> C[Wait until all<br/>operators answer]
    C --> D[Read all result pages]
    D --> E[pandas DataFrame<br/>parse price & currency]
    E --> F[Translate room &<br/>resort names]
    F --> G[Filters, analytics,<br/>comparison]
    G --> H[Excel / CSV]
```

The app calls the same JSON endpoints the sletat.ru search page uses (`GetTours`, `GetLoadState`, and the lookup lists), so it does not need to parse HTML or run a browser.

## Key design decisions

**Picking the lowest price per hotel**
- Offers are grouped by `hotel_id`. If an ID is missing, the fallback key is name + stars + resort, so two different hotels with the same name are never merged.
- Only prices that are numeric and greater than zero count. Empty, zero and text values are ignored.
- If a hotel has no valid price at all, it stays in the sheet with an empty price and the status `no valid price`. The app never invents a price.
- Hotels with offers in more than one currency are flagged `mixed currencies`.

**Comparing hotels**

```
Percentage difference = (Price of hotel B − Price of hotel A) / Price of hotel A × 100
```

- The difference is only calculated when both prices are valid and in the same currency. Otherwise the row says why it was skipped.
- The app shows a warning when the selected hotels differ in nights, travellers, meal plan or departure date, so nobody compares unlike offers by mistake.

**Translation that never breaks the app**
1. Machine-translate the Russian room name (Google Translate's free endpoint, no API key).
2. Reject a translation if any number changed (for example "2-bedroom" must keep the 2).
3. If translation fails, fall back to the tour operator's own English room name from the API.
4. If that is missing too, keep the original Russian.

Successful translations are cached. Failures are not, so they are retried on the next search.

## Tech stack

| Area | Tools |
|---|---|
| Language | Python |
| Data processing | pandas |
| Web app | Streamlit (including a custom drag-and-drop component built with Streamlit's component API) |
| Charts | Altair |
| HTTP | requests |
| Excel export | openpyxl |
| Hosting | Streamlit Community Cloud, auto-deployed from GitHub |

## Project structure

```
sletat-scraper/
├── app.py              # Streamlit web app: search form, filters, tabs, downloads
├── sletat_scraper.py   # API client: builds the search, waits for results, reads all pages
├── analytics.py        # Unique hotels, price comparison, Excel export (pure pandas)
├── translator.py       # Russian → English translation with caching and fallbacks
├── column_order.py     # Drag-and-drop column ordering component
└── requirements.txt
```

The data logic (`analytics.py`, `translator.py`) has no Streamlit code, so it can be tested or reused on its own.

## Run it locally

```bash
git clone https://github.com/MohamedTarek012/sletat-scraper.git
cd sletat-scraper
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
streamlit run app.py
```

The app opens at `http://localhost:8501`.

You can also run a single fixed search from the command line. Edit `SEARCH` at the top of `sletat_scraper.py`, then run:

```bash
python sletat_scraper.py
```

It saves the results to `sletat_tours.csv`.

## Limitations

- The app depends on sletat.ru's public endpoints. If the site changes its API, the parser has to be updated.
- The free translation endpoint is unofficial. If it is unavailable, names fall back to the operator's English name or the original Russian.
- Prices are what the source shows at search time. They are not stored historically.
