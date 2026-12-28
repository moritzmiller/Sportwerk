from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as sportwerk_entrypoint  # noqa: E402
from Pressespiegel import web_app  # noqa: E402


class ParticipationTextModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = sportwerk_entrypoint.app.test_client()
        self.original_jobs = dict(web_app.PARTICIPATION_JOBS)
        web_app.PARTICIPATION_JOBS.clear()
        with self.client.session_transaction() as session:
            session["user"] = {"name": "Test", "email": "test@sportwerk.local"}

    def tearDown(self) -> None:
        web_app.PARTICIPATION_JOBS.clear()
        web_app.PARTICIPATION_JOBS.update(self.original_jobs)

    def post_job(self, payload: dict[str, str]):
        with (
            patch.object(web_app, "ensure_instance_dirs"),
            patch.object(web_app, "save_job_state"),
            patch.object(web_app.threading, "Thread") as thread,
        ):
            response = self.client.post("/teilnahmebedingungen/jobs", data=payload)
        return response, thread

    def base_payload(self, **overrides: str) -> dict[str, str]:
        return {
            "club_name": "HC Leipzig",
            "opponent": "HC Elbflorenz",
            "game_day": "2026-12-12",
            "mode": "auto",
            **overrides,
        }

    def test_auto_mode_allows_empty_texts_for_generation(self) -> None:
        response, thread = self.post_job(self.base_payload())

        self.assertEqual(response.status_code, 200)
        thread.assert_called_once()
        self.assertEqual(thread.call_args.kwargs["args"][1]["question"], "")
        self.assertEqual(thread.call_args.kwargs["args"][1]["caption"], "")
        thread.return_value.start.assert_called_once()

    def test_manual_mode_requires_question_when_caption_is_disabled(self) -> None:
        response, thread = self.post_job(
            self.base_payload(mode="manual", question="", include_caption="false")
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Gewinnspielfrage", response.get_json()["error"])
        self.assertNotIn("Caption", response.get_json()["error"])
        thread.assert_not_called()

    def test_manual_mode_requires_caption_when_requested(self) -> None:
        response, thread = self.post_job(
            self.base_payload(mode="manual", question="Eigene Frage", include_caption="true")
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Caption", response.get_json()["error"])
        thread.assert_not_called()

    def test_manual_mode_queues_the_supplied_question_and_caption(self) -> None:
        response, thread = self.post_job(
            self.base_payload(mode="manual", question="Eigene Frage", caption="Eigene Caption")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(thread.call_args.kwargs["args"][1]["question"], "Eigene Frage")
        self.assertEqual(thread.call_args.kwargs["args"][1]["caption"], "Eigene Caption")

    def test_unknown_mode_is_rejected(self) -> None:
        response, thread = self.post_job(self.base_payload(mode="other"))

        self.assertEqual(response.status_code, 400)
        thread.assert_not_called()


if __name__ == "__main__":
    unittest.main()
