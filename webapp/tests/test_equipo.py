import json

from webapp import equipo


def test_los_tres_datos_salen_con_valores_posibles():
    e = json.loads(json.dumps(equipo.estado()))
    assert 0 <= e["cpu"] <= 100
    assert 0 < e["memoria"]["libre"] < e["memoria"]["total"]
    assert e["discos"] and all(0 <= d["libre"] <= d["total"] for d in e["discos"])


def test_el_porcentaje_es_el_de_entre_dos_lecturas(monkeypatch):
    lecturas = iter([(10.0, 100.0), (40.0, 200.0)])
    monkeypatch.setattr(equipo, "_muestra", None)
    monkeypatch.setattr(equipo, "_tiempos", lambda: next(lecturas))
    monkeypatch.setattr(equipo.time, "sleep", lambda _s: None)
    assert equipo.cpu() == 30.0
    assert equipo.cpu() == 30.0  # enseguida: la misma, sin volver a medir


def test_un_dato_que_falla_no_tapa_a_los_otros(monkeypatch):
    def rota():
        raise OSError("no")

    monkeypatch.setattr(equipo, "memoria", rota)
    e = equipo.estado()
    assert e["memoria"] is None and e["cpu"] is not None and e["discos"]


def test_la_api_lo_da():
    from fastapi.testclient import TestClient

    from webapp.server import app

    r = TestClient(app).get("/api/core/equipo")
    assert r.status_code == 200 and set(r.json()) == {"cpu", "memoria", "discos"}
