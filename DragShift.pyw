# Лаунчер без консоли: запускает DragShift под сторожем (перезапуск после падения).
# Его вызывают автозапуск Windows и ярлыки; запускать нужно через pythonw.exe из .venv.
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
sys.argv = [sys.argv[0], "--watch"]
runpy.run_module("dragshift", run_name="__main__")
