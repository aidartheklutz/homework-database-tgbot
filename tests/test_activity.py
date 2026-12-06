import json
from concurrent.futures import ThreadPoolExecutor

from bot.activity import ActivityRepository


def make_repository(tmp_path):
    repository = ActivityRepository(
        tmp_path / "User activity.json",
        tmp_path / "tracked_users.json",
    )
    repository.initialize()
    return repository


def test_records_user_and_message_count(tmp_path):
    repository = make_repository(tmp_path)

    assert repository.record_message(123, "FirstName") is False
    assert repository.record_message(123, "NewName") is False

    data = json.loads(repository.activity_path.read_text(encoding="utf-8"))
    assert data == {
        "users": [
            {
                "telegram_id": 123,
                "username": "NewName",
                "messages_sent": 2,
            }
        ]
    }


def test_tracks_by_id_and_untracks_all(tmp_path):
    repository = make_repository(tmp_path)

    assert repository.track("123") == (True, "123")
    assert repository.track("456") == (True, "456")
    assert repository.record_message(123, "student") is True
    assert repository.record_message(999, "other") is False
    assert repository.untrack("all") == (2, "all")
    assert repository.record_message(123, "student") is False


def test_tracks_unseen_username_then_untracks_by_username(tmp_path):
    repository = make_repository(tmp_path)

    assert repository.track("@Student_Name") == (True, "@student_name")
    assert repository.record_message(321, "STUDENT_NAME") is True
    assert repository.untrack("student_name") == (1, "@student_name")
    assert repository.record_message(321, "student_name") is False


def test_unseen_username_tracking_follows_later_username_change(tmp_path):
    repository = make_repository(tmp_path)

    repository.track("student_name")
    assert repository.record_message(321, "student_name") is True
    assert repository.record_message(321, "renamed_student") is True


def test_known_username_is_bound_to_telegram_id(tmp_path):
    repository = make_repository(tmp_path)
    repository.record_message(321, "student")

    assert repository.track("student") == (True, "@student")
    assert repository.record_message(321, "renamed_student") is True
    assert repository.untrack("renamed_student") == (1, "@renamed_student")


def test_concurrent_messages_are_not_lost(tmp_path):
    repository = make_repository(tmp_path)

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda _: repository.record_message(123, "student"), range(50)))

    data = json.loads(repository.activity_path.read_text(encoding="utf-8"))
    assert data["users"][0]["messages_sent"] == 50
