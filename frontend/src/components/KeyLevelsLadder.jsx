import React from "react";

export default function KeyLevelsLadder({ snapshot }) {
  if (!snapshot) return null;
  const cpr = snapshot.cpr || {};
  const orb = snapshot.orb || {};
  const sr = snapshot.sr_zones || {};
  const ltp = snapshot.price;

  const levels = [
    cpr.s2 && { label: "S2", price: cpr.s2, color: "var(--red)" },
    cpr.s1 && { label: "S1", price: cpr.s1, color: "var(--red)" },
    cpr.pdl && { label: "PDL", price: cpr.pdl, color: "var(--amber)" },
    sr.support?.[0] && { label: "SUP ZONE", price: sr.support[0].mid, color: "var(--green)" },
    cpr.bc && { label: "CPR BC", price: cpr.bc, color: "var(--cyan)" },
    cpr.pivot && { label: "PIVOT", price: cpr.pivot, color: "#60a5fa" },
    cpr.tc && { label: "CPR TC", price: cpr.tc, color: "var(--cyan)" },
    { label: "VWAP", price: snapshot.vwap, color: "var(--amber)" },
    orb.orb30_high && { label: "ORB30 HI", price: orb.orb30_high, color: "#a855f7" },
    sr.resistance?.[0] && { label: "RES ZONE", price: sr.resistance[0].mid, color: "var(--red)" },
    cpr.pdh && { label: "PDH", price: cpr.pdh, color: "var(--amber)" },
    cpr.r1 && { label: "R1", price: cpr.r1, color: "var(--green)" },
    cpr.r2 && { label: "R2", price: cpr.r2, color: "var(--green)" },
    { label: "LIVE LTP", price: ltp, color: "#ffffff", isLtp: true },
  ]
    .filter(Boolean)
    .sort((a, b) => a.price - b.price);

  return (
    <div style={{ background: "var(--bg-root)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
      <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", marginBottom: 6 }}>
        Intraday Price Ladder (Support → CPR / VWAP → Resistance)
      </div>
      <div style={{ display: "flex", gap: 5, overflowX: "auto", paddingBottom: 2 }}>
        {levels.map((lv, idx) => (
          <div
            key={`${lv.label}-${idx}`}
            style={{
              padding: "4px 7px",
              borderRadius: 5,
              border: `1px solid ${lv.isLtp ? "var(--cyan)" : "var(--border)"}`,
              background: lv.isLtp ? "var(--cyan-soft)" : "var(--bg-panel)",
              whiteSpace: "nowrap",
              flexShrink: 0,
            }}
          >
            <div style={{ fontSize: 9, color: lv.color, fontWeight: 800 }}>{lv.label}</div>
            <div className="mono" style={{ fontSize: 11, fontWeight: 700 }}>{lv.price}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
