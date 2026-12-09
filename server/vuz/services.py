"""
Бизнес-логика расчётов мониторинга стоимости обучения.

Задача 1: ГЗ (условно), ДПД и КПД по вузам.
Задача 2: соотношение стоимости обучения с НЗ и рост стоимости.

Методика (из файла "Доход от платной деятельности"):
- ГЗ = сумма(бюджетный контингент по курсам) * НЗ  (коэффициент приведения = 1)
- ДПД = сумма(платный контингент курса * стоимость обучения курса)
- КПД = ДПД / (ГЗ + ДПД)
- НЗ ищется по цепочке: fieldid[:5] -> BNZ -> costgroupid -> NZ региона
- направления из Контингента без цены обучения пропускаются
"""

from django.core.cache import cache
from django.db.models import Avg

from vuz.models import (
    BNZ,
    FORM_ID_TO_NAME,
    Contingent,
    Main,
    Ministries,
    NZ,
    Vuz,
)

# Порог роста стоимости "в пределах инфляции", %
INFLATION_LIMIT = 7.6

# Заглушки, которые не учитываем в аналитике
EXCLUDED_REGION_ID = 9999
EXCLUDED_DISTRICT_ID = 9999

# Подстроки названий министерств, для которых цена ниже НЗ недопустима
SENSITIVE_MINISTRY_PATTERNS = ("науки и высшего", "сельского хозяйства")


FORM_NAME_TO_ID = {name: fid for fid, name in FORM_ID_TO_NAME.items()}


_CACHE_TTL = 60 * 60


def _format_kpd(dpd, gz):
    """КПД в процентах с одним знаком после запятой."""
    denominator = (gz or 0) + (dpd or 0)
    return round(dpd / denominator * 100, 1) if denominator else None


def _round_rubles(value):
    """Денежное значение для вывода в целых рублях."""
    return int(round(value)) if value is not None else None


def _get_sensitive_ministry_ids():
    """id министерств, для которых ниже НЗ устанавливать нельзя."""
    names = Ministries.objects.values_list("id_ministry", "ministry")
    return {
        mid
        for mid, name in names
        if any(
            pattern in (name or "").lower() for pattern in SENSITIVE_MINISTRY_PATTERNS
        )
    }


def _exclude_unspecified_geo(queryset, relation="id_vuz"):
    """Исключить вузы из региона и округа-заглушек с id=9999."""
    return queryset.exclude(
        **{f"{relation}__id_region_id": EXCLUDED_REGION_ID}
    ).exclude(**{f"{relation}__id_district_id": EXCLUDED_DISTRICT_ID})


def _avg_prices_by_key(year, key_fields):
    """Усреднённые цены по группам строк Main за год.

    key_fields -- кортеж имён полей группировки (без profile или с ним).
    Возвращает dict[key] -> [7 средних цен курса или None].
    """
    groups = {}
    rows = _exclude_unspecified_geo(Main.objects.filter(year=year)).values(
        *key_fields,
        "course1",
        "course2",
        "course3",
        "course4",
        "course5",
        "course6",
        "course7",
    )
    course_fields = [f"course{i}" for i in range(1, 8)]
    for row in rows:
        key = tuple(row[f] for f in key_fields)
        groups.setdefault(key, []).append([row[f] for f in course_fields])
    result = {}
    for key, price_rows in groups.items():
        averages = []
        for i in range(7):
            values = [p[i] for p in price_rows if p[i] is not None]
            averages.append(sum(values) / len(values) if values else None)
        result[key] = averages
    return result


def _load_nz_context(year):
    """Контекст нормативов: BNZ и NZ за год в виде словарей."""
    bnz_map = {}
    for bnz in BNZ.objects.filter(year=year):
        bnz_map[(bnz.ugprog, bnz.formid)] = (bnz.costgroupid, bnz.progid_id)
    nz_map = {}
    for nz in NZ.objects.filter(year=year):
        nz_map[(nz.region_id, nz.progid_id, nz.formid, nz.costgroupid)] = nz.nz
    return bnz_map, nz_map


