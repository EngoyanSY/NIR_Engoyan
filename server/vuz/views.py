from django.shortcuts import redirect, render
from django.db.models import Min, Max, Avg, Q, IntegerField, Subquery, Value
from django.db.models import (
    F,
    Sum,
    DecimalField,
    ExpressionWrapper,
    OuterRef,
)
from django.db.models.functions import Cast, Coalesce
import json
from .services import (
    EXCLUDED_DISTRICT_ID,
    EXCLUDED_REGION_ID,
    get_cost_analysis,
    get_cost_analysis_by_ministry,
    get_income_report,
    get_vuz_price_growth,
)
from .models import (
    Main,
    Vuz,
    Training,
    Districts,
    Regions,
    Discount,
)


def vuz(request):
    vuz = Vuz.objects.all().select_related("id_region", "id_district", "id_ministry")
    regions = vuz.values("id_region__region").distinct().order_by("id_region__region")
    districts = (
        vuz.values("id_district__district")
        .distinct()
        .order_by("id_district__district")
    )
    ministry = (
        vuz.values("id_ministry__ministry")
        .distinct()
        .order_by("id_ministry__ministry")
    )

    fields = (
        Training.objects.all()
        .values("fieldid", "fieldname")
        .distinct()
        .order_by("fieldid")
    )

    context = {
        "regions": regions,
        "districts": districts,
        "ministry": ministry,
        "fields": fields,
        "vuz": vuz,
    }
    return render(request, "vuz/vuz.html", context)


def vuz_info(request, vuz_id):
    vuz = Vuz.objects.get(pk=vuz_id)
    fields = (
        Training.objects.all()
        .values("fieldid", "fieldname")
        .distinct()
        .order_by("fieldid")
    )
    price_growth_years = list(
        Main.objects.filter(id_vuz=vuz_id, formname="очная", course1__isnull=False)
        .exclude(id_vuz__id_region_id=EXCLUDED_REGION_ID)
        .exclude(id_vuz__id_district_id=EXCLUDED_DISTRICT_ID)
        .values_list("year", flat=True)
        .distinct()
        .order_by("year")
    )
    context = {
        "vuz": vuz,
        "fields": fields,
        "price_growth_years": price_growth_years,
        "price_growth_latest": price_growth_years[-1] if price_growth_years else 2025,
    }
    return render(request, "vuz/vuz_info.html", context)


def prog(request, vuz_id, year):
    vuz = Vuz.objects.get(pk=vuz_id)
    vuzid = vuz.id

    main_obj = (
        Main.objects.filter(id_vuz=vuzid, year=year)
        .select_related("fieldid", "progid", "id_vuz")
        .order_by("fieldid", "-formname", "profile")
    )
    fieldname = (
        main_obj.values("fieldid__fieldname").distinct().order_by("fieldid__fieldname")
    )

    fields = (
        Training.objects.all()
        .values("fieldid", "fieldname")
        .distinct()
        .order_by("fieldid")
    )

    formname = main_obj.values("formname").distinct().order_by("-formname")
    prog = main_obj.values("progid__progname").distinct().order_by("progid__progname")
    context = {
        "main_obj": main_obj,
        "fieldname": fieldname,
        "fields": fields,
        "formname": formname,
        "prog": prog,
    }
    return render(request, "vuz/prog.html", context)


