import QtQuick
import QtQuick.Window

Window {
    id: win
    width: 1200; height: 740; minimumWidth: 820; minimumHeight: 480
    visible: true; color: "#131719"; title: "boustro · " + song
    property color paper: "#eef1e8"
    property color quiet: "#a9b3b1"
    property color accent: "#dcf69b"
    property int cols: 1
    property int rows: 1
    property real tempo: 0
    property string song: ""
    property string section: ""
    property bool playing: false
    property bool counting: false
    property var heads: []
    property var tracks: []
    property real clockBeat: 0
    property real anchorBeat: 0
    property real anchorTime: 0
    property int selectedCol: 0
    property int selectedRow: 0
    property string selectedTitle: ""
    property string committed: ""
    property bool dirty: code.text !== committed
    property string feedback: ""
    property int launchX: -1
    property int launchY: -1
    property string launchHeading: ""
    property bool menuOpen: false
    property real zoom: 1
    property real inspectorWidth: 250
    property var songs: ["Borrowed Seconds","Black Tie Optional","False Landing"]
    ListModel { id: cells }
    component Label: Text {
        color: win.paper; font.family: "Helvetica Neue"; font.pixelSize: 13
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    component Mono: Label { font.family: "Menlo"; font.pixelSize: 11 }
    component Action: Rectangle {
        id: btn
        property string label
        property bool primary: false
        signal pressed()
        implicitWidth: txt.implicitWidth+24; implicitHeight: 30
        width: implicitWidth; height: implicitHeight; radius: 6
        color: primary ? win.accent : hover.hovered ? "#384346" : "#252d30"
        border.color: activeFocus ? win.accent : primary ? win.accent : "#3e484a"
        activeFocusOnTab: enabled; opacity: enabled ? 1 : 0.45
        Accessible.role: Accessible.Button; Accessible.name: label
        Accessible.onPressAction: pressed()
        Label { id: txt; anchors.centerIn: parent; text: btn.label; color: btn.primary ? "#182014" : win.paper; font.weight: Font.Medium }
        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: btn.pressed() }
        Keys.onReturnPressed: pressed()
        Keys.onSpacePressed: pressed()
    }
    function selectAt(x,y) {
        if (dirty) { feedback="Apply or revert the cell draft first."; return }
        score.selectCell(x,y)
    }
    function openAt(index) {
        if (dirty) { feedback="Apply or revert the cell draft first."; return }
        menuOpen=false
        score.openScore(index)
    }
    function zoomAt(factor, x, y) {
        let u=(field.contentX+x)/field.cellW, v=(field.contentY+y)/field.cellH
        zoom=Math.max(1,Math.min(12,zoom*factor))
        field.contentX=Math.max(0,Math.min(field.contentWidth-field.width,u*field.cellW-x))
        field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,v*field.cellH-y))
    }
    function fit() { zoom=1; field.contentX=0; field.contentY=0 }
    function pose(track,beat) {
        if (!track || track.length===0) return null
        let i=track.length-1
        while (i>=0 && track[i][0]>beat) --i
        if (i<0) return null
        let a=track[i], b=track[i+1], f=0
        if (a[4]>=0 && b && b[4]===a[4] && Math.abs(b[1]-a[1])+Math.abs(b[2]-a[2])===1)
            f=Math.max(0,Math.min(1,(beat-a[0])/(b[0]-a[0])))
        return [a[1]+(f ? (b[1]-a[1])*f : 0),a[2]+(f ? (b[2]-a[2])*f : 0),a[3],a[4]]
    }
    FrameAnimation {
        running: win.playing
        onTriggered: win.clockBeat = win.anchorBeat + (win.counting ? 0 : 1)*Math.min(.16,Math.max(0,(Date.now()-win.anchorTime)/1000))*win.tempo/60
    }
    Connections {
        target: score
        function onDocument(w,h,title,bpm,items,parts) {
            win.cols=w;win.rows=h;win.song=title;win.tempo=bpm;win.heads=parts;win.tracks=[]
            cells.clear();for(let item of items) cells.append(item)
            win.feedback="";win.fit()
        }
        function onCellsChanged(items) { for(let item of items) cells.set(item.idx,item) }
        function onCellSource(x,y,text,title) {
            let keep=win.dirty && x===win.selectedCol && y===win.selectedRow
            win.selectedCol=x;win.selectedRow=y;win.selectedTitle=title
            if (!keep) {win.committed=text;code.text=text}
        }
        function onRunning(active) {win.playing=active}
        function onTracksChanged(moves) {win.tracks=moves}
        function onLaunchChanged(x,y,heading) {win.launchX=x;win.launchY=y;win.launchHeading=heading}
        function onMotion(beat,stamp,sectionName) {
            win.counting=sectionName.startsWith("Count-in");win.anchorBeat=beat;win.anchorTime=stamp;win.clockBeat=beat;win.section=sectionName
        }
        function onNotice(message) {win.feedback=message}
    }
    Component.onCompleted: score.openScore(0)
    Rectangle {
        id: header; height: 66; width: parent.width; color: "#1c2224"
        Row {
            anchors.left: parent.left; anchors.leftMargin: 20; anchors.verticalCenter: parent.verticalCenter; spacing: 18
            Label {text: "boustro";font.pixelSize: 24;font.weight: Font.Bold;font.letterSpacing: -1.3;height: 32}
            Rectangle {width: 1;height: 26;color: "#465050";anchors.verticalCenter: parent.verticalCenter}
            Action {label: win.song+"   ⌄";onPressed:win.menuOpen=!win.menuOpen}
        }
        Row {
            anchors.right: parent.right;anchors.rightMargin: 18;anchors.verticalCenter: parent.verticalCenter;spacing: 12
            Mono {height: 30;text: win.tempo+" BPM";color: win.quiet}
            Mono {height: 30;width: 104;text: "BEAT  "+win.clockBeat.toFixed(2)}
            Action {label: win.playing ? "Ⅱ   Pause" : "▶   Play";primary:true;onPressed: win.playing ? score.pause() : score.play()}
            Action {label:"Restart";onPressed:{if(!win.dirty)score.openScore(win.songs.indexOf(win.song));else win.feedback="Apply or revert the draft first."}}
        }
    }
    Item {
        id: workspace; anchors.top:header.bottom;anchors.bottom:parent.bottom;anchors.left:parent.left
        anchors.right:inspector.left;anchors.margins:16
        Row {
            id: gridHead;height:40;spacing:10
            Label {text:"Score grid";font.weight:Font.DemiBold;font.pixelSize:19;height:30}
            Mono {text:win.cols+" × "+win.rows;color:win.quiet;height:30}
        }
        Row {
            anchors.right: parent.right;spacing:3
            Action {label:"−";onPressed:win.zoomAt(0.8,field.width/2,field.height/2)}
            Action {label:"+";onPressed:win.zoomAt(1.25,field.width/2,field.height/2)}
            Action {label:"Fit";onPressed:win.fit()}
        }
        Flickable {
            id: field;objectName:"scoreField";anchors.top:gridHead.bottom;anchors.bottom:footer.top
            width:parent.width;clip:true;boundsBehavior:Flickable.StopAtBounds
            readonly property real cellW:width/Math.max(1,win.cols)*win.zoom
            readonly property real cellH:height/Math.max(1,win.rows)*win.zoom
            contentWidth:win.cols*cellW;contentHeight:win.rows*cellH
            interactive:win.zoom>1
            Repeater {
                model:cells
                delegate:Rectangle {
                    id: tile
                    required property int idx
                    required property string caption
                    required property string detail
                    required property string hue
                    required property string mark
                    required property string kind
                    required property int hits
                    required property bool slide
                    required property bool filled
                    readonly property bool wide: width>=70 && height>=35
                    readonly property bool selected: win.selectedCol===idx%win.cols && win.selectedRow===Math.floor(idx/win.cols)
                    x:(idx%win.cols)*field.cellW;y:Math.floor(idx/win.cols)*field.cellH
                    width:Math.max(1,field.cellW-1);height:Math.max(1,field.cellH-1)
                    color: hue ? Qt.tint("#22272a",Qt.alpha(hue,.22)) : kind==="flow" ? "#25403d" : filled ? "#293134" : "#1a2022"
                    border.width:selected ? 2 : 0;border.color:win.accent;clip:true
                    Rectangle {visible:!!tile.hue;x:3;y:parent.height-4;width:parent.width-6;height:2;color:tile.hue || "transparent"}
                    Label {
                        anchors.left:parent.left;anchors.right:parent.right;anchors.margins:tile.wide?9:2
                        anchors.verticalCenter:parent.verticalCenter
                        anchors.verticalCenterOffset:tile.wide && tile.detail ? -7 : 1
                        horizontalAlignment:tile.wide ? Text.AlignLeft : Text.AlignHCenter
                        text:tile.filled ? (tile.wide ? tile.caption : tile.mark) : ""
                        color:tile.hue ? Qt.tint("#ffffff",Qt.alpha(tile.hue,.38)) : win.paper
                        font.pixelSize:Math.max(8,Math.min(tile.wide?18:12,heightLimit));property real heightLimit:tile.height*.48
                        font.weight:Font.DemiBold
                    }
                    Mono {visible:tile.wide && !!tile.detail;x:9;y:parent.height/2+4;width:parent.width-18;text:tile.detail;color:win.quiet}
                    Row {
                        x:4;y:3;visible:tile.hits>1;width:parent.width-8
                        Repeater {model:tile.hits;Rectangle {width:Math.max(1,(tile.width-8)/Math.max(1,tile.hits)-1);height:2;color:tile.hue||win.accent}}
                    }
                    Mono {visible:tile.slide && tile.height>23;anchors.right:parent.right;anchors.top:parent.top;anchors.rightMargin:4;text:"↝";color:win.accent}
                    TapHandler {onTapped:win.selectAt(tile.idx%win.cols,Math.floor(tile.idx/win.cols))}
                }
            }
            Item {
                visible:win.launchX>=0
                x:(win.launchX+.5)*field.cellW;y:(win.launchY+.5)*field.cellH
                Rectangle {width:11;height:11;rotation:45;color:"#1a2421";border.color:win.accent;anchors.centerIn:parent}
                Mono {x:9;y:-10;text:win.launchHeading;color:win.accent}
            }
            Repeater {
                model:win.heads
                delegate:Item {
                    id: cursor
                    required property var modelData
                    required property int index
                    readonly property var track:win.tracks[index]
                    readonly property var current:win.pose(track,win.clockBeat)
                    readonly property real col:current ? current[0] : modelData.x
                    readonly property real row:current ? current[1] : modelData.y
                    Repeater {
                        model:cursor.track && cursor.current && cursor.current[3]>=0 ? cursor.track.length-1 : 0
                        delegate:Rectangle {
                            required property int index
                            readonly property var entry:cursor.track[index]
                            readonly property var next:cursor.track[index+1]
                            readonly property real progress:Math.min(1,Math.max(0,(win.clockBeat-entry[0])/Math.max(.0001,next[0]-entry[0])))
                            visible:entry[4]===cursor.current[3] && next[4]===entry[4] && entry[0]<=win.clockBeat &&
                                    Math.abs(next[1]-entry[1])+Math.abs(next[2]-entry[2])===1
                            x:(entry[1]+.24)*field.cellW;y:(entry[2]+.24)*field.cellH
                            width:Math.hypot((next[1]-entry[1])*field.cellW,(next[2]-entry[2])*field.cellH)*progress
                            height:2;transformOrigin:Item.TopLeft
                            rotation:Math.atan2(next[2]-entry[2],next[1]-entry[1])*180/Math.PI
                            color:cursor.modelData.colour;opacity:.7
                        }
                    }
                    Repeater {
                        model:cursor.current && cursor.current[3]>=0 ? 6 : 0
                        delegate:Rectangle {
                            required property int index
                            readonly property var sample:win.pose(cursor.track,win.clockBeat-(index+1)/8)
                            visible:sample && sample[3]===cursor.current[3]
                            x:((sample ? sample[0] : 0)+.24)*field.cellW-width/2
                            y:((sample ? sample[1] : 0)+.24)*field.cellH-height/2
                            width:Math.min(7,field.cellH*.22);height:width;radius:width/2
                            color:cursor.modelData.colour;opacity:1-index*.12
                        }
                    }
                    Rectangle {
                        x:cursor.col*field.cellW+2;y:cursor.row*field.cellH+2
                        height:Math.max(8,Math.min(17,field.cellH*.35));width:Math.min(field.cellW-3,tag.implicitWidth+5)
                        radius:3;color:cursor.modelData.colour
                        Mono {id:tag;anchors.centerIn:parent;font.bold:true;font.pixelSize:Math.max(7,parent.height-4);text:cursor.modelData.id+(cursor.current?cursor.current[2]:cursor.modelData.direction);color:"white"}
                    }
                }
            }
            WheelHandler {
                acceptedDevices:PointerDevice.Mouse|PointerDevice.TouchPad
                onWheel:(event)=>{win.zoomAt(Math.exp(event.angleDelta.y*.0015),point.position.x-field.contentX,point.position.y-field.contentY);event.accepted=true}
            }
            PinchHandler {
                target:null;property real previous:1
                onActiveChanged:previous=1
                onActiveScaleChanged:{ if(active){win.zoomAt(activeScale/previous,centroid.position.x-field.contentX,centroid.position.y-field.contentY);previous=activeScale} }
            }
        }
        Row {id:footer;anchors.bottom:parent.bottom;height:29;spacing:14
            Mono {height:parent.height;text:win.playing ? "●  PLAYING" : "○  IDLE";color:win.playing?win.accent:win.quiet}
            Label {height:parent.height;text:win.section;color:win.quiet}
        }
    }
    Rectangle {
        id:inspector;width:win.inspectorWidth;anchors.top:header.bottom;anchors.right:parent.right;anchors.bottom:parent.bottom;color:"#1c2224"
        Rectangle {width:4;height:parent.height;color:drag.hovered?"#839272":"#333e40"
            HoverHandler {id:drag;cursorShape:Qt.SplitHCursor}
            MouseArea {anchors.fill:parent;cursorShape:Qt.SplitHCursor;property real prev:0
                onPressed:(m)=>prev=mapToGlobal(m.x,m.y).x
                onPositionChanged:(m)=>{if(pressed){let gx=mapToGlobal(m.x,m.y).x;win.inspectorWidth=Math.min(win.width*.48,Math.max(205,win.inspectorWidth+prev-gx));prev=gx}}
            }
        }
        Column {x:18;y:18;width:parent.width-36;spacing:12
            Row {spacing:8;Label{text:"Cell editor";font.pixelSize:18;font.weight:Font.DemiBold}
                Mono {text:"("+win.selectedCol+", "+win.selectedRow+")";color:win.accent}}
            Rectangle {width:parent.width;height:Math.min(155,win.height*.19);color:"#101617";radius:6;border.color:code.activeFocus?"#92a478":"#384244"
                Flickable {anchors.fill:parent;anchors.margins:9;clip:true;contentHeight:Math.max(height,code.contentHeight)
                    TextEdit {id:code;objectName:"cellCode";width:parent.width;wrapMode:TextEdit.Wrap;selectByMouse:true;color:win.paper;selectionColor:"#4b6250";font.family:"Menlo";font.pixelSize:13}
                }}
            Row {spacing:6
                Action {label:"Apply cell";enabled:win.dirty;primary:true;onPressed:{let draft=code.text;if(score.commit(draft)){win.committed=draft;code.text=draft}}}
                Action {label:"Revert";enabled:win.dirty;onPressed:code.text=win.committed}
            }
            Label {width:parent.width;visible:!!win.feedback;text:win.feedback;wrapMode:Text.Wrap;color:win.accent}
            Rectangle {width:parent.width;height:1;color:"#364042"}
            Label {text:"Playheads";font.weight:Font.DemiBold;font.pixelSize:16}
            Flickable {width:parent.width;height:Math.max(70,inspector.height-y-40);contentHeight:parts.height;clip:true
                Column {id:parts;width:parent.width;spacing:6
                    Repeater {model:win.heads
                        delegate:Row {required property var modelData;spacing:8
                            Rectangle {width:24;height:18;radius:4;color:modelData.colour
                                Mono {anchors.centerIn:parent;font.bold:true;text:modelData.id;color:"white"}}
                            Label {height:18;text:modelData.title}
                        }}
                }}
        }
    }
    Rectangle {
        visible:win.menuOpen;x:127;y:55;width:210;height:choices.height+12;z:20;radius:6;color:"#293235";border.color:"#536063"
        Column {id:choices;x:6;y:6;width:parent.width-12
            Repeater {model:win.songs;delegate:Action {required property int index; required property string modelData
                width:choices.width;label:modelData;onPressed:win.openAt(index)}}
        }
    }
}
