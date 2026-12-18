import json
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]

from translation.errors import TranslationValidationError
from translation.providers.browser_bridge_provider import BrowserBridgePolisherProvider
from translation.video_recap import generate_video_recap
from translation.video_summary import generate_video_hooks, generate_video_summary, transcript_snapshot


def _reply(ids):
    return json.dumps({
        "summary": "Tóm tắt mẫu",
        "points": [{"text": "Một ý chính", "cues": ids}],
        "people": [{"name": "An", "role": "", "kind": "mentioned", "cues": ids}],
    }, ensure_ascii=False)


class VideoSummaryTests(unittest.TestCase):
    def test_long_transcript_includes_every_cue_and_all_fragments(self):
        segments = [{"start": i + .125, "end": i + 1, "text": "ả" * 1600 + str(i)}
                    for i in range(24)]
        rows, _ = transcript_snapshot(segments)
        received = {}
        calls = []

        def answer(*, user_msg, **kwargs):
            instruction, _, data = user_msg.partition("\n")
            batch = json.loads(data)
            calls.append(instruction)
            if "lời thoại" in instruction:
                for item in batch:
                    received[item["id"]] = received.get(item["id"], "") + item["text"]
                ids = [batch[-1]["id"]]
            else:
                ids = [batch[-1]["points"][-1]["cues"][-1]]
            return _reply(ids + [99999])

        progress = Mock()
        result = generate_video_summary(rows, answer, progress=progress, is_canceled=lambda: False)
        self.assertEqual(received, {row["id"]: row["text"] for row in rows})
        self.assertGreater(calls.count("Tổng hợp tất cả phần sau theo trình tự, giữ ID làm căn cứ."), 1)
        self.assertEqual(result["points"][0]["times_ms"], [23125])
        self.assertEqual(result["people"][0]["times_ms"], [23125])
        steps = [call.args for call in progress.call_args_list]
        self.assertEqual(steps[0], ("transcript", 0, len(calls)))
        self.assertEqual(steps[-1], ("merge", len(calls), len(calls)))
        self.assertEqual({total for _, _, total in steps}, {len(calls)})
        self.assertEqual([done for _, done, _ in steps], sorted(done for _, done, _ in steps))

    def test_retries_only_bad_format_and_maps_citations_to_transcript(self):
        rows, _ = transcript_snapshot([{"start": .42, "end": .8, "text": "An"}])
        provider = Mock(side_effect=["invalid", _reply([1, 12, True, "1"])])
        result = generate_video_summary(rows, provider, progress=Mock(), is_canceled=lambda: False)
        self.assertEqual(provider.call_count, 2)
        self.assertEqual(result["points"][0]["times_ms"], [420])
        self.assertEqual(result["people"][0]["kind"], "mentioned")

    def test_browser_summary_uses_its_own_chat_and_closes_it(self):
        server = Mock()
        server.extension_connected = True
        completed = Mock()
        completed.wait.return_value = True
        server.enqueue_task.return_value = ("task", completed)
        server.get_task_result.return_value = {"success": True, "text": _reply([1])}
        browser = BrowserBridgePolisherProvider(bridge_server=server)
        rows, _ = transcript_snapshot([{"start": 0, "end": 1, "text": "An"}])

        browser.run_video_analysis(generate_video_summary, rows, progress=Mock(),
                                   is_canceled=lambda: False, json_reply_key="summary")

        task = server.enqueue_task.call_args.kwargs["payload"]
        self.assertEqual(task["operation"], "summary")
        self.assertEqual(task["json_reply_key"], "summary")
        self.assertTrue(task["isolated"])
        self.assertTrue(task["new_chat"])
        cleanup = server.enqueue_fire_and_forget_task.call_args.args[0]
        self.assertEqual(cleanup["session_id"], task["session_id"])
        self.assertTrue(cleanup["close_owned"])

    def test_hook_request_uses_only_summary_text_and_rejects_duplicate_suggestions(self):
        summary = {"summary": "Giới thiệu", "points": [{"text": "Một phát hiện", "times_ms": [330]}],
                   "people": [{"name": "An"}]}
        provider = Mock(return_value=json.dumps({"hooks": ["Một câu", "MỘT CÂU", "Câu khác"]}))
        with self.assertRaises(TranslationValidationError):
            generate_video_hooks(summary, provider, progress=Mock(), is_canceled=lambda: False)
        provider.assert_called_once()
        self.assertEqual(json.loads(provider.call_args.kwargs["user_msg"]),
                         {"summary": "Giới thiệu", "points": ["Một phát hiện"]})

    def test_recap_uses_nearby_dialogue_and_resolves_only_valid_citations(self):
        rows, _ = transcript_snapshot([
            {"start": 0.125, "end": 1.1, "text": "Điều gì đã xảy ra?"},
            {"start": 2.2, "end": 3.1, "text": "Cửa đã bị khóa."},
            {"start": 50.0, "end": 51.0, "text": "Không liên quan."},
        ])
        summary = {"summary": "Một người không thể vào.", "points": [{"text": "Cửa khóa", "times_ms": [2200]}]}
        provider = Mock(side_effect=[
            json.dumps({"segments": [{"narration": "Sai", "cue_ids": [3, 99]}]}),
            json.dumps({"segments": [{"narration": "Cánh cửa đã bị khóa.", "cue_ids": [2, 3], "time_ms": 99}]}),
        ])
        progress = Mock()
        result = generate_video_recap((summary, rows, 60), provider, progress=progress, is_canceled=lambda: False)
        request = json.loads(provider.call_args_list[0].kwargs["user_msg"])
        self.assertEqual([row["id"] for row in request["evidence"]], [1, 2])
        self.assertEqual(request["target_seconds"], 60)
        self.assertEqual(result["segments"][0]["evidence"],
                         [{"cue_id": 2, "time_ms": 2200, "text": "Cửa đã bị khóa."}])
        self.assertEqual(provider.call_count, 2)
        self.assertEqual([call.args for call in progress.call_args_list], [("recap", 0, 1), ("recap", 1, 1)])

    def test_recap_reads_rendered_json_with_headers_in_one_request(self):
        rows, _ = transcript_snapshot([{"start": 1.2, "end": 2, "text": "A cue"}])
        summary = {"summary": "Summary", "points": [{"text": "Point", "times_ms": [1200]}]}
        payload = json.dumps({"segments": [{"narration": 'Anh nói: "Mở cửa {ngay}".', "cue_ids": [1]}]})
        for text in (
            f"Here is a recap.\nJSON\nCopy code\n{payload}\nEnd of reply.",
            f'Example: {{"other": true}}\n```json\n{payload}\n```\nDone.',
        ):
            with self.subTest(text=text):
                provider = Mock(return_value=text)
                result = generate_video_recap((summary, rows, 60), provider, progress=Mock(), is_canceled=lambda: False)
                self.assertEqual(result["segments"][0]["narration"], 'Anh nói: "Mở cửa {ngay}".')
                self.assertEqual(result["segments"][0]["evidence"][0]["time_ms"], 1200)
                provider.assert_called_once()
