# Ejercicio — control humano

Extiende `refund_workflow.py` con una regla de monto máximo. Conserva los tres
caminos (`approve`, `edit`, `reject`) y la clave idempotente. Verifica con:

```powershell
uv run --frozen pytest -q tests/exercises/test_section_03.py
```
