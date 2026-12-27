import QtQuick
import QtQuick.Controls.Basic

Slider {
    id: r
    stepSize: 1
    snapMode: Slider.SnapAlways
    implicitHeight: 28
    implicitWidth: 120
    padding: 0
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        x: 0
        y: (r.height - height) / 2
        width: r.width
        height: 4
        radius: 2
        color: "#3a404a"
        Rectangle { width: r.handle.x + r.handle.width / 2; height: 4; radius: 2; color: "#e4e7ec" }
    }
    handle: Rectangle {
        x: r.visualPosition * (r.width - width)
        y: (r.height - height) / 2
        width: 18
        height: 18
        radius: 9
        color: r.pressed ? "#ffffff" : "#e4e7ec"
        border.color: r.visualFocus ? "#8fbaff" : "#101216"
        border.width: 2
    }
}
