import QtQuick

Rectangle {
    id: win
    color: "#121719"
    property color paper: "#eef1e8"
    property color quiet: "#a9b3b1"
    property color accent: "#dcf69b"
    property int cols: 1
    property int rows: 1
    property var heads: []
    property var tracks: []
    property real clockBeat: 0
    property real anchorBeat: 0
    property double anchorTime: 0
    property real tempo: 120
    property bool running: false
    property bool showFlows: true
    readonly property bool sparse: cols*rows>4096
    property int selectedCol: 0
    property int selectedRow: 0
    property int anchorCol: 0
    property int anchorRow: 0
    property int launchX: -1
    property int launchY: -1
    property string launchHeading: ""
    property real zoom: 1

    ListModel { id: cells }
    function document(w,h,items,parts) {
        cols=w; rows=h; heads=parts; tracks=[]
        replaceTiles(items)
        fit()
    }
    function replaceTiles(items) {
        cells.clear()
        for(let item of items) cells.append(item)
    }
    function updateViewport() {
        if(sparse && field.cellW>0 && field.cellH>0) {
            host.visibleTiles(field.contentX/field.cellW, field.contentY/field.cellH,
                              (field.contentX+width)/field.cellW,(field.contentY+field.height)/field.cellH,field.cellW,field.cellH)
            divisions.requestPaint()
        }
    }
    function patch(items) { for (let item of items) cells.set(item.idx,item) }
    function fit() { zoom=1; field.contentX=0; field.contentY=0 }
    function zoomAt(factor,x,y) {
        let u=(field.contentX+x)/field.cellW, v=(field.contentY+y)/field.cellH
        zoom=Math.max(1,Math.min(Math.max(32,cols,rows)*200,zoom*factor))
        field.contentX=Math.max(0,Math.min(field.contentWidth-field.width,u*field.cellW-x))
        field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,v*field.cellH-y))
    }
    function zoomCentre(factor) {zoomAt(factor,width/2,height/2)}
    function follow(x,y) {
        if(zoom===1) return
        if(x*field.cellW<field.contentX || (x+1)*field.cellW>field.contentX+width)
            field.contentX=Math.max(0,Math.min(field.contentWidth-width,(x+.5)*field.cellW-width/2))
        if(y*field.cellH<field.contentY || (y+1)*field.cellH>field.contentY+field.height)
            field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,(y+.5)*field.cellH-field.height/2))
    }
    function scroll(dx,dy) {
        field.contentX=Math.max(0,Math.min(field.contentWidth-width,field.contentX+dx*field.cellW))
        field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,field.contentY+dy*field.cellH))
    }
    function clock(beat,bpm,active) {
        anchorBeat=beat; anchorTime=Date.now(); tempo=bpm; clockBeat=beat; running=active
    }
    FrameAnimation {
        running:win.running && win.visible
        onTriggered:win.clockBeat=win.anchorBeat+Math.min(.16,(Date.now()-win.anchorTime)/1000)*win.tempo/60
    }
    component Label: Text {
        color: win.paper; font.family: "Helvetica Neue"; font.pixelSize: 13
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    component Mono: Label { font.family: "Menlo"; font.pixelSize: 11 }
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
    Canvas {
        id:divisions;anchors.fill:field;visible:win.sparse
        onPaint:{
            const ctx=getContext("2d");ctx.clearRect(0,0,width,height)
            ctx.strokeStyle="#30393b";ctx.lineWidth=1;ctx.beginPath()
            if(field.cellW>=7) for(let x=-field.contentX%field.cellW;x<width;x+=field.cellW) {ctx.moveTo(x,0);ctx.lineTo(x,height)}
            if(field.cellH>=7) for(let y=-field.contentY%field.cellH;y<height;y+=field.cellH) {ctx.moveTo(0,y);ctx.lineTo(width,y)}
            ctx.stroke()
        }
    }
    Flickable {
        id: field
        width: parent.width
        height: Math.min(parent.height, win.rows * 128)
        anchors.verticalCenter: parent.verticalCenter
        clip: true
        interactive:false
        onContentXChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        onContentYChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        onCellWChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        onCellHChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        readonly property real cellW:Math.min(Math.max(190,width/win.cols),width/Math.max(1,win.cols)*win.zoom)
        readonly property real cellH:Math.min(Math.max(100,height/win.rows),height/Math.max(1,win.rows)*win.zoom)
        contentWidth:win.cols*cellW;contentHeight:win.rows*cellH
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
                readonly property bool roomy: width>=64 && height>=82
                readonly property bool wide: width>=70 && height>=35
                readonly property bool selected: win.selectedCol===idx%win.cols && win.selectedRow===Math.floor(idx/win.cols)
                x:(idx%win.cols)*field.cellW;y:Math.floor(idx/win.cols)*field.cellH
                width:Math.max(1,field.cellW-1);height:Math.max(1,field.cellH-1)
                color: hue ? Qt.tint("#22272a",Qt.alpha(hue,.32)) : kind==="flow" ? "#25403d" : filled ? "#293134" : "#1a2022"
                radius: roomy ? 6 : 0
                Mono {
                    visible: tile.roomy
                    anchors.right: parent.right; anchors.rightMargin: 8; y: 7
                    text: (tile.idx % win.cols) + " · " + Math.floor(tile.idx / win.cols)
                    color: tile.selected ? win.accent : "#c4cecc"
                    font.pixelSize: 10
                }
                border.width:selected ? 2 : 0;border.color:win.accent;clip:true
                Rectangle {visible:!!tile.hue;x:3;y:parent.height-(tile.roomy?7:4);width:Math.max(0,parent.width-6);height:tile.roomy?4:2;radius:2;color:tile.hue || "transparent"}
                Label {
                    anchors.left:parent.left;anchors.right:parent.right;anchors.margins:tile.wide?9:2
                    anchors.verticalCenter:parent.verticalCenter
                    anchors.verticalCenterOffset:tile.wide && tile.detail ? -7 : 1
                    horizontalAlignment:tile.wide && !tile.roomy ? Text.AlignLeft : Text.AlignHCenter
                    text:tile.filled ? (tile.wide ? tile.caption : tile.mark) : ""
                    color:tile.hue ? Qt.tint("#ffffff",Qt.alpha(tile.hue,.38)) : win.paper
                    font.pixelSize:Math.max(8,Math.min(tile.roomy?21:tile.wide?17:12,heightLimit));property real heightLimit:tile.height*.48
                    font.weight:Font.DemiBold
                }
                Mono {visible:tile.wide && !!tile.detail;horizontalAlignment:tile.roomy ? Text.AlignHCenter : Text.AlignLeft;x:9;y:parent.height/2+4;width:parent.width-18;text:tile.detail;color:win.quiet}
                Row {
                    x:4;y:3;visible:tile.hits>1;width:parent.width-8
                    Repeater {model:tile.hits;Rectangle {width:Math.max(1,(tile.width-8)/Math.max(1,tile.hits)-1);height:2;color:tile.hue||win.accent}}
                }
                Mono {visible:tile.slide && tile.height>23;anchors.right:parent.right;anchors.top:parent.top;anchors.rightMargin:4;anchors.topMargin:tile.roomy?22:0;text:"↝";color:win.accent}

            }
        }
        Item {
            visible:win.showFlows && win.launchX>=0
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
                    model:win.showFlows && cursor.track && cursor.current && cursor.current[3]>=0 ? cursor.track.length-1 : 0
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
                    model:win.showFlows && cursor.current && cursor.current[3]>=0 ? 6 : 0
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
                    Mono {id:tag;anchors.centerIn:parent;font.bold:true;font.pixelSize:Math.max(7,parent.height-4);text:cursor.modelData.id+(cursor.current?cursor.current[2]:cursor.modelData.direction);color:cursor.modelData.ink}
                }
            }
        }
        Rectangle {
            visible:win.sparse || win.anchorCol!==win.selectedCol || win.anchorRow!==win.selectedRow
            x:Math.min(win.anchorCol,win.selectedCol)*field.cellW
            y:Math.min(win.anchorRow,win.selectedRow)*field.cellH
            width:(Math.abs(win.anchorCol-win.selectedCol)+1)*field.cellW
            height:(Math.abs(win.anchorRow-win.selectedRow)+1)*field.cellH
            color:Qt.alpha(win.accent,.09);border.color:win.accent;border.width:2
        }
    }
    MouseArea {
        anchors.fill:field;acceptedButtons:Qt.LeftButton|Qt.MiddleButton|Qt.RightButton
        property real px:0; property real py:0
        function select(x,y,extend) {
            host.cell(Math.floor((field.contentX+x)/field.cellW),Math.floor((field.contentY+y)/field.cellH),extend)
        }
        onPressed:(m)=>{px=m.x;py=m.y;if(m.button===Qt.LeftButton)select(m.x,m.y,!!(m.modifiers&Qt.ShiftModifier))}
        onPositionChanged:(m)=>{
            if(pressedButtons&Qt.LeftButton) select(m.x,m.y,true)
            else if(pressedButtons) win.scroll((px-m.x)/field.cellW,(py-m.y)/field.cellH)
            px=m.x;py=m.y
        }
        onWheel:(e)=>{win.zoomAt(Math.exp(e.angleDelta.y*.0015),e.x,e.y);e.accepted=true}
    }
    PinchHandler {
        target:null;property real previous:1
        onActiveChanged:previous=1
        onActiveScaleChanged:if(active){win.zoomAt(activeScale/previous,centroid.position.x,centroid.position.y-field.y);previous=activeScale}
    }
}
