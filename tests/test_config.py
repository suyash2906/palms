"""Settings: sensible without a file, forgiving with a wrong one."""

from palms import config


def test_the_file_that_comes_with_palms_says_what_holds_without_it():
    assert config.read() == config.Settings() == config.read(config.ROOT / "no-such-file.toml")


def test_wrong_settings_fall_back(tmp_path, capsys):
    file = tmp_path / "config.toml"
    file.write_text('[cursor]\nspeed = 2\n[camera]\nwidth = "wide"\nheight = 1080.5\nnumber = true\n')
    assert config.read(file) == config.Settings(speed=2.0)
    assert capsys.readouterr().out.count("is used") == 3
    file.write_text("[cursor\nspeed = ")
    assert config.read(file) == config.Settings()
    assert "cannot be read" in capsys.readouterr().out
