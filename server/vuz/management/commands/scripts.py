import pandas as pd
import os
from django.core.management.base import BaseCommand

from ...models import (
    Main,
    Vuz,
    Regions,
    Districts,
    Ministries,
    Program,
    Training,
    Discount,
    Knowledge,
    UGNP,
    BNZ,
    NZ,
    Contingent,
    FORM_ID_TO_NAME,
)


class Command(BaseCommand):
    help = "Загрузка данных из Excel файлов в базу с возможностью дополнения"

    def _check_file_exists(self, file_path, table_name):
        """Проверяет наличие файла и выводит сообщение"""
        if not os.path.exists(file_path):
            self.stdout.write(
                self.style.WARNING(
                    f"Файл не найден, пропускаем: {table_name} "
                    f"({os.path.basename(file_path)})"
                )
            )
            return False

        self.stdout.write(
            self.style.NOTICE(
                f"Файл найден: {os.path.basename(file_path)} → загружаем {table_name}"
            )
        )
        return True

    def handle(self, *args, **kwargs):
        current_dir = os.path.dirname(__file__)
        data_path = os.path.join(current_dir, "..", "..", "..", "data")

        self.stdout.write(self.style.WARNING("=== Начало загрузки данных ==="))

        # === 1. Справочники (get_or_create — безопасно дополняются) ===
        self.load_ministries(os.path.join(data_path, "Министерства.xlsx"))
        self.load_districts(os.path.join(data_path, "Округа.xlsx"))
        self.load_regions(os.path.join(data_path, "Регионы.xlsx"))
        self.load_programs(os.path.join(data_path, "Программы.xlsx"))
        self.load_training(os.path.join(data_path, "Направления подготовки.xlsx"))
        self.load_vuz(os.path.join(data_path, "Вузы.xlsx"))
        self.load_knowledge(os.path.join(data_path, "Области знаний.xlsx"))
        self.load_ugpn(os.path.join(data_path, "УГНП.xlsx"))

        # === 2. Основные таблицы (дополняются новыми записями) ===
        self.load_main(os.path.join(data_path, "main.xlsx"))
        self.load_discount(os.path.join(data_path, "Скидки.xlsx"))

        # === 3. Нормативы и фактический контингент (мониторинг 2025) ===
        self.load_bnz(os.path.join(data_path, "BNZ.xlsx"))
        self.load_nz(os.path.join(data_path, "NZ.xlsx"))
        self.load_contingent(os.path.join(data_path, "Contingent.xlsx"))

        self.stdout.write(
            self.style.SUCCESS("=== Загрузка данных успешно завершена ===")
        )

    # ====================== СПРАВОЧНИКИ ======================
    def load_ministries(self, file_path):
        if not self._check_file_exists(file_path, "Ministries"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            data = row.dropna().to_dict()
            _, created_flag = Ministries.objects.get_or_create(
                id_ministry=data["id_ministry"], defaults=data
            )
            if created_flag:
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Ministries: +{created} новых"))

    def load_districts(self, file_path):
        if not self._check_file_exists(file_path, "Districts"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            data = row.dropna().to_dict()
            _, created_flag = Districts.objects.get_or_create(
                id_district=data["id_district"], defaults=data
            )
            if created_flag:
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Districts: +{created} новых"))

    def load_regions(self, file_path):
        if not self._check_file_exists(file_path, "Regions"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            try:
                district = Districts.objects.get(id_district=row["id_district"])
                data = row.dropna().to_dict()
                data["id_district"] = district
                _, created_flag = Regions.objects.get_or_create(
                    id_region=data["id_region"], defaults=data
                )
                if created_flag:
                    created += 1
            except Districts.DoesNotExist:
                self.stderr.write(
                    self.style.ERROR(f"District не найден: {row.get('id_district')}")
                )
        self.stdout.write(self.style.SUCCESS(f"Regions: +{created} новых"))

    def load_programs(self, file_path):
        if not self._check_file_exists(file_path, "Programs"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            data = row.dropna().to_dict()
            _, created_flag = Program.objects.get_or_create(
                progid=data["progid"], defaults=data
            )
            if created_flag:
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Programs: +{created} новых"))

    def load_training(self, file_path):
        if not self._check_file_exists(file_path, "Training"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            try:
                program = Program.objects.get(progid=row["progid"])
                data = row.dropna().to_dict()
                data["progid"] = program
                _, created_flag = Training.objects.get_or_create(
                    fieldid=data["fieldid"], defaults=data
                )
                if created_flag:
                    created += 1
            except Program.DoesNotExist:
                self.stderr.write(
                    self.style.ERROR(f"Program не найден: progid={row.get('progid')}")
                )
        self.stdout.write(self.style.SUCCESS(f"Training: +{created} новых"))

    def load_vuz(self, file_path):
        if not self._check_file_exists(file_path, "Vuz"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            try:
                district = Districts.objects.get(id_district=row["id_district"])
                region = Regions.objects.get(id_region=row["id_region"])
                ministry = Ministries.objects.get(id_ministry=row["id_ministry"])

                data = row.dropna().to_dict()
                data["id_district"] = district
                data["id_region"] = region
                data["id_ministry"] = ministry

                _, created_flag = Vuz.objects.get_or_create(
                    id_listedu=data["id_listedu"],
                    id_parent=data["id_parent"],
                    defaults=data,
                )
                if created_flag:
                    created += 1
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(f"Ошибка Vuz {row.get('id_listedu')}: {e}")
                )
        self.stdout.write(self.style.SUCCESS(f"Vuz: +{created} новых"))

    def load_knowledge(self, file_path):
        if not self._check_file_exists(file_path, "Knowledge"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            data = row.dropna().to_dict()
            _, created_flag = Knowledge.objects.get_or_create(
                fieldeduid=data["fieldeduid"], defaults=data
            )
            if created_flag:
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Knowledge: +{created} новых"))

    def load_ugpn(self, file_path):
        if not self._check_file_exists(file_path, "UGNP"):
            return
        df = pd.read_excel(file_path)
        created = 0
        for _, row in df.iterrows():
            try:
                knowledge = Knowledge.objects.get(fieldeduid=row["fieldeduid"])
                data = row.dropna().to_dict()
                data["fieldeduid"] = knowledge
                _, created_flag = UGNP.objects.get_or_create(
                    ugnp=data["ugnp"], defaults=data
                )
                if created_flag:
                    created += 1
            except Knowledge.DoesNotExist:
                self.stderr.write(
                    self.style.ERROR(
                        f"Knowledge не найден: fieldeduid={row.get('fieldeduid')}"
                    )
                )
        self.stdout.write(self.style.SUCCESS(f"UGNP: +{created} новых"))

    # ====================== ОСНОВНЫЕ ТАБЛИЦЫ ======================
    def load_main(self, file_path):
        """Дополняет таблицу Main только новыми записями"""
        if not self._check_file_exists(file_path, "Main"):
            return

        df = pd.read_excel(file_path)
        main_objects = []
        created_count = 0
        skipped_count = 0
        error_count = 0

        existing_ids = set(Main.objects.values_list("id", flat=True))

        for _, row in df.iterrows():
            try:
                vuz_instance = Vuz.objects.get(
                    id_listedu=row["id_listedu"], id_parent=row["id_parent"]
                )
                prog_instance = Program.objects.get(progid=row["progid"])
                training_instance = Training.objects.get(fieldid=row["fieldid"])

                main_data = row.dropna().to_dict()

                del main_data["id_listedu"]
                del main_data["id_parent"]

                main_data["id_vuz"] = vuz_instance
                main_data["progid"] = prog_instance
                main_data["fieldid"] = training_instance

                main_obj = Main(**main_data)

                if main_obj.id not in existing_ids:
                    main_objects.append(main_obj)
                    created_count += 1
                else:
                    skipped_count += 1

            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(f"Ошибка Main (id={row.get('id')}): {e}")
                )
                error_count += 1

        if main_objects:
            Main.objects.bulk_create(main_objects, batch_size=2000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Main: +{created_count} новых | {skipped_count} "
                f"пропущено | {error_count} ошибок"
            )
        )

    def load_discount(self, file_path):
        """Дополняет таблицу Discount только новыми записями"""
        if not self._check_file_exists(file_path, "Discount"):
            return

        df = pd.read_excel(file_path)

        discount_objects = []
        created_count = 0
        skipped_count = 0
        error_count = 0

        # Множество id_main, для которых уже есть запись в Discount
        existing_id_main = set(Discount.objects.values_list("id_main_id", flat=True))

        for _, row in df.iterrows():
            try:
                # Находим Main по полю id_main из Excel
                main_id = int(row["id_main"])  # важно: приводим к int
                main_instance = Main.objects.get(id=main_id)

                # Подготавливаем данные
                discount_data = row.dropna().to_dict()

                # Удаляем id_main из данных, т.к. мы его передаём через ForeignKey
                discount_data.pop("id_main", None)

                discount_data["id_main"] = main_instance

                # Создаём объект модели
                discount_obj = Discount(**discount_data)

                # Проверяем, есть ли уже скидка для этого id_main
                if main_id not in existing_id_main:
                    discount_objects.append(discount_obj)
                    created_count += 1
                else:
                    skipped_count += 1

            except Main.DoesNotExist:
                self.stderr.write(
                    self.style.ERROR(
                        f"Main не найден для id_main = {row.get('id_main')}"
                    )
                )
                error_count += 1
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(
                        f"Ошибка при обработке Discount "
                        f"(id_main={row.get('id_main')}): {e}"
                    )
                )
                error_count += 1

        # Массовое добавление новых записей
        if discount_objects:
            Discount.objects.bulk_create(discount_objects, batch_size=2000)
            self.stdout.write(
                self.style.SUCCESS(
                    f"bulk_create Discount: добавлено {len(discount_objects)} записей"
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Discount: +{created_count} новых | {skipped_count} "
                f"уже существовало | {error_count} ошибок"
            )
        )

    # ====================== НОРМАТИВЫ И КОНТИНГЕНТ ======================
    def _read_monitoring_table(self, file_path, sheet_name=0):
        """Читает xlsx мониторинга: шапкой становится строка с ключами (year, ...).

        В файлах мониторинга две шапки: русская и строка с английскими
        ключами (year, ugprog, ...). Данные идут после строки ключей.
        """
        raw = pd.read_excel(file_path, sheet_name=sheet_name, header=None, dtype=str)
        header_idx = None
        for i in range(min(len(raw), 10)):
            if str(raw.iat[i, 0]).strip().lower() == "year":
                header_idx = i
                break
        if header_idx is None:
            self.stderr.write(
                self.style.ERROR(
                    f"Не найдена строка заголовков (year, ...) "
                    f"в {os.path.basename(file_path)}"
                )
            )
            return None

        columns = [str(c).strip() for c in raw.iloc[header_idx]]
        df = raw.iloc[header_idx + 1 :].copy()
        df.columns = columns
        year_norm = df["year"].astype(str).str.strip().str.lower()
        df = df[year_norm != "year"]

        for col in df.columns:
            if col not in ("ugprog", "fieldid"):
                df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["year"])
        return df

    # ---------- BNZ ----------
    def load_bnz(self, file_path):
        """Загружает базовые нормативы затрат (таблица BNZ)."""
        if not self._check_file_exists(file_path, "BNZ"):
            return
        df = self._read_monitoring_table(file_path)
        if df is None:
            return
        self._import_bnz(df)

    def _import_bnz(self, df):
        programs = {p.progid: p for p in Program.objects.all()}
        # уровень из ugprog (01.03 -> 03) и ожидаемый progid
        level_to_progid = {"03": 62, "04": 68, "05": 65}

        created_count = skipped_count = error_count = 0
        for _, row in df.iterrows():
            try:
                ugprog = str(row["ugprog"]).strip()
                formid = int(row["formid"])
                progid = int(row["progid"])
                year = int(row["year"])
                costgroupid = int(row["costgroupid"])
                cost = int(row["cost"])

                expected_progid = level_to_progid.get(ugprog.split(".")[1])
                if expected_progid and expected_progid != progid:
                    self.stdout.write(
                        self.style.WARNING(
                            f"BNZ: ugprog {ugprog} обычно соответствует progid "
                            f"{expected_progid}, в файле {progid}"
                        )
                    )

                if formid not in FORM_ID_TO_NAME:
                    self.stderr.write(
                        self.style.ERROR(
                            f"BNZ: неизвестная форма обучения {formid} "
                            f"(ugprog={ugprog})"
                        )
                    )
                    error_count += 1
                    continue
                if progid not in programs:
                    self.stderr.write(
                        self.style.ERROR(f"BNZ: Program не найден progid={progid}")
                    )
                    error_count += 1
                    continue

                _, created_flag = BNZ.objects.get_or_create(
                    year=year,
                    ugprog=ugprog,
                    formid=formid,
                    defaults={
                        "progid": programs[progid],
                        "costgroupid": costgroupid,
                        "cost": cost,
                    },
                )
                if created_flag:
                    created_count += 1
                else:
                    skipped_count += 1
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(f"Ошибка BNZ (ugprog={row.get('ugprog')}): {e}")
                )
                error_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"BNZ: +{created_count} новых | {skipped_count} пропущено | "
                f"{error_count} ошибок"
            )
        )

    # ---------- NZ ----------
    def load_nz(self, file_path):
        """Загружает региональные нормативы затрат (таблица NZ)."""
        if not self._check_file_exists(file_path, "NZ"):
            return
        df = self._read_monitoring_table(file_path)
        if df is None:
            return
        self._import_nz(df)

    def _import_nz(self, df):
        programs = {p.progid: p for p in Program.objects.all()}
        regions = {r.id_region: r for r in Regions.objects.all()}

        created_count = skipped_count = error_count = 0
        for _, row in df.iterrows():
            try:
                year = int(row["year"])
                id_region = int(row["id_region"])
                progid = int(row["progid"])
                formid = int(row["formid"])
                costgroupid = int(row["costgroupid"])
                nz = int(row["nz"])

                if formid not in FORM_ID_TO_NAME:
                    self.stderr.write(
                        self.style.ERROR(
                            f"NZ: неизвестная форма обучения {formid} "
                            f"(id_region={id_region})"
                        )
                    )
                    error_count += 1
                    continue
                region = regions.get(id_region)
                if region is None:
                    self.stderr.write(
                        self.style.ERROR(
                            f"NZ: Regions не найден id_region={id_region}"
                        )
                    )
                    error_count += 1
                    continue
                if progid not in programs:
                    self.stderr.write(
                        self.style.ERROR(f"NZ: Program не найден progid={progid}")
                    )
                    error_count += 1
                    continue

                _, created_flag = NZ.objects.get_or_create(
                    year=year,
                    region=region,
                    progid=programs[progid],
                    formid=formid,
                    costgroupid=costgroupid,
                    defaults={"nz": nz},
                )
                if created_flag:
                    created_count += 1
                else:
                    skipped_count += 1
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(
                        f"Ошибка NZ (id_region={row.get('id_region')}): {e}"
                    )
                )
                error_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"NZ: +{created_count} новых | {skipped_count} пропущено | "
                f"{error_count} ошибок"
            )
        )

    # ---------- Contingent ----------
    def load_contingent(self, file_path):
        """Загружает фактический платный и бюджетный контингент."""
        if not self._check_file_exists(file_path, "Contingent"):
            return
        df = self._read_monitoring_table(file_path)
        if df is None:
            return
        self._import_contingent(df)

    def _import_contingent(self, df):
        vuz_map = {v.id_listedu: v for v in Vuz.objects.all()}
        field_map = {t.fieldid: t for t in Training.objects.all()}

        dcont_fields = [f"dcont{i}" for i in range(1, 8)]
        bcont_fields = [f"bcont{i}" for i in range(1, 8)]

        existing = set(
            Contingent.objects.values_list("year", "vuz_id", "fieldid_id", "formid")
        )

        objects_to_create = []
        created_count = skipped_count = error_count = 0

        for _, row in df.iterrows():
            try:
                year = int(row["year"])
                id_listedu = int(row["idlistedu"])
                fieldid = str(row["fieldid"]).strip()
                formid = int(row["formid"])

                if formid not in FORM_ID_TO_NAME:
                    self.stderr.write(
                        self.style.ERROR(
                            f"Contingent: неизвестная форма обучения {formid} "
                            f"(id_listedu={id_listedu})"
                        )
                    )
                    error_count += 1
                    continue

                vuz = vuz_map.get(id_listedu)
                if vuz is None:
                    self.stderr.write(
                        self.style.ERROR(
                            f"Contingent: Vuz не найден id_listedu={id_listedu}"
                        )
                    )
                    error_count += 1
                    continue

                training = field_map.get(fieldid)
                if training is None:
                    self.stderr.write(
                        self.style.ERROR(
                            f"Contingent: Training не найден fieldid={fieldid}"
                        )
                    )
                    error_count += 1
                    continue

                key = (year, vuz.pk, fieldid, formid)
                if key in existing:
                    skipped_count += 1
                    continue

                dconts = [
                    int(row[c]) if pd.notna(row[c]) else None for c in dcont_fields
                ]
                bconts = [
                    int(row[c]) if pd.notna(row[c]) else None for c in bcont_fields
                ]

                cont_data = dict(zip(dcont_fields, dconts))
                cont_data.update(dict(zip(bcont_fields, bconts)))

                objects_to_create.append(
                    Contingent(
                        year=year,
                        vuz=vuz,
                        fieldid=training,
                        formid=formid,
                        **cont_data,
                    )
                )
                existing.add(key)
                created_count += 1
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(
                        f"Ошибка Contingent (id_listedu={row.get('idlistedu')}, "
                        f"fieldid={row.get('fieldid')}): {e}"
                    )
                )
                error_count += 1

        if objects_to_create:
            Contingent.objects.bulk_create(objects_to_create, batch_size=2000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Contingent: +{created_count} новых | {skipped_count} пропущено | "
                f"{error_count} ошибок"
            )
        )
