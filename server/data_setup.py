"""First-use project connections, CSV imports, and bundled sample datasets."""
import csv
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

import duckdb

from . import sample_knowledge
from . import sources, modeling, projects as P, runtime as R, storage as S

MAX_CSV_BYTES = 100_000_000
MAX_CSV_FILES = 10
SAMPLE_MODELS = {
    "customers": "olist_customers_dataset",
    "order_items": "olist_order_items_dataset",
    "orders": "olist_orders_dataset",
    "order_payments": "olist_order_payments_dataset",
    "products": "olist_products_dataset",
    "order_reviews": "olist_order_reviews_dataset",
    "geolocation": "olist_geolocation_dataset",
    "sellers": "olist_sellers_dataset",
    "product_category_name_translation": "product_category_name_translation",
}
SAMPLE_JOINS = [
    ("orders", "customer_id", "customers", "customer_id", "MANY_TO_ONE"),
    ("order_items", "order_id", "orders", "order_id", "MANY_TO_ONE"),
    ("order_items", "product_id", "products", "product_id", "MANY_TO_ONE"),
    ("order_items", "seller_id", "sellers", "seller_id", "MANY_TO_ONE"),
    ("order_payments", "order_id", "orders", "order_id", "MANY_TO_ONE"),
    ("order_reviews", "order_id", "orders", "order_id", "MANY_TO_ONE"),
    ("products", "product_category_name", "product_category_name_translation", "product_category_name", "MANY_TO_ONE"),
    ("customers", "customer_zip_code_prefix", "geolocation", "geolocation_zip_code_prefix", "MANY_TO_MANY"),
    ("sellers", "seller_zip_code_prefix", "geolocation", "geolocation_zip_code_prefix", "MANY_TO_MANY"),
]
SAMPLE_KEYS = {
    "customers": "customer_id", "orders": "order_id", "products": "product_id", "sellers": "seller_id",
    "order_items": ["order_id", "order_item_id"], "order_payments": ["order_id", "payment_sequential"],
    "product_category_name_translation": "product_category_name",
}


def _sample_directory():
    return Path(os.environ.get("WREN_UI_SAMPLE_DIRECTORY", "/app/sample-data"))


# Additional datasets are installed as local Parquet assets under their ID.
# Never interpolate a request value into an import path.
def _dataset(key, keys, joins):
    files = {table: key + "/" + table for table in keys}
    return files, keys, joins


SAMPLES = {
    "ecommerce": (SAMPLE_MODELS, SAMPLE_KEYS, SAMPLE_JOINS),
    "hotel-reviews": _dataset("hotel-reviews", {
        "reviews": "review_id", "users": "user_id", "hotels": "hotel_id",
    }, [
        ("reviews", "hotel_id", "hotels", "hotel_id", "MANY_TO_ONE"),
        ("reviews", "user_id", "users", "user_id", "MANY_TO_ONE"),
    ]),
    "credit-card": _dataset("credit-card", {
        "transactions": "id", "users": "id", "cards": "id", "mcc_codes": "mcc",
        "train_fraud_labels": "transaction_id",
    }, [
        ("transactions", "client_id", "users", "id", "MANY_TO_ONE"),
        ("transactions", "card_id", "cards", "id", "MANY_TO_ONE"),
        ("cards", "client_id", "users", "id", "MANY_TO_ONE"),
        ("transactions", "mcc", "mcc_codes", "mcc", "MANY_TO_ONE"),
        ("transactions", "id", "train_fraud_labels", "transaction_id", "ONE_TO_ONE"),
    ]),
    "human-resources": _dataset("human-resources", {
        "employees": "emp_no", "departments": "dept_no",
        "salaries": ["emp_no", "from_date"], "titles": ["emp_no", "title", "from_date"],
        "dept_emp": ["emp_no", "dept_no"], "dept_manager": ["emp_no", "dept_no"],
    }, [
        (table, "emp_no", "employees", "emp_no", "MANY_TO_ONE")
        for table in ("salaries", "titles", "dept_emp", "dept_manager")
    ] + [
        (table, "dept_no", "departments", "dept_no", "MANY_TO_ONE")
        for table in ("dept_emp", "dept_manager")
    ]),
    "supply-chain": _dataset("supply-chain", {
        "sales": "sku", "products": "sku", "suppliers": "supplier_id",
        "customers": "customer_id", "shipping": "sku", "manufacturing": "sku",
    }, [
        ("sales", "sku", table, "sku", "ONE_TO_ONE")
        for table in ("products", "shipping", "manufacturing")
    ] + [
        ("sales", "customer_id", "customers", "customer_id", "MANY_TO_ONE"),
        ("sales", "supplier_id", "suppliers", "supplier_id", "MANY_TO_ONE"),
    ]),
}


