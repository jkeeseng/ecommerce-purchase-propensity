from build_orders import build
from pathlib import Path
from tempfile import TemporaryDirectory
import duckdb

with TemporaryDirectory() as folder, duckdb.connect() as db:
    src=Path(folder)/"events.parquet"
    db.sql("""SELECT token, TIMESTAMP '2023-09-01' + n * INTERVAL '1 minute' AS "time",
               uid AS userId, 'Purchase' AS category, act AS "action", ref AS "name"
        FROM (VALUES (1,1,'a','Order','01'),(1,2,'a','Order','01'),
          (2,9,'a','Order','01'),(3,2,NULL,'Order','-'),(4,2,NULL,'View',NULL),
          (5,3,'b','Order','02'),(6,3,'b','Order','02'),(1,7,'a','Order','03'),
          (7,4,'c','Order','04'),(8,5,'d','Order','04'))
          t(token,n,uid,act,ref)""").write_parquet(str(src))
    build(src)
    rows=db.read_parquet(str(src.parent/'sessions.parquet')).order('token').project('order_count, order_status').fetchall()
    assert rows == [(2,'order_observed'),(0,'uncertain'),(0,'uncertain'),(0,'no_order_observed')]+[(0,'uncertain')]*4, rows
    print("Sample checks passed")
