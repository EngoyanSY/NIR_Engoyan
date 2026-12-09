from django.db import models


class Program(models.Model):
    progid = models.IntegerField(primary_key=True)
    progname = models.CharField(max_length=25)
    progcode = models.IntegerField(null=True)

    class Meta:
        db_table = "Program"


class Training(models.Model):
    fieldid = models.CharField(max_length=8, primary_key=True)
    fieldname = models.CharField(max_length=200)
    progid = models.ForeignKey(Program, on_delete=models.CASCADE, db_column="progid")
    progcode = models.IntegerField(null=True)

    class Meta:
        db_table = "Training"


class Ministries(models.Model):
    id_ministry = models.IntegerField(primary_key=True)
    ministry = models.CharField(max_length=150)

    class Meta:
        db_table = "Ministries"


class Districts(models.Model):
    id_district = models.IntegerField(primary_key=True)
    district = models.CharField(max_length=20)

    class Meta:
        db_table = "Districts"


class Regions(models.Model):
    id_region = models.IntegerField(primary_key=True)
    region = models.CharField(max_length=40)
    id_district = models.ForeignKey(
        Districts, on_delete=models.CASCADE, db_column="id_district"
    )

    class Meta:
        db_table = "Regions"


class Vuz(models.Model):
    id_listedu = models.IntegerField(unique=True)
    id_parent = models.IntegerField()
    fullname = models.CharField(max_length=500)
    name = models.CharField(max_length=300)
    address = models.CharField(max_length=200)
    rector = models.CharField(max_length=50)
    id_region = models.ForeignKey(
        Regions, on_delete=models.CASCADE, db_column="id_region"
    )
    id_district = models.ForeignKey(
        Districts, on_delete=models.CASCADE, db_column="id_district"
    )
    id_ministry = models.ForeignKey(
        Ministries, on_delete=models.CASCADE, db_column="id_ministry"
    )

    class Meta:
        db_table = "Vuz"


class Main(models.Model):
    id = models.IntegerField(primary_key=True, serialize=False)
    id_vuz = models.ForeignKey(
        Vuz, on_delete=models.CASCADE, default=0, db_column="id_vuz"
    )
    progid = models.ForeignKey(Program, on_delete=models.CASCADE, db_column="progid")
    fieldid = models.ForeignKey(
        Training, on_delete=models.CASCADE, db_column="fieldid"
    )
    profile = models.CharField(max_length=100)
    formname = models.CharField(max_length=12)

    course1 = models.IntegerField(null=True)
    course2 = models.IntegerField(null=True)
    course3 = models.IntegerField(null=True)
    course4 = models.IntegerField(null=True)
    course5 = models.IntegerField(null=True)
    course6 = models.IntegerField(null=True)
    course7 = models.IntegerField(null=True)

    dcont1 = models.IntegerField(null=True)
    dcont2 = models.IntegerField(null=True)
    dcont3 = models.IntegerField(null=True)
    dcont4 = models.IntegerField(null=True)
    dcont5 = models.IntegerField(null=True)
    dcont6 = models.IntegerField(null=True)
    dcont7 = models.IntegerField(null=True)

    year = models.IntegerField(default=2023)

    class Meta:
        db_table = "Main"

class Discount(models.Model):
    id_main = models.ForeignKey(Main, on_delete=models.CASCADE, db_column="id_main", default=0)
    discount = models.IntegerField()
    dcont1 = models.IntegerField(null=True)
    dcont2 = models.IntegerField(null=True)
    dcont3 = models.IntegerField(null=True)
    dcont4 = models.IntegerField(null=True)
    dcont5 = models.IntegerField(null=True)
    dcont6 = models.IntegerField(null=True)
    dcont7 = models.IntegerField(null=True)

    class Meta:
        db_table = "Discount"

class Knowledge(models.Model):
    fieldeduid = models.IntegerField(primary_key=True)
    fieldedu = models.CharField(max_length=80)

    class Meta:
        db_table = "Knowledge"

class UGNP(models.Model):
    ugnp = models.CharField(max_length=8, primary_key=True)
    groupname = models.CharField(max_length=80)
    fieldeduid = models.ForeignKey(
        Knowledge, on_delete=models.CASCADE, db_column="fieldeduid"
    )

    class Meta:
        db_table = "UGNP"



class FormOfStudy(models.IntegerChoices):
    FULL_TIME = 1, "очная"
    EVENING_FULL_TIME = 2, "очно-заочная"
    PART_TIME = 3, "заочная"


# Соответствие кода формы из файлов мониторинга имени формы в таблице Main
FORM_ID_TO_NAME = {
    FormOfStudy.FULL_TIME: "очная",
    FormOfStudy.EVENING_FULL_TIME: "очно-заочная",
    FormOfStudy.PART_TIME: "заочная",
}


class BNZ(models.Model):
    """Базовые нормативы затрат (лист БНЗ файла мониторинга)."""

    year = models.IntegerField()
    ugprog = models.CharField(max_length=8)
    formid = models.SmallIntegerField(choices=FormOfStudy.choices)
    progid = models.ForeignKey(Program, on_delete=models.CASCADE, db_column="progid")
    costgroupid = models.IntegerField()
    cost = models.IntegerField()

    class Meta:
        db_table = "BNZ"
        unique_together = (("year", "ugprog", "formid"),)


class NZ(models.Model):
    """Региональные нормативы затрат (лист НЗ файла мониторинга)."""

    year = models.IntegerField()
    region = models.ForeignKey(Regions, on_delete=models.CASCADE, db_column="id_region")
    progid = models.ForeignKey(Program, on_delete=models.CASCADE, db_column="progid")
    formid = models.SmallIntegerField(choices=FormOfStudy.choices)
    costgroupid = models.IntegerField()
    nz = models.IntegerField()

    class Meta:
        db_table = "NZ"
        unique_together = (
            ("year", "region", "progid", "formid", "costgroupid"),
        )


class Contingent(models.Model):
    """Фактический платный (dcont) и бюджетный (bcont) контингент по курсам."""

    year = models.IntegerField(default=2025)
    vuz = models.ForeignKey(Vuz, on_delete=models.CASCADE, db_column="id_vuz")
    fieldid = models.ForeignKey(Training, on_delete=models.CASCADE, db_column="fieldid")
    formid = models.SmallIntegerField(choices=FormOfStudy.choices)

    dcont1 = models.IntegerField(null=True)
    dcont2 = models.IntegerField(null=True)
    dcont3 = models.IntegerField(null=True)
    dcont4 = models.IntegerField(null=True)
    dcont5 = models.IntegerField(null=True)
    dcont6 = models.IntegerField(null=True)
    dcont7 = models.IntegerField(null=True)

    bcont1 = models.IntegerField(null=True)
    bcont2 = models.IntegerField(null=True)
    bcont3 = models.IntegerField(null=True)
    bcont4 = models.IntegerField(null=True)
    bcont5 = models.IntegerField(null=True)
    bcont6 = models.IntegerField(null=True)
    bcont7 = models.IntegerField(null=True)

    class Meta:
        db_table = "Contingent"
        unique_together = (("year", "vuz", "fieldid", "formid"),)