def sample_available(key):
    if not isinstance(key, str) or key not in SAMPLES:
        return False
    try:
        for filename in SAMPLES[key][0].values():
            path = _sample_directory() / (filename + ".parquet")
            if not path.is_file() or path.stat().st_size < 12:
                return False
        return True
    except OSError:
        return False


def capabilities():
    samples = {key: sample_available(key) for key in SAMPLES}
    return {"mysql": R.mysql_available(), "ecommerce": samples["ecommerce"], "samples": samples,
            "forms": {k:sources.form(k) for k in sources.DRIVERS}}


def _check(pid, body):
    project = S.get("project", pid)
    P.check_revision(pid, body.get("base_revision"))
    if body.get("reset_id") != project.get("last_reset_id"):
        raise S.Problem("项目已重置，请重新进入数据连接", 409, "setup_conflict")
    if project.get("active_release_id") or any(
        any((P.path_for(pid) / kind).glob("*/metadata.yml")) for kind in P.KINDS
    ):
        raise S.Problem("请在空项目中建立新连接", 409, "setup_already_configured")
    return project


def _credentials(project, body):
    source = body.get("source")
    if not isinstance(source,str) or source not in sources.DRIVERS:
        raise S.Problem("此数据库连接器当前不可用", 409, "connector_unavailable")
    if source == "mysql" and not R.mysql_available():
        raise S.Problem("当前部署缺少 MySQL 驱动", 409, "connector_unavailable")
    supplied = body.get("connection")
    if not isinstance(supplied, dict):
        raise S.Problem("请填写连接配置")
    old = S.secret("conn:" + project["id"]) if project["data_source"] == source else {}
    connection = P.database_parameters(source, supplied, old)
    return source, connection


def check_database(pid, body):
    with S.LOCK:
        project = _check(pid, body)
        source, connection = _credentials(project, body)
    return {"tables": _discover(source, connection)}


def _discover(source, connection):
    try:
        return R.discover(source, connection)
    except S.Problem:
        raise
    except Exception as exc:
        logging.getLogger(__name__).info("Database setup connection failed: %s", type(exc).__name__)
        raise S.Problem("连接失败，请检查主机、端口、凭据、SSL 和账户权限", 400, "connection_failed") from exc


def _quote(value):
    return '"' + value.replace('"', '""') + '"'


def _write_and_publish(pid, project, source, connection, definitions, relationships, actor, details, database=None):
    root = P.path_for(pid)
    layout = root / "wren_project.yml"
    relations = root / "relationships.yml"
    profile = S.DATA / "profiles" / pid / "profiles.yml"
    original = {file: file.read_text() if file.exists() else None for file in (layout, relations, profile)}
    original_connection = S.secret("conn:" + pid)
    target = root.parent / "database" / "warehouse.duckdb"
    created = []
    seeded = []
    with tempfile.TemporaryDirectory(prefix=".setup-", dir=root.parent) as backup:
        previous_db = Path(backup) / target.name
        previous_db_moved = False
        installed_db = False
        try:
            if database:
                target.parent.mkdir(exist_ok=True)
                if target.exists():
                    target.replace(previous_db)
                    previous_db_moved = True
                database.replace(target)
                installed_db = True
            config = P.load_yaml(layout)
            P.save_yaml(layout, {**config, "data_source": sources.dialect(source)})
            S.put("project", {**project, **details, "data_source": source}, project=pid)
            if source != project["data_source"]:
                S.secret("conn:" + pid, {})
            P.configure(pid, connection)
            for name, definition in definitions.items():
                folder = root / "models" / name
                folder.mkdir()
                created.append(folder)
                P.save_yaml(folder / "metadata.yml", definition)
            if details.get("sample_dataset"):
                for relative, content in sample_knowledge.documents(details["sample_dataset"], definitions):
                    target_doc = P.knowledge_target(pid, relative)
                    if target_doc.exists() or target_doc.with_suffix(".md.disabled").exists():
                        continue
                    if not target_doc.parent.exists():
                        target_doc.parent.mkdir()
                        created.append(target_doc.parent)
                    seeded.append(target_doc)
                    S.atomic(target_doc, content)
            P.save_yaml(relations, {"relationships": relationships})
            P.mark_ui(pid)
            P.publish(pid, P.revision(pid), actor)
        except Exception:
            for file in seeded:
                file.unlink(missing_ok=True)
            for folder in created:
                shutil.rmtree(folder)
            for file, content in original.items():
                if content is None:
                    file.unlink(missing_ok=True)
                else:
                    S.atomic(file, content)
            if installed_db:
                target.unlink()
            if previous_db_moved:
                previous_db.replace(target)
            S.secret("conn:" + pid, original_connection)
            S.put("project", project, project=pid)
            raise
    return {"models": [{"name": name, "label": value.get("properties", {}).get("display_name", name)}
                       for name, value in definitions.items()]}


