"""Database connection forms and validation shared by setup and settings."""
import base64
import json
import os
import re
from functools import lru_cache
from importlib.util import find_spec

from wren.model.data_source import DataSource
from wren.model.field_registry import get_fields
from .storage import Problem

DRIVERS = {
    "postgres": "psycopg", "mysql": "MySQLdb", "doris": "MySQLdb", "starrocks": "MySQLdb",
    "bigquery": "google.cloud.bigquery", "mssql": "pyodbc", "oracle": "oracledb",
    "clickhouse": "clickhouse_connect", "trino": "trino", "snowflake": "snowflake.connector",
    "redshift": "redshift_connector", "databricks": "databricks.sql", "athena": "pyathena",
    "spark": "pyspark.sql.connect.session", "emr-spark": "pyspark.sql.connect.session",
    "athena-spark": "pyspark.sql.connect.session",
}
PORTS = {"mysql":3306, "postgres":5432, "doris":9030, "starrocks":9030, "oracle":1521,
         "mssql":1433, "clickhouse":8123, "trino":8080, "redshift":5439, "spark":15002}
LABELS = {"host":"主机", "port":"端口", "user":"用户名", "database":"数据库名称",
          "password":"密码", "ssl":"使用 SSL", "secure":"使用 HTTPS", "schema_name":"数据库 (Schema)",
          "workgroup":"工作组", "region_name":"AWS 区域", "account":"账户", "warehouse":"计算仓库",
          "schema":"Schema", "namespace":"数据库 (Schema)", "credentials":"服务账号 JSON",
          "private_key":"私钥 (PEM)", "dsn":"DSN", "encrypt":"加密连接"}
VARIANTS = {
    "redshift": ("redshift_type", {"redshift":"用户名和密码", "redshift_iam":"IAM"}),
    "databricks": ("databricks_type", {"token":"Access Token", "service_principal":"Service Principal"}),
    "bigquery": ("bigquery_type", {"dataset":"Dataset", "project":"Project"}),
}
PRIVATE = {"password", "private_key", "credentials", "access_token", "accessToken", "clientSecret",
           "client_secret", "aws_access_key_id", "aws_secret_access_key", "aws_session_token",
           "access_key_id", "access_key_secret", "web_identity_token", "dsn", "token", "connectionUrl", "api_key"}


def dialect(source):
    return "spark" if source in ("athena-spark", "emr-spark") else source


@lru_cache
def available(source):
    try:
        if find_spec(DRIVERS[source]) is None:
            return False
        if source == "mssql":
            import pyodbc
            return any(d in pyodbc.drivers() for d in ("ODBC Driver 18 for SQL Server", "FreeTDS"))
        return True
    except (ImportError, KeyError, OSError):
        return False


def fields(source, variant=None):
    engine = dialect(source)
    model = "athena" if source == "athena-spark" else engine
    result = []
    for item in get_fields(model, variant=variant):
        name = item.alias or item.name
        if item.input_type == "hidden" or name in ("dsn","job_timeout_ms","TDS_Version","driver","sslMode","sslCA",
                                                   "web_identity_token","role_arn","role_session_name"):
            continue
        if source == "athena-spark" and name in ("s3_staging_dir","schema_name"):
            continue
        required = item.required or name in ("host","port","region_name","aws_access_key_id",
                                              "aws_secret_access_key","credentials")
        if (source == "trino" and name=="user") or (source == "oracle" and name == "database") or (source=="mssql" and name=="password"):
            required = True
        kind = "password" if name in PRIVATE else "text"
        if name in ("private_key","credentials"):
            kind = "multiline"
        if name == "secure":
            kind = "switch"
        default = PORTS.get(engine) if name == "port" else None
        if name == "schema_name":
            default = "default"
        result.append(dict(name=name,label=LABELS.get(name,item.label),kind=kind,required=required,default=default))
    if engine in ("mysql","postgres","doris","starrocks","trino","mssql"):
        key = "encrypt" if engine == "mssql" else "ssl"
        result.append(dict(name=key,label=LABELS[key],kind="switch",default=engine=="mssql",required=False))
    if source in ("athena","athena-spark"):
        result.append(dict(name="workgroup",label="工作组",kind="text",required=source=="athena-spark"))
    if engine in ("spark","databricks"):
        result.append(dict(name="namespace",label=LABELS["namespace"],kind="text",required=False))
    if engine in ("mysql","postgres","doris","starrocks"):
        order = ["host","port","user","password","database","ssl"]
        result.sort(key=lambda field:order.index(field["name"]))
    return result


