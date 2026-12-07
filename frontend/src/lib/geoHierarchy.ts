import { GEO_TYPE_LABEL } from "@/lib/format";
import type { ExtendedGeoType } from "@/types/api";

export interface GeoLevelMeta {
  type: ExtendedGeoType;
  label: string;
  shortLabel: string;
  idFormat: string;
  nestingNote: string;
  backendSupportedToday: boolean;
  routeHref: string;
}

export const GEO_HIERARCHY_LEVELS: GeoLevelMeta[] = [
  {
    type: "nation",
    label: "Nation",
    shortLabel: "U.S.",
    idFormat: "1 (United States)",
    nestingNote: "Top-level U.S. aggregate.",
    backendSupportedToday: true,
    routeHref: "/explore/?geo=nation:1",
  },
  {
    type: "state",
    label: "State & D.C. / PR",
    shortLabel: "State",
    idFormat: "2-digit FIPS (e.g., 02 AK, 15 HI, 48 TX)",
    nestingNote: "All 50 states, District of Columbia, and Puerto Rico (where published).",
    backendSupportedToday: true,
    routeHref: "/map/?map_geo=state",
  },
  {
    type: "metro",
    label: "Metropolitan area (CBSA)",
    shortLabel: "Metro",
    idFormat: "5-digit OMB CBSA code (2023 vintage)",
    nestingNote: "Crosses state lines in multi-state metros; kept distinct from 2020 vintage.",
    backendSupportedToday: true,
    routeHref: "/map/?map_geo=metro",
  },
  {
    type: "micropolitan",
    label: "Micropolitan area",
    shortLabel: "Micro",
    idFormat: "5-digit OMB CBSA code",
    nestingNote: "Delineation held; awaiting backend exposure (Decision 25).",
    backendSupportedToday: false,
    routeHref: "/coverage/",
  },
  {
    type: "county",
    label: "County / equivalent",
    shortLabel: "County",
    idFormat: "5-digit FIPS (state + county, incl. CT planning regions)",
    nestingNote: "CT planning regions replaced legacy counties in 2022 ACS/PEP; not spliced.",
    backendSupportedToday: true,
    routeHref: "/map/?map_geo=county",
  },
  {
    type: "zcta",
    label: "ZCTA (approximates ZIP)",
    shortLabel: "ZCTA",
    idFormat: "5-digit Census ZCTA5",
    nestingNote: "USPS ZIP codes are mail routes, not areas. ZCTAs cross county and state lines and never aggregate to counties.",
    backendSupportedToday: false,
    routeHref: "/zcta/",
  },
  {
    type: "tract",
    label: "Census tract",
    shortLabel: "Tract",
    idFormat: "11-digit GEOID (state 2 + county 3 + tract 6)",
    nestingNote: "Nests within counties; redrawn every decade (2020 tracts do not splice to 2010).",
    backendSupportedToday: false,
    routeHref: "/tracts/",
  },
  {
    type: "block_group",
    label: "Census block group",
    shortLabel: "Block group",
    idFormat: "12-digit GEOID",
    nestingNote: "Nests within tracts; high sampling error (CV > 30% common). Deferred until tracts are live.",
    backendSupportedToday: false,
    routeHref: "/tracts/",
  },
  {
    type: "school_district_unified",
    label: "Unified school district",
    shortLabel: "Unified SD",
    idFormat: "7-digit NCES LEAID (state 2 + district 5)",
    nestingNote: "Crosses county boundaries; ACS values describe residents, not student enrollment or outcomes.",
    backendSupportedToday: true,
    routeHref: "/school-districts/",
  },
  {
    type: "school_district_elementary",
    label: "Elementary school district",
    shortLabel: "Elem. SD",
    idFormat: "7-digit NCES LEAID",
    nestingNote: "Crosses county boundaries; overlaps secondary districts.",
    backendSupportedToday: true,
    routeHref: "/school-districts/",
  },
  {
    type: "school_district_secondary",
    label: "Secondary school district",
    shortLabel: "Sec. SD",
    idFormat: "7-digit NCES LEAID",
    nestingNote: "Crosses county boundaries; overlaps elementary districts.",
    backendSupportedToday: true,
    routeHref: "/school-districts/",
  },
  {
    type: "attendance_zone",
    label: "School attendance zone",
    shortLabel: "Zone",
    idFormat: "School catchment ID",
    nestingNote: "Blocked pending Owner Decisions 16 & 23 (no current national public source; steering risk).",
    backendSupportedToday: false,
    routeHref: "/school-districts/",
  },
  {
    type: "parcel",
    label: "Parcel / tax lot",
    shortLabel: "Parcel",
    idFormat: "Jurisdiction APN / Parcel ID",
    nestingNote: "Requires authorized jurisdiction or licensed feed; nationwide bulk exceeds 20 GiB storage budget.",
    backendSupportedToday: false,
    routeHref: "/parcels/",
  },
];