def _database_relations(body, selected, tables, definitions):
    # An explicit list (including []) is authoritative after review in the wizard.
    physical = [row for key in dict.fromkeys(selected) for row in tables[key].get("foreign_keys",[])
                if row["to_key"] in selected]
    rows = body.get("relationships", physical)
    if not isinstance(rows, list) or len(rows) > 200:
        raise S.Problem("关系列表格式错误")
    result = []
    for row in rows:
        if isinstance(row,dict) and "from_key" in row and row not in physical:
            raise S.Problem("数据库外键已变更，请重新读取表结构",409)
        result.append(modeling._relation(row, definitions, result))
    return result


def finish_database(pid, body, actor):
    with S.LOCK:
        project = _check(pid, body)
        source, connection = _credentials(project, body)
    selected = body.get("tables")
    if not isinstance(selected, list) or not selected or any(not isinstance(key, str) for key in selected):
        raise S.Problem("请至少选择一张数据表")
    tables = {_table_key(t): t for t in _discover(source, connection)}
    if set(selected) - tables.keys():
        raise S.Problem("部分数据表已不可访问，请重新读取表结构", 409)
    definitions = {}
    for key in dict.fromkeys(selected):
        table = tables[key]
        name = table["table"]
        if name in definitions:
            raise S.Problem("选中的数据表存在同名模型，请分别导入", 409)
        definitions[name] = P.source_table_definition(source, table)
    relationships = _database_relations(body, selected, tables, definitions)
    label = body.get("display_name")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 100:
        raise S.Problem("请输入 1 至 100 字符的显示名称")
    with S.LOCK:
        project = _check(pid, body)
        return _write_and_publish(pid, project, source, connection, definitions, relationships, actor,
                                  {"setup_source": "database", "connection_display_name": label.strip()})


def _table_key(table):
    return ".".join(table[key] for key in ("catalog", "schema", "table"))


def _upload_directory(pid, project):
    root = P.path_for(pid).parent / ".setup-csv"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = root / (project.get("last_reset_id") or "initial")
    target.mkdir(exist_ok=True, mode=0o700)
    return target


def _file_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise S.Problem("文件标识无效")
    return value


def _filename(header):
    name = unquote(header or "", errors="strict")
    if not name.lower().endswith(".csv") or len(name) > 180 or any(c in name for c in "/\\\x00\r\n"):
        raise S.Problem("请选择有效的 CSV 文件")
    return name


def _read_csv(connection, path, name=None):
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            header = next(csv.reader(source, strict=True), [])
        if not header or any(not item.strip() or any(ord(char) < 32 for char in item) for item in header):
            raise S.Problem("CSV 第一行必须包含有效列名")
        if len({item.casefold() for item in header}) != len(header):
            raise S.Problem("CSV 存在重复列名")
        relation = connection.read_csv(str(path), header=True, delimiter=",", strict_mode=True,
                                       null_padding=False, parallel=False, normalize_names=False)
        if name is not None:
            relation.create(name)
        else:
            relation.aggregate("count(*)").fetchone()
    except (UnicodeError, csv.Error, duckdb.InvalidInputException, duckdb.ConversionException) as exc:
        raise S.Problem("CSV 格式无效，请使用 UTF-8、逗号分隔，并检查列数及引号", 400, "invalid_csv") from exc


async def upload_csv(pid, token, request, revision, reset_id):
    token = _file_id(token)
    try:
        name = _filename(request.headers.get("x-csv-name"))
    except UnicodeError as exc:
        raise S.Problem("文件名编码无效") from exc
    body = {"base_revision": revision, "reset_id": reset_id}
    with S.LOCK:
        target = _upload_directory(pid, _check(pid, body))
        for stale in target.iterdir():
            if stale.is_dir() and time.time() - stale.stat().st_mtime > 86400:
                shutil.rmtree(stale)
        if len(list(target.iterdir())) >= MAX_CSV_FILES:
            raise S.Problem("最多上传 10 个 CSV 文件")
        folder = target / token
        try:
            folder.mkdir()
        except FileExistsError as exc:
            raise S.Problem("此文件已经上传", 409) from exc
    path = folder / "input.csv"
    try:
        size = 0
        with path.open("wb") as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_CSV_BYTES:
                    raise S.Problem("单个 CSV 文件最多 100 MB", 413)
                stream.write(chunk)
        from starlette.concurrency import run_in_threadpool

        def validate():
            with duckdb.connect() as connection:
                _read_csv(connection, path)
        await run_in_threadpool(validate)
        with S.LOCK:
            _check(pid, body)
            S.atomic(folder / "name", name)
        return {"id": token, "name": name, "size": size}
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def delete_csv(pid, token, body):
    with S.LOCK:
        folder = _upload_directory(pid, _check(pid, body)) / _file_id(token)
        if (folder / "name").is_file():
            shutil.rmtree(folder)
    return {"ok": True}


