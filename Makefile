PROVIDER ?= claude-sub
MAX_COST_USD ?= 0.25
CAPTURE_ROOT ?= artifacts
UV_CACHE_DIR ?= $(CURDIR)/.uv-cache
export UV_CACHE_DIR
PYTHON := uv run --frozen python

.PHONY: sync check check-captures check-live-anthropic check-live-openai check-live-ollama check-live-claude-sub \
	lg-1-1 lg-2-1 lg-2-2 lg-2-3 lg-2-4 lg-2-5 lg-2-6 \
	lg-3-1 lg-3-2 lg-3-3 lg-4-1 lg-4-2 lg-5-1 lg-5-2 \
	lg-6-1 lg-6-2 lg-6-3 lg-6-4 lg-6-5 lg-7-1 lg-7-2

sync:
	uv sync --all-extras --python 3.12

check:
	uv lock --check
	$(PYTHON) -c "import langgraph_agents_course"
	$(PYTHON) -m compileall -q src exercises solutions
	uv run --frozen pytest -q -m "not live and not postgres"

check-captures:
	$(PYTHON) scripts/validate_artifacts.py $(CAPTURE_ROOT)

check-live-anthropic:
	$(PYTHON) scripts/capture_all.py --provider anthropic

check-live-openai:
	$(PYTHON) scripts/capture_all.py --provider openai

check-live-ollama:
	$(PYTHON) scripts/capture_all.py --provider ollama

check-live-claude-sub:
	$(PYTHON) scripts/capture_all.py --provider claude-sub

lg-1-1:
	$(PYTHON) -m langgraph_agents_course.s01_graph_contract.lg_1_1 --capture-dir artifacts/lg-1-1
lg-2-1:
	$(PYTHON) -m langgraph_agents_course.s02_core.lg_2_1 --capture-dir artifacts/lg-2-1
lg-2-2:
	$(PYTHON) -m langgraph_agents_course.s02_core.lg_2_2 --capture-dir artifacts/lg-2-2
lg-2-3:
	$(PYTHON) -m langgraph_agents_course.s02_core.lg_2_3 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-2-3
lg-2-4:
	$(PYTHON) -m langgraph_agents_course.s02_core.lg_2_4 --capture-dir artifacts/lg-2-4
lg-2-5:
	$(PYTHON) -m langgraph_agents_course.s02_core.lg_2_5 --capture-dir artifacts/lg-2-5
lg-2-6:
	$(PYTHON) -m langgraph_agents_course.s02_core.lg_2_6 --capture-dir artifacts/lg-2-6
lg-3-1:
	$(PYTHON) -m langgraph_agents_course.s03_human_in_the_loop.lg_3_1 --capture-dir artifacts/lg-3-1
lg-3-2:
	$(PYTHON) -m langgraph_agents_course.s03_human_in_the_loop.lg_3_2 --capture-dir artifacts/lg-3-2
lg-3-3:
	$(PYTHON) -m langgraph_agents_course.s03_human_in_the_loop.lg_3_3 --capture-dir artifacts/lg-3-3
lg-4-1:
	$(PYTHON) -m langgraph_agents_course.s04_memory.lg_4_1 --capture-dir artifacts/lg-4-1
lg-4-2:
	$(PYTHON) -m langgraph_agents_course.s04_memory.lg_4_2 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-4-2
lg-5-1:
	$(PYTHON) -m langgraph_agents_course.s05_patterns.lg_5_1 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-5-1
lg-5-2:
	$(PYTHON) -m langgraph_agents_course.s05_patterns.lg_5_2 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-5-2
lg-6-1:
	$(PYTHON) -m langgraph_agents_course.s06_multi_agent.lg_6_1 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-6-1
lg-6-2:
	$(PYTHON) -m langgraph_agents_course.s06_multi_agent.lg_6_2 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-6-2
lg-6-3:
	$(PYTHON) -m langgraph_agents_course.s06_multi_agent.lg_6_3 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-6-3
lg-6-4:
	$(PYTHON) -m langgraph_agents_course.s06_multi_agent.lg_6_4 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-6-4
lg-6-5:
	$(PYTHON) -m langgraph_agents_course.s06_multi_agent.lg_6_5 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-6-5
lg-7-1:
	$(PYTHON) -m langgraph_agents_course.s07_production.lg_7_1 --capture-dir artifacts/lg-7-1
lg-7-2:
	$(PYTHON) -m langgraph_agents_course.s07_production.lg_7_2 --provider $(PROVIDER) --max-cost-usd $(MAX_COST_USD) --capture-dir artifacts/lg-7-2
