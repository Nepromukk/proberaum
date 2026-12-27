import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Bedienung

Window {
    id: fenster
    title: "projectM Bedienung"
    width: Math.min(800, Screen.desktopAvailableWidth)
    height: Math.min(860, Screen.desktopAvailableHeight)
    minimumWidth: 560
    minimumHeight: 480
    visible: true
    color: "#101216"
    onClosing: Qt.quit()

    readonly property color text: "#e4e7ec"
    readonly property color leise: "#a7aeb9"
    readonly property color linie: "#2b3038"
    readonly property bool schmal: width < 760
    readonly property bool flach: height < 640
    property color akzent: app.farbe
    Behavior on akzent { ColorAnimation { duration: 600 } }

    component Schrift: Text {
        color: fenster.text
        font.pixelSize: 16
        elide: Text.ElideRight
    }
    component Linie: Rectangle { color: fenster.linie; Layout.fillWidth: true; implicitHeight: 1 }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ---------- Was läuft ----------
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: kopf.implicitHeight + 32
            color: "#171a1f"
            RowLayout {
                id: kopf
                anchors { fill: parent; margins: 16 }
                spacing: 20
                LiveBild {
                    Layout.preferredWidth: fenster.flach ? 176 : fenster.schmal ? 224 : 272
                    Layout.preferredHeight: Math.round(Layout.preferredWidth * 9 / 16)
                    Accessible.role: Accessible.Graphic
                    Accessible.name: "Vorschau: " + app.name
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 0
                    Schrift {
                        text: app.name
                        font.pixelSize: fenster.flach || fenster.schmal ? 24 : 32
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                    }
                    Schrift { text: app.status; color: fenster.leise; Layout.fillWidth: true; Layout.topMargin: 4 }
                    Balken {
                        Layout.fillWidth: true
                        Layout.topMargin: 10
                        implicitHeight: 4
                        wert: app.fortschritt
                        farbe: fenster.akzent
                    }
                    Item { Layout.fillHeight: true; Layout.minimumHeight: 10 }
                    RowLayout {
                        spacing: 8
                        Knopf { text: "Zurück"; onClicked: app.schritt(-1) }
                        Knopf {
                            text: "Weiter"
                            grund: "#e4e7ec"; rand: "#e4e7ec"; schriftfarbe: "#101216"
                            leftPadding: fenster.schmal ? 18 : 28; rightPadding: leftPadding
                            font.weight: Font.Bold
                            onClicked: app.schritt(1)
                        }
                        Item { Layout.fillWidth: true }
                        Knopf {
                            text: app.istSchwarz ? "Bild wieder an" : "Schwarz"
                            grund: app.istSchwarz ? "#c8363b" : "#20242b"
                            rand: app.istSchwarz ? "#c8363b" : "#3a404a"
                            schriftfarbe: "#ffffff"
                            onClicked: app.schwarz()
                        }
                    }
                }
            }
        }
        Linie {}

        // ---------- Ton ----------
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 12
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            spacing: 20
            Knopf {
                id: tonknopf
                Layout.preferredWidth: fenster.schmal ? 224 : 272
                implicitHeight: 48
                leftPadding: 12
                rightPadding: 12
                Accessible.name: "Ton von " + app.tonName
                onClicked: quellmenue.opened ? quellmenue.close() : quellmenue.open()
                contentItem: RowLayout {
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Schrift { text: "Ton von"; font.pixelSize: 13; color: fenster.leise; Layout.fillWidth: true }
                        Schrift { text: app.tonName; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    }
                    Pfeil { rotation: 90 }
                }
                Popup {
                    id: quellmenue
                    y: tonknopf.height + 4
                    width: Math.min(460, fenster.width - 32)
                    padding: 6
                    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                    background: Rectangle { color: "#20242b"; border.color: "#4a515d"; radius: 6 }
                    onOpened: app.quellen_zeigen(true)
                    onClosed: app.quellen_zeigen(false)
                    contentItem: ListView {
                        implicitHeight: Math.min(contentHeight, fenster.height - 260)
                        spacing: 2
                        clip: true
                        model: app.quellen
                        ScrollBar.vertical: ScrollBar {}
                        delegate: AbstractButton {
                            id: q
                            required property var modelData
                            width: ListView.view.width
                            implicitHeight: 54
                            leftPadding: 12
                            rightPadding: 12
                            Accessible.name: modelData.name
                            onClicked: { app.ton_waehlen(modelData.id); quellmenue.close() }
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            background: Rectangle {
                                radius: 4
                                color: q.modelData.id === app.tonId ? "#343a44" : q.hovered ? "#282d36" : "transparent"
                                border.color: "#8fbaff"
                                border.width: q.visualFocus ? 2 : 0
                            }
                            contentItem: RowLayout {
                                spacing: 16
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Schrift { text: q.modelData.name; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                    Schrift {
                                        text: q.modelData.hinweis
                                        visible: text !== ""
                                        font.pixelSize: 14; color: fenster.leise; Layout.fillWidth: true
                                    }
                                }
                                Balken { id: messer; color: "#101216"; Layout.preferredWidth: 120 }
                                Timer {
                                    interval: 66; repeat: true; running: quellmenue.opened
                                    onTriggered: messer.wert = app.pegel_von(q.modelData.id)
                                }
                            }
                        }
                    }
                }
            }
            RowLayout {
                visible: app.tonHinweis === ""
                Layout.fillWidth: true
                spacing: 12
                Repeater {
                    model: ["Bass", "Mitten", "Höhen"]
                    ColumnLayout {
                        id: band
                        required property string modelData
                        required property int index
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        spacing: 0
                        Schrift { text: band.modelData; font.pixelSize: 14; color: "#c3c8d0" }
                        Item {
                            Layout.fillWidth: true
                            implicitHeight: 24
                            Balken { anchors.verticalCenter: parent.verticalCenter; width: parent.width; wert: app.pegel[band.index]; farbe: fenster.akzent }
                        }
                    }
                }
            }
            Schrift {
                visible: app.tonHinweis !== ""
                text: app.tonHinweis
                color: "#ffb020"
                wrapMode: Text.WordWrap
                maximumLineCount: 3
                Layout.fillWidth: true
            }
            ColumnLayout {
                Layout.preferredWidth: 150
                Layout.maximumWidth: 150
                spacing: 0
                RowLayout {
                    Schrift { text: "Reaktion"; font.pixelSize: 14; color: "#c3c8d0"; Layout.fillWidth: true }
                    Schrift {
                        text: ["sehr ruhig", "ruhig", "normal", "stark", "sehr stark"][app.reaktion]
                        font.pixelSize: 14; color: "#c3c8d0"
                    }
                }
                Regler {
                    Layout.fillWidth: true
                    implicitHeight: 24
                    from: 0; to: 4; value: app.reaktion
                    Accessible.name: "Reaktion auf die Musik"
                    onMoved: app.setze_reaktion(value)
                }
            }
        }
        Linie {}

        // ---------- Auswahl ----------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            ListView {
                id: ordner
                Layout.preferredWidth: fenster.schmal ? 158 : 184
                Layout.fillHeight: true
                Layout.topMargin: 12
                Layout.leftMargin: 8
                Layout.rightMargin: 8
                Layout.bottomMargin: 8
                clip: true
                spacing: 2
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                // nur die Anzahl als Modell, damit die Liste stehen bleibt, wenn sich Zahlen ändern
                model: app.ordner.length
                delegate: AbstractButton {
                    id: o
                    required property int index
                    readonly property var e: app.ordner[index] || ({ id: "", name: "", zahl: 0, unter: false, an: false, auf: false })
                    width: ListView.view.width
                    implicitHeight: e.unter ? 36 : 44
                    leftPadding: e.unter ? 22 : 10
                    rightPadding: 10
                    Accessible.name: e.name + ", " + e.zahl
                    onClicked: { suchfeld.clear(); app.ordner_waehlen(e.id) }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle {
                        radius: 4
                        color: o.e.an ? "#2b3038" : o.hovered ? "#20242b" : "transparent"
                        border.color: "#8fbaff"
                        border.width: o.visualFocus ? 2 : 0
                    }
                    contentItem: RowLayout {
                        spacing: 6
                        Schrift {
                            text: o.e.name
                            font.pixelSize: o.e.unter ? 15 : 16
                            font.weight: o.e.unter ? Font.Normal : Font.DemiBold
                            Layout.fillWidth: !o.e.auf
                        }
                        Pfeil { visible: o.e.auf; rotation: app.ausklapp ? 90 : 0 }
                        Item { visible: o.e.auf; Layout.fillWidth: true }
                        Schrift { text: o.e.zahl; font.pixelSize: 14; color: fenster.leise }
                    }
                }
            }
            Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: fenster.linie }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0
                TextField {
                    id: suchfeld
                    Layout.fillWidth: true
                    Layout.margins: 12
                    Layout.leftMargin: 16
                    Layout.rightMargin: 16
                    implicitHeight: 44
                    leftPadding: 12
                    rightPadding: 44
                    font.pixelSize: 16
                    color: fenster.text
                    placeholderText: "In allen Visuals suchen"
                    placeholderTextColor: "#9aa1ac"
                    selectionColor: "#4a6fa5"
                    selectByMouse: true
                    background: Rectangle {
                        radius: 4
                        color: "#20242b"
                        border.color: suchfeld.activeFocus ? "#8fbaff" : "#3a404a"
                    }
                    onTextEdited: warten.restart()
                    onAccepted: { warten.stop(); app.suchen(text) }
                    Keys.onEscapePressed: { clear(); app.suchen(""); focus = false }
                    Timer { id: warten; interval: 180; onTriggered: app.suchen(suchfeld.text) }
                    AbstractButton {
                        visible: suchfeld.text !== ""
                        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
                        width: 44
                        Accessible.name: "Suche leeren"
                        onClicked: { suchfeld.clear(); app.suchen("") }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        contentItem: Text {
                            text: "×"; color: "#c3c8d0"; font.pixelSize: 22
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
                GridView {
                    id: raster
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.leftMargin: 16
                    Layout.rightMargin: 4
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    readonly property int spalten: Math.max(2, Math.floor(width / 185))
                    cellWidth: Math.floor((width - 1) / spalten)
                    cellHeight: Math.round((cellWidth - 12) * 9 / 16) + 40
                    cacheBuffer: cellHeight * 2
                    model: app.kacheln
                    ScrollBar.vertical: ScrollBar { policy: raster.contentHeight > raster.height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse
                        onWheel: e => raster.contentY = Math.max(0, Math.min(Math.max(0, raster.contentHeight - raster.height),
                                                                             raster.contentY - e.angleDelta.y))
                    }
                    function melden() {
                        const oben = Math.floor(contentY / cellHeight) * spalten
                        app.sichtbar_ist(oben, oben + (Math.ceil(height / cellHeight) + 1) * spalten - 1)
                    }
                    onContentYChanged: ruhe.restart()
                    onHeightChanged: ruhe.restart()
                    onSpaltenChanged: ruhe.restart()
                    Timer { id: ruhe; interval: 120; onTriggered: raster.melden() }
                    footer: Item {
                        width: raster.cellWidth * raster.spalten
                        implicitHeight: fuss.implicitHeight + 16
                        ColumnLayout {
                            id: fuss
                            width: parent.width - 12
                            spacing: 8
                            Schrift {
                                visible: app.hinweis !== ""
                                text: app.hinweis
                                color: fenster.leise
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                            Knopf {
                                visible: app.ansichtId === "meine" && app.suche === ""
                                text: "Eigene Visuals dazulegen"
                                onClicked: app.eigene_oeffnen()
                            }
                        }
                    }
                    delegate: Item {
                        id: kachel
                        required property string vid
                        required property string name
                        required property string bild
                        required property color farbe
                        required property bool fav
                        required property bool laeuft
                        required property string kaputt
                        width: GridView.view.cellWidth
                        height: GridView.view.cellHeight
                        AbstractButton {
                            id: spiel
                            width: parent.width - 12
                            height: parent.height - 14
                            Accessible.name: kachel.name + " abspielen"
                            onClicked: app.waehle(kachel.vid)
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            Rectangle {
                                id: rahmen
                                width: parent.width
                                height: Math.round(width * 9 / 16)
                                color: "#000000"
                                Image {
                                    anchors.fill: parent
                                    source: kachel.bild
                                    asynchronous: true
                                    cache: false
                                    fillMode: Image.PreserveAspectCrop
                                    opacity: status === Image.Ready ? 1 : 0
                                    Behavior on opacity { NumberAnimation { duration: 200 } }
                                }
                                Rectangle { anchors.fill: parent; color: "#ffffff"; opacity: spiel.hovered ? 0.1 : 0 }
                                Schrift {
                                    anchors.centerIn: parent
                                    width: parent.width - 20
                                    visible: kachel.kaputt !== ""
                                    text: kachel.kaputt
                                    color: "#ffb020"
                                    font.pixelSize: 14
                                    horizontalAlignment: Text.AlignHCenter
                                }
                                Rectangle {
                                    anchors.fill: parent
                                    color: "transparent"
                                    border.color: spiel.visualFocus ? "#8fbaff" : kachel.laeuft ? kachel.farbe : "#2b3038"
                                    border.width: kachel.laeuft || spiel.visualFocus ? 3 : 1
                                }
                            }
                            Schrift {
                                anchors { left: parent.left; right: parent.right; top: rahmen.bottom; topMargin: 4 }
                                text: kachel.name
                                font.pixelSize: 15
                                font.weight: kachel.laeuft ? Font.Bold : Font.Normal
                                color: kachel.laeuft ? kachel.farbe : fenster.text
                            }
                        }
                        AbstractButton {
                            width: 44
                            height: 44
                            anchors { right: spiel.right; top: parent.top }
                            Accessible.name: kachel.fav ? kachel.name + " aus Favoriten nehmen" : kachel.name + " zu Favoriten"
                            onClicked: app.favorit(kachel.vid)
                            opacity: kachel.fav || hovered || spiel.hovered || visualFocus ? 1 : 0.55
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            contentItem: Item { Stern { anchors.centerIn: parent; voll: kachel.fav } }
                        }
                    }
                }
            }
        }

        // ---------- Wechsel und Bildfenster ----------
        Linie {}
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: unten.implicitHeight + 26
            color: "#171a1f"
            GridLayout {
                id: unten
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16; topMargin: 12 }
                columns: fenster.schmal ? 2 : 3
                columnSpacing: 20
                rowSpacing: 10
                ColumnLayout {
                    Layout.columnSpan: fenster.schmal ? 2 : 1
                    spacing: 5
                    Schrift { text: "Visual wechseln"; font.pixelSize: 14; color: "#c3c8d0" }
                    RowLayout {
                        spacing: 4
                        Repeater {
                            model: [["hand", "Von Hand"], ["zeit", "Nach Zeit"], ["beat", "Beim Beat"]]
                            Knopf {
                                required property var modelData
                                readonly property bool an: app.modus === modelData[0]
                                text: modelData[1]
                                leftPadding: 12; rightPadding: 12
                                grund: an ? "#e4e7ec" : "#20242b"
                                rand: an ? "#e4e7ec" : "#3a404a"
                                schriftfarbe: an ? "#101216" : "#e4e7ec"
                                Accessible.checkable: true
                                Accessible.checked: an
                                onClicked: app.setze_modus(modelData[0])
                            }
                        }
                        Auswahl {
                            visible: app.modus === "zeit"
                            implicitWidth: 88
                            Accessible.name: "Zeit bis zum Wechsel"
                            eintraege: [{ wert: 15, text: "15 s" }, { wert: 30, text: "30 s" }, { wert: 60, text: "1 min" }, { wert: 300, text: "5 min" }]
                            wert: app.zeit
                            onGewaehlt: w => app.setze_zeit(w)
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 5
                    RowLayout {
                        Schrift { text: "Überblenden"; font.pixelSize: 14; color: "#c3c8d0"; Layout.fillWidth: true }
                        Schrift { text: app.blende ? app.blende + " s" : "aus"; font.pixelSize: 14; color: "#c3c8d0" }
                    }
                    Regler {
                        Layout.fillWidth: true
                        implicitHeight: 44
                        from: 0; to: 8; value: app.blende
                        Accessible.name: "Überblenden in Sekunden"
                        onMoved: app.setze_blende(value)
                    }
                }
                ColumnLayout {
                    spacing: 5
                    RowLayout {
                        Schrift { text: "Bildfenster"; font.pixelSize: 14; color: "#c3c8d0"; Layout.fillWidth: true }
                        Schrift { visible: app.fps > 0; text: app.fps + " Bilder/s"; font.pixelSize: 14; color: fenster.leise }
                    }
                    RowLayout {
                        spacing: 8
                        Auswahl {
                            visible: app.bildOffen
                            implicitWidth: 128
                            Accessible.name: "Größe des Bildfensters"
                            eintraege: [{ wert: "960", text: "960 × 540" }, { wert: "1280", text: "1280 × 720" }]
                            wert: app.groesse
                            onGewaehlt: w => app.setze_groesse(w)
                        }
                        Knopf {
                            text: !app.bildOffen ? "Bildfenster öffnen" : app.istVollbild ? "Vollbild aus" : "Vollbild"
                            leftPadding: 14; rightPadding: 14
                            onClicked: app.bildOffen ? app.vollbild(fenster.screen.name) : app.bild_oeffnen()
                        }
                    }
                }
            }
        }
    }
}
