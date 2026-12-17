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
    "ASR": "amritsar",
    "AMRITSAR": "amritsar",
    "UMB": "ambala",
    "AMBALA": "ambala",
}


def _city_slug(raw: str) -> str:
    key = (raw or "").strip().upper()
    if key in CITY_SLUG_MAP:
        return CITY_SLUG_MAP[key]
    cleaned = "".join(ch if ch.isalnum() or ch == " " else " " for ch in raw.lower()).strip()
    first = "-".join(cleaned.split()[:2]) if cleaned else "delhi"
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
    offers: list[dict[str, Any]] = []

    if mode == "train":
        is_ac = base >= 500
        irctc_fee = 35 if is_ac else 18
        pg_fee = max(10, int(round(base * 0.012)))
        train_num = "".join(ch for ch in str(service_id) if ch.isdigit())
        ixigo_url = (
            f"https://www.ixigo.com/trains/{train_num}"
            if train_num
            else f"https://www.ixigo.com/trains/{src.lower()}-to-{dst_code.lower()}"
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
                "redirect_url": f"https://www.easemytrip.com/trains?from={quote(src)}&to={quote(dst_code)}&date={d_iso}",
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
                "redirect_url": f"https://www.goibibo.com/trains/search/?source={quote(src)}&destination={quote(dst_code)}&date={d_yyyymmdd}",
            },
            {
                "provider": "ConfirmTkt",
                "tag": "Alternate Routes",
                "base_fare_inr": base,
                "fee_inr": 30,
                "discount_inr": 0,
                "total_inr": base + 30,
                "perk": "Waitlist confirmation prediction & same-train splits",
                "redirect_url": f"https://www.confirmtkt.com/rbooking-d/trains/from/{quote(src)}/to/{quote(dst_code)}/{d_iso}",
            },
            {
                "provider": "MakeMyTrip",
                "tag": "Trip Guarantee",
                "base_fare_inr": base,
                "fee_inr": 40,
                "discount_inr": 0,
                "total_inr": base + 40,
                "perk": "Optional Trip Guarantee upgrade on waitlisted seats",
                "redirect_url": f"https://www.makemytrip.com/railways/listing?fromCity={quote(src)}&toCity={quote(dst_code)}&date={d_ddmmyyyy}",
            },
        ]
    else:
        src_slug = _city_slug(from_hub or src)
        dst_slug = _city_slug(to_city_or_code)
        offers = [
            {
                "provider": "AbhiBus",
                "tag": "Winter Promo",
                "base_fare_inr": base,
                "fee_inr": 0,
                "discount_inr": 50 if base >= 700 else 25,
                "total_inr": max(150, base - (50 if base >= 700 else 25)),
                "perk": "Instant bus promo + state RTC Volvo inventory",
                "redirect_url": f"https://www.abhibus.com/{src_slug}-to-{dst_slug}-bus-tickets",
            },
            {
                "provider": "EaseMyTrip Bus",
                "tag": "Zero Convenience Fee",
                "base_fare_inr": base,
                "fee_inr": 0,
                "discount_inr": 0,
                "total_inr": base,
                "perk": "No platform convenience surcharge",
                "redirect_url": "https://www.easemytrip.com/bus/",
            },
            {
                "provider": "redBus",
                "tag": "Live Bus Tracking",
                "base_fare_inr": base,
                "fee_inr": 25,
                "discount_inr": 0,
                "total_inr": base + 25,
                "perk": "Largest Volvo/Sleeper fleet + Primo GPS tracking",
                "redirect_url": f"https://www.redbus.in/bus-tickets/{src_slug}-to-{dst_slug}?date={d_redbus}",
            },
            {
                "provider": "Paytm Travel",
                "tag": "UPI Cashback",
                "base_fare_inr": base,
                "fee_inr": 20,
                "discount_inr": 0,
                "total_inr": base + 20,
                "perk": "Fast UPI checkout & instant cancellation wallet",
                "redirect_url": "https://tickets.paytm.com/bus",
            },
            {
                "provider": "Goibibo Bus",
                "tag": "Verified Boarding",
                "base_fare_inr": base,
                "fee_inr": 35,
                "discount_inr": 0,
                "total_inr": base + 35,
                "perk": "Live pickup point pins & goCash savings",
                "redirect_url": "https://www.goibibo.com/bus/",
            },
            {
                "provider": "MakeMyTrip Bus",
                "tag": "Flexible Reschedule",
                "base_fare_inr": base,
                "fee_inr": 45,
                "discount_inr": 0,
                "total_inr": base + 45,
                "perk": "MySafety hygiene & reschedule protection",
                "redirect_url": "https://www.makemytrip.com/bus-tickets/",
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