export const US_STATE_NAMES: Record<string, string> = {
  "01": "Alabama", "02": "Alaska", "04": "Arizona", "05": "Arkansas", "06": "California",
  "08": "Colorado", "09": "Connecticut", "10": "Delaware", "11": "District of Columbia",
  "12": "Florida", "13": "Georgia", "15": "Hawaii", "16": "Idaho", "17": "Illinois",
  "18": "Indiana", "19": "Iowa", "20": "Kansas", "21": "Kentucky", "22": "Louisiana",
  "23": "Maine", "24": "Maryland", "25": "Massachusetts", "26": "Michigan", "27": "Minnesota",
  "28": "Mississippi", "29": "Missouri", "30": "Montana", "31": "Nebraska", "32": "Nevada",
  "33": "New Hampshire", "34": "New Jersey", "35": "New Mexico", "36": "New York",
  "37": "North Carolina", "38": "North Dakota", "39": "Ohio", "40": "Oklahoma", "41": "Oregon",
  "42": "Pennsylvania", "44": "Rhode Island", "45": "South Carolina", "46": "South Dakota",
  "47": "Tennessee", "48": "Texas", "49": "Utah", "50": "Vermont", "51": "Virginia",
  "53": "Washington", "54": "West Virginia", "55": "Wisconsin", "56": "Wyoming", "72": "Puerto Rico",
};

export interface BreadcrumbNode {
  label: string;
  geoKey: string | null;
  href: string;
  geoType: ExtendedGeoType;
  geoId: string;
}

/** Build deterministic parent hierarchy breadcrumbs without inventing unverified nesting. */
export function buildGeoBreadcrumbs(
  geoType: ExtendedGeoType,
  geoId: string,
  geoName?: string | null,
  metros?: { cbsa: string; cbsa_title: string }[],
): { nodes: BreadcrumbNode[]; warnings: string[] } {
  const nodes: BreadcrumbNode[] = [
    { label: "United States", geoKey: "nation:1", href: "/explore/?geo=nation:1", geoType: "nation", geoId: "1" },
  ];
  const warnings: string[] = [];

  if (geoType === "nation") {
    return { nodes, warnings };
  }

  const stateFips =
    geoType === "state"
      ? geoId.slice(0, 2)
      : geoType === "county" || geoType === "tract" || geoType === "block_group" || geoType.startsWith("school_district")
        ? geoId.slice(0, 2)
        : null;

  if (stateFips && US_STATE_NAMES[stateFips] && geoType !== "state") {
    nodes.push({
      label: `${US_STATE_NAMES[stateFips]} (${stateFips})`,
      geoKey: `state:${stateFips}`,
      href: `/explore/?geo=state:${stateFips}`,
      geoType: "state",
      geoId: stateFips,
    });
  }

  if ((geoType === "tract" || geoType === "block_group") && geoId.length >= 5) {
    const countyFips = geoId.slice(0, 5);
    nodes.push({
      label: `County ${countyFips}`,
      geoKey: `county:${countyFips}`,
      href: `/explore/?geo=county:${countyFips}`,
      geoType: "county",
      geoId: countyFips,
    });
  }

  if (geoType === "block_group" && geoId.length >= 11) {
    const tractId = geoId.slice(0, 11);
    nodes.push({
      label: `Tract ${tractId}`,
      geoKey: `tract:${tractId}`,
      href: `/tracts/?geo=tract:${tractId}`,
      geoType: "tract",
      geoId: tractId,
    });
  }

  if (geoType === "county" && metros && metros.length > 0) {
    const m = metros[0];
    nodes.push({
      label: `${m.cbsa_title} (CBSA ${m.cbsa})`,
      geoKey: `metro:${m.cbsa}`,
      href: `/explore/?geo=metro:${m.cbsa}`,
      geoType: "metro",
      geoId: m.cbsa,
    });
  }

  if (geoType === "zcta") {
    warnings.push("ZCTA (approximates USPS ZIP): ZCTAs cross county and state boundaries and never aggregate to counties.");
  } else if (geoType === "metro") {
    warnings.push("Metropolitan CBSAs can span multiple states (OMB 2023 delineation).");
  } else if (geoType.startsWith("school_district")) {
    warnings.push("School districts can cross county boundaries; attendance zones are distinct from district boundaries.");
  } else if (geoType === "county" && stateFips === "09") {
    warnings.push("Connecticut replaced legacy counties (09001–09015) with planning regions (09110–09190) in 2022; series are not spliced.");
  }

  const targetRoute =
    geoType === "zcta"
      ? `/zcta/?geo=zcta:${geoId}`
      : geoType === "tract" || geoType === "block_group"
        ? `/tracts/?geo=${geoType}:${geoId}`
        : geoType === "parcel"
          ? `/parcels/?geo=parcel:${geoId}`
          : `/explore/?geo=${geoType}:${geoId}`;

  nodes.push({
    label: geoName ?? `${GEO_TYPE_LABEL[geoType] ?? geoType} ${geoId}`,
    geoKey: `${geoType}:${geoId}`,
    href: targetRoute,
    geoType,
    geoId,
  });

  return { nodes, warnings };
}
