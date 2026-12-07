import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    property var palette: ({ danger: "#ED5B5B", text: "#F2F4F7", muted: "#A8AFBA" })
    readonly property color dangerColor: palette && palette.danger ? palette.danger : "#ED5B5B"
    readonly property color textColor: palette && palette.text ? palette.text : "#F2F4F7"
    readonly property color mutedColor: palette && palette.muted ? palette.muted : "#A8AFBA"
    property bool active: false
    property string title: ""
    property string explanation: ""
    property var actions: []
    signal actionRequested(string action)
    signal dismissRequested()
    visible: active
    implicitHeight: Math.max(72, issueContent.implicitHeight + 26)
    radius: 14
    color: Qt.rgba(dangerColor.r, dangerColor.g, dangerColor.b, 0.12)
    border.color: Qt.rgba(dangerColor.r, dangerColor.g, dangerColor.b, 0.48)
    border.width: 1
    RowLayout {
        id: issueContent
        anchors.fill: parent
        anchors.margins: 13
        spacing: 12
        Label { text: "!"; color: root.dangerColor; font.pixelSize: 21; font.bold: true }
        ColumnLayout { Layout.fillWidth: true; spacing: 2
            Label { text: root.title; color: root.textColor; font.pixelSize: 13; font.weight: Font.DemiBold }
            Label { text: root.explanation; color: root.mutedColor; font.pixelSize: 12; wrapMode: Text.Wrap; Layout.fillWidth: true }
        }
        Repeater { model: root.actions.slice(0, 2); delegate: Button { required property string modelData; text: modelData; font.pixelSize: 11; onClicked: root.actionRequested(modelData) } }
        Button {
            objectName: "dismissIssueBanner"
            text: "Dismiss"
            font.pixelSize: 11
            onClicked: root.dismissRequested()
        }
    }
}
