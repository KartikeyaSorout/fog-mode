from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote

from .north_india_data import IST

# City slugs for bus OTAs keyed by station code or city name
CITY_SLUG_MAP: dict[str, str] = {
    "NDLS": "delhi",
    "DLI": "delhi",
    "ANVT": "delhi",
    "NZM": "delhi",
    "DELHI": "delhi",
    "ISBT KASHMIRI GATE": "delhi",
    "MAJNU KA TILA": "delhi",
    "DHAULA KUAN": "delhi",
    "ISBT ANAND VIHAR": "delhi",
    "ISBT SARAI KALE KHAN": "delhi",
    "JP": "jaipur",
    "SINDHI CAMP ISBT": "jaipur",
    "JAIPUR": "jaipur",
    "CDG": "chandigarh",
    "CHANDIGARH": "chandigarh",
    "DDN": "dehradun",
    "DEHRADUN": "dehradun",
    "LKO": "lucknow",
    "LJN": "lucknow",
    "LUCKNOW": "lucknow",
    "CNB": "kanpur",
    "JHAKARKATI BUS STAND": "kanpur",
    "KANPUR": "kanpur",
    "AGC": "agra",
    "IDGAH BUS STAND AGRA": "agra",
    "ISBT AGRA": "agra",
    "AGRA": "agra",
    "BSB": "varanasi",
    "VARANASI": "varanasi",
    "PRYJ": "allahabad",
    "ALD": "allahabad",
    "PRAYAGRAJ": "allahabad",
    "ALLAHABAD JN": "allahabad",
    "PNBE": "patna",
    "RJPB": "patna",
    "PATNA": "patna",
    "BPL": "bhopal",
    "HBJ": "bhopal",
    "RKMP": "bhopal",
    "BHOPAL": "bhopal",
    "ADI": "ahmedabad",
    "GNC": "gandhinagar",
    "AHMEDABAD": "ahmedabad",
    "SBC": "bangalore",
    "BENGALURU": "bangalore",
    "SC": "hyderabad",
    "HYDERABAD": "hyderabad",
    "PUNE": "pune",
    "BDTS": "mumbai",
    "BCT": "mumbai",
    "MMCT": "mumbai",
    "BVI": "mumbai",
    "CSTM": "mumbai",
    "CSMT": "mumbai",
    "MUMBAI": "mumbai",
    "DEE": "delhi",
    "DEC": "delhi",
    "NEW DELHI": "delhi",
    "DELHI CANTT": "delhi",
    "DELHI SARAI ROHILLA": "delhi",
    "ANAND VIHAR TERMINAL": "delhi",
    "HAZRAT NIZAMUDDIN": "delhi",
    "GGN": "gurugram",
    "GURUGRAM": "gurugram",
    "ASR": "amritsar",
    "AMRITSAR": "amritsar",
    "UMB": "ambala",
    "AMBALA": "ambala",
    "SVDK": "katra",
    "JAT": "jammu",
    "JAMMU": "jammu",
    "JAMMU TAWI": "jammu",
    "HW": "haridwar",
    "HARIDWAR": "haridwar",
    "RKSH": "rishikesh",
    "RISHIKESH": "rishikesh",
    "KLK": "shimla",
    "SHIMLA": "shimla",
    "MANALI": "manali",
    "INDB": "indore",
    "INDORE": "indore",
    "ST": "surat",
    "SURAT": "surat",
    "RJT": "rajkot",
    "RAJKOT": "rajkot",
    "UDZ": "udaipur",
    "UDAIPUR": "udaipur",
    "JU": "jodhpur",
    "JODHPUR": "jodhpur",
    "GKP": "gorakhpur",
    "GORAKHPUR": "gorakhpur",
    "HWH": "kolkata",
    "SDAH": "kolkata",
    "KOAA": "kolkata",
    "KOLKATA": "kolkata",
    "MAS": "chennai",
    "MS": "chennai",
    "CHENNAI": "chennai",
    "MAO": "goa",
    "GOA": "goa",
}

