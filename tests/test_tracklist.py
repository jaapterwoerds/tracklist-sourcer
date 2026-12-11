from tracklist_sourcer.tracklist import Track, parse_line, parse_tracklist, tracks_from_chapters
from tracklist_sourcer.youtube import extract_tracklist

DESCRIPTION = """\
Recorded live at the warehouse, March 2026.

Follow me - https://instagram.com/somedj
Tracklist:
00:00 Floating Points - Silhouettes (I, II & III)
[04:12] Four Tet – Baby
1:02:03 - Jay-Z - Song Cry
12:40 ID - ID
01. Bicep - Glue (Hammer Remix) [Ninja Tune]
02 Overmono - So U Kno
3) Peggy Gou – (It Goes Like) Nanana 15:20
00:00 Floating Points - Silhouettes (I, II & III)
Thanks for listening - see you next time
"""


def test_parse_description():
    tracks = parse_tracklist(DESCRIPTION)
    assert tracks == [
        Track("Floating Points", "Silhouettes (I, II & III)", "00:00"),
        Track("Four Tet", "Baby", "04:12"),
        Track("Jay-Z", "Song Cry", "1:02:03"),
        Track("ID", "ID", "12:40"),
        Track("Bicep", "Glue (Hammer Remix) [Ninja Tune]", None),
        Track("Overmono", "So U Kno", None),
        Track("Peggy Gou", "(It Goes Like) Nanana", "15:20"),
    ]


RADIO_SHOW = """\
Dave Clarke presents White Noise, the weekly techno & electro radio show.

Setlist:
Dave Clarke - Wisdom To The Wise - Skint
DMX Krew – Snow Rhythm [Breakin' Records]
Jeff Mills "The Bells" (Purpose Maker)
Helena Hauff - Hyper-Intelligent Genetically Enriched Cyborg (Dave Clarke Remix)
Dopplereffekt: "Pornoactress" (Gigolo Records)

Listen on the radio - every Saturday night
Stream it - anywhere
"""


def test_radio_show_setlist_without_markers():
    assert parse_tracklist(RADIO_SHOW) == [
        Track("Dave Clarke", "Wisdom To The Wise - Skint"),
        Track("DMX Krew", "Snow Rhythm [Breakin' Records]"),
        Track("Jeff Mills", "The Bells"),
        Track("Helena Hauff", "Hyper-Intelligent Genetically Enriched Cyborg (Dave Clarke Remix)"),
        Track("Dopplereffekt", "Pornoactress"),
    ]


def test_header_with_dash_is_not_a_track():
    text = "Tracklist - White Noise 1068\nA - One\nB - Two"
    assert parse_tracklist(text) == [Track("A", "One"), Track("B", "Two")]


def test_unmarked_run_without_header():
    text = "Great show!\n\nA - One\nB - Two\nC - Three\n\nBuy - now"
    assert [t.artist for t in parse_tracklist(text)] == ["A", "B", "C"]


def test_quoted_title_keeps_remix():
    assert parse_line('Jeff Mills "The Bells" (Joris Voorn Remix) [Purpose Maker]', require_marker=False) == Track(
        "Jeff Mills", "The Bells (Joris Voorn Remix)"
    )


def test_unknown_track():
    assert Track("ID", "ID").is_unknown
    assert Track("Bicep", "?").is_unknown
    assert not Track("Bicep", "Glue").is_unknown


def test_unmarked_lines_need_opt_in():
    assert parse_line("Bicep - Glue") is None
    assert parse_line("Bicep - Glue", require_marker=False) == Track("Bicep", "Glue")
    assert parse_line("808 State - Pacific", require_marker=False) == Track("808 State", "Pacific")


def test_chapters():
    chapters = [
        {"title": "Intro", "start_time": 0},
        {"title": "Bicep - Glue", "start_time": 3725.0},
    ]
    assert tracks_from_chapters(chapters) == [Track("Bicep", "Glue", "1:02:05")]


def test_extract_prefers_richest_source():
    info = {
        "title": "Set",
        "description": "Great set!",
        "chapters": [],
        "comments": [
            {"author": "@fan", "text": "1. A - One\n2. B - Two\n3. C - Three"},
            {"author": "@other", "text": "0:00 tune - so good"},
        ],
    }
    result = extract_tracklist(info)
    assert result.source == "comment by @fan"
    assert [t.artist for t in result.tracks] == ["A", "B", "C"]


def test_numbered_list_past_nine():
    text = (
        "Full Tracklist. (just for you).....x\n\n"
        "08 Ben Sims vs. Stephen Brown - Fuego (Ben Sims Remix)\n"
        "09 Psyk - Distane\n"
        "10 Urban Peace - Get Up (Clap Your Hands)\n"
        "11 Tuff City Kids - SFS\n"
        "12 (1:18:00) \xa0Manic Brothers - Black Bay\n"
        "13 Donna Summer - I Feel Love (Sterac Instrumental Dub)\n"
        "14 (1:30:30) Gregor Tresher - About A Good Place\n"
    )
    tracks = parse_tracklist(text)
    assert [t.artist for t in tracks] == [
        "Ben Sims vs. Stephen Brown", "Psyk", "Urban Peace", "Tuff City Kids",
        "Manic Brothers", "Donna Summer", "Gregor Tresher",
    ]
    assert tracks[4].timestamp == "1:18:00"


def test_bare_number_outside_sequence_is_kept():
    text = "01 Bicep - Glue\n808 State - Pacific\n02 Four Tet - Baby\n"
    assert [t.artist for t in parse_tracklist(text)] == ["Bicep", "Four Tet"]
    text = "Tracklist:\n808 State - Pacific\n909 Dreams - Acid\n"
    assert [t.artist for t in parse_tracklist(text)][0] == "808 State"
