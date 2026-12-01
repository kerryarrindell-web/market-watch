"""The five markets the app tracks. Edit here, nowhere else.

`symbol` is the Yahoo Finance code. The two funds use Yahoo's Morningstar-style
codes, matched to their ISINs with Yahoo's own search on 27 Nov 2026.
`ft` is the Financial Times code: a second, published source for every market
(fills a day Yahoo leaves blank, and cross-checks Yahoo).
"""

MARKETS = [
    {
        "id": "vwrp",
        "name": "Vanguard FTSE All-World",
        "short": "VWRP",
        "symbol": "VWRP.L",
        "isin": "IE00BK5BQT80",
        "ft": "VWRP:LSE:GBP",
        "kind": "etf",
        "pricing": "Trades on the London Stock Exchange during market hours",
    },
    {
        "id": "vuag",
        "name": "Vanguard S&P 500",
        "short": "VUAG",
        "symbol": "VUAG.L",
        "isin": "IE00BFMXXD54",
        "ft": "VUAG:LSE:GBP",
        "kind": "etf",
        "pricing": "Trades on the London Stock Exchange during market hours",
    },
    {
        "id": "sgln",
        "name": "iShares Physical Gold",
        "short": "SGLN",
        "symbol": "SGLN.L",
        "isin": "IE00B4ND3602",
        "ft": "SGLN:LSE:GBX",
        "kind": "etf",
        "pricing": "Trades on the London Stock Exchange; quoted in pence, shown in pounds",
    },
    {
        "id": "hsbc",
        "name": "HSBC FTSE All-World Index",
        "short": "HSBC C Acc",
        "symbol": "0P00013P6I.L",
        "isin": "GB00BMJJJF91",
        "ft": "GB00BMJJJF91:GBP",
        "kind": "fund",
        "pricing": "Priced once a day; the price date is shown",
    },
    {
        "id": "mymap8",
        "name": "BlackRock MyMap 8 Select ESG",
        "short": "MyMap 8 S Acc",
        "symbol": "0P0001ONUK.L",
        "isin": "GB00BN090N06",
        "ft": "GB00BN090N06:GBP",
        "kind": "fund",
        "pricing": "Priced once a day; the price date is shown (Monzo Adventurous)",
    },
]

OVERLAP_NOTES = [
    "VWRP and the HSBC fund both track the FTSE All-World index, so they hold "
    "almost the same shares and will move almost together.",
    "VUAG (S&P 500) overlaps with both: US companies make up about 60-65% of "
    "the FTSE All-World.",
]

# A price is flagged as old when more than this many weekdays have passed with
# no new price. Funds publish a day later than ETFs, so they get one extra day.
# (UK bank holidays count as weekdays, which gives a day's slack.)
STALE_AFTER_BUSINESS_DAYS = {"etf": 1, "fund": 2}

WEEKLY_FALL_WARNING_PCT = -5.0
