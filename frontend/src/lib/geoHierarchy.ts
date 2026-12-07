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
    type: "region",
    label: "Census region",
    shortLabel: "Region",
    idFormat: "1=Northeast, 2=Midwest, 3=South, 4=West",
    nestingNote: "Four Census regions (finest level for Census New Residential Sales & Construction).",
    backendSupportedToday: true,
    routeHref: "/explore/?geo=region:3",
  },
  {
    type: "census_division",
    label: "Census division",
    shortLabel: "Division",
    idFormat: "1–9 (New England to Pacific)",
    nestingNote: "Nine Census divisions nesting inside the 4 regions; FHFA HPI & NMDB published cleanly.",
    backendSupportedToday: true,
    routeHref: "/explore/?geo=census_division:9",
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
    type: "metro_division",
    label: "Metropolitan division",
    shortLabel: "Metro Div",
    idFormat: "5-digit OMB 2023 division code (37 divisions)",
    nestingNote: "Sub-divisions of the largest divided CBSAs; FHFA HPI & 33 NMDB performance series published without summing into parent CBSAs.",
    backendSupportedToday: true,
    routeHref: "/explore/?geo=metro_division:35614",
  },
  {
    type: "micro",
    label: "Micropolitan area",
    shortLabel: "Micro",
    idFormat: "5-digit OMB CBSA code",
    nestingNote: "Served via /api/v1/small-areas (ACS 1- & 5-year); member counties listed.",
    backendSupportedToday: true,
    routeHref: "/tracts/?small_type=micro",
  },
  {
    type: "county_subdivision",
    label: "Town / township (county subdivision)",
    shortLabel: "Town / MCD",
    idFormat: "10-digit GEOID (state 2 + county 3 + cousub 5)",
    nestingNote: "Nests in counties; ACS 5-year estimates by ACS release vintage.",
    backendSupportedToday: true,
    routeHref: "/tracts/?small_type=county_subdivision",
  },
  {
    type: "place",
    label: "City / place",
    shortLabel: "Place",
    idFormat: "7-digit GEOID (state 2 + place 5)",
    nestingNote: "Incorporated places and CDPs nest in a state only (places can cross county lines).",
    backendSupportedToday: true,
    routeHref: "/tracts/?small_type=place",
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
    label: "ZCTA (approximates ZIP code)",
    shortLabel: "ZCTA",
    idFormat: "5-digit Census ZCTA5",
    nestingNote: "USPS ZIP codes are delivery routes, not Census areas. ZCTAs cross county and state lines and never aggregate to counties.",
    backendSupportedToday: true,
    routeHref: "/zcta/",
  },
  {
    type: "zip",
    label: "ZIP code (USPS, FHFA index only)",
    shortLabel: "USPS ZIP5",
    idFormat: "5-digit USPS ZIP",
    nestingNote: "FHFA developmental 5-digit ZIP HPI only; never joined with Census ZCTA estimates.",
    backendSupportedToday: true,
    routeHref: "/zcta/?small_type=zip",
  },
  {
    type: "zip3",
    label: "3-digit ZIP (FHFA)",
    shortLabel: "USPS ZIP3",
    idFormat: "3-digit USPS ZIP prefix",
    nestingNote: "FHFA quarterly index; substituted metro/state values are flagged.",
    backendSupportedToday: true,
    routeHref: "/zcta/?small_type=zip3",
  },
  {
    type: "tract",
    label: "Census tract",
    shortLabel: "Tract",
    idFormat: "11-digit GEOID (state 2 + county 3 + tract 6)",
    nestingNote: "Nests within counties; 2010 and 2020 tract vintages are different areas and never spliced.",
    backendSupportedToday: true,
    routeHref: "/tracts/",
  },
  {
    type: "block_group",
    label: "Census block group",
    shortLabel: "Block group",
    idFormat: "12-digit GEOID",
    nestingNote: "Nests within tracts; ACS 5-year only with frequent high CVs (CV > 30% flagged).",
    backendSupportedToday: true,
    routeHref: "/tracts/?small_type=block_group",
  },
  {
    type: "permit_office",
    label: "Permit-issuing jurisdiction (BPS)",
    shortLabel: "Permit office",
    idFormat: "8-digit Census BPS survey ID",
    nestingNote: "Links to places, towns, and counties are relationships, not identities; includes Census imputation.",
    backendSupportedToday: true,
    routeHref: "/tracts/?small_type=permit_office",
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

export const CT_LEGACY_COUNTIES: Record<string, string> = {
  "09001": "Fairfield County (legacy, pre-2022)",
  "09003": "Hartford County (legacy, pre-2022)",
  "09005": "Litchfield County (legacy, pre-2022)",
  "09007": "Middlesex County (legacy, pre-2022)",
  "09009": "New Haven County (legacy, pre-2022)",
  "09011": "New London County (legacy, pre-2022)",
  "09013": "Tolland County (legacy, pre-2022)",
  "09015": "Windham County (legacy, pre-2022)",
};

export const CT_PLANNING_REGIONS: Record<string, string> = {
  "09110": "Capitol Planning Region (2022+)",
  "09120": "Greater Bridgeport Planning Region (2022+)",
  "09130": "Lower Connecticut River Valley Planning Region (2022+)",
  "09140": "Naugatuck Valley Planning Region (2022+)",
  "09150": "Northeastern Connecticut Planning Region (2022+)",
  "09160": "Northwest Hills Planning Region (2022+)",
  "09170": "South Central Connecticut Planning Region (2022+)",
  "09180": "Southeastern Connecticut Planning Region (2022+)",
  "09190": "Western Connecticut Planning Region (2022+)",
};

export const CENSUS_REGION_NAMES: Record<string, string> = {
  "1": "Northeast Census Region",
  "2": "Midwest Census Region",
  "3": "South Census Region",
  "4": "West Census Region",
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
      : geoType === "county" ||
          geoType === "county_subdivision" ||
          geoType === "place" ||
          geoType === "tract" ||
          geoType === "block_group" ||
          geoType === "permit_office" ||
          geoType.startsWith("school_district")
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

  if ((geoType === "tract" || geoType === "block_group" || geoType === "county_subdivision") && geoId.length >= 5) {
    const countyFips = geoId.slice(0, 5);
    const ctLabel = CT_PLANNING_REGIONS[countyFips] ?? CT_LEGACY_COUNTIES[countyFips];
    nodes.push({
      label: ctLabel ? `${ctLabel} (${countyFips})` : `County ${countyFips}`,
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
      href: `/tracts/?small_type=tract&geo=tract:${tractId}`,
      geoType: "tract",
      geoId: tractId,
    });
  }

  if ((geoType === "county" || geoType === "metro_division") && metros && metros.length > 0) {
    const m = metros[0];
    nodes.push({
      label: `${m.cbsa_title} (CBSA ${m.cbsa})`,
      geoKey: `metro:${m.cbsa}`,
      href: `/explore/?geo=metro:${m.cbsa}`,
      geoType: "metro",
      geoId: m.cbsa,
    });
  }
  if (geoType === "metro_division") {
    warnings.push("Metropolitan division: member counties listed; NMDB division series are not combined into parent metro totals.");
  }

  if (geoType === "zcta") {
    warnings.push("ZCTA (approximates USPS ZIP): ZCTAs cross county and state boundaries and never aggregate to counties.");
  } else if (geoType === "zip" || geoType === "zip3") {
    warnings.push("USPS ZIP delivery code (FHFA House Price Index only); never conflated or joined with Census ZCTAs.");
  } else if (geoType === "place") {
    warnings.push("Incorporated places and CDPs nest in a state only and can cross county boundaries.");
  } else if (geoType === "permit_office") {
    warnings.push("Permit-issuing jurisdiction (Census BPS survey ID); overlaps with places and counties are relationships, not identities.");
  } else if (geoType === "metro" || geoType === "micro") {
    warnings.push("CBSAs can span multiple states (OMB 2023 delineation).");
  } else if (geoType.startsWith("school_district")) {
    warnings.push("School districts can cross county boundaries; attendance zones are distinct from district boundaries.");
  } else if ((geoType === "county" || geoType === "tract" || geoType === "block_group") && stateFips === "09") {
    const cty = geoId.slice(0, 5);
    if (CT_LEGACY_COUNTIES[cty]) {
      warnings.push("Connecticut legacy county code (09001–09015, pre-2022): cannot be spliced with 2022+ Planning Regions (09110–09190).");
    } else if (CT_PLANNING_REGIONS[cty]) {
      warnings.push("Connecticut Planning Region (09110–09190, 2022+): replaced legacy counties (09001–09015); historical series are not spliced.");
    } else {
      warnings.push("Connecticut replaced legacy counties (09001–09015) with planning regions (09110–09190) in 2022; series are not spliced.");
    }
  }

  const targetRoute =
    geoType === "zcta" || geoType === "zip" || geoType === "zip3"
      ? `/zcta/?small_type=${geoType}&geo=${geoType}:${geoId}`
      : geoType === "tract" ||
          geoType === "block_group" ||
          geoType === "micro" ||
          geoType === "county_subdivision" ||
          geoType === "place" ||
          geoType === "permit_office"
        ? `/tracts/?small_type=${geoType}&geo=${geoType}:${geoId}`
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

/** Route any canonical or small-area geoKey (`type:id`) to the page that serves it. */
export function geoHrefForExtendedKey(geoKey: string): string {
  const [geoType, geoId] = geoKey.split(":", 2);
  if (!geoType || !geoId) return "/explore/";
  if (geoType === "zcta" || geoType === "zip" || geoType === "zip3") {
    return `/zcta/?small_type=${geoType}&geo=${geoType}:${geoId}`;
  }
  if (
    geoType === "tract" ||
    geoType === "block_group" ||
    geoType === "micro" ||
    geoType === "county_subdivision" ||
    geoType === "place" ||
    geoType === "permit_office"
  ) {
    return `/tracts/?small_type=${geoType}&geo=${geoType}:${geoId}`;
  }
  if (geoType === "parcel") return `/parcels/?geo=parcel:${geoId}`;
  return `/explore/?geo=${geoType}:${geoId}`;
}
