import React, { useState } from "react";

const COMPANY_DOMAINS = {
  // India Benchmarks & ETFs
  "^NSEI": "nseindia.com",
  "^NSEBANK": "nseindia.com",
  "^INDIAVIX": "nseindia.com",
  "GOLDBEES.NS": "nipponindiamf.com",
  "SILVERBEES.NS": "nipponindiamf.com",
  // US Benchmarks
  "^GSPC": "spglobal.com",
  "^IXIC": "nasdaq.com",
  "^DJI": "spglobal.com",
  // US Tech Mega-Caps
  NVDA: "nvidia.com",
  AAPL: "apple.com",
  MSFT: "microsoft.com",
  GOOGL: "google.com",
  AMZN: "amazon.com",
  META: "meta.com",
  TSLA: "tesla.com",
  AMD: "amd.com",
  // Crypto
  "BTC-USD": "bitcoin.org",
  "ETH-USD": "ethereum.org",
  "SOL-USD": "solana.com",
  // NSE Heavyweights & Sector Leaders
  "RELIANCE.NS": "ril.com",
  "HDFCBANK.NS": "hdfcbank.com",
  "ICICIBANK.NS": "icicibank.com",
  "INFY.NS": "infosys.com",
  "BHARTIARTL.NS": "airtel.in",
  "SBIN.NS": "sbi.co.in",
  "KOTAKBANK.NS": "kotak.com",
  "AXISBANK.NS": "axisbank.com",
  "LT.NS": "larsentoubro.com",
  "HINDUNILVR.NS": "hul.co.in",
  "BAJFINANCE.NS": "bajajfinserv.in",
  "BAJAJFINSV.NS": "bajajfinserv.in",
  "MARUTI.NS": "marutisuzuki.com",
  "TATAMOTORS.NS": "tatamotors.com",
  "TMPV.NS": "tatamotors.com",
  "TMCV.NS": "tatamotors.com",
  "M&M.NS": "mahindra.com",
  "SUNPHARMA.NS": "sunpharma.com",
  "WIPRO.NS": "wipro.com",
  "TECHM.NS": "techmahindra.com",
  "ASIANPAINT.NS": "asianpaints.com",
  "TITAN.NS": "titan.co.in",
  "BEL.NS": "bel-india.in",
  "NTPC.NS": "ntpc.co.in",
  "ONGC.NS": "ongcindia.com",
  "POWERGRID.NS": "powergrid.in",
  "COALINDIA.NS": "coalindia.in",
  "ADANIENT.NS": "adani.com",
  "ADANIPORTS.NS": "adaniports.com",
  "JSWSTEEL.NS": "jsw.in",
  "TATASTEEL.NS": "tatasteel.com",
  "HINDALCO.NS": "hindalco.com",
  "DRREDDY.NS": "drreddys.com",
  "CIPLA.NS": "cipla.com",
  "DIVISLAB.NS": "divislabs.com",
  "ULTRACEMCO.NS": "ultratechcement.com",
  "NESTLEIND.NS": "nestle.in",
  "ETERNAL.NS": "zomato.com",
  "INDIGO.NS": "goindigo.in",
  "APOLLOHOSP.NS": "apollohospitals.com",
  "DMART.NS": "dmartindia.com",
  "MCX.NS": "mcxindia.com",
  "BAJAJ-AUTO.NS": "bajajauto.com",
  "EICHERMOT.NS": "eichermotors.com",
  "HEROMOTOCO.NS": "heromotocorp.com",
  "TVSMOTOR.NS": "tvsmotor.com",
  "TATAPOWER.NS": "tatapower.com",
  "SIEMENS.NS": "siemens.com",
  "ABB.NS": "abb.com",
  "CGPOWER.NS": "cgglobal.com",
  "PIDILITIND.NS": "pidilite.com",
  "BRITANNIA.NS": "britannia.co.in",
  "DABUR.NS": "dabur.com",
  "VBL.NS": "varunbeverages.com",
  "DLF.NS": "dlf.in",
  "LODHA.NS": "lodhagroup.in",
  "OBEROIRLTY.NS": "oberoirealty.com",
  "PFC.NS": "pfcindia.com",
  "RECLTD.NS": "recindia.nic.in",
  "IRFC.NS": "irfc.co.in",
  "COFORGE.NS": "coforge.com",
  "PERSISTENT.NS": "persistent.com",
  "LTIM.NS": "ltimindtree.com",
  "IOC.NS": "iocl.com",
  "BPCL.NS": "bharatpetroleum.in",
  "GAIL.NS": "gailonline.com",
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

export default function SymbolLogo({
  symbol = "",
  name = "",
  domain = "",
  localSrc = "",
  size = 22,
  radius = 6,
}) {
  const [imgError, setImgError] = useState(false);

  let resolvedSrc = localSrc;
  if (!resolvedSrc) {
    if (symbol === "GC=F") resolvedSrc = "/images/gold-bullion.jpg";
    else if (symbol === "SI=F") resolvedSrc = "/images/silver-bullion.jpg";
    else {
      const dom = domain || COMPANY_DOMAINS[symbol];
      if (dom) {
        resolvedSrc = `https://www.google.com/s2/favicons?domain=${encodeURIComponent(dom)}&sz=64`;
      }
    }
  }

  const [c1, c2] = getColors(symbol || name || domain);
  const initials = getInitials(symbol, name);

  if (!resolvedSrc || imgError) {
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
      onError={() => setImgError(true)}
      style={{
        width: size,
        height: size,
        minWidth: size,
        borderRadius: radius,
        objectFit: "cover",
        background: "rgba(255, 255, 255, 0.06)",
        border: "1px solid rgba(148, 163, 184, 0.22)",
        flexShrink: 0,
      }}
    />
  );
}