def vuz_profit(request, vuz_id, year):
    # 1. Параметры сортировки
    sort_field = request.GET.get("sort")
    filter_condition = {}
    order = request.GET.get("order", "desc")
    progid = request.GET.get("level")
    formname = request.GET.get("form")
    if progid:
        filter_condition["progid"] = int(progid)
    if formname:
        filter_condition["formname"] = formname
    output = DecimalField(max_digits=20, decimal_places=2)

    # 2. Базовый запрос (без джойна Discount, чтобы не было дублей)
    queryset = Main.objects.filter(
        **filter_condition, id_vuz=vuz_id, year=year, course1__isnull=False
    ).select_related("fieldid", "progid")

    # 3. Подзапросы для получения данных из таблицы Discount
    # Считаем суммы отдельно для каждой записи Main (через id_main)
    discount_qs = Discount.objects.filter(id_main=OuterRef("pk")).values("id_main")

    queryset = queryset.annotate(
        # Сумма всех dcont1 в скидках
        discount__dcont1_total=Coalesce(
            Subquery(discount_qs.annotate(total=Sum("dcont1")).values("total")), 0
        ),
        # Вес для потерянной прибыли: SUM(discount * dcont1)
        _lost_weight=Coalesce(
            Subquery(
                discount_qs.annotate(
                    weight=Sum(
                        ExpressionWrapper(
                            F("discount") * F("dcont1"), output_field=output
                        )
                    )
                ).values("weight")
            ),
            0,
            output_field=output,
        ),
        # Вес для прибыли со скидкой: SUM((100 - discount) * dcont1)
        _with_disc_weight=Coalesce(
            Subquery(
                discount_qs.annotate(
                    weight=Sum(
                        ExpressionWrapper(
                            (100 - F("discount")) * F("dcont1"), output_field=output
                        )
                    )
                ).values("weight")
            ),
            0,
            output_field=output,
        ),
    )

    # 4. Финальные расчеты на основе аннотаций
    queryset = queryset.annotate(
        # Прибыль без скидки: цена * кол-во людей (из таблицы Main)
        sum_no_discount=ExpressionWrapper(
            F("course1") * Coalesce(F("dcont1"), 0), output_field=output
        ),
        # Потерянная прибыль: цена * вес_скидок / 100
        lost_profit=ExpressionWrapper(
            F("course1") * F("_lost_weight") / 100, output_field=output
        ),
        # Прибыль со скидкой: цена * вес_прибыли / 100
        sum_with_discount=ExpressionWrapper(
            F("course1") * F("_with_disc_weight") / 100, output_field=output
        ),
    ).annotate(
        # Общая прибыль: без скидок + со скидками
        total_profit=ExpressionWrapper(
            F("sum_no_discount") + F("sum_with_discount"), output_field=output
        ),
        fieldname=F("fieldid__fieldname"),
    )

    # 5. Сортировка
    valid_sort_fields = {
        "id": "id",
        "fieldname": "fieldname",
        "course1": "course1",
        "dcont1": "dcont1",
        "discount__dcont1_total": "discount__dcont1_total",
        "sum_no_discount": "sum_no_discount",
        "sum_with_discount": "sum_with_discount",
        "lost_profit": "lost_profit",
        "total_profit": "total_profit",
    }

    if sort_field in valid_sort_fields:
        field = valid_sort_fields[sort_field]
        queryset = queryset.order_by(field if order == "asc" else F(field).desc())
    else:
        queryset = queryset.order_by("-total_profit")

    # 6. Подготовка данных для шаблона
    main_obj = queryset.values(
        "id",
        "id_vuz__name",
        "fieldid__fieldname",
        "fieldid",
        "course1",
        "dcont1",
        "discount__dcont1_total",
        "sum_no_discount",
        "sum_with_discount",
        "total_profit",
        "lost_profit",
        "progid__progname",
        "formname",
    )

    # 7. Итоги
    overall_results = queryset.aggregate(
        total_course1=Sum("course1"),
        total_dcont1=Sum("dcont1"),
        total_discount_dcont1=Sum("discount__dcont1_total"),
        total_no_discount=Sum("sum_no_discount"),
        total_with_discount=Sum("sum_with_discount"),
        total_profit_all=Sum("total_profit"),
        total_lost_profit=Sum("lost_profit"),
    )

    fields = (
        Training.objects.all()
        .values("fieldid", "fieldname")
        .distinct()
        .order_by("fieldid")
    )
    formname = main_obj.values("formname").distinct().order_by("-formname")
    prog = (
        main_obj.values("progid", "progid__progname")
        .distinct()
        .order_by("progid__progname")
    )
    return render(
        request,
        "vuz/vuz_profit.html",
        {
            "main_obj": main_obj,
            "overall_results": overall_results,
            "current_year": year,
            "vuz_id": vuz_id,
            "fields": fields,
            "formname": formname,
            "prog": prog,
        },
    )


def field_stat(request, year):
    field_id = request.GET.get("field_id", "")

    filter_condition = {}

    if field_id:
        field = Training.objects.get(pk=field_id)
        filter_condition["fieldid"] = field_id
    else:
        field = ""
        filter_condition["fieldid"] = "99999"

    main_obj = (
        Main.objects.filter(**filter_condition, year=year)
        .select_related("progid", "id_vuz")
        .order_by("id_vuz__name")
    )

    fields = (
        Training.objects.all()
        .values("fieldid", "fieldname")
        .distinct()
        .order_by("fieldid")
    )

    formname = main_obj.values("formname").distinct().order_by("-formname")
    vuzname = main_obj.values("id_vuz__name").distinct().order_by("id_vuz__name")
    prog = main_obj.values("progid__progname").distinct().order_by("progid__progname")
    context = {
        "main_obj": main_obj,
        "field": field,
        "fields": fields,
        "formname": formname,
        "vuzname": vuzname,
        "prog": prog,
    }
    return render(request, "vuz/prog_stat.html", context)


