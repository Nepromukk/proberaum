import numpy as np
import pytest

import ton

LISTE = [
    {"name": "raus.monitor", "description": "Monitor of Lautsprecher", "properties": {"device.class": "monitor"}},
    {"name": "hdmi.monitor", "description": "Monitor von HDMI", "properties": {"device.class": "monitor"}},
    {"name": "usb", "description": "Scarlett Solo", "properties": {}},
    {"name": "mikro", "description": "Mikrofon", "properties": {}},
]


def test_quellen_reihenfolge_und_namen():
    q = ton.quellen_aus(LISTE, "raus", "mikro")
    assert [(x["id"], x["name"], x["hinweis"]) for x in q] == [
        (ton.LAPTOP, "Was der Laptop abspielt", "Lautsprecher"),
        ("mikro", "Mikrofon", "Eingang, als Standard eingestellt"),
        ("usb", "Scarlett Solo", "Eingang"),
        ("hdmi.monitor", "HDMI", "Wiedergabe über dieses Gerät"),
    ]
    assert q[0]["geraet"] == "raus.monitor"


def test_ohne_soundserver_bleibt_ein_eintrag():
    assert [q["id"] for q in ton.quellen_aus([], "", "")] == [ton.LAPTOP]


def musik(sekunden=6, tempo=0.5):
    t = np.arange(int(sekunden * ton.RATE)) / ton.RATE
    kick = np.sin(2 * np.pi * 60 * t) * np.exp(-(t % tempo) * 12) * 0.8
    leise = np.sin(2 * np.pi * 900 * t) * 0.05
    return np.repeat((kick + leise)[:, None], 2, 1).astype(np.float32)


def test_beats_im_takt():
    x, a, n = musik(), ton.Auswertung(), int(0.05 * ton.RATE)
    beats = sum(a(x[i:i + n], 0.05)[1] for i in range(0, len(x) - n, n))
    assert 8 <= beats <= 12


def test_dauerton_ist_kein_beat():
    t = np.arange(5 * ton.RATE) / ton.RATE
    x = np.repeat(np.sin(2 * np.pi * 60 * t)[:, None], 2, 1).astype(np.float32)
    a, n = ton.Auswertung(), int(0.05 * ton.RATE)
    assert sum(a(x[i:i + n], 0.05)[1] for i in range(0, len(x) - n, n)) <= 1


def test_stille_nach_zwei_sekunden_und_ton_hebt_sie_auf():
    a, leer = ton.Auswertung(), np.zeros((0, 2), np.float32)
    still = [a(leer, 0.05)[2] for _ in range(60)]
    assert not still[30] and still[-1]
    assert a(musik(0.1), 0.05)[2] is False
    assert max(a(leer, 0.05)[0]) >= 0


@pytest.mark.parametrize("stufe, vergleich", [(0, "kleiner"), (4, "groesser")])
def test_reaktion_formt_die_dynamik(stufe, vergleich):
    x, d = musik(), ton.Dynamik()
    d.stufe = stufe
    y = np.concatenate([d(x[i:i + 735]) for i in range(0, len(x), 735)])[2 * ton.RATE:]
    assert y.shape == x[2 * ton.RATE:].shape and np.abs(y).max() <= 1

    def spanne(z):
        teile = np.sqrt((z[:len(z) // 512 * 512].reshape(-1, 1024) ** 2).mean(1))
        return np.percentile(teile, 95) / np.percentile(teile, 20)
    vorher, nachher = spanne(x[2 * ton.RATE:]), spanne(y)
    assert nachher < vorher * 0.8 if vergleich == "kleiner" else nachher > vorher * 1.25


def test_normal_laesst_den_ton_unveraendert():
    x = musik(1)
    assert ton.Dynamik()(x) is x
