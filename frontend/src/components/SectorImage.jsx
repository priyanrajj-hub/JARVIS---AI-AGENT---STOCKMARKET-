import React from "react";

const SECTOR_NAME_TO_ID = {
  "financial services": "financial_services",
  "information technology": "information_technology",
  automobile: "automobile",
  healthcare: "healthcare",
  fmcg: "fmcg",
  "metals & mining": "metals_mining",
  "oil, gas & fuels": "oil_gas_fuels",
  "consumer services": "consumer_services",
  services: "services",
  power: "power",
  "construction materials": "construction_materials",
  "consumer durables": "consumer_durables",
  telecommunication: "telecommunication",
  construction: "construction",
  "capital goods": "capital_goods",
};

export default function SectorImage({ sectorId = "", sectorName = "", size = 32, radius = 8 }) {
  const resolvedId =
    sectorId || SECTOR_NAME_TO_ID[(sectorName || "").trim().toLowerCase()] || "financial_services";

  return (
    <img
      src={`/images/sectors/${resolvedId}.svg`}
      alt={sectorName || resolvedId}
      width={size}
      height={size}
      loading="lazy"
      style={{
        width: size,
        height: size,
        minWidth: size,
        borderRadius: radius,
        objectFit: "cover",
        flexShrink: 0,
        boxShadow: "0 2px 8px rgba(0, 0, 0, 0.35)",
      }}
    />
  );
}