def analitic_districts_get(request, year):
    field_id = request.GET.get("field_id", "")

    filter_condition = {}

    if field_id:
        field = Training.objects.get(pk=field_id)
        filter_condition["fieldid"] = field_id
    else:
        field = ""

    main_obj = (
        Main.objects.filter(**filter_condition, year=year)
        .values("id_vuz__id_district__id_district", "id_vuz__id_district__district")
        .exclude(id_vuz__id_district__id_district=9999)
        .exclude(id_vuz__id_region_id=EXCLUDED_REGION_ID)
        .annotate(
            och_avg=Cast(
                Avg("course1", filter=Q(formname="очная"), default=Value(0)),
                IntegerField(),
            ),
            och_min=Min("course1", filter=Q(formname="очная"), default=Value(0)),
            och_max=Max("course1", filter=Q(formname="очная"), default=Value(0)),
            ochzaoch_avg=Cast(
                Avg("course1", filter=Q(formname="очно-заочная"), default=Value(0)),
                IntegerField(),
            ),
            ochzaoch_min=Min(
                "course1", filter=Q(formname="очно-заочная"), default=Value(0)
            ),
            ochzaoch_max=Max(
                "course1", filter=Q(formname="очно-заочная"), default=Value(0)
            ),
            zaoch_avg=Cast(
                Avg("course1", filter=Q(formname="заочная"), default=Value(0)),
                IntegerField(),
            ),
            zaoch_min=Min("course1", filter=Q(formname="заочная"), default=Value(0)),
            zaoch_max=Max("course1", filter=Q(formname="заочная"), default=Value(0)),
        )
    )

    overall_results = (
        Main.objects.filter(**filter_condition, year=year)
        .exclude(id_vuz__id_district__id_district=9999)
        .exclude(id_vuz__id_region_id=EXCLUDED_REGION_ID)
        .aggregate(
            overall_och_avg=Cast(
                Avg("course1", filter=Q(formname="очная"), default=Value(0)),
                IntegerField(),
            ),
            overall_och_min=Min(
                "course1", filter=Q(formname="очная"), default=Value(0)
            ),
            overall_och_max=Max(
                "course1", filter=Q(formname="очная"), default=Value(0)
            ),
            overall_ochzaoch_avg=Cast(
                Avg("course1", filter=Q(formname="очно-заочная"), default=Value(0)),
                IntegerField(),
            ),
            overall_ochzaoch_min=Min(
                "course1", filter=Q(formname="очно-заочная"), default=Value(0)
            ),
            overall_ochzaoch_max=Max(
                "course1", filter=Q(formname="очно-заочная"), default=Value(0)
            ),
            overall_zaoch_avg=Cast(
                Avg("course1", filter=Q(formname="заочная"), default=Value(0)),
                IntegerField(),
            ),
            overall_zaoch_min=Min(
                "course1", filter=Q(formname="заочная"), default=Value(0)
            ),
            overall_zaoch_max=Max(
                "course1", filter=Q(formname="заочная"), default=Value(0)
            ),
        )
    )

    fields = Training.objects.all().values("fieldname", "fieldid").order_by("fieldid")

    context = {
        "fields": fields,
        "field": field,
        "overall_results": overall_results,
        "main_obj": main_obj,
    }
    return render(request, "vuz/analitic_districts.html", context)


def _sort_items(items, field, order, allowed_fields):
    """Стабильная сортировка списков со значениями, которые могут быть None."""
    if not field or field not in allowed_fields:
        return items
    text_fields = {
        "vuz_name",
        "ministry",
        "fieldid",
        "fieldname",
        "profile",
        "category",
    }
    if not order:
        order = "asc" if field in text_fields else "desc"

    not_null = [item for item in items if item.get(field) is not None]
    nulls = [item for item in items if item.get(field) is None]
    return (
        sorted(not_null, key=lambda item: item[field], reverse=order == "desc") + nulls
    )


