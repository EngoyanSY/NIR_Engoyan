from django.urls import path

from . import views

urlpatterns = [
    path("", views.vuz, name="vuz_view"),
    path("<int:vuz_id>/", views.vuz_info, name="vuz_info_view"),
    path("<int:year>/<int:vuz_id>/profit/", views.vuz_profit, name="vuz_profit_view"),
    path("<int:year>/prog/<int:vuz_id>/", views.prog, name="prog_view"),
    path("<int:year>/analitic/prog/", views.field_stat, name="prog_stat_view"),
    path(
        "<int:year>/analitic/income/", views.income_report, name="income_report_view"
    ),
    path("<int:year>/analitic/cost/", views.cost_analysis, name="cost_analysis_view"),
    path(
        "<int:year>/analitic/cost/ministry/<int:ministry_id>/",
        views.cost_analysis_ministry,
        name="cost_analysis_ministry_view",
    ),
    path(
        "<int:year>/<int:vuz_id>/price-growth/",
        views.vuz_price_growth,
        name="vuz_price_growth_view",
    ),
    path(
        "<int:year>/analitic/district/",
        views.analitic_districts_get,
        name="analitic_districts_view",
    ),
    path("analitic/price/", views.analitic_price, name="analitic_price_view"),
]