def form(source):
    selector, variants = VARIANTS.get(source,(None,{"default":""}))
    return {"available":available(source),"selector":selector,"variants":[
        {"value":key,"label":label,"fields":fields(source, key if selector else None)}
        for key,label in variants.items()]}


def public(values):
    return {key:value for key,value in values.items() if key not in PRIVATE}


def validate(source, supplied, previous=None):
    if source not in DRIVERS or not available(source):
        raise Problem("当前部署缺少此数据源的驱动",409,"connector_unavailable")
    previous = previous or {}
    selector, choices = VARIANTS.get(source,(None,{}))
    variant = supplied.get(selector,previous.get(selector,next(iter(choices),None))) if selector else None
    if selector and (not isinstance(variant,str) or variant not in choices):
        raise Problem("无效的认证方式")
    if selector and previous.get(selector) != variant:
        previous = {}
    values = {selector:variant} if selector else {}
    for field in fields(source,variant):
        name = field["name"]
        value = supplied.get(name,previous.get(name,field.get("default")))
        if name in PRIVATE and value in ("",None):
            value = previous.get(name)
        if value in ("",None):
            if field["required"]:
                raise Problem("缺少连接字段："+field["label"])
            continue
        if field["kind"] == "switch":
            if not isinstance(value,bool):
                raise Problem("连接开关格式无效")
        elif name == "port":
            if not re.fullmatch("[0-9]{1,5}",str(value)) or not 1<=int(value)<=65535:
                raise Problem("端口不合法")
            value = str(value)
        elif not isinstance(value,str) or not value.strip() or len(value)>65536:
            raise Problem("连接字段格式无效："+field["label"])
        elif name not in PRIVATE:
            value = value.strip()
        values[name] = value
    host = values.get("host") or values.get("serverHostname")
    if host:
        allowed = os.getenv("WREN_"+source.upper().replace("-","_")+"_HOSTS","")
        if not re.fullmatch(r"[\w.:-]+",host) or (allowed and host.lower() not in {h.strip().lower() for h in allowed.split(",")}):
            raise Problem("主机地址格式无效或不在部署许可名单中")
    if source == "bigquery":
        try:
            raw = values["credentials"].strip()
            obj = json.loads(raw if raw.startswith("{") else base64.b64decode(raw))
            if obj["type"]!="service_account" or obj["token_uri"]!="https://oauth2.googleapis.com/token":
                raise ValueError()
            values["credentials"] = base64.b64encode(json.dumps(obj).encode()).decode()
        except (TypeError, KeyError, ValueError):
            raise Problem("请提供有效的 Google 服务账号 JSON") from None
    if source == "trino" and values.get("password") and not values.get("ssl"):
        raise Problem("使用 Trino 密码认证时请开启 SSL")
    if source == "mssql" and not values.get("password"):
        raise Problem("请填写 SQL Server 密码")
    if source == "snowflake":
        if supplied.get("password") and not supplied.get("private_key"):
            values.pop("private_key",None)
        if supplied.get("private_key"):
            values.pop("password",None)
        if values.get("private_key"):
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
            try:
                key=serialization.load_pem_private_key(values["private_key"].encode(),password=None)
                if not isinstance(key,RSAPrivateKey):
                    raise ValueError()
            except (TypeError,ValueError):
                raise Problem("请提供有效的未加密 RSA PEM 私钥") from None
    if source == "snowflake" and not (values.get("password") or values.get("private_key")):
        raise Problem("请提供密码或私钥")
    if source == "athena" and not values["s3_staging_dir"].startswith("s3://"):
        raise Problem("请填写 S3 暂存路径")
    try:
        connection_info(source,values)
    except (TypeError,ValueError,KeyError):
        raise Problem("数据库连接参数无效") from None
    return values


