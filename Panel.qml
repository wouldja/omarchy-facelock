import QtQuick
import QtQuick.Controls
import Quickshell
import Quickshell.Io
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

Panel {
  id: root
  moduleName: "io.github.wouldja.facelock"
  ipcTarget: "io.github.wouldja.facelock"

  property var users: []
  property var userOptions: []
  property string selectedUser: ""
  property var enrollment: ({})
  property var faces: []
  property bool facesLoaded: false
  property bool facelockInstalled: true
  property string actionKind: ""
  property string statusText: ""
  property string actionError: ""
  property int confirmRemoveId: -1
  property bool cursorActive: false
  property int requestSerial: 0

  readonly property color ink: bar ? bar.foreground : Commons.Color.foreground
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight
  readonly property string enrollmentLine: Model.enrollmentText(selectedUser, enrollment)
  readonly property string addText: actionKind === "enroll" ? "Capturing\u2026" : Model.addButtonText(enrollment)
  readonly property bool busy: actionKind !== ""
  readonly property bool canAct: facelockInstalled && selectedUser !== "" && !busy

  function scriptPath() {
    var url = String(Qt.resolvedUrl("facelock_ctl.py"))
    var path = url.indexOf("file://") === 0 ? url.slice(7) : url
    if (path.indexOf("%") !== -1) {
      try { path = decodeURIComponent(path) } catch (e) {}
    }
    return path
  }

  function begin(kind) {
    root.requestSerial += 1
    root.actionKind = kind
    root.actionError = ""
    root.confirmRemoveId = -1
    return root.requestSerial
  }

  function finish(serial, errorText) {
    if (serial !== root.requestSerial) return
    root.actionKind = ""
    root.actionError = errorText || ""
  }

  function refreshUsers() {
    if (usersProc.running) return
    usersProc.command = ["python3", "-u", scriptPath(), "users"]
    usersProc.running = true
  }

  function refreshEnrolled() {
    if (selectedUser === "" || enrolledProc.running) return
    enrolledProc.command = ["python3", "-u", scriptPath(), "enrolled", selectedUser]
    enrolledProc.running = true
  }

  function showFaces() {
    if (!canAct || listProc.running) return
    var serial = begin("list")
    root.statusText = "Approve the password prompt to show stored faces."
    listProc.serial = serial
    listProc.command = ["python3", "-u", scriptPath(), "list", selectedUser]
    listProc.running = true
  }

  function addFace() {
    if (!canAct || enrollProc.running) return
    var label = labelField.text.trim()
    if (label === "") {
      root.actionError = "Enter a label for this face"
      return
    }
    var serial = begin("enroll")
    root.statusText = "Approve the password prompt, then look at the camera and turn your head slowly."
    enrollProc.serial = serial
    enrollProc.command = ["python3", "-u", scriptPath(), "enroll", selectedUser, label]
    enrollProc.running = true
  }

  function removeFace(modelId) {
    if (!canAct || removeProc.running) return
    if (root.confirmRemoveId !== modelId) {
      root.confirmRemoveId = modelId
      return
    }
    var serial = begin("remove")
    root.statusText = "Approve the password prompt to remove this face."
    removeProc.serial = serial
    removeProc.command = ["python3", "-u", scriptPath(), "remove", selectedUser, String(modelId)]
    removeProc.running = true
  }

  function chooseUser(value) {
    if (busy) return
    if (!value || value === selectedUser) return
    selectedUser = value
    faces = []
    facesLoaded = false
    enrollment = {}
    confirmRemoveId = -1
    actionError = ""
    refreshEnrolled()
  }

  function applyUsers(payload) {
    if (!payload || payload.ok === false) {
      actionError = payload && payload.error ? payload.error : "Could not list accounts"
      return
    }
    facelockInstalled = payload.facelock !== false
    users = payload.users || []
    userOptions = Model.userNames(users)
    var current = String(payload.current || "")
    if (selectedUser === "" || userOptions.indexOf(selectedUser) < 0) {
      selectedUser = userOptions.indexOf(current) >= 0 ? current : (userOptions[0] || "")
    }
    refreshEnrolled()
  }

  Component.onCompleted: refreshUsers()

  onOpenedChanged: if (opened) {
    cursorActive = false
    if (labelField.text === "") labelField.text = Model.suggestLabel(new Date())
    refreshUsers()
    refreshEnrolled()
  }

  Process {
    id: usersProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.applyUsers(Model.parseJson(text))
    }
  }

  Process {
    id: enrolledProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var parsed = Model.parseJson(text)
        if (parsed) root.enrollment = parsed
      }
    }
  }

  Process {
    id: listProc
    property int serial: 0
    stdout: StdioCollector {
      id: listOut
      waitForEnd: true
    }
    stderr: StdioCollector {
      id: listErr
      waitForEnd: true
    }
    onExited: function(exitCode) {
      var parsed = Model.parseJson(listOut.text)
      if (parsed && parsed.ok && parsed.models) {
        root.faces = parsed.models
        root.facesLoaded = true
        root.statusText = ""
      }
      var errorText = ""
      if (exitCode !== 0)
        errorText = (parsed && parsed.error) || listErr.text.trim() || "Could not list faces"
      root.finish(listProc.serial, errorText)
    }
  }

  Process {
    id: enrollProc
    property int serial: 0
    stdout: SplitParser {
      onRead: function(line) {
        var parsed = Model.parseJson(line)
        if (!parsed) return
        if (parsed.event === "log" && parsed.text)
          root.statusText = String(parsed.text)
        if (parsed.event === "done") {
          if (!parsed.ok)
            root.actionError = parsed.error || "Could not enroll this face"
          else {
            root.statusText = "Face enrolled."
            root.facesLoaded = false
            root.faces = []
            labelField.text = Model.suggestLabel(new Date())
            root.refreshEnrolled()
          }
        }
      }
    }
    stderr: StdioCollector {
      id: enrollErr
      waitForEnd: true
    }
    onExited: function(exitCode) {
      var errorText = root.actionError
      if (exitCode !== 0 && errorText === "")
        errorText = enrollErr.text.trim() || "Could not enroll this face"
      if (exitCode === 0) errorText = ""
      root.finish(enrollProc.serial, errorText)
    }
  }

  Process {
    id: removeProc
    property int serial: 0
    stdout: StdioCollector {
      id: removeOut
      waitForEnd: true
    }
    stderr: StdioCollector {
      id: removeErr
      waitForEnd: true
    }
    onExited: function(exitCode) {
      var parsed = Model.parseJson(removeOut.text)
      var errorText = ""
      if (exitCode !== 0)
        errorText = (parsed && parsed.error) || removeErr.text.trim() || "Could not remove that face"
      else {
        root.statusText = "Face removed."
        root.facesLoaded = false
        root.faces = []
        root.refreshEnrolled()
      }
      root.finish(removeProc.serial, errorText)
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\uf007"
    tooltipText: "Face unlock"
    onPressed: root.toggle()
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(340))
    contentHeight: panel.fittedContentHeight(panelColumn.implicitHeight, Style.space(560))

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      blocked: labelField.activeFocus || userDropdown.popupOpen
      onCloseRequested: {
        if (labelField.activeFocus) labelField.focus = false
        else if (userDropdown.popupOpen) userDropdown.close()
        else root.close()
      }
      onActivateRequested: if (root.cursorActive && root.canAct) root.addFace()
      onTabRequested: function(direction) { root.switchPanel(direction) }

      ScrollView {
        id: scrollArea
        anchors.fill: parent
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: panelColumn.implicitHeight > height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff

        Column {
          id: panelColumn
          width: scrollArea.availableWidth
          spacing: Style.space(12)

          PanelHero {
            width: parent.width
            title: "Face unlock"
            detail: root.selectedUser !== "" ? root.selectedUser : "No account"
            meta: root.facelockInstalled
              ? "Another look, or a local account that is not enrolled yet"
              : "facelock is not installed"
            foreground: root.ink
            fontFamily: root.fontFamily
            iconComponent: heroIcon
          }

          Dropdown {
            id: userDropdown
            width: parent.width
            label: "ACCOUNT"
            options: root.userOptions
            value: root.selectedUser
            foreground: root.ink
            fontFamily: root.fontFamily
            onChanged: function(value) { root.chooseUser(value) }
            onHovered: function(isHovered) { if (isHovered) root.cursorActive = true }
          }

          Text {
            width: parent.width
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            text: root.enrollmentLine
            color: root.ink
            font.family: root.fontFamily
            font.pixelSize: Style.font.body
          }

          TextField {
            id: labelField
            width: parent.width
            placeholderText: "glasses, office, no glasses"
            foreground: root.ink
            font.family: root.fontFamily
            font.pixelSize: Style.font.body
            enabled: root.facelockInstalled && !root.busy
            Keys.onEscapePressed: function(event) {
              focus = false
              event.accepted = true
            }
            Keys.onReturnPressed: function(event) {
              root.addFace()
              event.accepted = true
            }
          }

          Text {
            width: parent.width
            visible: Model.labelReplaces(labelField.text, root.faces)
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            text: "This label replaces the face that already uses it."
            color: Qt.darker(root.ink, 1.4)
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }

          Button {
            width: parent.width
            bordered: true
            text: root.addText
            foreground: root.ink
            fontFamily: root.fontFamily
            enabled: root.canAct
            onClicked: root.addFace()
            onHovered: function(isHovered) { if (isHovered) root.cursorActive = true }
          }

          Text {
            width: parent.width
            visible: root.statusText !== ""
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            text: root.statusText
            color: root.ink
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }

          Text {
            width: parent.width
            visible: root.actionError !== ""
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            text: root.actionError
            color: Qt.darker(root.ink, 1.4)
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }

          PanelSeparator {
            width: parent.width
            foreground: root.ink
          }

          PanelSectionHeader {
            text: "STORED FACES"
            foreground: root.ink
            fontFamily: root.fontFamily
          }

          Text {
            width: parent.width
            visible: !root.facesLoaded
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            text: "Show faces reads the stored models. That asks for your password."
            color: Qt.darker(root.ink, 1.4)
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }

          Text {
            width: parent.width
            visible: root.facesLoaded && root.faces.length === 0
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            text: "No faces stored for this account."
            color: root.ink
            font.family: root.fontFamily
            font.pixelSize: Style.font.body
          }

          Repeater {
            model: root.faces
            delegate: Item {
              id: faceRow
              required property var modelData
              width: panelColumn.width
              implicitHeight: faceLabel.implicitHeight + faceWhen.implicitHeight + Style.space(8)

              Column {
                anchors.left: parent.left
                anchors.right: removeButton.left
                anchors.rightMargin: Style.space(8)
                anchors.verticalCenter: parent.verticalCenter
                spacing: Style.space(2)

                Text {
                  id: faceLabel
                  width: parent.width
                  textFormat: Text.PlainText
                  elide: Text.ElideRight
                  text: faceRow.modelData.label !== "" ? faceRow.modelData.label : ("Face " + faceRow.modelData.id)
                  color: root.ink
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.body
                }

                Text {
                  id: faceWhen
                  width: parent.width
                  textFormat: Text.PlainText
                  text: Model.formatWhen(faceRow.modelData.created_at)
                  color: Qt.darker(root.ink, 1.4)
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }
              }

              Button {
                id: removeButton
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                bordered: true
                text: root.confirmRemoveId === faceRow.modelData.id ? "Confirm" : "Remove"
                foreground: root.ink
                fontFamily: root.fontFamily
                enabled: root.canAct
                onClicked: root.removeFace(faceRow.modelData.id)
              }
            }
          }

          Button {
            width: parent.width
            bordered: true
            text: root.actionKind === "list" ? "Reading\u2026" : "Show faces"
            foreground: root.ink
            fontFamily: root.fontFamily
            enabled: root.canAct
            onClicked: root.showFaces()
          }
        }
      }
    }
  }

  Component {
    id: heroIcon
    Text {
      textFormat: Text.PlainText
      text: "\uf007"
      color: root.ink
      font.family: root.fontFamily
      font.pixelSize: Style.font.title
    }
  }
}
