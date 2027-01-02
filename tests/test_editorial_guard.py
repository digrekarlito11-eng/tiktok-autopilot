from types import SimpleNamespace
from unittest.mock import Mock

from src.editorial_guard import choose_evidence, ground_package
from src.growth_optimizer import GrowthOptimizer


def clip(*sentences):
    segments = [{"start": i * 5, "end": i * 5 + 5, "text": s}
                for i, s in enumerate(sentences)]
    return dict(start=0, end=len(segments) * 5, duration=len(segments) * 5,
                score=10, segments=segments, text=" ".join(sentences),
                recommended_hook="LA VÉRITÉ SUR LE MARIAGE QUE PERSONNE N'OSE DIRE",
                recommended_cta="Dis que tu vas recevoir ta guérison !")


def test_recurring_topic_beats_incidental_marriage():
    source = clip("Le mariage et le travail sont deux exemples.",
                  "Connaissez-vous les promesses de Dieu ?",
                  "Appuyez votre prière sur les promesses de Dieu.",
                  "Méditez les promesses de Dieu chaque jour.")
    old = GrowthOptimizer().generate_growth_package(source, "Prière")
    updated = ground_package(old, source, set())
    assert "promesses" in updated["hook_banner"]
    assert updated["hook_evidence"]["start"] >= 5
    assert "mariage" not in updated["caption"].lower()
    assert "guérison" not in updated["full_post_text"]


def test_exact_phrase_keeps_negation_and_words():
    source = clip("Ne promettez pas un miracle à chaque personne.")
    proof = choose_evidence(source, set())
    assert proof["quote"] == "Ne promettez pas un miracle à chaque personne."
    assert choose_evidence(source, {proof["key"]}) is None


def test_rejects_out_of_bounds_fragments_and_metadata():
    source = clip("Parce que tu connais les promesses de Dieu.",
                  "Les promesses de Dieu dans cette situation")
    source["segments"].append({"start": 10, "end": 12, "text": "La guérison est une réalité dans ce récit."})
    assert choose_evidence(source, set()) is None


def test_tiktok_entry_point_blocks_before_render_and_send(tmp_path):
    from src.pipeline import TikTokPipeline
    good = clip("Présentons tous nos besoins à Dieu dans la prière.")
    duplicate = dict(good)
    pipeline = TikTokPipeline.__new__(TikTokPipeline)
    pipeline.output_dir = str(tmp_path)
    pipeline.theme_name = "gospel"
    pipeline.watermark = ""
    pipeline.with_progress_bar = False
    pipeline.publish_mode = "public"
    pipeline.upload_delay_seconds = 0
    pipeline.transcriber = SimpleNamespace(transcribe=Mock(return_value=good["segments"]))
    pipeline.extractor = SimpleNamespace(find_best_clips=Mock(return_value=[good, duplicate]))
    pipeline.growth = GrowthOptimizer()
    pipeline.formatter = SimpleNamespace(render_tiktok_video=Mock(return_value="stub.mp4"))
    pipeline.notifier = SimpleNamespace(notify_clip_ready=Mock())
    pipeline.publisher = SimpleNamespace(publish_clip=Mock(return_value={"status": "success"}))
    result = pipeline._process_video_file("stub-input.mp4", "Prière", None)
    pipeline.formatter.render_tiktok_video.assert_called_once()
    pipeline.publisher.publish_clip.assert_called_once()
    pipeline.notifier.notify_clip_ready.assert_called_once()
    assert result["clips"][0]["hook"] == good["segments"][0]["text"]
    assert result["clips"][1]["publication"]["status"] == "editorial_review"


def test_editorial_review_is_not_processed_and_does_not_stall_queue(tmp_path):
    from unittest.mock import patch
    from src.library_autopilot import LibraryAutopilot
    kwargs = dict(history_path=str(tmp_path / "history.json"),
                  report_path=str(tmp_path / "report.md"))
    entries = [{"id": "review", "title": "Exemple", "url": "https://example.invalid/review"},
               {"id": "next", "title": "Suite", "url": "https://example.invalid/next"}]
    bot = LibraryAutopilot(**kwargs)
    with patch.object(bot, "fetch_playlist_items", return_value=entries):
        with patch("src.library_autopilot.TikTokPipeline") as factory:
            factory.return_value.process_url.return_value = {"clips": [
                {"clip_number": 1, "duration": 60, "publication": {"status": "editorial_review"}}
            ]}
            assert bot.run_cycle()["status"] == "editorial_review"
    second = LibraryAutopilot(**kwargs)
    assert second.history_data["total_processed"] == 0
    assert second.history_data["editorial_review_video_ids"] == ["review"]
    with patch.object(second, "fetch_playlist_items", return_value=entries):
        assert second.get_unprocessed_videos() == [entries[1]]
