import json

import sammlung


def lege(ordner, *namen):
    for n in namen:
        p = ordner / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("[preset00]")


def test_eigene_namen_reihenfolge_und_vorrang(tmp_path):
    lege(tmp_path / "a", "10 Maske.milk", "2 Roehrentunnel.milk", "1 Schwarze Sonne.milk", "liesmich.txt")
    lege(tmp_path / "b", "2 Roehrentunnel.milk", "Neu.milk")
    v = sammlung.eigene((tmp_path / "a", tmp_path / "b"))
    assert [x.name for x in v] == ["Schwarze Sonne", "Röhrentunnel", "Maske", "Neu"]
    assert v[1].pfad == str(tmp_path / "b" / "2 Roehrentunnel.milk")
    assert v[0].id == "meine/1 Schwarze Sonne.milk"


def test_name_nur_aus_zahl_bleibt(tmp_path):
    lege(tmp_path, "11.milk", "3 4.milk")
    assert [x.name for x in sammlung.eigene((tmp_path,))] == ["3 4", "11"]


def test_mitgelieferte_ordner(tmp_path):
    lege(tmp_path, "presets_milkdrop_104/b.milk", "presets_milkdrop_104/unter/a.prjm", "lose.milk", "x/tex.jpg")
    v = sammlung.mitgelieferte(tmp_path)
    assert [(x.name, x.ordner) for x in v] == [("a", "projectm/presets_milkdrop_104"),
                                              ("b", "projectm/presets_milkdrop_104"), ("lose", "projectm/")]
    assert sammlung.ordnername(v[0].ordner) == "MilkDrop 1.04"
    assert sammlung.ordnername(v[2].ordner) == "Ohne Ordner"
    assert sammlung.ordnername("projectm/presets_fremd") == "fremd"


def test_json_kaputt_und_falsche_art(tmp_path):
    p = tmp_path / "tief" / "e.json"
    assert sammlung.json_lesen(p, {"a": 1}) == {"a": 1}
    sammlung.json_schreiben(p, {"ä": [1]})
    assert json.loads(p.read_text("utf-8")) == {"ä": [1]} and [x.name for x in p.parent.iterdir()] == ["e.json"]
    p.write_text("{halb")
    assert sammlung.json_lesen(p, {}) == {}
    p.write_text("[1]")
    assert sammlung.json_lesen(p, {}) == {}


def test_beigelegte_visuals_vollstaendig():
    namen = [x.name for x in sammlung.eigene((sammlung.HIER.parent / "visuals",))]
    assert len(namen) == 10 and "Röhrentunnel" in namen and "Skarabäus" in namen
