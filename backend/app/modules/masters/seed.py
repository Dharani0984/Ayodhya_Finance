"""Idempotent Telangana/Andhra Pradesh geography and 2026 holiday sample seed."""
from datetime import date, datetime, time, timezone

from sqlalchemy import select

from app.shared.db import database, table


GEOGRAPHY = {
    "TS": ("Telangana", [
        ("HYD", "Hyderabad", ["500001", "500034", "500081"]), ("WGL", "Warangal", ["506001"]),
        ("KNR", "Karimnagar", ["505001"]), ("NZB", "Nizamabad", ["503001"]),
        ("KHM", "Khammam", ["507001"]), ("MBN", "Mahabubnagar", ["509001"]),
        ("NLG", "Nalgonda", ["508001"]), ("ADB", "Adilabad", ["504001"]),
        ("SIDD", "Siddipet", ["502103"]), ("SRP", "Suryapet", ["508213"]),
    ]),
    "AP": ("Andhra Pradesh", [
        ("VJA", "Vijayawada", ["520001"]), ("VSKP", "Visakhapatnam", ["530001"]),
        ("GNT", "Guntur", ["522001"]), ("TPT", "Tirupati", ["517501"]),
        ("NLR", "Nellore", ["524001"]), ("KUR", "Kurnool", ["518001"]),
        ("RJM", "Rajamahendravaram", ["533101"]), ("KDP", "Kadapa", ["516001"]),
        ("ONG", "Ongole", ["523001"]), ("ELR", "Eluru", ["534001"]),
    ]),
}

HOLIDAYS_2026 = {
    "TS": [
        ("Bhogi", "2026-01-14"), ("Sankranti / Pongal", "2026-01-15"), ("Republic Day", "2026-01-26"),
        ("Maha Shivaratri", "2026-02-15"), ("Holi", "2026-03-03"), ("Ugadi", "2026-03-19"),
        ("Eidul Fitr (Ramzan)", "2026-03-21"), ("Following day of Ramzan", "2026-03-22"),
        ("Sri Rama Navami", "2026-03-27"), ("Good Friday", "2026-04-03"),
        ("Babu Jagjivan Ram's Birthday", "2026-04-05"), ("Dr. B.R. Ambedkar's Birthday", "2026-04-14"),
        ("Eidul Azha (Bakrid)", "2026-05-27"), ("Moharram", "2026-06-26"), ("Bonalu", "2026-08-10"),
        ("Independence Day", "2026-08-15"), ("Eid Miladun Nabi", "2026-08-26"),
        ("Sri Krishna Astami", "2026-09-04"), ("Vinayaka Chavithi", "2026-09-14"),
        ("Mahatma Gandhi Jayanthi", "2026-10-02"), ("Saddula Bathukamma", "2026-10-18"),
        ("Vijaya Dasami / Dushera", "2026-10-20"), ("Following day of Vijaya Dasami", "2026-10-21"),
        ("Deepavali", "2026-11-08"), ("Karthika Purnima / Guru Nanak Jayanti", "2026-11-24"),
        ("Christmas", "2026-12-25"), ("Following day of Christmas (Boxing Day)", "2026-12-26"),
    ],
    "AP": [
        ("Bhogi", "2026-01-14"), ("Makara Sankranti", "2026-01-15"), ("Kanuma", "2026-01-16"),
        ("Republic Day", "2026-01-26"), ("Maha Sivaratri", "2026-02-15"), ("Holi", "2026-03-03"),
        ("Ugadi", "2026-03-19"), ("Eid-ul-Fitr (Ramzan)", "2026-03-20"), ("Sri Rama Navami", "2026-03-27"),
        ("Good Friday", "2026-04-03"), ("Babu Jagjivan Ram's Birthday", "2026-04-05"),
        ("Dr. B.R. Ambedkar's Birthday", "2026-04-14"), ("Eid-ul-Adha (Bakrid)", "2026-05-27"),
        ("Moharrum", "2026-06-25"), ("Independence Day", "2026-08-15"),
        ("Vara Lakshmi Vratham", "2026-08-21"), ("Milad-un-Nabi", "2026-08-25"),
        ("Sri Krishnaashtami", "2026-09-04"), ("Vinayaka Chavithi", "2026-09-14"),
        ("Mahatma Gandhi Jayanthi", "2026-10-02"), ("Durgashtami", "2026-10-18"),
        ("Vijaya Dasami", "2026-10-20"), ("Deepavali", "2026-11-08"), ("Christmas", "2026-12-25"),
    ],
}


