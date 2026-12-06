import React, { useEffect, useState } from "react";

const COMPANY_DOMAINS = {
  // India Benchmarks & ETFs
  "^NSEI": "nseindia.com",
  "^NSEBANK": "nseindia.com",
  "^INDIAVIX": "nseindia.com",
  "GOLDBEES.NS": "nipponindiamf.com",
  "SILVERBEES.NS": "nipponindiamf.com",
  // US & Global Benchmarks
  "^GSPC": "spglobal.com",
  "^IXIC": "nasdaq.com",
  "^DJI": "spglobal.com",
  "^N225": "nikkei.com",
  "^TNX": "treasury.gov",
  // US Mega-Caps & Tech
  NVDA: "nvidia.com",
  AAPL: "apple.com",
  MSFT: "microsoft.com",
  GOOGL: "google.com",
  AMZN: "amazon.com",
  META: "meta.com",
  TSLA: "tesla.com",
  AMD: "amd.com",
  AVGO: "broadcom.com",
  NFLX: "netflix.com",
  JPM: "jpmorganchase.com",
  V: "visa.com",
  GS: "goldmansachs.com",
  MS: "morganstanley.com",
  "BRK-B": "berkshirehathaway.com",
  UNH: "unitedhealthgroup.com",
  LLY: "lilly.com",
  XOM: "exxonmobil.com",
  COST: "costco.com",
  WMT: "walmart.com",
  CRM: "salesforce.com",
  ORCL: "oracle.com",
  INTC: "intel.com",
  QCOM: "qualcomm.com",
  MU: "micron.com",
  BA: "boeing.com",
  DIS: "thewaltdisneycompany.com",
  PYPL: "paypal.com",
  PLTR: "palantir.com",
  COIN: "coinbase.com",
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

  const customSvg = !localSrc && !domain ? CustomAssetSvg({ symbol, size, radius }) : null;
  if (customSvg) return customSvg;

  const dom = domain || COMPANY_DOMAINS[symbol] || "";
  const candidates = [];
  if (localSrc) {
    candidates.push(localSrc);
  } else if (symbol === "GC=F" || symbol === "GOLDBEES.NS") {
    candidates.push("/images/gold-bullion.jpg");
  } else if (symbol === "SI=F" || symbol === "SILVERBEES.NS") {
    candidates.push("/images/silver-bullion.jpg");
  }
  if (dom) {
    candidates.push(`https://www.google.com/s2/favicons?domain=${encodeURIComponent(dom)}&sz=128`);
    candidates.push(`https://icons.duckduckgo.com/ip3/${encodeURIComponent(dom)}.ico`);
  }

  const resolvedSrc = candidates[tier] || "";
  const [c1, c2] = getColors(symbol || name || domain);
  const initials = getInitials(symbol, name);

  if (!resolvedSrc) {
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
          fontSize: Math.max(9, Math.round(size * 0.42)),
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

  return (
    <img
      src={resolvedSrc}
      alt={symbol || name || "logo"}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setTier((t) => t + 1)}
      style={{
        width: size,
        height: size,
        minWidth: size,
        borderRadius: radius,
        objectFit: "cover",
        background: "rgba(255, 255, 255, 0.92)",
        padding: 1,
        border: "1px solid rgba(148, 163, 184, 0.25)",
        flexShrink: 0,
      }}
    />
  );
}