def _csv_name(name, used):
    slug = re.sub(r"[^A-Za-z0-9_]+", "_", Path(name).stem).strip("_") or "csv"
    if slug[0].isdigit():
        slug = "csv_" + slug
    slug = slug[:70]
    candidate = slug
    suffix = 2
    while candidate.casefold() in used:
        candidate = f"{slug}_{suffix}"
        suffix += 1
    used.add(candidate.casefold())
    return candidate


def finish_csv(pid, body, actor):
    tokens = body.get("files")
    if not isinstance(tokens, list) or not 1 <= len(tokens) <= MAX_CSV_FILES:
        raise S.Problem("请选择 1 至 10 个 CSV 文件")
    ids = [_file_id(token) for token in tokens]
    if len(set(ids)) != len(ids):
        raise S.Problem("文件列表中有重复的文件")
    with S.LOCK:
        project = _check(pid, body)
        target = _upload_directory(pid, project)
        with tempfile.TemporaryDirectory(prefix=".csv-build-", dir=P.path_for(pid).parent) as scratch:
            database = Path(scratch) / "warehouse.duckdb"
            aliases = {}
            used = set()
            with duckdb.connect(str(database)) as connection:
                for token in ids:
                    folder = target / token
                    if not (folder / "name").is_file():
                        raise S.Problem("部分 CSV 已失效，请移除后重新上传", 409)
                    label = (folder / "name").read_text()
                    name = _csv_name(label, used)
                    aliases[name] = Path(label).stem
                    _read_csv(connection, folder / "input.csv", name)
            definitions = _duck_definitions(database, aliases)
            result = _write_and_publish(pid, project, "duckdb", {}, definitions, [], actor,
                                        {"setup_source": "csv"}, database)
        for token in ids:
            shutil.rmtree(target / token, ignore_errors=True)
        return result


def _duck_definitions(database, aliases):
    tables = R.discover("duckdb", {"url": str(database.parent)})
    definitions = {}
    for table in tables:
        name = table["table"]
        definition = P.source_table_definition("duckdb", table)
        if aliases[name] != name:
            definition["properties"] = {**definition.get("properties", {}), "display_name": aliases[name]}
        definitions[name] = definition
    return definitions


def finish_sample(pid, body, actor):
    key = body.get("dataset")
    if not sample_available(key):
        raise S.Problem("所选示例数据集当前不可用", 409, "sample_unavailable")
    models, keys, joins = SAMPLES[key]
    with S.LOCK:
        project = _check(pid, body)
    # Build outside the shared project lock. Recheck reset ID and revision before publishing.
    with tempfile.TemporaryDirectory(prefix=".sample-build-", dir=S.DATA) as scratch:
        database = Path(scratch) / "warehouse.duckdb"
        try:
            with duckdb.connect(str(database), config={"threads": 2, "memory_limit": "768MB"}) as connection:
                for name, filename in models.items():
                    location = _sample_directory() / (filename + ".parquet")
                    connection.execute("CREATE TABLE " + _quote(name) + " AS SELECT * FROM read_parquet(?)", [str(location)])
            definitions = _duck_definitions(database, {name: name.replace("_", " ") for name in models})
            for name, primary in keys.items():
                definitions[name]["primary_key"] = primary
            relationships = []
            for source, from_column, target, to_column, kind in joins:
                raw = {"from_model": source, "from_column": from_column, "to_model": target,
                       "to_column": to_column, "join_type": kind}
                relationships.append(modeling._relation(raw, definitions, relationships))
        except (OSError, duckdb.Error, KeyError) as exc:
            raise S.Problem("示例数据读取失败，请检查数据文件和磁盘空间", 500, "sample_read_failed") from exc
        with S.LOCK:
            current = _check(pid, body)
            if current.get("connection_revision") != project.get("connection_revision"):
                raise S.Problem("项目连接已变更，请刷新后重试", 409, "setup_conflict")
            return _write_and_publish(pid, current, "duckdb", {}, definitions, relationships, actor,
                                      {"setup_source": "sample", "sample_dataset": key, "sample_knowledge_version": int(key in sample_knowledge.PACKS)}, database)
