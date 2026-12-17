from mtgtool.gui.analysis_area import sim_note


def test_sim_note_marks_custom_runs() -> None:
    sim = {"n_games": 500, "seed": 7}
    assert sim_note(sim, 500, 7) == "500 partite · seed 7"
    assert sim_note(sim, 1000, 7).endswith(" · personalizzata")
    assert sim_note(sim, 500, 8).endswith(" · personalizzata")
