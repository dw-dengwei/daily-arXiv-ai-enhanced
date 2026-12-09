import unittest

from runtime import (
    build_chat_openai_kwargs,
    build_topics_field_description,
    extract_partial_ai_fields,
    load_topic_catalog,
    normalize_llm_topics,
    raise_if_processing_failed,
)


class BuildChatOpenAIKwargsTests(unittest.TestCase):
    def test_openai_configuration_strips_key_and_omits_provider_extensions(self):
        """Catches accidentally sending a provider-specific `thinking` field to OpenAI."""
        kwargs = build_chat_openai_kwargs(
            model_name="gpt-4.1-mini",
            base_url="https://api.openai.com/v1/",
            api_key="  sk-test-key  ",
        )

        self.assertEqual("gpt-4.1-mini", kwargs["model"])
        self.assertEqual("https://api.openai.com/v1", kwargs["base_url"])
        self.assertEqual("sk-test-key", kwargs["api_key"])
        self.assertNotIn("extra_body", kwargs)

    def test_volcengine_configuration_disables_thinking_with_extra_body(self):
        """Catches losing the Ark-specific request option required by the current model."""
        kwargs = build_chat_openai_kwargs(
            model_name="doubao-seed-1.6-250615",
            base_url="https://ark.cn-beijing.volces.com/api/v3",
            api_key="ark-test-key",
        )

        self.assertEqual(
            {"thinking": {"type": "disabled"}},
            kwargs["extra_body"],
        )

    def test_deepseek_configuration_disables_thinking_with_extra_body(self):
        """Catches 400 tool_choice errors when DeepSeek thinking mode defaults to enabled."""
        kwargs = build_chat_openai_kwargs(
            model_name="deepseek-v4-flash",
            base_url="https://api.deepseek.com/v1",
            api_key="deepseek-test-key",
        )

        self.assertEqual(
            {"thinking": {"type": "disabled"}},
            kwargs["extra_body"],
        )

    def test_deepseek_model_behind_custom_proxy_disables_thinking(self):
        """Catches proxies/relays serving DeepSeek models under a non-deepseek hostname."""
        kwargs = build_chat_openai_kwargs(
            model_name="deepseek/deepseek-v4-flash",
            base_url="https://proxy.example.com/v1",
            api_key="proxy-test-key",
        )

        self.assertEqual(
            {"thinking": {"type": "disabled"}},
            kwargs["extra_body"],
        )

    def test_non_thinking_model_behind_custom_proxy_omits_extra_body(self):
        """Ensures non-thinking models on generic endpoints do not get extra_body."""
        kwargs = build_chat_openai_kwargs(
            model_name="gpt-4o-mini",
            base_url="https://proxy.example.com/v1",
            api_key="proxy-test-key",
        )

        self.assertNotIn("extra_body", kwargs)

    def test_extract_partial_ai_fields_recovers_valid_fields_from_validation_errors(self):
        """Catches losing already-generated fields when the LLM omits one required field."""
        errors = [
            {
                "type": "missing",
                "loc": ("conclusion",),
                "msg": "Field required",
                "input": {
                    "tldr": "简明总结",
                    "motivation": "研究动机",
                    "method": "方法概述",
                    "result": "实验结果",
                    "extra_ignored": "should not be included",
                },
            }
        ]

        recovered = extract_partial_ai_fields(
            errors, ("tldr", "motivation", "method", "result", "conclusion")
        )

        self.assertEqual(
            {
                "tldr": "简明总结",
                "motivation": "研究动机",
                "method": "方法概述",
                "result": "实验结果",
            },
            recovered,
        )

    def test_processing_error_is_reported_after_a_batch(self):
        """Catches swallowing authentication failures and publishing fallback summaries."""
        with self.assertRaisesRegex(RuntimeError, r"2 paper\(s\) failed"):
            raise_if_processing_failed(["401 Unauthorized", "401 Unauthorized"])

    def test_topic_catalog_and_llm_topic_normalization(self):
        """Ensures enhance.py shares topics.json and safely normalizes messy LLM outputs."""
        catalog = load_topic_catalog()
        self.assertEqual(12, len(catalog))
        desc = build_topics_field_description()
        self.assertIn("embodied_world", desc)
        self.assertIn("foundation_llm", desc)

        self.assertEqual(
            ["embodied_world", "vision_3d"],
            normalize_llm_topics(["embodied_world (Embodied AI)", "vision_3d", "hallucinated_id", "ml_systems"]),
        )
        self.assertEqual(
            ["rl_agents", "eval_benchmarks"],
            normalize_llm_topics("rl_agents, eval_benchmarks, rl_agents"),
        )
        self.assertEqual([], normalize_llm_topics(None))
        self.assertEqual([], normalize_llm_topics(["nonexistent_area"]))


if __name__ == "__main__":
    unittest.main()