# Verified live AbhiBus route URLs (/buses/{id}/{From}-{To}) replacing 404 *-to-*-bus-tickets slugs
ABHIBUS_ROUTES_MAP: dict[tuple[str, str], str] = {
    ("hyderabad", "bangalore"): "/buses/1/Hyderabad-Bangalore",
    ("bangalore", "hyderabad"): "/buses/10/Bangalore-Hyderabad",
    ("ahmedabad", "rajkot"): "/buses/103/Ahmedabad-Rajkot",
    ("ahmedabad", "jaipur"): "/buses/106/Ahmedabad-Jaipur",
    ("delhi", "lucknow"): "/buses/107/Delhi-Lucknow",
    ("delhi", "manali"): "/buses/108/Delhi-Manali",
    ("hyderabad", "pune"): "/buses/11/Hyderabad-Pune",
    ("pune", "nagpur"): "/buses/111/Pune-Nagpur",
    ("jaipur", "delhi"): "/buses/120/Jaipur-Delhi",
    ("hyderabad", "nagpur"): "/buses/13/Hyderabad-Nagpur",
    ("chandigarh", "delhi"): "/buses/131/Chandigarh-Delhi",
    ("chandigarh", "manali"): "/buses/132/Chandigarh-Manali",
    ("indore", "bhopal"): "/buses/139/Indore-Bhopal",
    ("indore", "ahmedabad"): "/buses/141/Indore-Ahmedabad",
    ("delhi", "ambala"): "/buses/1440/Delhi-Ambala",
    ("bangalore", "mumbai"): "/buses/15/Bangalore-Mumbai",
    ("bangalore", "goa"): "/buses/16/Bangalore-Goa",
    ("bangalore", "vijayawada"): "/buses/17/Bangalore-Vijayawada",
    ("lucknow", "delhi"): "/buses/189/Lucknow-Delhi",
    ("bangalore", "pune"): "/buses/19/Bangalore-Pune",
    ("delhi", "varanasi"): "/buses/19024/Delhi-Varanasi",
    ("bangalore", "chennai"): "/buses/2/Bangalore-Chennai",
    ("nagpur", "pune"): "/buses/221/Nagpur-Pune",
    ("chennai", "bangalore"): "/buses/23/Chennai-Bangalore",
    ("chennai", "coimbatore"): "/buses/24/Chennai-Coimbatore",
    ("chennai", "hyderabad"): "/buses/25/Chennai-Hyderabad",
    ("hyderabad", "goa"): "/buses/254/Hyderabad-Goa",
    ("hyderabad", "chennai"): "/buses/3/Hyderabad-Chennai",
    ("chennai", "madurai"): "/buses/30/Chennai-Madurai",
    ("ahmedabad", "indore"): "/buses/312/Ahmedabad-Indore",
    ("delhi", "ahmedabad"): "/buses/33/Delhi-Ahmedabad",
    ("delhi", "ajmer"): "/buses/34/Delhi-Ajmer",
    ("delhi", "amritsar"): "/buses/35/Delhi-Amritsar",
    ("delhi", "chandigarh"): "/buses/36/Delhi-Chandigarh",
    ("coimbatore", "bangalore"): "/buses/365/Coimbatore-Bangalore",
    ("coimbatore", "chennai"): "/buses/366/Coimbatore-Chennai",
    ("delhi", "dehradun"): "/buses/37/Delhi-Dehradun",
    ("delhi", "haridwar"): "/buses/38/Delhi-Haridwar",
    ("dehradun", "delhi"): "/buses/385/Dehradun-Delhi",
    ("delhi", "jaipur"): "/buses/39/Delhi-Jaipur",
    ("delhi", "rishikesh"): "/buses/413/Delhi-Rishikesh",
    ("delhi", "shimla"): "/buses/415/Delhi-Shimla",
    ("mumbai", "ahmedabad"): "/buses/43/Mumbai-Ahmedabad",
    ("mumbai", "goa"): "/buses/45/Mumbai-Goa",
    ("mumbai", "hyderabad"): "/buses/46/Mumbai-Hyderabad",
    ("mumbai", "pune"): "/buses/47/Mumbai-Pune",
    ("pune", "bangalore"): "/buses/54/Pune-Bangalore",
    ("pune", "goa"): "/buses/55/Pune-Goa",
    ("pune", "mumbai"): "/buses/57/Pune-Mumbai",
    ("delhi", "gorakhpur"): "/buses/6116/Delhi-Gorakhpur",
    ("hyderabad", "vijayawada"): "/buses/7/Hyderabad-Vijayawada",
    ("vijayawada", "hyderabad"): "/buses/79/Vijayawada-Hyderabad",
    ("hyderabad", "mumbai"): "/buses/9/Hyderabad-Mumbai",
    ("udaipur", "jaipur"): "/buses/914/Udaipur-Jaipur",
    ("jaipur", "ahmedabad"): "/buses/94/Jaipur-Ahmedabad",
    ("bhopal", "indore"): "/buses/945/Bhopal-Indore",
    ("kolkata", "digha"): "/buses/9903/Kolkata-Digha",
    ("kolkata", "siliguri"): "/buses/9914/Kolkata-Siliguri",
}

