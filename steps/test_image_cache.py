"""사진 캐시 재사용·무효화·저장 실패를 실제 API 없이 검사합니다."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steps import extract as b


class ImageCacheTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.image = Path(self.temp.name) / "picture.png"
        self.image.write_bytes(b"mock image bytes")
        self.cache = self.image.parent / "IMG-01.analysis.json"
        response = SimpleNamespace(
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=100, output_tokens=30),
            content=[SimpleNamespace(type="text", text=json.dumps({
                "observations": ["차량이 보임"],
                "visible_text": [], "uncertain_details": ["인물 신원 미확인"],
            }, ensure_ascii=False))],
        )
        self.client = patch.object(b, "_call_image", return_value=response).start()
        self.addCleanup(patch.stopall)

    def seed(self):
        b.extract_image(self.image, "IMG-01")
        self.client.reset_mock()

    def alter(self, callback):
        data = json.loads(self.cache.read_text())
        callback(data)
        self.cache.write_text(json.dumps(data), encoding="utf-8")

    def test_first_call_saves_and_second_call_avoids_api(self):
        first = b.extract_image(self.image, "IMG-01")
        self.assertTrue(first["usage"]["api_called"])
        second = b.extract_image(self.image, "IMG-01")
        self.assertEqual(self.client.call_count, 1)
        self.assertEqual(first["observations"], second["observations"])
        self.assertEqual(second["usage"]["input_tokens"], 0)
        self.assertEqual(second["usage"]["original_analysis_usage"]["input_tokens"], 100)
        self.assertTrue(second["usage"]["cache_hit"])
        self.assertFalse(second["usage"]["api_called"])

    def test_colab_flat_cache_with_extra_metadata_and_renamed_image(self):
        self.seed()
        self.alter(lambda d: d.update(case_id="PARK-01", drive_image_id="drive-id", request_key="colab-key"))
        renamed = self.image.with_name("IMG-01.png")
        self.image.rename(renamed)
        with patch.object(b, "_get_key", side_effect=AssertionError("API 키 접근 금지")):
            result = b.extract_image(renamed, "IMG-01")
        self.client.assert_not_called()
        self.assertEqual(result["filename"], "IMG-01.png")

    def test_changed_image_is_reanalysed(self):
        self.seed()
        self.image.write_bytes(b"different image")
        self.assertFalse(b.extract_image(self.image, "IMG-01")["usage"]["cache_hit"])
        self.client.assert_called_once()

    def test_changed_prompt_or_model_is_reanalysed(self):
        for constant in ("IMAGE_MODEL", "IMAGE_SYSTEM_PROMPT", "IMAGE_PROMPT_VERSION", "IMAGE_EFFORT"):
            with self.subTest(constant=constant):
                self.seed()
                with patch.object(b, constant, "changed"):
                    b.extract_image(self.image, "IMG-01")
                self.client.assert_called_once()

    def test_corrupt_or_mismatched_cache_is_reanalysed(self):
        for field, value in (
            ("format_version", "old"), ("source_id", "IMG-02"),
            ("image_sha256", "wrong"), ("config_sha256", "wrong"),
            ("config", {}), ("observations", "invalid"), ("usage", {}),
        ):
            with self.subTest(field=field):
                self.seed()
                self.alter(lambda d: d.update({field: value}))
                b.extract_image(self.image, "IMG-01")
                self.client.assert_called_once()

    def test_invalid_json_is_reanalysed(self):
        self.cache.write_text("{")
        b.extract_image(self.image, "IMG-01")
        self.client.assert_called_once()

    def test_separate_image_ids_have_separate_caches(self):
        self.seed()
        b.extract_image(self.image, "IMG-02")
        self.client.assert_called_once()
        self.assertTrue((self.image.parent / "IMG-02.analysis.json").is_file())

    def test_force_refresh(self):
        self.seed()
        result = b.extract_image(self.image, "IMG-01", force_refresh=True)
        self.client.assert_called_once()
        self.assertEqual(result["usage"]["cache_miss_reason"], "force_refresh")

    def test_missing_empty_image_and_invalid_id_do_not_call_api(self):
        with self.assertRaises(ValueError):
            b.extract_image(self.image, "IMG-xx")
        self.image.write_bytes(b"")
        with self.assertRaises(ValueError):
            b.extract_image(self.image, "IMG-01")
        self.image.unlink()
        with self.assertRaises(FileNotFoundError):
            b.extract_image(self.image, "IMG-01")
        self.client.assert_not_called()

    def test_api_failure_preserves_old_cache(self):
        self.seed()
        before = self.cache.read_bytes()
        self.client.side_effect = RuntimeError("API failure")
        with self.assertRaises(RuntimeError):
            b.extract_image(self.image, "IMG-01", force_refresh=True)
        self.assertEqual(self.cache.read_bytes(), before)

    def test_truncated_response_is_not_cached(self):
        self.client.return_value.stop_reason = "max_tokens"
        with self.assertRaises(RuntimeError):
            b.extract_image(self.image, "IMG-01")
        self.assertFalse(self.cache.exists())

    def test_image_mutated_during_analysis_is_not_cached(self):
        response = self.client.return_value
        def mutate(**kwargs):
            self.image.write_bytes(b"changed during call")
            return response
        self.client.side_effect = mutate
        with self.assertRaises(RuntimeError):
            b.extract_image(self.image, "IMG-01")
        self.assertFalse(self.cache.exists())

    def make_work(self, files=None):
        from common.schemas import CaseInput, CaseResult, CaseWork
        text = self.image.parent / "TEXT-01.txt"
        text.write_text("주차장 사진입니다.", encoding="utf-8")
        return CaseWork(case=CaseInput(case_id="CACHE-01", files={
            "TEXT-01": str(text), "IMG-01": str(self.image), **(files or {}),
        }), result=CaseResult(case_id="CACHE-01", member="test"))

    def add_audio(self):
        audio = self.image.parent / "voice.mp3"
        audio.write_bytes(b"mock audio bytes")
        response = {
            "source_id": "AUDIO-01", "filename": audio.name, "model": b.AUDIO_MODEL,
            "transcript": "차량이 보입니다.",
            "words": [{"text": "차량이 보입니다.", "start": 0.0, "end": 1.0,
                       "speaker_id": "speaker_0"}],
            "utterances": [{"text": "차량이 보입니다.", "start": 0.0, "end": 1.0,
                            "speaker": "speaker_0"}],
            "usage": {"model": b.AUDIO_MODEL, "seconds": 2.0},
        }
        api = patch.object(b, "_transcribe_audio_uncached", return_value=response).start()
        return audio, api

    def test_mixed_sources_record_misses_then_hits_and_save_run(self):
        import core
        audio, audio_api = self.add_audio()
        with patch.object(b, "register_parties", side_effect=lambda w: w):
            first = b.step_extract(self.make_work({"AUDIO-01": str(audio)}))
            second = b.step_extract(self.make_work({"AUDIO-01": str(audio)}))
        self.client.assert_called_once()
        audio_api.assert_called_once()
        self.assertEqual(set(second.notes["cache"]), {"IMG-01", "AUDIO-01"})
        for sid, path, version, fmt in (
            ("IMG-01", self.image, b.IMAGE_PROMPT_VERSION, b.IMAGE_CACHE_VERSION),
            ("AUDIO-01", audio, b.AUDIO_PIPELINE_VERSION, b.AUDIO_CACHE_VERSION),
        ):
            with self.subTest(source=sid):
                miss, hit = first.notes["cache"][sid], second.notes["cache"][sid]
                self.assertIs(miss["hit"], False)
                self.assertIs(miss["api_called"], True)
                self.assertEqual(miss["miss_reason"], "not_found")
                self.assertIs(hit["hit"], True)
                self.assertIs(hit["api_called"], False)
                self.assertNotIn("miss_reason", hit)
                self.assertEqual(hit["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
                self.assertEqual(hit["version"], version)
                self.assertEqual(hit["format_version"], fmt)
        with patch.object(core, "ME", self.image.parent):
            folder = core.save_run(second)
        saved = json.loads((folder / "run.json").read_text())
        self.assertEqual(saved["cache"], second.notes["cache"])

    def test_invalid_and_forced_caches_record_reason_and_current_hash(self):
        audio, _ = self.add_audio()
        with patch.object(b, "register_parties", side_effect=lambda w: w):
            b.step_extract(self.make_work({"AUDIO-01": str(audio)}))
            self.image.write_bytes(b"changed image")
            audio.write_bytes(b"changed audio")
            changed = b.step_extract(self.make_work({"AUDIO-01": str(audio)}))
        for sid, path in (("IMG-01", self.image), ("AUDIO-01", audio)):
            entry = changed.notes["cache"][sid]
            self.assertFalse(entry["hit"])
            self.assertEqual(entry["miss_reason"], "invalid_or_mismatch")
            self.assertEqual(entry["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        work = self.make_work()
        work.notes["cache"] = {}
        for path, sid, func, version, fmt in (
            (self.image, "IMG-01", b.extract_image, b.IMAGE_PROMPT_VERSION, b.IMAGE_CACHE_VERSION),
            (audio, "AUDIO-01", b.transcribe_audio, b.AUDIO_PIPELINE_VERSION, b.AUDIO_CACHE_VERSION),
        ):
            result = func(path, sid, force_refresh=True)
            b._record_cache_usage(work, result, version=version, format_version=fmt)
            self.assertEqual(work.notes["cache"][sid]["miss_reason"], "force_refresh")

    def test_cache_records_survive_later_extraction_or_party_failure(self):
        import core
        work = self.make_work({"IMG-02": str(self.image)})
        with patch.object(b, "register_parties", side_effect=RuntimeError("party failure")):
            with self.assertRaisesRegex(RuntimeError, "party failure"):
                b.step_extract(work)
        self.assertEqual(set(work.notes["cache"]), {"IMG-01", "IMG-02"})
        with patch.object(core, "ME", self.image.parent):
            folder = core.save_run(work)
        self.assertEqual(json.loads((folder / "run.json").read_text())["cache"], work.notes["cache"])
        self.cache.unlink()
        work.notes["unrelated"] = "keep"
        real_extract = b.extract_image
        def fail_second(path, sid):
            if sid == "IMG-02":
                raise RuntimeError("second image failure")
            return real_extract(path, sid)
        with patch.object(b, "extract_image", side_effect=fail_second):
            with self.assertRaisesRegex(RuntimeError, "second image failure"):
                b.step_extract(work)
        self.assertEqual(set(work.notes["cache"]), {"IMG-01"})
        self.assertEqual(work.notes["unrelated"], "keep")

    def test_step_extract_passes_cached_image_to_materials(self):
        self.seed()
        text = self.image.parent / "TEXT-01.txt"
        text.write_text("주차장 사진입니다.", encoding="utf-8")
        from common.schemas import CaseInput, CaseResult, CaseWork
        work = CaseWork(case=CaseInput(case_id="CACHE-01", files={
            "TEXT-01": str(text), "IMG-01": str(self.image),
        }), result=CaseResult(case_id="CACHE-01", member="test"))
        with patch.object(b, "register_parties", side_effect=lambda w: w):
            result = b.step_extract(work)
        self.client.assert_not_called()
        material = json.loads(result.materials["IMG-01"])
        self.assertEqual(material["observations"], ["차량이 보임"])


if __name__ == "__main__":
    unittest.main()