def _existing(connection, target, **keys):
    return connection.execute(select(target).filter_by(**keys)).mappings().one_or_none()


def seed():
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    states, cities, pincodes = (table("masters", name) for name in ("states", "cities", "pincodes"))
    holidays, weekly, hours = (table("masters", name) for name in ("holidays", "weekly_offs", "working_hours"))
    inserted = {"states": 0, "cities": 0, "pincodes": 0, "holidays": 0}
    with database("masters").begin() as connection:
        state_ids = {}
        for state_code, (state_name, city_rows) in GEOGRAPHY.items():
            state = _existing(connection, states, code=state_code)
            if state is None:
                result = connection.execute(states.insert().values(code=state_code, name=state_name, status="ACTIVE",
                    needs_review=True, created_at=stamp, updated_at=stamp))
                state_id = result.inserted_primary_key[0]
                inserted["states"] += 1
            else:
                state_id = state["id"]
            state_ids[state_code] = state_id
            city_ids = {}
            for city_code, city_name, pins in city_rows:
                city = _existing(connection, cities, state_id=state_id, code=city_code)
                if city is None:
                    result = connection.execute(cities.insert().values(state_id=state_id, code=city_code,
                        name=city_name, status="ACTIVE", needs_review=True, created_at=stamp, updated_at=stamp))
                    city_id = result.inserted_primary_key[0]
                    inserted["cities"] += 1
                else:
                    city_id = city["id"]
                city_ids[city_name] = city_id
                for pin in pins:
                    pincode = _existing(connection, pincodes, pincode=pin, city_id=city_id)
                    if pincode is None:
                        connection.execute(pincodes.insert().values(pincode=pin, city_id=city_id,
                            status="ACTIVE", needs_review=True, created_at=stamp, updated_at=stamp))
                        inserted["pincodes"] += 1
            for name, day_text in HOLIDAYS_2026[state_code]:
                day = date.fromisoformat(day_text)
                holiday = _existing(connection, holidays, name=name, holiday_date=day, scope="STATE", state_id=state_id)
                if holiday is None:
                    source = ("Telangana G.O.Rt.No.1715 (06-12-2025)" if state_code == "TS"
                              else "Andhra Pradesh G.O.Rt.No.2276 (04-12-2025)")
                    connection.execute(holidays.insert().values(name=name, holiday_date=day, scope="STATE",
                        state_id=state_id, source=source, status="ACTIVE", needs_review=True,
                        created_at=stamp, updated_at=stamp))
                    inserted["holidays"] += 1
        for weekday, week_of_month in ((6, None), (5, 2)):
            if _existing(connection, weekly, scope="NATIONAL", state_id=None, branch_id=None,
                         weekday=weekday, week_of_month=week_of_month) is None:
                connection.execute(weekly.insert().values(scope="NATIONAL", weekday=weekday,
                    week_of_month=week_of_month, status="ACTIVE", needs_review=True,
                    created_at=stamp, updated_at=stamp))
        if _existing(connection, hours, scope="NATIONAL", state_id=None, branch_id=None) is None:
            connection.execute(hours.insert().values(scope="NATIONAL", opens_at=time(9), closes_at=time(18),
                effective_from=date(2026, 1, 1), status="ACTIVE", needs_review=True,
                created_at=stamp, updated_at=stamp))
    print(f"Reference master seed ready (new rows: {inserted}; holiday rows flagged needs_review=true).")


if __name__ == "__main__":
    seed()
