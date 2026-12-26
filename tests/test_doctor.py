import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import doctor


def test_comprobar_devuelve_lista():
    res = doctor.comprobar()
    assert isinstance(res, list)
    assert all(isinstance(r, tuple) and len(r) == 2 for r in res)


def test_resumen_no_vacio():
    res = doctor.comprobar()
    assert doctor.resumen(res)