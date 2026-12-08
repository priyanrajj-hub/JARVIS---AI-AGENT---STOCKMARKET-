"""
Nifty 50 Sectoral Hierarchy & Constituent Universe
Modeled on the Top-Down Framework: Index -> Nifty -> Sector -> Stock
(15 NSE Sectors with Market-Cap Weights, Equal-Weight %, and Top Constituents).
"""

from typing import Any, Dict, List, TypedDict


class StockMeta(TypedDict):
    symbol: str
    name: str
    sector_share: float
    nifty50: bool


class SectorMeta(TypedDict):
    id: str
    name: str
    tagline: str
    nifty50_weight: float
    equal_weight: float
    index_symbol: str | None
    stocks: List[StockMeta]


BENCHMARK_INDICES = [
    {"symbol": "^NSEI", "name": "NIFTY 50", "short": "NIFTY 50"},
    {"symbol": "^NSEBANK", "name": "BANK NIFTY", "short": "BANKNIFTY"},
    {"symbol": "^BSESN", "name": "SENSEX", "short": "SENSEX"},
    {"symbol": "^INDIAVIX", "name": "INDIA VIX", "short": "INDIA VIX"},
]

US_BENCHMARK_INDICES = [
    {"symbol": "^GSPC", "name": "S&P 500", "short": "S&P 500"},
    {"symbol": "^IXIC", "name": "NASDAQ Composite", "short": "NASDAQ"},
    {"symbol": "^DJI", "name": "Dow Jones", "short": "DOW 30"},
]

GLOBAL_WATCHLIST = [
    {"symbol": "USDINR=X", "name": "USD / INR Forex", "sector": "Forex"},
    {"symbol": "CL=F", "name": "WTI Crude Oil", "sector": "Commodities"},
    {"symbol": "BZ=F", "name": "Brent Crude Oil", "sector": "Commodities"},
    {"symbol": "GC=F", "name": "Gold Futures ($/oz)", "sector": "Commodities"},
    {"symbol": "GOLDBEES.NS", "name": "Nippon Gold ETF (NSE)", "sector": "Commodities"},
    {"symbol": "SI=F", "name": "Silver Futures ($/oz)", "sector": "Commodities"},
    {"symbol": "SILVERBEES.NS", "name": "Nippon Silver ETF (NSE)", "sector": "Commodities"},
    {"symbol": "^GSPC", "name": "S&P 500", "sector": "US Index"},
    {"symbol": "^IXIC", "name": "NASDAQ Composite", "sector": "US Index"},
    {"symbol": "^DJI", "name": "Dow Jones Industrial", "sector": "US Index"},
    {"symbol": "^N225", "name": "Nikkei 225", "sector": "Asia Index"},
    {"symbol": "^TNX", "name": "US 10Y Bond Yield", "sector": "Rates"},
    {"symbol": "NVDA", "name": "NVIDIA Corp", "sector": "US Mega-Cap"},
    {"symbol": "AAPL", "name": "Apple Inc", "sector": "US Mega-Cap"},
    {"symbol": "MSFT", "name": "Microsoft Corp", "sector": "US Mega-Cap"},
    {"symbol": "GOOGL", "name": "Alphabet Inc", "sector": "US Mega-Cap"},
    {"symbol": "AMZN", "name": "Amazon.com Inc", "sector": "US Mega-Cap"},
    {"symbol": "META", "name": "Meta Platforms", "sector": "US Mega-Cap"},
    {"symbol": "TSLA", "name": "Tesla Inc", "sector": "US Mega-Cap"},
    {"symbol": "AMD", "name": "AMD Inc", "sector": "US Mega-Cap"},
    {"symbol": "AVGO", "name": "Broadcom Inc", "sector": "US Mega-Cap"},
    {"symbol": "NFLX", "name": "Netflix Inc", "sector": "US Mega-Cap"},
    {"symbol": "JPM", "name": "JPMorgan Chase", "sector": "US Financials"},
    {"symbol": "V", "name": "Visa Inc", "sector": "US Financials"},
    {"symbol": "GS", "name": "Goldman Sachs", "sector": "US Financials"},
    {"symbol": "MS", "name": "Morgan Stanley", "sector": "US Financials"},
    {"symbol": "BRK-B", "name": "Berkshire Hathaway", "sector": "US Financials"},
    {"symbol": "UNH", "name": "UnitedHealth Group", "sector": "US Healthcare"},
    {"symbol": "LLY", "name": "Eli Lilly & Co", "sector": "US Healthcare"},
    {"symbol": "XOM", "name": "Exxon Mobil", "sector": "US Energy"},
    {"symbol": "COST", "name": "Costco Wholesale", "sector": "US Consumer"},
    {"symbol": "WMT", "name": "Walmart Inc", "sector": "US Consumer"},
    {"symbol": "CRM", "name": "Salesforce Inc", "sector": "US Tech"},
    {"symbol": "ORCL", "name": "Oracle Corp", "sector": "US Tech"},
    {"symbol": "INTC", "name": "Intel Corp", "sector": "US Tech"},
    {"symbol": "QCOM", "name": "Qualcomm Inc", "sector": "US Tech"},
    {"symbol": "MU", "name": "Micron Technology", "sector": "US Tech"},
    {"symbol": "BA", "name": "Boeing Co", "sector": "US Industrials"},
    {"symbol": "DIS", "name": "Walt Disney Co", "sector": "US Media"},
    {"symbol": "PYPL", "name": "PayPal Holdings", "sector": "US Fintech"},
    {"symbol": "PLTR", "name": "Palantir Technologies", "sector": "US AI"},
    {"symbol": "COIN", "name": "Coinbase Global", "sector": "US Crypto"},
    {"symbol": "BTC-USD", "name": "Bitcoin USD", "sector": "Crypto"},
]

