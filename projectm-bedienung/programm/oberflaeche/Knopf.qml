import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: k
    property color grund: "#20242b"
    property color rand: "#3a404a"
    property color schriftfarbe: "#e4e7ec"
    property int rundung: 4
    implicitHeight: 44
    leftPadding: 16
    rightPadding: 16
    implicitWidth: contentItem.implicitWidth + leftPadding + rightPadding
    font.weight: Font.DemiBold
    focusPolicy: Qt.TabFocus
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: k.rundung
        color: k.down ? Qt.darker(k.grund, 1.15) : k.hovered ? Qt.lighter(k.grund, k.grund.hslLightness > 0.5 ? 1.08 : 1.25) : k.grund
        border.color: k.visualFocus ? "#8fbaff" : k.rand
        border.width: k.visualFocus ? 2 : 1
    }
    contentItem: Text {
        text: k.text
        font: k.font
        color: k.schriftfarbe
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
}