def _lookup_nz(bnz_map, nz_map, ugprog, formid, region_id):
    """НЗ для группы направлений и формы в регионе (или None)."""
    bnz = bnz_map.get((ugprog, formid))
    if bnz is None:
        return None
    costgroupid, progid = bnz
    return nz_map.get((region_id, progid, formid, costgroupid))


def get_income_report(year=2025):
    """Задача 1: ГЗ, ДПД и КПД по всем вузам за год.

    Возвращает dict с построчными данными по вузам и итогами.
    """
    cache_key = f"income_report:v4:{year}:{Contingent.objects.count()}"
    cached_result = cache.get(cache_key)
    if cached_result is not None:
        return cached_result

    bnz_map, nz_map = _load_nz_context(year)
    prices = _avg_prices_by_key(year, ("id_vuz_id", "fieldid_id", "formname"))

    sensitive = _get_sensitive_ministry_ids()

    stats = {}
    meta = {
        "rows_total": 0,
        "rows_matched": 0,
        "rows_skipped_no_price": 0,
        "rows_skipped_no_nz": 0,
    }

    contingent = _exclude_unspecified_geo(
        Contingent.objects.filter(year=year), "vuz"
    ).select_related("vuz", "fieldid")
    for c in contingent:
        meta["rows_total"] += 1
        vuz = c.vuz
        formname = FORM_ID_TO_NAME.get(c.formid)
        price = prices.get((vuz.pk, c.fieldid_id, formname))
        if price is None:
            meta["rows_skipped_no_price"] += 1
            continue

        ugprog = c.fieldid.fieldid[:5]
        nz = _lookup_nz(bnz_map, nz_map, ugprog, c.formid, vuz.id_region_id)
        if nz is None:
            meta["rows_skipped_no_nz"] += 1

        gz = 0
        if nz is not None:
            bcont_total = sum(getattr(c, f"bcont{i}") or 0 for i in range(1, 8))
            gz = bcont_total * nz

        dpd = 0.0
        for i in range(1, 8):
            dcont = getattr(c, f"dcont{i}") or 0
            course_price = price[i - 1]
            if dcont and course_price is not None:
                dpd += dcont * course_price

        meta["rows_matched"] += 1
        item = stats.setdefault(
            vuz.pk,
            {
                "vuz_id": vuz.pk,
                "id_listedu": vuz.id_listedu,
                "vuz_name": vuz.name,
                "region": vuz.id_region.region if vuz.id_region else "",
                "ministry": vuz.id_ministry.ministry if vuz.id_ministry else "",
                "is_sensitive_ministry": vuz.id_ministry_id in sensitive,
                "gz": 0,
                "dpd": 0.0,
                "rows": 0,
            },
        )
        item["gz"] += gz
        item["dpd"] += dpd
        item["rows"] += 1

    by_vuz = []
    for item in stats.values():
        item["kpd"] = _format_kpd(item["dpd"], item["gz"])
        by_vuz.append(item)
    by_vuz.sort(key=lambda x: x["dpd"], reverse=True)

    total_gz = sum(item["gz"] for item in by_vuz)
    total_dpd = sum(item["dpd"] for item in by_vuz)
    totals = {
        "gz": total_gz,
        "dpd": total_dpd,
        "kpd": _format_kpd(total_dpd, total_gz),
    }
    result = {"year": year, "by_vuz": by_vuz, "totals": totals, "meta": meta}
    cache.set(cache_key, result, _CACHE_TTL)
    return result


