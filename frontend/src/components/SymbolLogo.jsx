import React, { useEffect, useState } from "react";
import LOGO_MANIFEST from "../data/logoManifest.json";

const COMPANY_DOMAINS = {
  // India Benchmarks & ETFs
  "^NSEI": "nseindia.com",
  "^NSEBANK": "nseindia.com",
  "^INDIAVIX": "nseindia.com",
  "GOLDBEES.NS": "nipponindiamf.com",
  "SILVERBEES.NS": "nipponindiamf.com",
  "CUPID.NS": "cupidlimited.com",
  "PATANJALI.NS": "patanjalifoods.com",
  "IRFC.NS": "irfc.co.in",
  "IREDA.NS": "ireda.in",
  "JIOFIN.NS": "jfs.in",
  "IRCTC.NS": "irctc.co.in",
  "CDSL.NS": "cdslindia.com",
  "TATAELXSI.NS": "tataelxsi.com",
  "DEEPAKNTR.NS": "godeepak.com",
  "AARTIIND.NS": "aarti-industries.com",
  "PVRINOX.NS": "pvrcinemas.com",
  "PAYTM.NS": "paytm.com",
  "ITBEES.NS": "mf.nipponindiaim.com",
  "PHARMABEES.NS": "mf.nipponindiaim.com",
  "PSUBNKBEES.NS": "mf.nipponindiaim.com",
  "AUTOBEES.NS": "mf.nipponindiaim.com",
  "INFRABEES.NS": "mf.nipponindiaim.com",
  "CONSUMBEES.NS": "mf.nipponindiaim.com",
  "CPSEETF.NS": "mf.nipponindiaim.com",
  "FMCGIETF.NS": "icicipruamc.com",
  "HEALTHY.NS": "icicipruamc.com",
  "MOM30IETF.NS": "icicipruamc.com",
  "LOWVOLIETF.NS": "icicipruamc.com",
  "ALPHA.NS": "kotakmf.com",
  "MON100.NS": "motilaloswalmf.com",
  "MAFANG.NS": "miraeassetmf.co.in",
  ARKK: "ark-funds.com",
  XBI: "ssga.com",
  KRE: "ssga.com",
  XRT: "ssga.com",
  XLP: "ssga.com",
  XLU: "ssga.com",
  XLI: "ssga.com",
  XLY: "ssga.com",
  XLB: "ssga.com",
  XLC: "ssga.com",
  TAN: "invesco.com",
  ICLN: "ishares.com",
  VNQ: "vanguard.com",
  // US & Global Benchmarks
  "^GSPC": "spglobal.com",
  "^IXIC": "nasdaq.com",
  "^DJI": "spglobal.com",
  "^N225": "nikkei.com",
  "^TNX": "treasury.gov",
  // US Equities & ETFs (258 symbols across 11 GICS sectors + ETFs)
  AAPL: "apple.com", MSFT: "microsoft.com", NVDA: "nvidia.com", AVGO: "broadcom.com",
  AMD: "amd.com", ORCL: "oracle.com", CRM: "salesforce.com", CSCO: "cisco.com",
  ADBE: "adobe.com", ACN: "accenture.com", IBM: "ibm.com", INTU: "intuit.com",
  NOW: "servicenow.com", TXN: "ti.com", QCOM: "qualcomm.com", AMAT: "appliedmaterials.com",
  LRCX: "lamresearch.com", KLAC: "kla.com", MU: "micron.com", INTC: "intel.com",
  ADI: "analog.com", MRVL: "marvell.com", ARM: "arm.com", TSM: "tsmc.com",
  ASML: "asml.com", SMCI: "supermicro.com", ANET: "arista.com", PLTR: "palantir.com",
  PANW: "paloaltonetworks.com", CRWD: "crowdstrike.com", FTNT: "fortinet.com", ZS: "zscaler.com",
  NET: "cloudflare.com", SNOW: "snowflake.com", DDOG: "datadoghq.com", MDB: "mongodb.com",
  SHOP: "shopify.com", SNPS: "synopsys.com", CDNS: "cadence.com", ADSK: "autodesk.com",
  WDAY: "workday.com", DELL: "dell.com", HPQ: "hp.com", HPE: "hpe.com",
  ROP: "ropertech.com", MSI: "motorolasolutions.com", NXPI: "nxp.com", ON: "onsemi.com",
  MCHP: "microchip.com", TEAM: "atlassian.com", HUBS: "hubspot.com", TTD: "thetradedesk.com",
  APP: "applovin.com", MSTR: "strategy.com",
  GOOGL: "google.com", META: "meta.com", NFLX: "netflix.com", DIS: "disney.com",
  CMCSA: "comcast.com", TMUS: "t-mobile.com", VZ: "verizon.com", T: "att.com",
  CHTR: "charter.com", SPOT: "spotify.com", TTWO: "take2games.com", RBLX: "roblox.com",
  RDDT: "redditinc.com", SNAP: "snap.com", PINS: "pinterest.com",
  AMZN: "amazon.com", TSLA: "tesla.com", HD: "homedepot.com", LOW: "lowes.com",
  MCD: "mcdonalds.com", SBUX: "starbucks.com", NKE: "nike.com", BKNG: "bookingholdings.com",
  ABNB: "airbnb.com", UBER: "uber.com", DASH: "doordash.com", TJX: "tjx.com",
  CMG: "chipotle.com", MAR: "marriott.com", HLT: "hilton.com", GM: "gm.com",
  F: "ford.com", RIVN: "rivian.com", LULU: "lululemon.com", ORLY: "oreillyauto.com",
  AZO: "autozone.com", ROST: "rossstores.com", DPZ: "dominos.com", YUM: "yum.com",
  EBAY: "ebay.com", MELI: "mercadolibre.com", RCL: "royalcaribbean.com", DHI: "drhorton.com",
  WMT: "walmart.com", COST: "costco.com", PG: "pg.com", KO: "coca-cola.com",
  PEP: "pepsico.com", PM: "pmi.com", MO: "altria.com", MDLZ: "mondelezinternational.com",
  CL: "colgatepalmolive.com", TGT: "target.com", KR: "kroger.com", KMB: "kimberly-clark.com",
  GIS: "generalmills.com", STZ: "cbrands.com", MNST: "monsterbevcorp.com", EL: "elcompanies.com",
  SYY: "sysco.com", DG: "dollargeneral.com",
  "BRK-B": "berkshirehathaway.com", JPM: "jpmorganchase.com", V: "visa.com", MA: "mastercard.com",
  BAC: "bankofamerica.com", WFC: "wellsfargo.com", GS: "goldmansachs.com", MS: "morganstanley.com",
  C: "citigroup.com", AXP: "americanexpress.com", BLK: "blackrock.com", SCHW: "schwab.com",
  SPGI: "spglobal.com", MCO: "moodys.com", ICE: "ice.com", CME: "cmegroup.com",
  PGR: "progressive.com", CB: "chubb.com", AON: "aon.com", TRV: "travelers.com",
  BX: "blackstone.com", KKR: "kkr.com", APO: "apollo.com", PYPL: "paypal.com",
  COIN: "coinbase.com", HOOD: "robinhood.com", SOFI: "sofi.com", XYZ: "block.xyz",
  USB: "usbank.com", PNC: "pnc.com", COF: "capitalone.com",
  LLY: "lilly.com", UNH: "unitedhealthgroup.com", JNJ: "jnj.com", ABBV: "abbvie.com",
  MRK: "merck.com", TMO: "thermofisher.com", ABT: "abbott.com", DHR: "danaher.com",
  ISRG: "intuitive.com", AMGN: "amgen.com", GILD: "gilead.com", VRTX: "vrtx.com",
  REGN: "regeneron.com", PFE: "pfizer.com", BMY: "bms.com", SYK: "stryker.com",
  BSX: "bostonscientific.com", MDT: "medtronic.com", ELV: "elevancehealth.com", CI: "thecignagroup.com",
  CVS: "cvshealth.com", MCK: "mckesson.com", HCA: "hcahealthcare.com", MRNA: "modernatx.com",
  NVO: "novonordisk.com",
  GE: "geaerospace.com", CAT: "caterpillar.com", RTX: "rtx.com", LMT: "lockheedmartin.com",
  NOC: "northropgrumman.com", GD: "gd.com", BA: "boeing.com", HON: "honeywell.com",
  UNP: "up.com", UPS: "ups.com", FDX: "fedex.com", DE: "deere.com",
  ETN: "eaton.com", PH: "parker.com", EMR: "emerson.com", ITW: "itw.com",
  MMM: "3m.com", GEV: "gevernova.com", WM: "wm.com", CSX: "csx.com",
  NSC: "norfolksouthern.com", AXON: "axon.com", DAL: "delta.com", UAL: "united.com",
  CTAS: "cintas.com", GWW: "grainger.com",
  XOM: "exxonmobil.com", CVX: "chevron.com", COP: "conocophillips.com", EOG: "eogresources.com",
  SLB: "slb.com", MPC: "marathonpetroleum.com", PSX: "phillips66.com", VLO: "valero.com",
  OXY: "oxy.com", HAL: "halliburton.com", BKR: "bakerhughes.com", KMI: "kindermorgan.com",
  WMB: "williams.com", DVN: "devonenergy.com",
  NEE: "nexteraenergy.com", CEG: "constellationenergy.com", VST: "vistracorp.com", SO: "southerncompany.com",
  DUK: "duke-energy.com", D: "dominionenergy.com", AEP: "aep.com", EXC: "exeloncorp.com",
  SRE: "sempra.com", PCG: "pge.com", NRG: "nrg.com", XEL: "xcelenergy.com",
  PLD: "prologis.com", AMT: "americantower.com", EQIX: "equinix.com", CCI: "crowncastle.com",
  DLR: "digitalrealty.com", SPG: "simon.com", O: "realtyincome.com", WELL: "welltower.com",
  PSA: "publicstorage.com", VICI: "viciproperties.com",
  LIN: "linde.com", SHW: "sherwin-williams.com", APD: "airproducts.com", ECL: "ecolab.com",
  FCX: "fcx.com", NEM: "newmont.com", SCCO: "southerncoppercorp.com", NUE: "nucor.com",
  DOW: "dow.com", DD: "dupont.com", CTVA: "corteva.com",
  SPY: "ssga.com", QQQ: "invesco.com", DIA: "ssga.com", IWM: "ishares.com",
  VOO: "vanguard.com", VTI: "vanguard.com", SMH: "vaneck.com", SOXX: "ishares.com",
  XLK: "ssga.com", XLF: "ssga.com", XLE: "ssga.com", XLV: "ssga.com",
  GLD: "ssga.com", TLT: "ishares.com",
  // Crypto
  "BTC-USD": "bitcoin.org",
  "ETH-USD": "ethereum.org",
  "SOL-USD": "solana.com",
  // All 131 NSE Stocks across 15 Sectors
  "ACC.NS": "acclimited.com",
  "ADANIENSOL.NS": "adanienergysolutions.com",
  "ADANIENT.NS": "adani.com",
  "ADANIGREEN.NS": "adanigreenenergy.com",
  "ADANIPORTS.NS": "adaniports.com",
  "ADANIPOWER.NS": "adanipower.com",
  "AMBUJACEM.NS": "ambujacement.com",
  "APOLLOHOSP.NS": "apollohospitals.com",
  "ASHOKLEY.NS": "ashokleyland.com",
  "ASIANPAINT.NS": "asianpaints.com",
  "ATGL.NS": "adanitotalgas.com",
  "AUROPHARMA.NS": "aurobindo.com",
  "AXISBANK.NS": "axisbank.com",
  "BAJAJ-AUTO.NS": "bajajauto.com",
  "BAJAJFINSV.NS": "bajajfinserv.in",
  "BAJFINANCE.NS": "bajajfinserv.in",
  "BEL.NS": "bel-india.in",
  "BHARATFORG.NS": "bharatforge.com",
  "BHARTIARTL.NS": "airtel.in",
  "BHARTIHEXA.NS": "bhartihexacom.in",
  "BHEL.NS": "bhel.com",
  "BLUESTARCO.NS": "bluestarindia.com",
  "BOSCHLTD.NS": "bosch.in",
  "BPCL.NS": "bharatpetroleum.in",
  "BRITANNIA.NS": "britannia.co.in",
  "BSE.NS": "bseindia.com",
  "CGPOWER.NS": "cgglobal.com",
  "CIPLA.NS": "cipla.com",
  "COALINDIA.NS": "coalindia.in",
  "COFORGE.NS": "coforge.com",
  "CONCOR.NS": "concorindia.co.in",
  "CROMPTON.NS": "crompton.co.in",
  "CUMMINSIND.NS": "cummins.com",
  "DALBHARAT.NS": "dalmiabharat.com",
  "DELHIVERY.NS": "delhivery.com",
  "DIVISLAB.NS": "divislabs.com",
  "DIXON.NS": "dixoninfo.com",
  "DMART.NS": "dmartindia.com",
  "DRREDDY.NS": "drreddys.com",
  "EICHERMOT.NS": "eichermotors.com",
  "ENGINERSIN.NS": "engineersindia.com",
  "ETERNAL.NS": "zomato.com",
  "GAIL.NS": "gailonline.com",
  "GMRAIRPORT.NS": "gmrgroup.in",
  "GODREJCP.NS": "godrejcp.com",
  "GRASIM.NS": "grasim.com",
  "HAL.NS": "hal-india.co.in",
  "HAVELLS.NS": "havells.com",
  "HCLTECH.NS": "hcltech.com",
  "HDFCBANK.NS": "hdfcbank.com",
  "HEROMOTOCO.NS": "heromotocorp.com",
  "HFCL.NS": "hfcl.com",
  "HINDALCO.NS": "hindalco.com",
  "HINDPETRO.NS": "hindustanpetroleum.com",
  "HINDUNILVR.NS": "hul.co.in",
  "HINDZINC.NS": "hzlindia.com",
  "ICICIBANK.NS": "icicibank.com",
  "IDEA.NS": "myvi.in",
  "INDHOTEL.NS": "ihcltata.com",
  "INDIGO.NS": "goindigo.in",
  "INDUSTOWER.NS": "industowers.com",
  "INFY.NS": "infosys.com",
  "IOC.NS": "iocl.com",
  "IRB.NS": "irb.co.in",
  "ITC.NS": "itcportal.com",
  "JINDALSTEL.NS": "jindalsteelpower.com",
  "JKCEMENT.NS": "jkcement.com",
  "JSWENERGY.NS": "jsw.in",
  "JSWINFRA.NS": "jsw.in",
  "JSWSTEEL.NS": "jsw.in",
  "KALYANKJIL.NS": "kalyanjewellers.net",
  "KEC.NS": "kecrpg.com",
  "KOTAKBANK.NS": "kotak.com",
  "KPIL.NS": "kalpatarupower.com",
  "LAURUSLABS.NS": "lauruslabs.com",
  "LT.NS": "larsentoubro.com",
  "LTIM.NS": "ltimindtree.com",
  "LTM.NS": "ltimindtree.com",
  "LUPIN.NS": "lupin.com",
  "M&M.NS": "mahindra.com",
  "MARICO.NS": "marico.com",
  "MARUTI.NS": "marutisuzuki.com",
  "MAXHEALTH.NS": "maxhealthcare.in",
  "MCX.NS": "mcxindia.com",
  "MOTHERSON.NS": "motherson.com",
  "MPHASIS.NS": "mphasis.com",
  "NATIONALUM.NS": "nalcoindia.com",
  "NAUKRI.NS": "infoedge.in",
  "NBCC.NS": "nbccindia.in",
  "NCC.NS": "ncclimited.com",
  "NESTLEIND.NS": "nestle.in",
  "NHPC.NS": "nhpcindia.com",
  "NTPC.NS": "ntpc.co.in",
  "NYKAA.NS": "nykaa.com",
  "OFSS.NS": "oracle.com",
  "OIL.NS": "oil-india.com",
  "ONGC.NS": "ongcindia.com",
  "PERSISTENT.NS": "persistent.com",
  "PETRONET.NS": "petronetlng.in",
  "PFC.NS": "pfcindia.com",
  "PIDILITIND.NS": "pidilite.com",
  "POLYCAB.NS": "polycab.com",
  "POWERGRID.NS": "powergrid.in",
  "RADICO.NS": "radicokhaitan.com",
  "RAILTEL.NS": "railtel.in",
  "RAMCOCEM.NS": "ramcocements.in",
  "RECLTD.NS": "recindia.nic.in",
  "REDINGTON.NS": "redingtongroup.com",
  "RELIANCE.NS": "ril.com",
  "RVNL.NS": "rvnl.org",
  "SAIL.NS": "sail.co.in",
  "SBIN.NS": "sbi.co.in",
  "SHREECEM.NS": "shreecement.com",
  "SHRIRAMFIN.NS": "shriramfinance.in",
  "SIEMENS.NS": "siemens.com",
  "SUNPHARMA.NS": "sunpharma.com",
  "SUZLON.NS": "suzlon.com",
  "SWIGGY.NS": "swiggy.com",
  "TATACOMM.NS": "tatacommunications.com",
  "TATACONSUM.NS": "tataconsumer.com",
  "TATAMOTORS.NS": "tatamotors.com",
  "TATAPOWER.NS": "tatapower.com",
  "TATASTEEL.NS": "tatasteel.com",
  "TCS.NS": "tcs.com",
  "TECHM.NS": "techmahindra.com",
  "TITAN.NS": "titan.co.in",
  "TMCV.NS": "tatamotors.com",
  "TMPV.NS": "tatamotors.com",
  "TORNTPHARM.NS": "torrentpharma.com",
  "TORNTPOWER.NS": "torrentpower.com",
  "TRENT.NS": "trentlimited.com",
  "TVSMOTOR.NS": "tvsmotor.com",
  "ULTRACEMCO.NS": "ultratechcement.com",
  "UNITDSPR.NS": "diageoindia.com",
  "VBL.NS": "varunbeverages.com",
  "VEDL.NS": "vedantalimited.com",
  "VOLTAS.NS": "voltas.com",
  "WIPRO.NS": "wipro.com",
};

