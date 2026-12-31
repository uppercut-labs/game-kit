from uppercut_pad_replay_tools import Button, Replay, main, read_replay


def test_check_passes_and_fails(tmp_path, capsys):
    good = Replay().event(0, 0).tap(5, 0, 8, rx=0, pressure=[9] * 16).write(tmp_path / "good.input")
    bad = tmp_path / "bad.input"
    bad.write_text("0 0 0000 128 128 1\nnot a line\n")
    assert main([str(good)]) == 0
    assert capsys.readouterr().out == f"PASS {good}: 3 events, last frame 6, uses held right_x press\n"
    old = tmp_path / "old.input"
    old.write_text("0 0 0000 128 128 1\n")
    assert main([str(old)]) == 0
    assert "uses no control" in capsys.readouterr().out
    assert main([str(good), str(bad), str(tmp_path / "missing.input")]) == 1
    err = capsys.readouterr().err
    assert "bad.input: line 2" in err and "missing.input" in err


def test_the_cap_and_slots_flags(tmp_path):
    path = Replay().event(0, 0).tap(1, 0, 1).write(tmp_path / "x.input")
    assert main([str(path), "--max-events", "2"]) == 1
    assert main([str(path), "--max-events", "3"]) == 0
    assert main([str(path), "--slots", "1"]) == 0


def test_convert(tmp_path, capsys):
    old, new = tmp_path / "old.input", tmp_path / "new.input"
    old.write_text("# mine\n0 0 0008 1 2 1\n")
    assert main(["convert", str(old), str(new)]) == 0
    assert new.read_bytes() == b"# mine\n0 0 00000008 1 2 128 128 0 0 1\n"
    assert main(["convert", str(old), str(new)]) == 1  # a file that is there is not overwritten
    moved = tmp_path / "moved.input"
    assert main(["convert", str(old), str(moved), "--button", "0x0008=Start"]) == 0
    assert read_replay(moved)[0].buttons == Button.START
    assert main(["convert", str(old), str(tmp_path / "x"), "--button", "0x0001=Start"]) == 1
    assert main(["convert", str(old), str(tmp_path / "x"), "--button", "Start"]) == 1
    assert "0x8" in capsys.readouterr().err and not (tmp_path / "x").exists()
