import sys, re, pathlib, traceback
sys.path.insert(0, "scripts")
from common import Fetcher
f = Fetcher(delay=3)
out = pathlib.Path("probe/html"); out.mkdir(exist_ok=True)
for u in open("probe/urls.txt").read().split():
    name = re.sub(r"[^a-z0-9]+", "_", u.split("//")[1].lower()).strip("_")[:120]
    try:
        (out / f"{name}.html").write_text(f.get(u), encoding="utf-8")
        print("OK", u)
    except Exception as e:
        print("FAIL", u, e)
        (out / f"{name}.err").write_text(repr(e))
