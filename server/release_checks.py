"""User-authored business assertions stored with each Wren project."""
import json
import math
import yaml
from .storage import Problem

FILE_NAME="regression.yml"
MAX_CASES=20

def parse_suite(text):
    if not isinstance(text,str) or len(text.encode())>128*1024:
        raise Problem("回归定义必须为 128 KiB 以内的 YAML")
    try:suite=yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise Problem("回归定义 YAML 无效") from exc
    cases=[] if suite is None else suite.get("cases") if isinstance(suite,dict) else None
    if not isinstance(cases,list) or len(cases)>MAX_CASES:
        raise Problem(f"回归定义须提供 cases 数组，最多 {MAX_CASES} 项")
    names=set()
    for case in cases:
        if not isinstance(case,dict):
            raise Problem("回归条目必须为对象")
        name,sql,rows=(case.get(k) for k in ("name","sql","expected_rows"))
        if not isinstance(name,str) or not name.strip() or len(name)>100 or name in names:
            raise Problem("回归条目名称须非空、唯一且在 100 字符以内")
        if not isinstance(sql,str) or not sql.strip() or len(sql)>50000:
            raise Problem(f"回归条目 {name} 的 SQL 无效")
        if not isinstance(rows,list) or len(rows)>1000:
            raise Problem(f"回归条目 {name} 的预期值必须是至多 1000 行的数组")
        for row in rows:
            if not isinstance(row,list) or len(row)>100 or any(
                type(value) not in (str,int,float,bool,type(None)) or
                (type(value) is float and not math.isfinite(value)) for value in row
            ):
                raise Problem(f"回归条目 {name} 每行须为标量数组")
        names.add(name)
    return cases

def run_suite(root,source,connection,query):
    path=root/FILE_NAME
    cases=parse_suite(path.read_text()) if path.is_file() else []
    for case in cases:
        try:observed=query(root,source,connection,case["sql"])
        except Exception as exc:
            raise Problem(f"回归查询失败：{case['name']}",409,"release_regression_failed") from exc
        if observed["truncated"] or json.dumps(observed["rows"])!=json.dumps(case["expected_rows"]):
            raise Problem(f"回归结果与预期不符：{case['name']}",409,"release_regression_failed")
    return len(cases)