const PALETTE = [
  ["#0891b2", "#22d3ee"],
  ["#2563eb", "#60a5fa"],
  ["#059669", "#34d399"],
  ["#7c3aed", "#a78bfa"],
  ["#d97706", "#fbbf24"],
  ["#dc2626", "#f87171"],
];

function getInitials(symbol = "", name = "") {
  const clean = (symbol || name || "JV").replace(/^\^/, "").replace(/\.(NS|BO)$/i, "").replace(/-USD$/, "");
  return clean.slice(0, 2).toUpperCase();
}

function getColors(key = "") {
  let h = 0;
  for (let i = 0; i < key.length; i += 1) {
    h = (h * 31 + key.charCodeAt(i)) % PALETTE.length;
  }
  return PALETTE[Math.abs(h) % PALETTE.length];
}

export const NEWS_SOURCE_DOMAINS = {
  "simply wall st": "simplywall.st",
  "upstox": "upstox.com",
  "groww": "groww.in",
  "economic times": "economictimes.indiatimes.com",
  "the economic times": "economictimes.indiatimes.com",
  "moneycontrol": "moneycontrol.com",
  "livemint": "livemint.com",
  "mint": "livemint.com",
  "reuters": "reuters.com",
  "bloomberg": "bloomberg.com",
  "cnbc": "cnbc.com",
  "cnbc tv18": "cnbctv18.com",
  "yahoo finance": "finance.yahoo.com",
  "business standard": "business-standard.com",
  "ndtv profit": "ndtvprofit.com",
  "zee business": "zeebiz.com",
  "facebook": "facebook.com",
  "open magazine": "openthemagazine.com",
  "the hindu": "thehindu.com",
  "financial express": "financialexpress.com",
  "investing.com": "investing.com",
  "seeking alpha": "seekingalpha.com",
  "marketwatch": "marketwatch.com",
  "barron's": "barrons.com",
  "forbes": "forbes.com",
  "fortune": "fortune.com",
  "times of india": "timesofindia.indiatimes.com",
  "angel one": "angelone.in",
  "zerodha": "zerodha.com",
  "5paisa": "5paisa.com",
  "motilal oswal": "motilaloswal.com",
  "business today": "businesstoday.in",
  "mintgenie": "livemint.com",
  "investing": "investing.com",
  "benzinga": "benzinga.com",
  "motley fool": "fool.com",
};