def get_income_detail(vuz_id, year=2025):
    """Задача 1: детализация ГЗ/ДПД/КПД по направлениям одного вуза."""
    vuz = Vuz.objects.select_related("id_region", "id_ministry").get(pk=vuz_id)
    bnz_map, nz_map = _load_nz_context(year)
    prices = _avg_prices_by_key(year, ("id_vuz_id", "fieldid_id", "formname"))

    rows = []
    total_gz = 0
    total_dpd = 0.0
    contingent = (
        Contingent.objects.filter(year=year, vuz_id=vuz_id)
        .select_related("fieldid")
        .order_by("fieldid__fieldname")
    )
    for c in contingent:
        formname = FORM_ID_TO_NAME.get(c.formid)
        price = prices.get((vuz_id, c.fieldid_id, formname))
        ugprog = c.fieldid.fieldid[:5]
        nz = _lookup_nz(bnz_map, nz_map, ugprog, c.formid, vuz.id_region_id)

        bcont_total = sum(getattr(c, f"bcont{i}") or 0 for i in range(1, 8))
        dcont_total = sum(getattr(c, f"dcont{i}") or 0 for i in range(1, 8))
        gz = bcont_total * nz if nz is not None else None

        dpd = 0.0
        if price is not None:
            for i in range(1, 8):
                dcont = getattr(c, f"dcont{i}") or 0
                course_price = price[i - 1]
                if dcont and course_price is not None:
                    dpd += dcont * course_price

        total_gz += gz or 0
        total_dpd += dpd
        rows.append(
            {
                "fieldid": c.fieldid.fieldid,
                "fieldname": c.fieldid.fieldname,
                "formname": formname,
                "bcont_total": bcont_total,
                "dcont_total": dcont_total,
                "nz": nz,
                "gz": gz,
                "dpd": round(dpd, 2),
                "price": price,
            }
        )

    return {
        "vuz": vuz,
        "year": year,
        "rows": rows,
        "totals": {
            "gz": total_gz,
            "dpd": round(total_dpd, 2),
            "kpd": _format_kpd(total_dpd, total_gz),
        },
    }


def get_vuz_price_growth(vuz_id, year_from=None, year_to=None):
    """Рост цен на очное обучение одного вуза по коду и профилю."""
    vuz = Vuz.objects.select_related("id_region", "id_ministry").get(pk=vuz_id)
    if (
        vuz.id_region_id == EXCLUDED_REGION_ID
        or vuz.id_district_id == EXCLUDED_DISTRICT_ID
    ):
        return {
            "vuz": vuz,
            "available_years": [],
            "year_from": None,
            "year_to": None,
            "rows": [],
            "has_comparison": False,
        }

    available_years = list(
        Main.objects.filter(id_vuz_id=vuz_id, formname="очная", course1__isnull=False)
        .values_list("year", flat=True)
        .distinct()
        .order_by("year")
    )

    if len(available_years) < 2:
        return {
            "vuz": vuz,
            "available_years": available_years,
            "year_from": None,
            "year_to": None,
            "rows": [],
            "has_comparison": False,
        }

    year_to = year_to if year_to in available_years else available_years[-1]
    previous_years = [year for year in available_years if year < year_to]
    year_from = year_from if year_from in previous_years else previous_years[-1]

    price_rows = (
        Main.objects.filter(
            id_vuz_id=vuz_id,
            formname="очная",
            course1__isnull=False,
            year__in=[year_from, year_to],
        )
        .values(
            "fieldid_id",
            "fieldid__fieldid",
            "fieldid__fieldname",
            "profile",
            "year",
        )
        .annotate(price=Avg("course1"))
    )

    prices = {}
    field_meta = {}
    for row in price_rows:
        key = (row["fieldid_id"], row["profile"] or "")
        prices.setdefault(key, {})[row["year"]] = row["price"]
        field_meta[key] = {
            "fieldid": row["fieldid__fieldid"],
            "fieldname": row["fieldid__fieldname"],
        }

    rows = []
    for (field_pk, profile), year_prices in prices.items():
        meta = field_meta[(field_pk, profile)]
        current_price = year_prices.get(year_to)
        if current_price is None:
            continue

        prev_price = year_prices.get(year_from)
        current_price = _round_rubles(current_price)
        prev_price = _round_rubles(prev_price)
        diff = current_price - prev_price if prev_price is not None else None
        growth_percent = (
            round(diff / prev_price * 100, 2)
            if prev_price is not None and prev_price > 0
            else None
        )

        if prev_price is None:
            category = "новое"
        elif diff == 0:
            category = "без изменения"
        elif 0 < growth_percent <= INFLATION_LIMIT:
            category = "рост до 7,6%"
        elif growth_percent > INFLATION_LIMIT:
            category = "рост выше 7,6%"
        else:
            category = "снижение"

        rows.append(
            {
                "fieldid": meta["fieldid"],
                "fieldname": meta["fieldname"],
                "profile": profile,
                "prev_price": prev_price,
                "current_price": current_price,
                "diff": diff,
                "growth_percent": growth_percent,
                "category": category,
            }
        )

    rows.sort(key=lambda x: (x["fieldid"] or "", x["profile"]))
    return {
        "vuz": vuz,
        "available_years": available_years,
        "year_from": year_from,
        "year_to": year_to,
        "rows": rows,
        "has_comparison": bool(rows),
    }


