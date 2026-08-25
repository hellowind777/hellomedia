#!/usr/bin/env python3
"""Atlas Cloud image generation contract tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import generate  # noqa: E402


class AtlasImageTests(unittest.TestCase):
    def test_channel_defaults_and_env_key(self) -> None:
        with mock.patch.dict("os.environ", {"ATLASCLOUD_API_KEY": "test-key"}, clear=False):
            params = generate.resolve_channel_params({"name": "Atlas", "api_format": "atlas"})
        self.assertEqual(params["base_url"], "https://api.atlascloud.ai")
        self.assertEqual(params["api_key"], "test-key")
        self.assertEqual(params["images_model"], generate.DEFAULT_ATLAS_IMAGE_MODEL)
        self.assertEqual(generate.resolve_endpoint_mode("auto", "atlas"), "atlas")

    def test_submit_once_then_poll(self) -> None:
        post = mock.Mock(return_value={"data": {"id": "prediction-1", "status": "starting"}})
        get = mock.Mock(side_effect=[
            {"data": {"id": "prediction-1", "status": "processing"}},
            {"data": {"id": "prediction-1", "status": "completed", "outputs": ["https://cdn.example/image.png"]}},
        ])
        with (
            mock.patch.object(generate, "_post_json", post),
            mock.patch.object(generate, "_get_json", get),
            mock.patch.object(generate, "_decode_image_bytes", return_value=b"png") as decode,
            mock.patch.object(generate.time, "sleep"),
        ):
            image, attempts, polls = generate._request_via_atlas(
                "https://api.atlascloud.ai/api/v1",
                "secret",
                generate.DEFAULT_ATLAS_IMAGE_MODEL,
                "a red square",
                "1024x1024",
                30,
                False,
                seed=7,
            )

        self.assertEqual(image, b"png")
        self.assertEqual(attempts, 1)
        self.assertEqual(polls, 2)
        post.assert_called_once()
        payload = post.call_args.args[1]
        self.assertEqual(payload, {
            "model": generate.DEFAULT_ATLAS_IMAGE_MODEL,
            "prompt": "a red square",
            "resolution": "1k",
            "aspect_ratio": "1:1",
            "seed": 7,
        })
        self.assertEqual(get.call_count, 2)
        decode.assert_called_once()

    def test_unsupported_ratio_maps_to_live_schema_enum(self) -> None:
        self.assertEqual(generate._size_to_atlas_aspect_ratio("2048x1024"), "16:9")
        self.assertIn(
            generate._size_to_atlas_aspect_ratio("1024x2048"),
            generate.ATLAS_ASPECT_RATIOS,
        )

    def test_failed_prediction_does_not_resubmit(self) -> None:
        post = mock.Mock(return_value={"data": {"id": "prediction-2"}})
        with (
            mock.patch.object(generate, "_post_json", post),
            mock.patch.object(generate, "_get_json", return_value={"data": {"status": "failed", "error": "denied"}}),
        ):
            with self.assertRaises(generate.RequestFailure):
                generate._request_via_atlas(
                    "https://api.atlascloud.ai", "secret",
                    generate.DEFAULT_ATLAS_IMAGE_MODEL, "prompt", "1024x1024", 30, False,
                )
        post.assert_called_once()

    def test_reference_image_rejected_before_submit(self) -> None:
        post = mock.Mock()
        with mock.patch.object(generate, "_post_json", post):
            with self.assertRaises(generate.RequestFailure):
                generate._request_via_atlas(
                    "https://api.atlascloud.ai", "secret",
                    generate.DEFAULT_ATLAS_IMAGE_MODEL, "prompt", "1024x1024", 30, False,
                    image_refs=["ref.png"],
                )
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
