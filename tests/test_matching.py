from tracklist_sourcer.matching import base_title, normalize, score


def test_normalize():
    assert normalize("Röyksopp & Robyn – Monument (Original Mix)") == "royksopp and robyn monument"
    assert normalize("Glue feat. Someone") == "glue"


def test_base_title():
    assert base_title("Glue (Hammer Remix) [Ninja Tune]") == "glue"


def test_exact_match_scores_high():
    assert score("Bicep", "Glue", "Bicep", "Glue") == 1.0


def test_label_page_with_artist_in_track_name():
    assert score("Bicep", "Glue", "Ninja Tune", "Bicep - Glue") > 0.9


def test_remix_mismatch_is_not_auto_accepted():
    assert score("Bicep", "Glue (Hammer Remix)", "Bicep", "Glue") < 0.88
    assert score("Bicep", "Glue (Hammer Remix)", "Bicep", "Glue (Hammer Remix)") > 0.95


def test_label_suffix_in_title():
    assert score("Dave Clarke", "Wisdom To The Wise - Skint", "Dave Clarke", "Wisdom To The Wise") > 0.95


def test_unrelated_track_scores_low():
    assert score("Bicep", "Glue", "Four Tet", "Baby") < 0.5
    assert score("Four Tet", "Love", "Four Tet", "Love Is Gone") < 0.88