export function getNewsDomain(source = "") {
  const s = source.trim().toLowerCase();
  if (!s) return "";
  if (NEWS_SOURCE_DOMAINS[s]) return NEWS_SOURCE_DOMAINS[s];
  for (const [key, dom] of Object.entries(NEWS_SOURCE_DOMAINS)) {
    if (s.includes(key)) return dom;
  }
  return "";
}

function CustomAssetSvg({ symbol, size, radius }) {
  if (symbol === "USDINR=X") {
    return (
      <svg width={size} height={size} viewBox="0 0 32 32" style={{ borderRadius: radius, flexShrink: 0 }}>
        <defs>
          <linearGradient id="fxGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#0284c7" />
            <stop offset="100%" stopColor="#10b981" />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="7" fill="url(#fxGrad)" />
        <text x="8" y="15" fill="#fff" fontSize="10" fontWeight="800" fontFamily="Inter,sans-serif">$</text>
        <text x="16" y="25" fill="#ecfdf5" fontSize="11" fontWeight="800" fontFamily="Inter,sans-serif">₹</text>
      </svg>
    );
  }
  if (symbol === "CL=F" || symbol === "BZ=F") {
    const isBrent = symbol === "BZ=F";
    return (
      <svg width={size} height={size} viewBox="0 0 32 32" style={{ borderRadius: radius, flexShrink: 0 }}>
        <defs>
          <linearGradient id={`oilGrad_${symbol}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={isBrent ? "#b91c1c" : "#d97706"} />
            <stop offset="100%" stopColor={isBrent ? "#f87171" : "#fbbf24"} />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="7" fill="#0f172a" stroke={`url(#oilGrad_${symbol})`} strokeWidth="1.5" />
        <path d="M16 6 C16 6 23 14.5 23 19.2 A7 7 0 0 1 9 19.2 C9 14.5 16 6 16 6 Z" fill={`url(#oilGrad_${symbol})`} />
        <circle cx="13.5" cy="20" r="1.5" fill="#fff" opacity="0.6" />
      </svg>
    );
  }
  if (symbol === "^BSESN") {
    return (
      <svg width={size} height={size} viewBox="0 0 32 32" style={{ borderRadius: radius, flexShrink: 0 }}>
        <defs>
          <linearGradient id="bseGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#1d4ed8" />
            <stop offset="100%" stopColor="#06b6d4" />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="7" fill="url(#bseGrad)" />
        <text x="16" y="20" textAnchor="middle" fill="#fff" fontSize="10" fontWeight="900" fontFamily="Inter,sans-serif">BSE</text>
      </svg>
    );
  }
  return null;
}

export default function SymbolLogo({
  symbol = "",
  name = "",
  domain = "",
  localSrc = "",
  size = 22,
  radius = 6,
}) {
  const [tier, setTier] = useState(0);

  useEffect(() => {
    setTier(0);
  }, [symbol, domain, localSrc]);

  const [c1, c2] = getColors(symbol || name || domain);
  const initials = getInitials(symbol, name);

  const upperSym = String(symbol || "").toUpperCase();
  const manifestSrc = LOGO_MANIFEST[upperSym] || LOGO_MANIFEST[symbol] || "";
  const dom = domain || COMPANY_DOMAINS[upperSym] || COMPANY_DOMAINS[symbol] || "";
  const candidates = [];
  const REAL_INDEX_LOGOS = {
    "^NSEI": "/logos/indices/nifty50.svg",
    "^BSESN": "/logos/indices/sensex.svg",
    "^NSEBANK": "/logos/indices/banknifty.svg",
    "^CNXIT": "/logos/indices/niftyit.svg",
    "^GSPC": "/logos/indices/sp500.svg",
    "^IXIC": "/logos/indices/nasdaq.svg",
    "^NDX": "/logos/indices/ndx.svg",
    "^DJI": "/logos/indices/dow30.svg",
    "^RUT": "/logos/indices/rut.svg",
    "^GSPTSE": "/logos/indices/tsx.svg",
    "^BVSP": "/logos/indices/bvsp.svg",
    "^MXX": "/logos/indices/mxx.svg",
    "^FTSE": "/logos/indices/ftse.svg",
    "^GDAXI": "/logos/indices/dax.svg",
    "^FCHI": "/logos/indices/cac.svg",
    "^STOXX50E": "/logos/indices/stoxx50.svg",
    "^SSMI": "/logos/indices/smi.svg",
    "^IBEX": "/logos/indices/ibex.svg",
    "FTSEMIB.MI": "/logos/indices/mib.svg",
    "^AEX": "/logos/indices/aex.svg",
    "^N225": "/logos/indices/nikkei.svg",
    "^HSI": "/logos/indices/hsi.svg",
    "000001.SS": "/logos/indices/sse.svg",
    "^KS11": "/logos/indices/kospi.svg",
    "^TWII": "/logos/indices/taiex.svg",
    "^AXJO": "/logos/indices/asx.svg",
    "^STI": "/logos/indices/sti.svg",
    "^JKSE": "/logos/indices/jkse.svg",
    "^KLSE": "/logos/indices/klci.svg",
    "^TA125.TA": "/logos/indices/ta125.svg",
    VT: "/logos/indices/vanguard.svg",
    VGK: "/logos/indices/vanguard.svg",
    ACWI: "/logos/indices/ishares.svg",
    EWJ: "/logos/indices/ishares.svg",
    FXI: "/logos/indices/ishares.svg",
    EEM: "/logos/indices/ishares.svg",
    INDA: "/logos/indices/ishares.svg",
    "NIFTYBEES.NS": "/logos/indices/nippon.png",
    "JUNIORBEES.NS": "/logos/indices/nippon.png",
    "MID150BEES.NS": "/logos/indices/nippon.png",
    "BANKBEES.NS": "/logos/indices/nippon.png",
    "ITBEES.NS": "/logos/indices/nippon.png",
    "PHARMABEES.NS": "/logos/indices/nippon.png",
    "PSUBNKBEES.NS": "/logos/indices/nippon.png",
    "AUTOBEES.NS": "/logos/indices/nippon.png",
    "INFRABEES.NS": "/logos/indices/nippon.png",
    "CONSUMBEES.NS": "/logos/indices/nippon.png",
    "CPSEETF.NS": "/logos/indices/nippon.png",
    ICLN: "/logos/indices/ishares.svg",
    VNQ: "/logos/indices/vanguard.svg",
    XBI: "/logos/spy.webp",
    KRE: "/logos/spy.webp",
    XRT: "/logos/spy.webp",
    XLP: "/logos/spy.webp",
    XLU: "/logos/spy.webp",
    XLI: "/logos/spy.webp",
    XLY: "/logos/spy.webp",
    XLB: "/logos/spy.webp",
    XLC: "/logos/spy.webp",
  };
  if (localSrc) {
    candidates.push(localSrc);
  } else if (REAL_INDEX_LOGOS[upperSym]) {
    candidates.push(REAL_INDEX_LOGOS[upperSym]);
  } else if (upperSym === "GC=F" || upperSym === "GOLDBEES.NS") {
    candidates.push("/images/gold-bullion.webp");
  } else if (upperSym === "SI=F" || upperSym === "SILVERBEES.NS") {
    candidates.push("/images/silver-bullion.webp");
  }
  if (manifestSrc && !candidates.includes(manifestSrc)) {
    candidates.push(manifestSrc);
  }
  if (dom) {
    candidates.push(`/api/logo?domain=${encodeURIComponent(dom)}&label=${encodeURIComponent(initials)}`);
  }

  const resolvedSrc = candidates[tier] || "";

  if (!resolvedSrc) {
    const customSvg = !localSrc && !domain ? CustomAssetSvg({ symbol: upperSym, size, radius }) : null;
    if (customSvg) return customSvg;
    return (
      <span
        style={{
          width: size,
          height: size,
          minWidth: size,
          borderRadius: radius,
          background: `linear-gradient(135deg, ${c1}, ${c2})`,
          color: "#040810",
          fontWeight: 800,
          fontSize: Math.max(8, Math.round(size * 0.4)),
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          letterSpacing: "-0.02em",
          flexShrink: 0,
        }}
        title={name || symbol}
      >
        {initials}
      </span>
    );
  }

  const isLocalAsset = resolvedSrc.startsWith("/logos/") || resolvedSrc.startsWith("/images/");
  const isIndexLogo = resolvedSrc.startsWith("/logos/indices/") && !resolvedSrc.endsWith("nippon.png");
  return (
    <img
      src={resolvedSrc}
      alt={symbol || name || "logo"}
      width={size}
      height={size}
      loading={isLocalAsset ? undefined : "lazy"}
      onError={() => setTier((t) => t + 1)}
      style={{
        width: size,
        height: size,
        minWidth: size,
        borderRadius: radius,
        objectFit: isIndexLogo ? "cover" : isLocalAsset ? "contain" : "cover",
        background: resolvedSrc.endsWith("nippon.png")
          ? "#f8fafc"
          : isIndexLogo
          ? "transparent"
          : isLocalAsset
          ? "rgba(15, 23, 42, 0.55)"
          : "rgba(241, 245, 249, 0.94)",
        padding: isIndexLogo ? 0 : isLocalAsset ? 0 : 1,
        border: "1px solid rgba(148, 163, 184, 0.28)",
        flexShrink: 0,
      }}
    />
  );
}
