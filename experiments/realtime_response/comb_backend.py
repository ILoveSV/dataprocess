"""Load the same comb implementation used in the historical pump profiles."""
from functools import lru_cache
from pathlib import Path
import sys
from types import ModuleType
from zipfile import ZipFile

FS=400_000
ROOT=Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def load_comb():
    deploy=Path(__file__).with_name("comb_v2_payload.py")
    if deploy.is_file():
        source,name=deploy.read_bytes(),str(deploy)
    else:
        archive,=(ROOT/"otherprompts").glob("TC2*.zip")
        with ZipFile(archive) as z:
            name,=[n for n in z.namelist() if n.endswith("/process_one_file.py")]
            source=z.read(name)
    mod=ModuleType("external_comb_v2")
    mod.__file__=name
    sys.modules[mod.__name__]=mod
    try:
        exec(compile(source.decode("utf-8-sig"),name,"exec"),mod.__dict__)
    except Exception:
        sys.modules.pop(mod.__name__,None)
        raise
    return mod