ABHIBUS_CITY_PAGES: set[str] = {
    "ahmedabad", "bangalore", "bhopal", "chandigarh", "chennai", "coimbatore",
    "delhi", "goa", "gorakhpur", "hyderabad", "indore", "jaipur", "jodhpur",
    "kolkata", "lucknow", "madurai", "manali", "mumbai", "pune", "rajkot",
    "shimla", "surat", "udaipur", "vijayawada",
}


def _abhibus_url(src_slug: str, dst_slug: str) -> str:
    path = ABHIBUS_ROUTES_MAP.get((src_slug, dst_slug))
    if path:
        return f"https://www.abhibus.com{path}"
    if dst_slug in ABHIBUS_CITY_PAGES:
        return f"https://www.abhibus.com/bus/{dst_slug}-bus-tickets"
    if src_slug in ABHIBUS_CITY_PAGES:
        return f"https://www.abhibus.com/bus/{src_slug}-bus-tickets"
    return "https://www.abhibus.com/bus-ticket-booking"


_STATION_SUFFIXES = (
    " jn", " junction", " cantt", " cantonment", " central", " terminal",
    " terminus", " charbagh", " city", " town", " term",
)


def _city_slug(raw: str) -> str:
    key = (raw or "").strip().upper()
    if key in CITY_SLUG_MAP:
        return CITY_SLUG_MAP[key]
    low = "".join(ch if ch.isalnum() or ch == " " else " " for ch in (raw or "").lower()).strip()
    low = " ".join(low.split())
    for suf in _STATION_SUFFIXES:
        if low.endswith(suf):
            stripped = low[: -len(suf)].strip()
            if stripped.upper() in CITY_SLUG_MAP:
                return CITY_SLUG_MAP[stripped.upper()]
            low = stripped
            break
    if low.upper() in CITY_SLUG_MAP:
        return CITY_SLUG_MAP[low.upper()]
    first = "-".join(low.split()[:2]) if low else "delhi"
    return first


def estimate_train_base_fare(distance_km: int, train_type: str = "Exp", travel_class: str = "3A") -> int:
    """
    Estimate Indian Railways base fare from route distance & train category
    (for display/comparison when live OTA quote API is not connected).
    """
    dist = max(80, int(distance_km or 280))
    t = (train_type or "").upper()
    is_prem = any(k in t for k in ("RAJ", "SHTB", "VANDE", "DUR", "TEJAS"))
    per_km = {
        "2S": 0.45,
        "SL": 0.72,
        "CC": 1.75 if is_prem else 1.35,
        "3A": 2.05 if is_prem else 1.75,
        "2A": 2.95 if is_prem else 2.55,
    }.get(travel_class, 1.75)
    min_fare = {"2S": 120, "SL": 220, "CC": 480, "3A": 550, "2A": 820}.get(travel_class, 500)
    raw = max(min_fare, int(round((dist * per_km) / 5.0) * 5))
    return raw


