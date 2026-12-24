"""Build curated Parquet sample packs offline from the named upstream archives."""
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import zipfile

import duckdb

src, out = map(Path, sys.argv[1:3])
db = duckdb.connect(config={'threads': 2, 'memory_limit': '780MB', 'preserve_insertion_order': False})
db.execute("SET temp_directory='/tmp/samples-spill'")


def export(name, sql, expected=None):
    file = folder / (name + ".parquet")
    count = db.execute(f"COPY ({sql}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(file)]).fetchone()[0]
    if not count or expected and expected != count:
        raise ValueError(f"{name}: expected {expected}, found {count}")
    print(folder.name, name, count, flush=True)


def load_csv(archive, name, options=""):
    with archive.open(name+'.csv') as fin, (tmp/'source.csv').open('wb') as fout:
        shutil.copyfileobj(fin, fout)
    db.execute(f"CREATE OR REPLACE VIEW raw AS SELECT * FROM read_csv('{tmp}/source.csv',header=true,quote=chr(34),escape=chr(34),normalize_names={name=='supply_chain_data'}{options})")


def hotel():
    with zipfile.ZipFile(src/'hotel-full.zip') as z:
        for table in ('hotels','users','reviews'):
            load_csv(z,table)
            export(table,"SELECT * FROM raw")


def supply():
    with zipfile.ZipFile(src/'supply.zip') as z:
        load_csv(z,'supply_chain_data')
    db.execute("""CREATE TABLE supply AS SELECT *,
        dense_rank() OVER (ORDER BY supplier_name, _location) supplier_id,
        dense_rank() OVER (ORDER BY customer_demographics) customer_id FROM raw""")
    export("products","SELECT sku,product_type,price,availability,stock_levels FROM supply",100)
    export("suppliers","SELECT DISTINCT supplier_id,supplier_name,_location AS location FROM supply")
    export("customers","SELECT DISTINCT customer_id,customer_demographics FROM supply")
    export("shipping","SELECT sku,shipping_times,shipping_carriers,shipping_costs,transportation_modes,routes,costs FROM supply",100)
    export("manufacturing","SELECT sku,production_volumes,manufacturing_lead_time,manufacturing_costs,defect_rates FROM supply",100)
    export("sales","SELECT sku,supplier_id,customer_id,number_of_products_sold,revenue_generated,order_quantities,lead_time,lead_times,inspection_results FROM supply",100)
    assert db.execute(f"""SELECT abs(sum(revenue_generated)-(SELECT sum(revenue_generated) FROM supply))<0.000001 AND count(*)=100
        FROM '{folder}/sales.parquet' JOIN '{folder}/products.parquet' USING(sku)
        JOIN '{folder}/customers.parquet' USING(customer_id) JOIN '{folder}/suppliers.parquet' USING(supplier_id)
        JOIN '{folder}/shipping.parquet' USING(sku) JOIN '{folder}/manufacturing.parquet' USING(sku)""").fetchone()[0]


def cards():
    with zipfile.ZipFile(src/'card.zip') as z:
        load_csv(z,'cards_data',",all_varchar=true")
        export("cards","""SELECT id::BIGINT id,client_id::BIGINT client_id,card_brand,card_type,expires,has_chip,
            num_cards_issued::INT num_cards_issued,replace(credit_limit,'$','')::DECIMAL(18,2) credit_limit,
            acct_open_date,year_pin_last_changed::INT year_pin_last_changed,card_on_dark_web FROM raw""")
        load_csv(z,'users_data')
        export("users","""SELECT id,current_age,retirement_age,birth_year,birth_month,gender,
            replace(per_capita_income,'$','')::DECIMAL(18,2) per_capita_income,
            replace(yearly_income,'$','')::DECIMAL(18,2) yearly_income,
            replace(total_debt,'$','')::DECIMAL(18,2) total_debt,credit_score,num_credit_cards FROM raw""")
        db.execute("CREATE TABLE codes(mcc BIGINT,description VARCHAR)")
        db.executemany("INSERT INTO codes VALUES (?,?)",list(json.loads(z.read('mcc_codes.json')).items()))
        export("mcc_codes","SELECT * FROM codes")
        # Stream the large single JSON object rather than materializing millions of Python objects.
        with z.open('train_fraud_labels.json') as labels, (tmp/'labels.csv').open('wb') as f:
            carry=b""
            while chunk:=labels.read(1024*1024):
                rows=(carry+chunk).split(b',')
                carry=rows.pop()
                for row in rows:
                    match=re.search(rb'"(\d+)"\s*:\s*"(Yes|No)"',row)
                    if not match:
                        raise ValueError('Unexpected fraud label')
                    f.write(match[1]+b','+match[2]+b'\n')
            match=re.search(rb'"(\d+)"\s*:\s*"(Yes|No)"',carry)
            if not match:
                raise ValueError('Unexpected last fraud label')
            f.write(match[1]+b','+match[2]+b'\n')
        export("train_fraud_labels",f"""SELECT column0 AS transaction_id,column1 AS is_fraud
            FROM read_csv('{tmp}/labels.csv',header=false)""")
        load_csv(z,'transactions_data',",types={'zip':'VARCHAR'}")
        export("transactions","""SELECT id,date,client_id,card_id,replace(amount,'$','')::DECIMAL(18,2) amount,
            use_chip,merchant_id,merchant_city,merchant_state,regexp_replace(zip,'[.]0$','') zip,mcc,errors FROM raw""")


def hr():
    for table, fields, rows in [
        ("employees","emp_no,birth_date,first_name,last_name,gender,hire_date",300024),
        ("departments","dept_no,dept_name",9), ("dept_manager","emp_no,dept_no,from_date,to_date",24),
        ("dept_emp","emp_no,dept_no,from_date,to_date",331603),
        ("titles","emp_no,title,from_date,to_date",443308),
        ("salaries","emp_no,salary,from_date,to_date",2844047),
    ]:
        names = ["salaries1","salaries2","salaries3"] if table=="salaries" else [table]
        with (tmp/"hr.csv").open("wb") as dest:
            dest.write((fields+"\n").encode())
            for name in names:
                with (src/'hr'/name).open('rb') as f:
                    for row in f:
                        row = row.strip().split(b'VALUES ',1)[-1].strip()
                        if not row or row.endswith(b'VALUES') or row.startswith(b'/*!'):
                            continue
                        if not row.startswith(b'(') or not row.endswith((b'),',b');')):
                            raise ValueError('Unexpected tuple in '+name)
                        dest.write(row[1:-2]+b'\n')
        export(table,f"""SELECT * FROM read_csv('{tmp}/hr.csv',header=true,quote=chr(39),escape=chr(92),delim=',')""",rows)


for dataset in sys.argv[3:]:
    folder = out / dataset
    folder.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        {"supply-chain":supply,"hotel-reviews":hotel,"human-resources":hr,"credit-card":cards}[dataset]()