US_SCREENER_SYMBOLS = [
    g["symbol"]
    for g in GLOBAL_WATCHLIST
    if g["sector"].startswith("US ")
]

COMMODITY_AND_INDEX_SYMBOLS = ["^NSEI", "^BSESN", "^NSEBANK", "GC=F", "SI=F", "CL=F", "BZ=F"]

# Exact Nifty 50 top heavyweight drivers emphasized in the video (~42%+ combined index move)
NIFTY_CORE_HEAVYWEIGHTS: List[Dict[str, Any]] = [
    {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "nifty_weight": 11.2, "sector": "Financials"},
    {"symbol": "ICICIBANK.NS", "name": "ICICI Bank", "nifty_weight": 8.9, "sector": "Financials"},
    {"symbol": "RELIANCE.NS", "name": "Reliance Ind", "nifty_weight": 8.6, "sector": "Energy"},
    {"symbol": "INFY.NS", "name": "Infosys", "nifty_weight": 5.8, "sector": "IT"},
    {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel", "nifty_weight": 4.9, "sector": "Telecom"},
    {"symbol": "LT.NS", "name": "Larsen & Toubro", "nifty_weight": 4.1, "sector": "Construction"},
    {"symbol": "TCS.NS", "name": "TCS", "nifty_weight": 3.8, "sector": "IT"},
    {"symbol": "ITC.NS", "name": "ITC", "nifty_weight": 3.7, "sector": "FMCG"},
]

# Core 8 sectoral indices & their Top 2-3 heavyweights taught in the video
CORE_SECTOR_IDS = {
    "financial_services",
    "information_technology",
    "automobile",
    "fmcg",
    "healthcare",
    "metals_mining",
    "oil_gas_fuels",
    "telecommunication",
}

SECTORS: List[SectorMeta] = [
    {
        "id": "financial_services",
        "name": "Financial Services",
        "tagline": "Banks, NBFCs, Exchanges & Insurance",
        "nifty50_weight": 37.13,
        "equal_weight": 23.87,
        "index_symbol": "^CNXFIN",
        "stocks": [
            {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "sector_share": 19.1, "nifty50": True},
            {"symbol": "ICICIBANK.NS", "name": "ICICI Bank", "sector_share": 17.5, "nifty50": True},
            {"symbol": "SBIN.NS", "name": "State Bank of India", "sector_share": 6.8, "nifty50": True},
            {"symbol": "AXISBANK.NS", "name": "Axis Bank", "sector_share": 5.9, "nifty50": True},
            {"symbol": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank", "sector_share": 5.4, "nifty50": True},
            {"symbol": "BAJFINANCE.NS", "name": "Bajaj Finance", "sector_share": 4.5, "nifty50": True},
            {"symbol": "BSE.NS", "name": "BSE Ltd", "sector_share": 2.4, "nifty50": True},
            {"symbol": "SHRIRAMFIN.NS", "name": "Shriram Finance", "sector_share": 2.1, "nifty50": True},
            {"symbol": "BAJAJFINSV.NS", "name": "Bajaj Finserv", "sector_share": 1.6, "nifty50": True},
            {"symbol": "MCX.NS", "name": "MCX India", "sector_share": 1.4, "nifty50": False},
        ],
    },
    {
        "id": "information_technology",
        "name": "Information Technology",
        "tagline": "Software, Cloud & Digital Services",
        "nifty50_weight": 8.80,
        "equal_weight": 9.49,
        "index_symbol": "^CNXIT",
        "stocks": [
            {"symbol": "INFY.NS", "name": "Infosys", "sector_share": 30.5, "nifty50": True},
            {"symbol": "TCS.NS", "name": "Tata Consultancy Services", "sector_share": 18.9, "nifty50": True},
            {"symbol": "HCLTECH.NS", "name": "HCL Technologies", "sector_share": 11.1, "nifty50": True},
            {"symbol": "TECHM.NS", "name": "Tech Mahindra", "sector_share": 8.6, "nifty50": True},
            {"symbol": "COFORGE.NS", "name": "Coforge", "sector_share": 5.3, "nifty50": False},
            {"symbol": "PERSISTENT.NS", "name": "Persistent Systems", "sector_share": 5.1, "nifty50": False},
            {"symbol": "WIPRO.NS", "name": "Wipro", "sector_share": 4.0, "nifty50": False},
            {"symbol": "LTM.NS", "name": "LTIMindtree (LTM)", "sector_share": 3.0, "nifty50": False},
            {"symbol": "MPHASIS.NS", "name": "Mphasis", "sector_share": 2.4, "nifty50": False},
            {"symbol": "OFSS.NS", "name": "Oracle Financial Services", "sector_share": 1.8, "nifty50": False},
        ],
    },
    {
        "id": "automobile",
        "name": "Automobile",
        "tagline": "2W, 4W, Commercial & Auto Ancillaries",
        "nifty50_weight": 6.28,
        "equal_weight": 9.52,
        "index_symbol": "^CNXAUTO",
        "stocks": [
            {"symbol": "M&M.NS", "name": "Mahindra & Mahindra", "sector_share": 20.0, "nifty50": True},
            {"symbol": "MARUTI.NS", "name": "Maruti Suzuki India", "sector_share": 11.2, "nifty50": True},
            {"symbol": "BAJAJ-AUTO.NS", "name": "Bajaj Auto", "sector_share": 7.9, "nifty50": True},
            {"symbol": "TVSMOTOR.NS", "name": "TVS Motor Company", "sector_share": 7.0, "nifty50": False},
            {"symbol": "EICHERMOT.NS", "name": "Eicher Motors", "sector_share": 7.0, "nifty50": True},
            {"symbol": "MOTHERSON.NS", "name": "Samvardhana Motherson", "sector_share": 4.8, "nifty50": False},
            {"symbol": "HEROMOTOCO.NS", "name": "Hero MotoCorp", "sector_share": 4.6, "nifty50": False},
            {"symbol": "TMPV.NS", "name": "Tata Motors Passenger", "sector_share": 4.1, "nifty50": True},
            {"symbol": "BHARATFORG.NS", "name": "Bharat Forge", "sector_share": 3.2, "nifty50": False},
            {"symbol": "BOSCHLTD.NS", "name": "Bosch Ltd", "sector_share": 2.9, "nifty50": False},
        ],
    },
    {
        "id": "healthcare",
        "name": "Healthcare",
        "tagline": "Pharma, APIs & Hospitals",
        "nifty50_weight": 4.68,
        "equal_weight": 9.88,
        "index_symbol": "^CNXPHARMA",
        "stocks": [
            {"symbol": "SUNPHARMA.NS", "name": "Sun Pharma", "sector_share": 13.4, "nifty50": True},
            {"symbol": "DIVISLAB.NS", "name": "Divi's Laboratories", "sector_share": 9.6, "nifty50": False},
            {"symbol": "LAURUSLABS.NS", "name": "Laurus Labs", "sector_share": 6.3, "nifty50": False},
            {"symbol": "APOLLOHOSP.NS", "name": "Apollo Hospitals", "sector_share": 5.8, "nifty50": True},
            {"symbol": "DRREDDY.NS", "name": "Dr. Reddy's Labs", "sector_share": 5.6, "nifty50": True},
            {"symbol": "CIPLA.NS", "name": "Cipla", "sector_share": 5.3, "nifty50": True},
            {"symbol": "TORNTPHARM.NS", "name": "Torrent Pharma", "sector_share": 4.7, "nifty50": False},
            {"symbol": "MAXHEALTH.NS", "name": "Max Healthcare", "sector_share": 4.6, "nifty50": True},
            {"symbol": "AUROPHARMA.NS", "name": "Aurobindo Pharma", "sector_share": 3.4, "nifty50": False},
            {"symbol": "LUPIN.NS", "name": "Lupin", "sector_share": 3.3, "nifty50": False},
        ],
    },
    {
        "id": "fmcg",
        "name": "FMCG",
        "tagline": "Consumer Staples, Food & Beverages",
        "nifty50_weight": 5.36,
        "equal_weight": 7.81,
        "index_symbol": "^CNXFMCG",
        "stocks": [
            {"symbol": "ITC.NS", "name": "ITC Ltd", "sector_share": 25.5, "nifty50": True},
            {"symbol": "HINDUNILVR.NS", "name": "Hindustan Unilever", "sector_share": 16.8, "nifty50": True},
            {"symbol": "NESTLEIND.NS", "name": "Nestle India", "sector_share": 8.8, "nifty50": True},
            {"symbol": "TATACONSUM.NS", "name": "Tata Consumer Products", "sector_share": 6.7, "nifty50": True},
            {"symbol": "VBL.NS", "name": "Varun Beverages", "sector_share": 5.6, "nifty50": False},
            {"symbol": "BRITANNIA.NS", "name": "Britannia Industries", "sector_share": 5.4, "nifty50": False},
            {"symbol": "MARICO.NS", "name": "Marico", "sector_share": 4.5, "nifty50": False},
            {"symbol": "UNITDSPR.NS", "name": "United Spirits", "sector_share": 4.0, "nifty50": False},
            {"symbol": "RADICO.NS", "name": "Radico Khaitan", "sector_share": 3.3, "nifty50": False},
            {"symbol": "GODREJCP.NS", "name": "Godrej Consumer", "sector_share": 3.3, "nifty50": False},
        ],
    },
    {
        "id": "metals_mining",
        "name": "Metals & Mining",
        "tagline": "Steel, Aluminium, Copper & Zinc",
        "nifty50_weight": 4.45,
        "equal_weight": 7.42,
        "index_symbol": "^CNXMETAL",
        "stocks": [
            {"symbol": "TATASTEEL.NS", "name": "Tata Steel", "sector_share": 18.0, "nifty50": True},
            {"symbol": "HINDALCO.NS", "name": "Hindalco Industries", "sector_share": 16.0, "nifty50": True},
            {"symbol": "JSWSTEEL.NS", "name": "JSW Steel", "sector_share": 15.0, "nifty50": True},
            {"symbol": "ADANIENT.NS", "name": "Adani Enterprises", "sector_share": 10.8, "nifty50": True},
            {"symbol": "VEDL.NS", "name": "Vedanta", "sector_share": 5.3, "nifty50": False},
            {"symbol": "JINDALSTEL.NS", "name": "Jindal Steel", "sector_share": 5.0, "nifty50": False},
            {"symbol": "NATIONALUM.NS", "name": "NALCO", "sector_share": 3.4, "nifty50": False},
            {"symbol": "HINDZINC.NS", "name": "Hindustan Zinc", "sector_share": 3.2, "nifty50": False},
            {"symbol": "SAIL.NS", "name": "SAIL", "sector_share": 2.9, "nifty50": False},
        ],
    },
    {
        "id": "oil_gas_fuels",
        "name": "Oil, Gas & Fuels",
        "tagline": "Refining, Upstream Energy & Coal",
        "nifty50_weight": 8.20,
        "equal_weight": 5.72,
        "index_symbol": "^CNXENERGY",
        "stocks": [
            {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "sector_share": 63.1, "nifty50": True},
            {"symbol": "COALINDIA.NS", "name": "Coal India", "sector_share": 6.8, "nifty50": True},
            {"symbol": "ONGC.NS", "name": "ONGC", "sector_share": 6.5, "nifty50": True},
            {"symbol": "BPCL.NS", "name": "BPCL", "sector_share": 4.5, "nifty50": False},
            {"symbol": "IOC.NS", "name": "Indian Oil Corp", "sector_share": 3.9, "nifty50": False},
            {"symbol": "GAIL.NS", "name": "GAIL (India)", "sector_share": 3.6, "nifty50": False},
            {"symbol": "HINDPETRO.NS", "name": "HPCL", "sector_share": 2.7, "nifty50": False},
            {"symbol": "PETRONET.NS", "name": "Petronet LNG", "sector_share": 1.7, "nifty50": False},
            {"symbol": "OIL.NS", "name": "Oil India", "sector_share": 1.7, "nifty50": False},
            {"symbol": "ATGL.NS", "name": "Adani Total Gas", "sector_share": 1.2, "nifty50": False},
        ],
    },
    {
        "id": "consumer_services",
        "name": "Consumer Services",
        "tagline": "Quick Commerce, Retail, Hotels & Digital",
        "nifty50_weight": 3.40,
        "equal_weight": 4.37,
        "index_symbol": None,
        "stocks": [
            {"symbol": "ETERNAL.NS", "name": "Eternal (Zomato)", "sector_share": 31.6, "nifty50": True},
            {"symbol": "TRENT.NS", "name": "Trent", "sector_share": 12.6, "nifty50": True},
            {"symbol": "INDHOTEL.NS", "name": "Indian Hotels Co", "sector_share": 9.3, "nifty50": False},
            {"symbol": "DMART.NS", "name": "Avenue Supermarts (DMart)", "sector_share": 6.6, "nifty50": False},
            {"symbol": "NYKAA.NS", "name": "FSN E-Commerce (Nykaa)", "sector_share": 5.7, "nifty50": False},
            {"symbol": "NAUKRI.NS", "name": "Info Edge (Naukri)", "sector_share": 5.5, "nifty50": False},
            {"symbol": "SWIGGY.NS", "name": "Swiggy", "sector_share": 3.5, "nifty50": False},
        ],
    },
    {
        "id": "services",
        "name": "Services",
        "tagline": "Ports, Aviation & Logistics",
        "nifty50_weight": 3.10,
        "equal_weight": 4.10,
        "index_symbol": None,
        "stocks": [
            {"symbol": "ADANIPORTS.NS", "name": "Adani Ports & SEZ", "sector_share": 34.7, "nifty50": True},
            {"symbol": "INDIGO.NS", "name": "InterGlobe Aviation (IndiGo)", "sector_share": 29.2, "nifty50": True},
            {"symbol": "GMRAIRPORT.NS", "name": "GMR Airports", "sector_share": 7.9, "nifty50": False},
            {"symbol": "DELHIVERY.NS", "name": "Delhivery", "sector_share": 6.0, "nifty50": False},
            {"symbol": "JSWINFRA.NS", "name": "JSW Infrastructure", "sector_share": 4.6, "nifty50": False},
            {"symbol": "REDINGTON.NS", "name": "Redington", "sector_share": 4.6, "nifty50": False},
            {"symbol": "CONCOR.NS", "name": "Container Corp of India", "sector_share": 3.5, "nifty50": False},
        ],
    },
    {
        "id": "power",
        "name": "Power",
        "tagline": "Generation, Transmission & Renewables",
        "nifty50_weight": 3.30,
        "equal_weight": 3.96,
        "index_symbol": None,
        "stocks": [
            {"symbol": "NTPC.NS", "name": "NTPC Ltd", "sector_share": 23.3, "nifty50": True},
            {"symbol": "POWERGRID.NS", "name": "Power Grid Corp", "sector_share": 17.6, "nifty50": True},
            {"symbol": "ADANIPOWER.NS", "name": "Adani Power", "sector_share": 12.8, "nifty50": False},
            {"symbol": "TATAPOWER.NS", "name": "Tata Power", "sector_share": 9.1, "nifty50": False},
            {"symbol": "ADANIGREEN.NS", "name": "Adani Green Energy", "sector_share": 7.3, "nifty50": False},
            {"symbol": "ADANIENSOL.NS", "name": "Adani Energy Solutions", "sector_share": 7.1, "nifty50": False},
            {"symbol": "JSWENERGY.NS", "name": "JSW Energy", "sector_share": 4.8, "nifty50": False},
            {"symbol": "NHPC.NS", "name": "NHPC", "sector_share": 4.4, "nifty50": False},
            {"symbol": "TORNTPOWER.NS", "name": "Torrent Power", "sector_share": 3.6, "nifty50": False},
        ],
    },
    {
        "id": "construction_materials",
        "name": "Construction Materials",
        "tagline": "Cement & Building Materials",
        "nifty50_weight": 2.40,
        "equal_weight": 3.90,
        "index_symbol": None,
        "stocks": [
            {"symbol": "ULTRACEMCO.NS", "name": "UltraTech Cement", "sector_share": 37.8, "nifty50": True},
            {"symbol": "GRASIM.NS", "name": "Grasim Industries", "sector_share": 31.4, "nifty50": True},
            {"symbol": "SHREECEM.NS", "name": "Shree Cement", "sector_share": 8.6, "nifty50": False},
            {"symbol": "AMBUJACEM.NS", "name": "Ambuja Cements", "sector_share": 6.3, "nifty50": False},
            {"symbol": "JKCEMENT.NS", "name": "J.K. Cement", "sector_share": 5.6, "nifty50": False},
            {"symbol": "DALBHARAT.NS", "name": "Dalmia Bharat", "sector_share": 3.1, "nifty50": False},
            {"symbol": "RAMCOCEM.NS", "name": "The Ramco Cements", "sector_share": 2.7, "nifty50": False},
            {"symbol": "ACC.NS", "name": "ACC Ltd", "sector_share": 1.9, "nifty50": False},
        ],
    },
    {
        "id": "consumer_durables",
        "name": "Consumer Durables",
        "tagline": "Jewellery, Paints, EMS & Appliances",
        "nifty50_weight": 2.70,
        "equal_weight": 3.77,
        "index_symbol": None,
        "stocks": [
            {"symbol": "TITAN.NS", "name": "Titan Company", "sector_share": 36.1, "nifty50": True},
            {"symbol": "ASIANPAINT.NS", "name": "Asian Paints", "sector_share": 20.2, "nifty50": True},
            {"symbol": "DIXON.NS", "name": "Dixon Technologies", "sector_share": 9.5, "nifty50": False},
            {"symbol": "HAVELLS.NS", "name": "Havells India", "sector_share": 5.1, "nifty50": False},
            {"symbol": "KALYANKJIL.NS", "name": "Kalyan Jewellers", "sector_share": 4.5, "nifty50": False},
            {"symbol": "VOLTAS.NS", "name": "Voltas", "sector_share": 4.5, "nifty50": False},
            {"symbol": "BLUESTARCO.NS", "name": "Blue Star", "sector_share": 3.6, "nifty50": False},
            {"symbol": "CROMPTON.NS", "name": "Crompton Greaves", "sector_share": 2.5, "nifty50": False},
        ],
    },
    {
        "id": "telecommunication",
        "name": "Telecommunication",
        "tagline": "Telecom Operators, Towers & Optical Fibre",
        "nifty50_weight": 3.60,
        "equal_weight": 2.24,
        "index_symbol": None,
        "stocks": [
            {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel", "sector_share": 79.0, "nifty50": True},
            {"symbol": "INDUSTOWER.NS", "name": "Indus Towers", "sector_share": 6.2, "nifty50": False},
            {"symbol": "IDEA.NS", "name": "Vodafone Idea", "sector_share": 4.4, "nifty50": False},
            {"symbol": "HFCL.NS", "name": "HFCL", "sector_share": 2.7, "nifty50": False},
            {"symbol": "TATACOMM.NS", "name": "Tata Communications", "sector_share": 2.5, "nifty50": False},
            {"symbol": "BHARTIHEXA.NS", "name": "Bharti Hexacom", "sector_share": 1.5, "nifty50": False},
            {"symbol": "RAILTEL.NS", "name": "RailTel Corp", "sector_share": 0.3, "nifty50": False},
        ],
    },
    {
        "id": "construction",
        "name": "Construction",
        "tagline": "EPC, Railways, Roads & Infrastructure",
        "nifty50_weight": 3.90,
        "equal_weight": 2.03,
        "index_symbol": None,
        "stocks": [
            {"symbol": "LT.NS", "name": "Larsen & Toubro", "sector_share": 85.3, "nifty50": True},
            {"symbol": "KPIL.NS", "name": "Kalpataru Projects", "sector_share": 2.6, "nifty50": False},
            {"symbol": "RVNL.NS", "name": "Rail Vikas Nigam", "sector_share": 2.1, "nifty50": False},
            {"symbol": "ENGINERSIN.NS", "name": "Engineers India", "sector_share": 1.5, "nifty50": False},
            {"symbol": "NBCC.NS", "name": "NBCC (India)", "sector_share": 1.4, "nifty50": False},
            {"symbol": "IRB.NS", "name": "IRB Infrastructure", "sector_share": 1.2, "nifty50": False},
            {"symbol": "NCC.NS", "name": "NCC Ltd", "sector_share": 0.9, "nifty50": False},
            {"symbol": "KEC.NS", "name": "KEC International", "sector_share": 0.8, "nifty50": False},
        ],
    },
    {
        "id": "capital_goods",
        "name": "Capital Goods",
        "tagline": "Defence, Aerospace, Heavy Electricals & Cables",
        "nifty50_weight": 2.20,
        "equal_weight": 1.91,
        "index_symbol": None,
        "stocks": [
            {"symbol": "BEL.NS", "name": "Bharat Electronics", "sector_share": 10.2, "nifty50": True},
            {"symbol": "HAL.NS", "name": "Hindustan Aeronautics", "sector_share": 6.8, "nifty50": False},
            {"symbol": "BHEL.NS", "name": "BHEL", "sector_share": 4.5, "nifty50": False},
            {"symbol": "CUMMINSIND.NS", "name": "Cummins India", "sector_share": 4.0, "nifty50": False},
            {"symbol": "CGPOWER.NS", "name": "CG Power & Industrial", "sector_share": 4.0, "nifty50": False},
            {"symbol": "ASHOKLEY.NS", "name": "Ashok Leyland", "sector_share": 3.6, "nifty50": False},
            {"symbol": "SUZLON.NS", "name": "Suzlon Energy", "sector_share": 3.4, "nifty50": False},
            {"symbol": "POLYCAB.NS", "name": "Polycab India", "sector_share": 3.0, "nifty50": False},
        ],
    },
]


def build_symbol_lookup() -> Dict[str, dict]:
    """Map every stock symbol to its metadata and sector info."""
    lookup: Dict[str, dict] = {}
    for sector in SECTORS:
        for st in sector["stocks"]:
            lookup[st["symbol"]] = {
                **st,
                "sector_id": sector["id"],
                "sector_name": sector["name"],
                "sector_nifty_weight": sector["nifty50_weight"],
                "sector_equal_weight": sector["equal_weight"],
            }
    return lookup


SYMBOL_LOOKUP = build_symbol_lookup()
ALL_STOCK_SYMBOLS = list(SYMBOL_LOOKUP.keys())
ALL_BENCHMARK_SYMBOLS = [b["symbol"] for b in BENCHMARK_INDICES]
