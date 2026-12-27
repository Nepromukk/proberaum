import QtQuick
import QtQuick.Controls.Basic

// Kleine Auswahlliste. eintraege: [{ wert, text }]
ComboBox {
    id: c
    property var eintraege: []
    property var wert
    property color rand: "#3a404a"
    signal gewaehlt(var wert)
    model: eintraege
    textRole: "text"
    valueRole: "wert"
    currentIndex: Math.max(0, eintraege.findIndex(e => e.wert === wert))
    onActivated: i => c.gewaehlt(eintraege[i].wert)
    implicitHeight: 44
    implicitWidth: 100
    leftPadding: 12
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: 4
        color: c.hovered ? "#282d36" : "#20242b"
        border.color: c.visualFocus ? "#8fbaff" : c.rand
        border.width: c.visualFocus ? 2 : 1
    }
    contentItem: Text { text: c.displayText; font: c.font; color: "#e4e7ec"; verticalAlignment: Text.AlignVCenter }
    indicator: Pfeil { x: c.width - width - 10; y: (c.height - height) / 2; rotation: 90 }
    popup: Popup {
        y: -height - 4
        width: Math.max(c.width, 120)
        padding: 4
        background: Rectangle { color: "#20242b"; border.color: "#4a515d"; radius: 6 }
        contentItem: ListView { implicitHeight: contentHeight; model: c.popup.visible ? c.delegateModel : null; clip: true }
    }
    delegate: ItemDelegate {
        id: d
        required property int index
        required property var modelData
        width: ListView.view ? ListView.view.width : 0
        height: 40
        highlighted: c.highlightedIndex === index
        background: Rectangle { radius: 4; color: d.highlighted ? "#343a44" : "transparent" }
        contentItem: Text {
            text: d.modelData.text
            font.family: c.font.family
            font.pixelSize: 16
            font.weight: c.currentIndex === d.index ? Font.Bold : Font.Normal
            color: "#e4e7ec"
            verticalAlignment: Text.AlignVCenter
        }
    }
}