def connection_info(source, values):
    engine = DataSource(dialect(source))
    if source == "athena-spark":
        return None
    if source=="snowflake" and values.get("private_key"):
        from cryptography.hazmat.primitives import serialization
        key=serialization.load_pem_private_key(values["private_key"].encode(),password=None)
        der=key.private_bytes(serialization.Encoding.DER,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        values={**values,"private_key":base64.b64encode(der).decode()}
    info = engine.get_connection_info(values, {"x-wren-db-statement_timeout":30})
    if source in ("doris","starrocks"):
        info.kwargs = {"connect_timeout":6,"read_timeout":30,"write_timeout":15,"local_infile":0,
                       "ssl_mode":"REQUIRED" if values.get("ssl") else "DISABLED"}
        if values.get("ssl"):
            info.kwargs["ssl"] = {}
    if source=="snowflake":
        info.kwargs={"login_timeout":10,"network_timeout":30,"statement_timeout":30}
    if source == "trino":
        info.kwargs.update(http_scheme="https" if values.get("ssl") else "http", request_timeout=15, max_attempts=1)
    if source == "athena" and values.get("workgroup"):
        object.__setattr__(info,"kwargs",{"work_group":values["workgroup"]})
    if source == "mssql":
        import pyodbc
        info.kwargs = {"statement_timeout":"30","Encrypt":"yes" if values.get("encrypt") else "no"}
        if info.driver not in pyodbc.drivers():
            info.driver = "FreeTDS"
            info.kwargs.update(Port=str(info.port), TDS_Version="7.4",
                               Encryption="require" if values.get("encrypt") else "request")
    return info


def connector(source, config):
    from wren.connector.factory import get_connector
    if dialect(source) != "spark":
        return get_connector(DataSource(source), connection_info(source,config))

    from wren.connector.spark import SparkConnector
    from pyspark.sql.connect.session import SparkSession

    class Session(SparkConnector):
        dialect = "spark"
        session_id = None

        def _create_session(self):
            try:
                url = self.athena_endpoint() if source == "athena-spark" else (
                    f"sc://{config['host']}:{config['port']}")
                return SparkSession.builder.remote(url).appName("wren").create()
            except Exception:
                self.terminate()
                raise

        def athena_endpoint(self):
            import boto3
            import time
            from botocore.config import Config
            from urllib.parse import urlsplit, quote
            self.aws = boto3.client("athena", config=Config(connect_timeout=5,read_timeout=10,
                retries={"max_attempts":0}), **{k:v for k,v in config.items()
                if k.startswith("aws_") or k=="region_name"})
            self.session_id = self.aws.start_session(WorkGroup=config["workgroup"],
                EngineConfiguration={},SessionIdleTimeoutInMinutes=10)["SessionId"]
            deadline = time.monotonic()+45
            while time.monotonic()<deadline:
                state = self.aws.get_session_status(SessionId=self.session_id)["Status"]["State"]
                if state in ("IDLE","BUSY","CREATED"):
                    endpoint = self.aws.get_session_endpoint(SessionId=self.session_id)
                    host = urlsplit(endpoint["EndpointUrl"]).hostname
                    return "sc://"+host+":443/;use_ssl=true;x-aws-proxy-auth="+quote(endpoint["AuthToken"],safe="")
                if state not in ("CREATING","QUEUED"):
                    raise ValueError("Athena Spark session failed")
                time.sleep(2)
            raise TimeoutError("Athena Spark session timed out")

        def terminate(self):
            if self.session_id:
                try:
                    self.aws.terminate_session(SessionId=self.session_id)
                finally:
                    self.session_id = None

        def close(self):
            try:
                super().close()
            finally:
                self.terminate()

    return Session(config)
