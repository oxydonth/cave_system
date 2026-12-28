"""``python -m custom_components.cave_dwd.validate``, which `cave apply` runs for a dwd.yaml."""

from __future__ import annotations

from pathlib import Path

import pytest

from custom_components.cave_dwd import validate


def test_a_valid_file_is_said_to_be_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "dwd.yaml"
    path.write_text(
        "version: 1\nrecipients: [notify.mobile_app_made_up, notify.mobile_app_other]\n",
        encoding="utf-8",
    )

    assert validate.main([str(path)]) == 0
    assert capsys.readouterr() == (f"{path} is valid: version 1, 2 recipients.\n", "")


def test_every_problem_is_named_and_no_value_quoted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "dwd.yaml"
    path.write_text("version: 1\nrecipients: [made-up-secret]\ncolour: red\n", encoding="utf-8")

    assert validate.main([str(path)]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith(f"{path} is not valid (2 problems):\n")
    assert 'field "colour"' in err
    assert 'field "recipients[0]"' in err
    assert "made-up-secret" not in err
    assert "red\n" not in err


@pytest.mark.parametrize("arguments", [[], ["--help"], ["one", "two"]])
def test_a_wrong_call_is_told_the_usage(
    arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert validate.main(arguments) == 2
    assert capsys.readouterr() == ("", validate.USAGE)