def build_ota_comparison(
    mode: str,
    service_id: str,
    from_code: str,
    to_city_or_code: str,
    base_fare_inr: int,
    dep_iso: str | None = None,
    from_hub: str = "",
) -> dict[str, Any]:
    """
    Build Skyscanner-style multi-platform fare comparison & deep-link redirect URLs
    across IRCTC, EaseMyTrip, MakeMyTrip, Goibibo, ixigo, ConfirmTkt, redBus, AbhiBus, Paytm.
    """
    dt = datetime.now(IST)
    if dep_iso:
        try:
            dt = datetime.fromisoformat(dep_iso.replace("Z", "+00:00")).astimezone(IST)
        except Exception:
            pass

    d_iso = dt.strftime("%Y-%m-%d")
    d_ddmmyyyy = dt.strftime("%d%m%Y")
    d_yyyymmdd = dt.strftime("%Y%m%d")
    d_redbus = dt.strftime("%d-%b-%Y")

    src = (from_code or "NDLS").strip().upper()
    dst = (to_city_or_code or "JP").strip().upper()
    # If to_city_or_code looks like a full city name, keep a compact station code guess for URLs
    dst_code = dst if (len(dst) <= 5 and dst.isalpha()) else {
        "CHANDIGARH": "CDG",
        "CHANDIGARH JN": "CDG",
        "JAIPUR": "JP",
        "JAIPUR JN": "JP",
        "DEHRADUN": "DDN",
        "LUCKNOW": "LKO",
        "LUCKNOW CHARBAGH": "LKO",
        "KANPUR": "CNB",
        "KANPUR CENTRAL": "CNB",
        "DELHI": "NDLS",
        "NEW DELHI": "NDLS",
        "AGRA": "AGC",
        "AGRA CANTT": "AGC",
        "VARANASI": "BSB",
        "VARANASI JN": "BSB",
        "PRAYAGRAJ": "PRYJ",
        "ALLAHABAD JN": "ALD",
        "PATNA": "PNBE",
        "PATNA JN": "PNBE",
        "BHOPAL": "BPL",
        "BHOPAL JN": "BPL",
        "RANI KAMALAPATI": "RKMP",
        "AMRITSAR": "ASR",
        "AMRITSAR JN": "ASR",
        "MUMBAI": "MMCT",
        "MUMBAI CENTRAL": "MMCT",
        "MUMBAI BANDRA TERMINUS": "BDTS",
        "AHMEDABAD": "ADI",
        "AHMEDABAD JN": "ADI",
        "PUNE": "PUNE",
        "PUNE JN": "PUNE",
        "BENGALURU": "SBC",
        "HYDERABAD": "SC",
    }.get(dst, dst[:4])

    base = max(150, int(base_fare_inr or 750))
    src_slug = _city_slug(from_hub or src)
    dst_slug = _city_slug(to_city_or_code)
    same_city = src_slug == dst_slug
    offers: list[dict[str, Any]] = []

    if mode == "train":
        is_ac = base >= 500
        irctc_fee = 35 if is_ac else 18
        pg_fee = max(10, int(round(base * 0.012)))
        train_num = "".join(ch for ch in str(service_id) if ch.isdigit())
        ixigo_url = (
            f"https://www.ixigo.com/trains/{train_num}"
            if train_num
            else "https://www.ixigo.com/trains"
        )
        emt_train_url = (
            f"https://www.easemytrip.com/railways/{train_num}-train/"
            if train_num
            else (
                f"https://www.easemytrip.com/railways/{src_slug}-to-{dst_slug}-train-tickets/"
                if not same_city
                else "https://www.easemytrip.com/railways/"
            )
        )
        goibibo_train_url = (
            f"https://www.goibibo.com/trains/{src_slug}-to-{dst_slug}-trains/"
            if not same_city
            else "https://www.goibibo.com/trains/"
        )
        mmt_train_url = (
            f"https://www.makemytrip.com/railways/listing?date={d_yyyymmdd}"
            f"&srcStn={quote(src)}&destStn={quote(dst_code)}"
            f"&srcName={quote(src_slug.replace('-', ' ').title())}&destName={quote(dst_slug.replace('-', ' ').title())}"
        )
        offers = [
            {
                "provider": "EaseMyTrip",
                "tag": "Zero Convenience Fee",
                "base_fare_inr": base,
                "fee_inr": 0,
                "discount_inr": 0,
                "total_inr": base,
                "perk": "Rs.0 convenience fee on train bookings",
                "redirect_url": emt_train_url,
            },
            {
                "provider": "IRCTC",
                "tag": "Official Portal",
                "base_fare_inr": base,
                "fee_inr": irctc_fee + pg_fee,
                "discount_inr": 0,
                "total_inr": base + irctc_fee + pg_fee,
                "perk": "Direct Indian Railways inventory & CURR_AVBL",
                "redirect_url": "https://www.irctc.co.in/nget/train-search",
            },
            {
                "provider": "ixigo",
                "tag": "Free Cancel Option",
                "base_fare_inr": base,
                "fee_inr": 25,
                "discount_inr": 0,
                "total_inr": base + 25,
                "perk": "Zero PG fee on UPI + instant refund option",
                "redirect_url": ixigo_url,
            },
            {
                "provider": "Goibibo",
                "tag": "UPI Offer",
                "base_fare_inr": base,
                "fee_inr": 35,
                "discount_inr": 15,
                "total_inr": base + 20,
                "perk": "goCash / UPI checkout discount",
                "redirect_url": goibibo_train_url,
            },
            {
                "provider": "ConfirmTkt",
                "tag": "Alternate Routes",
                "base_fare_inr": base,
                "fee_inr": 30,
                "discount_inr": 0,
                "total_inr": base + 30,
                "perk": "Waitlist confirmation prediction & same-train splits",
                "redirect_url": f"https://www.confirmtkt.com/rbooking/trains/from/{quote(src)}/to/{quote(dst_code)}/{d_iso}",
            },
            {
                "provider": "MakeMyTrip",
                "tag": "Trip Guarantee",
                "base_fare_inr": base,
                "fee_inr": 40,
                "discount_inr": 0,
                "total_inr": base + 40,
                "perk": "Optional Trip Guarantee upgrade on waitlisted seats",
                "redirect_url": mmt_train_url,
            },
        ]
    else:
        abhibus_url = _abhibus_url(src_slug, dst_slug)
        emt_bus_url = (
            f"https://www.easemytrip.com/bus/{src_slug}-to-{dst_slug}-bus-tickets/"
            if not same_city
            else "https://www.easemytrip.com/bus/"
        )
        redbus_url = (
            f"https://www.redbus.in/bus-tickets/{src_slug}-to-{dst_slug}"
            f"?fromCityName={quote(src_slug.replace('-', ' ').title())}"
            f"&toCityName={quote(dst_slug.replace('-', ' ').title())}&onward={d_redbus}"
        )
        paytm_bus_url = (
            f"https://tickets.paytm.com/bus/{src_slug}-to-{dst_slug}-booking"
            if not same_city
            else "https://tickets.paytm.com/bus/"
        )
        goibibo_bus_url = (
            f"https://www.goibibo.com/buses/{src_slug}-to-{dst_slug}-bus-tickets/"
            if not same_city
            else "https://www.goibibo.com/bus/"
        )
        mmt_bus_url = (
            f"https://www.makemytrip.com/bus-tickets/{src_slug}-{dst_slug}-bus.html"
            if not same_city
            else "https://www.makemytrip.com/bus-tickets/"
        )
        offers = [
            {
                "provider": "AbhiBus",
                "tag": "Winter Promo",
                "base_fare_inr": base,
                "fee_inr": 0,
                "discount_inr": 50 if base >= 700 else 25,
                "total_inr": max(150, base - (50 if base >= 700 else 25)),
                "perk": "Instant bus promo + state RTC Volvo inventory",
                "redirect_url": abhibus_url,
            },
            {
                "provider": "EaseMyTrip Bus",
                "tag": "Zero Convenience Fee",
                "base_fare_inr": base,
                "fee_inr": 0,
                "discount_inr": 0,
                "total_inr": base,
                "perk": "No platform convenience surcharge",
                "redirect_url": emt_bus_url,
            },
            {
                "provider": "redBus",
                "tag": "Live Bus Tracking",
                "base_fare_inr": base,
                "fee_inr": 25,
                "discount_inr": 0,
                "total_inr": base + 25,
                "perk": "Largest Volvo/Sleeper fleet + Primo GPS tracking",
                "redirect_url": redbus_url,
            },
            {
                "provider": "Paytm Travel",
                "tag": "UPI Cashback",
                "base_fare_inr": base,
                "fee_inr": 20,
                "discount_inr": 0,
                "total_inr": base + 20,
                "perk": "Fast UPI checkout & instant cancellation wallet",
                "redirect_url": paytm_bus_url,
            },
            {
                "provider": "Goibibo Bus",
                "tag": "Verified Boarding",
                "base_fare_inr": base,
                "fee_inr": 35,
                "discount_inr": 0,
                "total_inr": base + 35,
                "perk": "Live pickup point pins & goCash savings",
                "redirect_url": goibibo_bus_url,
            },
            {
                "provider": "MakeMyTrip Bus",
                "tag": "Flexible Reschedule",
                "base_fare_inr": base,
                "fee_inr": 45,
                "discount_inr": 0,
                "total_inr": base + 45,
                "perk": "MySafety hygiene & reschedule protection",
                "redirect_url": mmt_bus_url,
            },
        ]

    offers.sort(key=lambda o: o["total_inr"])
    best = offers[0]
    for idx, o in enumerate(offers):
        o["is_cheapest"] = idx == 0

    return {
        "mode": mode,
        "from_code": src,
        "to_target": to_city_or_code,
        "best_provider": best["provider"],
        "lowest_total_inr": best["total_inr"],
        "best_redirect_url": best["redirect_url"],
        "offers": offers,
        "note": "Estimated checkout total (base fare + typical platform fee/promo). Final seat & fare confirmed on partner site.",
    }
