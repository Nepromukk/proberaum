import QtQuick
import QtQuick.Shapes

Shape {
    property color farbe: "#c3c8d0"
    width: 14
    height: 14
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
        strokeColor: farbe
        strokeWidth: 1.6
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        PathSvg { path: "M5 3 L9.5 7 L5 11" }
    }
}
