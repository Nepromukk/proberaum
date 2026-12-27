import QtQuick
import QtQuick.Shapes

Shape {
    property bool voll: false
    width: 20
    height: 20
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
        strokeColor: "#a0000000"
        strokeWidth: 4
        fillColor: "transparent"
        joinStyle: ShapePath.RoundJoin
        PathSvg { path: "M10 2.2 L12.4 7.1 L17.8 7.900 L13.900 11.700 L14.800 17 L10 14.500 L5.200 17 L6.100 11.700 L2.200 7.900 L7.600 7.100 Z" }
    }
    ShapePath {
        strokeColor: "#ffffff"
        strokeWidth: 1.6
        fillColor: voll ? "#ffffff" : "#40000000"
        joinStyle: ShapePath.RoundJoin
        PathSvg { path: "M10 2.2 L12.4 7.1 L17.8 7.900 L13.900 11.700 L14.800 17 L10 14.500 L5.200 17 L6.100 11.700 L2.200 7.900 L7.600 7.100 Z" }
    }
}
