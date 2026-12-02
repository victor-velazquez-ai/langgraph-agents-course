from __future__ import annotations

import argparse
import json

from langchain_core.messages import HumanMessage

from langgraph_agents_course.common.models import (
    Provider,
    create_chat_model,
    model_identity,
    usage_from_message,
)


def smoke(provider: Provider) -> dict[str, object]:
    model = create_chat_model(
        provider,
        max_tokens=16,
        max_budget_usd=0.02,
    )
    message = model.invoke(
        [HumanMessage(content="Responde exactamente una palabra: hola")]
    )
    identity = model_identity(provider, message)
    return {
        "provider": provider,
        "model": identity.model,
        "adapter": identity.adapter,
        "adapter_version": identity.adapter_version,
        "content": str(message.content).strip(),
        "usage": usage_from_message(message),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "provider", choices=("anthropic", "openai", "ollama", "claude-sub")
    )
    args = parser.parse_args()
    print(json.dumps(smoke(args.provider), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
