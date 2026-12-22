"""
Cómo está la máquina: procesador, memoria y disco.

Existe porque hay varios Bots en varias PCs y nadie está sentado delante de
todas: un disco lleno o una máquina sin memoria se descubría por un flujo que
fallaba a la mitad, culpando al flujo. Quien los mira juntos (el Bot maestro)
lo lee de acá.

Con la stdlib y no con `psutil`: es una dependencia compilada más en el
instalador, para tres números que Windows da con tres llamadas.

Nada de esto nombra carpetas ni procesos: es lectura sin autenticación, como
el resto de la API, así que dice cuánto hay y no qué.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path

_llave = threading.Lock()
_muestra: tuple[float, float, float] | None = None  # (cuándo, ocupado, total)
_porcentaje: float | None = None
_MINIMO = 1.0  # s entre muestras: más juntas, el porcentaje salta sin sentido


def _tiempos_windows() -> tuple[float, float]:
    import ctypes
    from ctypes import wintypes

    ocioso, nucleo, usuario = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(
        ctypes.byref(ocioso), ctypes.byref(nucleo), ctypes.byref(usuario)
    ):
        raise OSError("GetSystemTimes falló")
    o, n, u = ((t.dwHighDateTime << 32) + t.dwLowDateTime for t in (ocioso, nucleo, usuario))
    total = n + u  # el tiempo de núcleo de Windows ya incluye el ocioso
    return total - o, total


def _tiempos_linux() -> tuple[float, float]:
    campos = [float(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
    total = sum(campos)
    return total - campos[3] - campos[4], total  # menos idle e iowait


def _tiempos() -> tuple[float, float]:
    return _tiempos_windows() if os.name == "nt" else _tiempos_linux()


def cpu() -> float | None:
    """
    El % de uso desde la lectura anterior. La primera vez no hay anterior, y se
    espera un instante para tener contra qué comparar.
    """
    global _muestra, _porcentaje
    with _llave:
        ahora = time.monotonic()
        if _muestra is None:
            _muestra = (ahora, *_tiempos())
            time.sleep(0.25)
        elif ahora - _muestra[0] < _MINIMO:
            return _porcentaje
        ocupado, total = _tiempos()
        if total > _muestra[2]:
            _porcentaje = round(100 * (ocupado - _muestra[1]) / (total - _muestra[2]), 1)
        _muestra = (time.monotonic(), ocupado, total)
        return _porcentaje


def memoria() -> dict:
    if os.name == "nt":
        import ctypes

        class Estado(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in (
                    "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                    "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]

        e = Estado(dwLength=ctypes.sizeof(Estado))
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)):
            raise OSError("GlobalMemoryStatusEx falló")
        return {"total": e.ullTotalPhys, "libre": e.ullAvailPhys}
    datos = dict(linea.split(":", 1) for linea in Path("/proc/meminfo").read_text().splitlines())
    kb = lambda clave: int(datos[clave].split()[0]) * 1024  # noqa: E731
    return {"total": kb("MemTotal"), "libre": kb("MemAvailable")}


def _unidades() -> list[tuple[str, str]]:
    """Los discos propios. Los de red no: uno caído cuelga la consulta."""
    if os.name != "nt":
        return [("/", "/")]
    import ctypes

    k = ctypes.windll.kernel32
    letras = [chr(65 + i) for i in range(26) if k.GetLogicalDrives() >> i & 1]
    return [(f"{x}:", f"{x}:\\") for x in letras if k.GetDriveTypeW(f"{x}:\\") == 3]  # DRIVE_FIXED


def discos() -> list[dict]:
    salida = []
    for nombre, ruta in _unidades():
        try:
            uso = shutil.disk_usage(ruta)
        except OSError:
            continue  # una unidad bloqueada no tapa a las demás
        salida.append({"nombre": nombre, "total": uso.total, "libre": uso.free})
    return salida


def estado() -> dict:
    """Cada dato por su lado: si uno no se puede leer, va `None` y los otros salen."""
    def probar(fn):
        try:
            return fn()
        except (OSError, ValueError, KeyError, AttributeError):
            return None

    return {"cpu": probar(cpu), "memoria": probar(memoria), "discos": probar(discos)}