def get_cost_analysis(year=2025, prev_year=2024):
    """Задача 2: цена vs НЗ и рост стоимости по вузам (шаблон "Анализ по стоимости").

    Единица анализа -- строка Main (направление с учётом профиля и формы).
    """
    cache_key = f"cost_analysis:v4:{year}:{prev_year}:{Main.objects.count()}"
    cached_result = cache.get(cache_key)
    if cached_result is not None:
        return cached_result

    bnz_map, nz_map = _load_nz_context(year)
    sensitive = _get_sensitive_ministry_ids()

    prev_prices = _avg_prices_by_key(
        prev_year, ("id_vuz_id", "fieldid_id", "profile", "formname")
    )

    stats = {}
    current = _exclude_unspecified_geo(
        Main.objects.filter(year=year, formname="очная", course1__isnull=False)
    ).select_related("id_vuz", "fieldid")
    for m in current:
        vuz = m.id_vuz
        item = stats.setdefault(
            vuz.pk,
            {
                "vuz_id": vuz.pk,
                "id_listedu": vuz.id_listedu,
                "vuz_name": vuz.name,
                "region": vuz.id_region.region if vuz.id_region else "",
                "ministry_id": vuz.id_ministry_id,
                "ministry": vuz.id_ministry.ministry if vuz.id_ministry else "",
                "is_sensitive_ministry": vuz.id_ministry_id in sensitive,
                "total": 0,
                "unchanged": 0,
                "growth_within_inflation": 0,
                "growth_above_inflation": 0,
                "decreased": 0,
                "new": 0,
                "below_nz": 0,
                "above_nz": 0,
                "ratios": [],
                "ratio_sum": 0.0,
                "ratio_count": 0,
            },
        )
        item["total"] += 1

        price = m.course1
        if price is None:
            continue

        prev_key = (vuz.pk, m.fieldid_id, m.profile, m.formname)
        prev_rows = prev_prices.get(prev_key)
        prev_price = prev_rows[0] if prev_rows and prev_rows[0] is not None else None
        if prev_price is None:
            item["new"] += 1
        else:
            growth = (price - prev_price) / prev_price * 100
            if growth == 0:
                item["unchanged"] += 1
            elif 0 < growth <= INFLATION_LIMIT:
                item["growth_within_inflation"] += 1
            elif growth > INFLATION_LIMIT:
                item["growth_above_inflation"] += 1
            else:
                item["decreased"] += 1

        ugprog = m.fieldid.fieldid[:5]
        formid = FORM_NAME_TO_ID.get(m.formname)
        nz = None
        if formid is not None:
            nz = _lookup_nz(bnz_map, nz_map, ugprog, formid, vuz.id_region_id)
        if nz is not None and nz > 0:
            ratio = price / nz * 100
            item["ratios"].append(ratio)
            item["ratio_sum"] += ratio
            item["ratio_count"] += 1
            if price < nz:
                item["below_nz"] += 1
            else:
                item["above_nz"] += 1

    by_vuz = []
    for item in stats.values():
        item["avg_ratio_to_nz"] = (
            round(item["ratio_sum"] / item["ratio_count"], 1)
            if item["ratio_count"]
            else None
        )
        del item["ratios"]
        by_vuz.append(item)
    by_vuz.sort(key=lambda x: x["vuz_name"])
    result = {"year": year, "prev_year": prev_year, "by_vuz": by_vuz}
    cache.set(cache_key, result, _CACHE_TTL)
    return result


