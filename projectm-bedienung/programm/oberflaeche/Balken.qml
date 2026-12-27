import QtQuick

Rectangle {
    property real wert: 0
    property color farbe: "#e4e7ec"
    implicitHeight: 8
    color: "#2b3038"
    Rectangle {
        height: parent.height
        width: parent.width * Math.max(0, Math.min(1, parent.wert))
        color: parent.farbe
    }
}
