from __future__ import annotations

import argparse
from pathlib import Path

from langgraph_agents_course.common.config import get_settings


HEADER = """# Índice de capturas — LangGraph y sistemas multi-agente

Manifiesto generado a partir de las partes verificadas por cada grupo. Los
archivos `INDEX-g1.md`, `INDEX-g2.md` e `INDEX-g3.md` se conservan como fuente
de cada sección. Meridian Logistics y todos sus datos son ficticios.

Consumo `claude-sub` documentado durante toda la producción: **66 llamadas
confirmadas y 1 corrida externa adicional posible** (Grupo 1: 7; evaluación
BASE: 3; Grupo 2: 2 confirmadas + 1 posible; Grupo 3: 54). Total por debajo
del límite aproximado de 150. Costo de Anthropic API: **US$0.00**. Tokens,
caché, costo y latencia de Claude Code no son métricas de Anthropic API.
"""


def merge(root: Path) -> list[Path]:
    parts = [root / f"INDEX-g{number}.md" for number in (1, 2, 3)]
    available = [part for part in parts if part.is_file()]
    body = [HEADER.rstrip()]
    for part in available:
        content = part.read_text(encoding="utf-8").strip()
        body += [f"\n---\n\n<!-- fuente: {part.name} -->\n", content]
    root.mkdir(parents=True, exist_ok=True)
    (root / "INDEX.md").write_text("\n".join(body) + "\n", encoding="utf-8")
    return available


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root", type=Path, default=get_settings().video_asset_dir
    )
    args = parser.parse_args()
    parts = merge(args.root)
    print(f"INDEX.md actualizado con {len(parts)} parte(s):")
    for part in parts:
        print(f"- {part.name}")


if __name__ == "__main__":
    main()
