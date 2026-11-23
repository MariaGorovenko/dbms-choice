"""Run: python -m app.llm_smoke --live (network) or without --live (config only)."""
import argparse
from .llm_client import LLMClient, LLMError, LLMSettings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Сделать один реальный запрос к модели")
    args = parser.parse_args()
    settings = LLMSettings.from_env()
    print(f"provider={settings.provider}; model={settings.model}; enabled={settings.enabled}")
    if not args.live:
        print("Только просмотр настроек. Для запроса добавьте --live")
        return 0
    try:
        result = LLMClient(settings).chat([
            {"role": "system", "content": "Отвечай кратко на русском языке."},
            {"role": "user", "content": "Ответь одним предложением: что такое СУБД?"},
        ])
        print("LLM:", result)
        return 0
    except LLMError as exc:
        print("LLM недоступна:", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
