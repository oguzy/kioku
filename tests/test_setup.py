from kioku.setup import set_env, split_list


def test_set_env_replaces_and_appends(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nTELEGRAM_BOT_TOKEN=abc\nGOOGLE_CALENDAR_ID=\n")
    set_env("GOOGLE_CALENDAR_ID", "xyz@group.calendar.google.com", env)
    set_env("NOTIFY_CHAT_ID", "-100123", env)
    assert env.read_text() == (
        "# comment\nTELEGRAM_BOT_TOKEN=abc\n"
        "GOOGLE_CALENDAR_ID=xyz@group.calendar.google.com\nNOTIFY_CHAT_ID=-100123\n"
    )


def test_split_list():
    assert split_list(" a@x.com, b@y.com;c@z.com ,") == ["a@x.com", "b@y.com", "c@z.com"]