def _put_new_price_rows_last(rows):
    """Строки без прошлой цены ("новое") показываем в конце таблицы."""
    other = [row for row in rows if row.get("category") != "новое"]
    new = [row for row in rows if row.get("category") == "новое"]
    return other + new


def _cost_totals(rows):
    """Суммарные показатели для строк анализа стоимости."""
    totals = {
        field: 0
        for field in (
            "total",
            "unchanged",
            "growth_within_inflation",
            "growth_above_inflation",
            "decreased",
            "new",
            "below_nz",
            "above_nz",
        )
    }
    ratio_sum = 0.0
    ratio_count = 0
    for row in rows:
        for field in totals:
            totals[field] += row.get(field, 0)
        ratio_sum += row.get("ratio_sum", 0.0)
        ratio_count += row.get("ratio_count", 0)
    totals["avg_ratio_to_nz"] = (
        round(ratio_sum / ratio_count, 1) if ratio_count else None
    )
    return totals


def income_report(request, year):
    """Сводка ГЗ, ДПД и КПД по вузам за выбранный год."""
    report = get_income_report(year)
    rows = _sort_items(
        report["by_vuz"],
        request.GET.get("sort") or "dpd",
        request.GET.get("order") or "desc",
        {"vuz_name", "gz", "dpd", "kpd", "rows"},
    )
    context = {
        "year": year,
        "rows": rows,
        "totals": report["totals"],
        "meta": report["meta"],
        "has_data": bool(rows),
    }
    return render(request, "vuz/income_report.html", context)


_COST_SORT_FIELDS = {
    "ministry",
    "total",
    "unchanged",
    "growth_within_inflation",
    "growth_above_inflation",
    "decreased",
    "new",
    "below_nz",
    "above_nz",
    "avg_ratio_to_nz",
    "vuz_name",
}


def cost_analysis(request, year):
    """Сводка стоимости обучения относительно НЗ по учредителям."""
    prev_year = year - 1
    below_nz = request.GET.get("below_nz") == "on"

    ministry_rows = get_cost_analysis_by_ministry(year, prev_year)["by_ministry"]
    if below_nz:
        ministry_rows = [row for row in ministry_rows if row["below_nz"] > 0]

    ministry_rows = _sort_items(
        ministry_rows,
        request.GET.get("sort"),
        request.GET.get("order"),
        _COST_SORT_FIELDS,
    )

    context = {
        "year": year,
        "prev_year": prev_year,
        "ministries": ministry_rows,
        "ministry_totals": _cost_totals(ministry_rows),
        "below_nz": below_nz,
        "has_data": bool(ministry_rows),
    }
    return render(request, "vuz/analitic_cost.html", context)


def cost_analysis_ministry(request, year, ministry_id):
    """Детализация анализа стоимости по вузам одного учредителя."""
    prev_year = year - 1
    below_nz = request.GET.get("below_nz") == "on"

    ministry_rows = get_cost_analysis_by_ministry(year, prev_year)["by_ministry"]
    selected_ministry = next(
        (row for row in ministry_rows if row["ministry_id"] == ministry_id), None
    )
    if selected_ministry is None:
        return redirect("cost_analysis_view", year=year)

    vuz_rows = [
        row
        for row in get_cost_analysis(year, prev_year)["by_vuz"]
        if row["ministry_id"] == ministry_id
    ]
    if below_nz:
        vuz_rows = [row for row in vuz_rows if row["below_nz"] > 0]

    vuz_rows = _sort_items(
        vuz_rows,
        request.GET.get("sort"),
        request.GET.get("order"),
        _COST_SORT_FIELDS,
    )

    context = {
        "year": year,
        "prev_year": prev_year,
        "ministry": selected_ministry,
        "vuz_rows": vuz_rows,
        "vuz_totals": _cost_totals(vuz_rows),
        "below_nz": below_nz,
        "has_data": bool(vuz_rows),
    }
    return render(request, "vuz/analitic_cost_ministry.html", context)


