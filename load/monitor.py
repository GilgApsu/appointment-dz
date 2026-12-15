import argparse, csv, os, time
import psutil, psycopg2
from dotenv import load_dotenv

load_dotenv()
ap = argparse.ArgumentParser()
ap.add_argument("--app-pid", type=int, required=True)
ap.add_argument("--out", default="load/results/resources.csv")
a = ap.parse_args()

app = psutil.Process(a.app_pid)
dsn = os.environ["DATABASE_URL"].replace("postgresql+psycopg2://", "postgresql://")
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
known = {}  # pid -> Process: cpu_percent считается между двумя вызовами одного объекта


def usage(procs):
    cpu = mem = 0.0
    for p in procs:
        p = known.setdefault(p.pid, p)
        try:
            cpu += p.cpu_percent(None)
            mem += p.memory_info().rss / 2**20
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            known.pop(p.pid, None)  # процесс PostgreSQL мог завершиться
    return cpu, mem


def sample():
    pg = [p for p in psutil.process_iter(["name"])
          if (p.info["name"] or "").lower().startswith("postgres")]
    return usage([app] + app.children(recursive=True)), usage(pg)


sample()
os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
t0 = time.time()
with open(a.out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["t", "app_cpu_pct", "db_cpu_pct", "app_mem_mb", "db_mem_mb", "db_conn_all", "db_conn_active"])
    print("Мониторинг идёт, остановить: Ctrl+C")
    try:
        while app.is_running():
            time.sleep(1)
            (ac, am), (dc, dm) = sample()
            cur.execute("select count(*), count(*) filter (where state='active') "
                        "from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")
            ca, cact = cur.fetchone()
            row = [round(time.time() - t0), round(ac, 1), round(dc, 1), round(am), round(dm), ca, cact]
            w.writerow(row); f.flush()
            print(row)
    except (KeyboardInterrupt, psutil.NoSuchProcess):
        pass
