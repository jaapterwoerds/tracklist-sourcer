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


def test_remix_mismatch_with_label_block_is_not_auto_accepted():
    # Token containment ("set it off" ⊂ "set it off makam … remix") must not win.
    assert score("Boris Werner", "Set It Off (Makam Orchestra Drama Remix) [Soweso - SWS 014]",
                 "Boris Werner", "Set It Off") < 0.88
    assert score("Boris Werner", "Set It Off (Makam Orchestra Drama Remix) [Soweso - SWS 014]",
                 "Boris Werner", "Set It Off (Makam Orchestra Drama Remix)") > 0.95


def test_result_remix_not_accepted_for_original():
    assert score("Margot", "Liuff Settanta [Hell Yeah - HYR 7097]",
                 "Luminodisco / Margot", "Margot - Liuff Settanta (Fango Rework)") < 0.88


def test_different_remix_not_accepted():
    assert score("Donna Summer", "I Feel Love (Sterac Instrumental Dub)",
                 "DJ Tools", "Donna Summer - I Feel Love (Extended)") < 0.88


def test_label_block_does_not_hurt_exact_match():
    assert score("Psyk", "Distane [Mote Evolver - MOTE 031D]", "Psyk", "Distane") > 0.95
    assert score("Rachel Row", "Follow The Step (KiNK Beat Mix) [Pets - 025]",
                 "Rachel Row", "Follow The Step (KiNK Beat Mix)") > 0.95


def test_original_mix_and_feat_count_as_same_version():
    assert score("Bicep", "Glue (Original Mix)", "Bicep", "Glue") > 0.95
    assert score("Flying Lotus Feat. Thom Yorke", "Electric Candyman",
                 "Flying Lotus & Thom Yorke", "Electric Candyman (feat. Thom Yorke)") > 0.9