def get_cost_analysis_by_ministry(year=2025, prev_year=2024):
    """Агрегация анализа стоимости по учредителям (первая таблица файла)."""
    report = get_cost_analysis(year, prev_year)
    stats = {}
    for item in report["by_vuz"]:
        key = item["ministry_id"]
        ministry = stats.setdefault(
            key,
            {
                "ministry_id": key,
                "ministry": item["ministry"],
                "is_sensitive_ministry": item["is_sensitive_ministry"],
                "total": 0,
                "unchanged": 0,
                "growth_within_inflation": 0,
                "growth_above_inflation": 0,
                "decreased": 0,
                "new": 0,
                "below_nz": 0,
                "above_nz": 0,
                "ratio_sum": 0.0,
                "ratio_count": 0,
            },
        )
        for field in (
            "total",
            "unchanged",
            "growth_within_inflation",
            "growth_above_inflation",
            "decreased",
            "new",
            "below_nz",
            "above_nz",
        ):
            ministry[field] += item[field]
        ministry["ratio_sum"] += item["ratio_sum"]
        ministry["ratio_count"] += item["ratio_count"]

    rows = []
    for item in stats.values():
        item["avg_ratio_to_nz"] = (
            round(item["ratio_sum"] / item["ratio_count"], 1)
            if item["ratio_count"]
            else None
        )
        rows.append(item)
    rows.sort(key=lambda x: x["total"], reverse=True)
    return {"year": year, "prev_year": prev_year, "by_ministry": rows}


def get_cost_analysis_detail(vuz_id, year=2025, prev_year=2024):
    """Задача 2: детализация по направлениям одного вуза."""
    vuz = Vuz.objects.select_related("id_region", "id_ministry").get(pk=vuz_id)
    bnz_map, nz_map = _load_nz_context(year)
    prev_prices = _avg_prices_by_key(
        prev_year, ("id_vuz_id", "fieldid_id", "profile", "formname")
    )

    rows = []
    current = (
        Main.objects.filter(year=year, id_vuz_id=vuz_id)
        .select_related("fieldid")
        .order_by("fieldid__fieldname", "profile")
    )
    for m in current:
        price = m.course1
        prev_key = (vuz_id, m.fieldid_id, m.profile, m.formname)
        prev_rows = prev_prices.get(prev_key)
        prev_price = prev_rows[0] if prev_rows and prev_rows[0] is not None else None

        growth_percent = None
        if price is not None and prev_price:
            growth_percent = round((price - prev_price) / prev_price * 100, 2)

        category = None
        if price is None:
            category = "нет цены"
        elif prev_price is None:
            category = "новое"
        else:
            growth = (price - prev_price) / prev_price * 100
            if growth == 0:
                category = "без изменения"
            elif 0 < growth <= INFLATION_LIMIT:
                category = "рост в пределах инфляции"
            elif growth > INFLATION_LIMIT:
                category = "рост выше инфляции"
            else:
                category = "снижение"

        ugprog = m.fieldid.fieldid[:5]
        formid = FORM_NAME_TO_ID.get(m.formname)
        nz = None
        if formid is not None:
            nz = _lookup_nz(bnz_map, nz_map, ugprog, formid, vuz.id_region_id)
        ratio = round(price / nz * 100, 1) if (nz and price is not None) else None
        if nz is not None and price is not None and price < nz:
            nz_relation = "ниже НЗ"
        elif nz is not None and price is not None:
            nz_relation = "не ниже НЗ"
        else:
            nz_relation = "нет НЗ"

        rows.append(
            {
                "fieldid": m.fieldid.fieldid,
                "fieldname": m.fieldid.fieldname,
                "profile": m.profile,
                "formname": m.formname,
                "price": price,
                "prev_price": prev_price,
                "growth_percent": growth_percent,
                "category": category,
                "nz": nz,
                "ratio_to_nz": ratio,
                "nz_relation": nz_relation,
            }
        )
    return {"vuz": vuz, "year": year, "prev_year": prev_year, "rows": rows}