def vuz_price_growth(request, vuz_id, year):
    """Рост цен по очным направлениям одного вуза за выбранный период."""
    raw_year_from = request.GET.get("year_from")
    raw_year_to = request.GET.get("year_to")

    try:
        year_from = int(raw_year_from) if raw_year_from else year - 1
        year_to = int(raw_year_to) if raw_year_to else year
    except ValueError:
        year_from = None
        year_to = None

    report = get_vuz_price_growth(vuz_id, year_from, year_to)
    rows = _put_new_price_rows_last(
        _sort_items(
            report["rows"],
            request.GET.get("sort"),
            request.GET.get("order"),
            {
                "fieldid",
                "fieldname",
                "profile",
                "prev_price",
                "current_price",
                "diff",
                "growth_percent",
                "category",
            },
        )
    )
    context = {
        "vuz": report["vuz"],
        "available_years": report["available_years"],
        "year_from": report["year_from"],
        "year_to": report["year_to"],
        "rows": rows,
        "has_comparison": report["has_comparison"],
        "can_compare": len(report["available_years"]) >= 2,
    }
    return render(request, "vuz/vuz_price_growth.html", context)


def analitic_price(request):
    # 1. Получаем параметры из GET-запроса
    field_id = request.GET.get("field_id")
    district_id = request.GET.get("district_id")
    region_id = request.GET.get("region_id")
    year_from = request.GET.get("year_from")
    year_to = request.GET.get("year_to")

    # 2. Данные для выпадающих списков
    districts = Districts.objects.exclude(id_district=EXCLUDED_DISTRICT_ID)
    regions = Regions.objects.exclude(id_region=EXCLUDED_REGION_ID)
    fields = Training.objects.all()

    # 3. Формируем базовый фильтр
    filter_condition = {}

    if field_id:
        filter_condition["fieldid"] = field_id

    # ВАЖНО: используем __id_district_id, так как фильтруем через связь FK
    if district_id and district_id != "9999":
        filter_condition["id_vuz__id_district_id"] = int(district_id)

    if region_id:
        filter_condition["id_vuz__id_region_id"] = int(region_id)

    yearly_stats = []

    # 4. Основной цикл расчетов
    if year_from and year_to:
        y_start = int(year_from)
        y_end = int(year_to)

        for year in range(y_start, y_end + 1):
            current_filter = filter_condition.copy()
            current_filter["year"] = year

            # Агрегируем среднюю стоимость
            avg_price = (
                Main.objects.filter(**current_filter)
                .exclude(id_vuz__id_region_id=EXCLUDED_REGION_ID)
                .aggregate(Avg("course1"))["course1__avg"]
            )

            # Текущие данные за год
            current_data = {
                "year": year,
                "price": float(avg_price) if avg_price else 0,
                "diff_price": 0,
                "diff_percent": 0,
            }

            # 5. Расчет динамики (сравнение с предыдущим годом в списке)
            if len(yearly_stats) > 0:
                prev_year_data = yearly_stats[-1]
                if current_data["price"] and prev_year_data["price"]:
                    diff = current_data["price"] - prev_year_data["price"]
                    percent = (diff / prev_year_data["price"]) * 100
                    current_data["diff_price"] = diff
                    current_data["diff_percent"] = percent

            yearly_stats.append(current_data)

    # 6. Расчет итоговых показателей за весь период
    overall_stats = None
    if len(yearly_stats) > 1:
        first = yearly_stats[0]
        last = yearly_stats[-1]
        if first["price"] > 0:
            overall_diff = last["price"] - first["price"]
            overall_stats = {
                "diff": overall_diff,
                "percent": (overall_diff / first["price"]) * 100,
            }

    # 7. Создание связей
    connections = {}
    valid_combinations = (
        Main.objects.exclude(id_vuz__id_region_id=EXCLUDED_REGION_ID)
        .exclude(id_vuz__id_district_id=EXCLUDED_DISTRICT_ID)
        .values("fieldid", "id_vuz__id_district_id", "id_vuz__id_region_id")
        .distinct()
    )

    for item in valid_combinations:
        f_id = str(item["fieldid"])
        d_id = str(item["id_vuz__id_district_id"])
        r_id = str(item["id_vuz__id_region_id"])

        if f_id not in connections:
            connections[f_id] = {"districts": set(), "regions": set()}

        connections[f_id]["districts"].add(d_id)
        connections[f_id]["regions"].add(r_id)

    # Преобразуем set в list для JSON
    for f_id in connections:
        connections[f_id]["districts"] = list(connections[f_id]["districts"])
        connections[f_id]["regions"] = list(connections[f_id]["regions"])

    context = {
        "districts": districts,
        "regions": regions,
        "fields": fields,
        "selected_district": district_id,
        "selected_region": region_id,
        "selected_field": field_id,
        "yearly_stats": yearly_stats,
        "overall_stats": overall_stats,
        "connections_json": json.dumps(connections),
    }

    return render(request, "vuz/analitic_price.html", context)
