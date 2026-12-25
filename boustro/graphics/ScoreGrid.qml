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
    property var passages: ({})
    property var titles: ({})
    // Fitted to the window, the cells of this score would be too small to read.
    readonly property bool dense: sparse || width/Math.max(1,cols)<60 || height/Math.max(1,rows)<30
    property string picture: ""
    // Until the user moves the view, keep the opening position as the window settles.
    property bool opening: false
    property int openCol: 0
    property int openRow: 0
    readonly property bool named: dense && (!sparse || Object.keys(passages).length>0)
    readonly property real gutter: named && height/Math.max(1,rows)*zoom>=13 && width>420 ? 148 : 0
    // Cells this small cannot hold text. Show the painted score instead.
    readonly property bool overview: field.cellW<20 || field.cellH<13
    onOverviewChanged: Qt.callLater(updateViewport)
    onWidthChanged: if(opening) Qt.callLater(open)
    onHeightChanged: if(opening) Qt.callLater(open)

    ListModel { id: cells }
    function document(w,h,items,parts,stay,col,row) {
        cols=w; rows=h; heads=parts; tracks=[]
        replaceTiles(items)
        if(stay) return
        fit()
        openCol=col; openRow=row; opening=true
        Qt.callLater(open)
    }
    // Large scores open zoomed in on their first music, at a size that can be read.
    function open() {
        if(!opening || width<2 || height<2) return
        zoom=1
        if(sparse ? overview : dense) read(openCol,openRow)
    }
    function read(col,row) {
        zoom=Math.max(1,(sparse?74:96)*cols/(width-(named && width>420 ? 148 : 0)),(sparse?34:40)*rows/height)
        field.contentX=Math.max(0,Math.min(field.contentWidth-field.width,col*field.cellW))
        field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,row*field.cellH))
    }
    function replaceTiles(items) {
        cells.clear()
        for(let item of items) cells.append(item)
    }
    function updateViewport() {
        if(sparse && overview) cells.clear()
        if(sparse && !overview && field.cellW>0 && field.cellH>0) {
            host.visibleTiles(field.contentX/field.cellW, field.contentY/field.cellH,
                              (field.contentX+field.width)/field.cellW,(field.contentY+field.height)/field.cellH,field.cellW,field.cellH)
        }
        divisions.requestPaint()
    }
    function patch(items) { for (let item of items) cells.set(item.idx,item) }
    function fit() { opening=false; zoom=1; field.contentX=0; field.contentY=0 }
    // x and y are measured from the corner of the view, as the pointer reports them.
    function zoomAt(factor,x,y) {
        opening=false
        x=Math.max(0,x-field.x); y-=field.y
        let u=(field.contentX+x)/field.cellW, v=(field.contentY+y)/field.cellH
        zoom=Math.max(1,Math.min(Math.max(32,cols,rows)*200,zoom*factor))
        field.contentX=Math.max(0,Math.min(field.contentWidth-field.width,u*field.cellW-x))
        field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,v*field.cellH-y))
    }
    function zoomCentre(factor) {zoomAt(factor,field.x+field.width/2,height/2)}
    function follow(x,y) {
        if(zoom===1) return
        if(x*field.cellW<field.contentX || (x+1)*field.cellW>field.contentX+field.width)
            field.contentX=Math.max(0,Math.min(field.contentWidth-field.width,(x+.5)*field.cellW-field.width/2))
        if(y*field.cellH<field.contentY || (y+1)*field.cellH>field.contentY+field.height)
            field.contentY=Math.max(0,Math.min(field.contentHeight-field.height,(y+.5)*field.cellH-field.height/2))
    }
    function scroll(dx,dy) {
        opening=false
        field.contentX=Math.max(0,Math.min(field.contentWidth-field.width,field.contentX+dx*field.cellW))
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
        id:divisions;anchors.fill:field;visible:win.sparse && !win.overview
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
        x: win.gutter
        width: parent.width-x
        height: Math.min(parent.height, win.rows * 128)
        anchors.verticalCenter: parent.verticalCenter
        clip: true
        interactive:false
        onContentXChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        onContentYChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        onCellWChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        onCellHChanged:if(win.sparse)Qt.callLater(win.updateViewport)
        readonly property real cellW:Math.min(Math.max(190,width/win.cols),width/Math.max(1,win.cols)*win.zoom)
        readonly property real cellH:Math.min(Math.max(win.dense?44:100,height/win.rows),height/Math.max(1,win.rows)*win.zoom)
        contentWidth:win.cols*cellW;contentHeight:win.rows*cellH
        Image {
            visible:win.overview;source:win.picture;cache:false
            width:parent.width;height:parent.height;fillMode:Image.Stretch
            smooth:field.cellW<8;mipmap:smooth
        }
        Repeater {
            model:cells
            delegate:Rectangle {
                id: tile
                required property int idx
                required property string caption
                required property string detail
                required property string hue
                required property string tint
                required property string mark
                required property string kind
                required property int hits
                required property bool slide
                required property bool filled
                required property string place
                readonly property bool roomy: width>=64 && height>=82
                readonly property bool wide: width>=70 && height>=35
                readonly property bool selected: win.selectedCol===idx%win.cols && win.selectedRow===Math.floor(idx/win.cols)
                readonly property bool silent: kind==="rest" || kind==="wait"
                visible:!win.overview
                x:(idx%win.cols)*field.cellW;y:Math.floor(idx/win.cols)*field.cellH
                width:Math.max(1,field.cellW-1);height:Math.max(1,field.cellH-1)
                color: hue ? Qt.tint("#22272a",Qt.alpha(hue,.32)) : tint && !(silent && win.sparse) ? Qt.tint("#22272a",Qt.alpha(tint,silent ? .16 : .42)) : kind==="flow" ? "#25403d" : silent && win.sparse ? "#161c1e" : filled ? "#293134" : "#1a2022"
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
                    anchors.rightMargin:tile.wide && tile.kind==="stop" ? 28 : anchors.margins
                    anchors.verticalCenter:parent.verticalCenter
                    anchors.verticalCenterOffset:tile.wide && (tile.detail || tile.place && tile.filled) ? -7 : 1
                    horizontalAlignment:tile.wide && !tile.roomy ? Text.AlignLeft : Text.AlignHCenter
                    // A narrow cell has room for its name or its instruction. The name says more.
                    text:tile.place && !tile.wide && tile.width>=34 ? tile.place : tile.filled ? (tile.wide ? tile.caption : tile.mark) : ""
                    color:tile.hue ? Qt.tint("#ffffff",Qt.alpha(tile.hue,.38)) : tile.silent ? "#8b9694" : win.paper
                    font.pixelSize:Math.max(8,Math.min(tile.roomy?21:tile.wide?17:12,heightLimit));property real heightLimit:tile.height*.48
                    fontSizeMode:Text.HorizontalFit;minimumPixelSize:Math.min(11,font.pixelSize)
                    font.weight:Font.DemiBold
                }
                Mono {visible:tile.wide && !!tile.detail && (tile.roomy || !tile.place);horizontalAlignment:tile.roomy ? Text.AlignHCenter : Text.AlignLeft;x:9;y:parent.height/2+4;width:parent.width-18;text:tile.detail;color:tile.tint ? "#d3dad6" : win.quiet;fontSizeMode:Text.HorizontalFit;minimumPixelSize:9}
                Label {
                    // In a smaller cell the name takes the line that the details would use.
                    objectName:"place"
                    visible:tile.wide && !!tile.place;text:tile.place
                    x:tile.roomy ? 6 : 9;y:parent.height/2+(tile.roomy ? -36 : tile.filled ? 4 : -7);width:parent.width-(tile.roomy ? 12 : 13)
                    horizontalAlignment:tile.roomy ? Text.AlignHCenter : Text.AlignLeft
                    font.pixelSize:tile.roomy ? 13 : 11;font.weight:Font.DemiBold;color:win.accent
                    fontSizeMode:Text.HorizontalFit;minimumPixelSize:7
                }
                Row {
                    x:4;y:3;visible:tile.hits>1;width:parent.width-8
                    Repeater {model:tile.hits;Rectangle {width:Math.max(1,(tile.width-8)/Math.max(1,tile.hits)-1);height:2;color:tile.hue||win.accent}}
                }
                Mono {visible:tile.slide && tile.height>23;anchors.right:parent.right;anchors.top:parent.top;anchors.rightMargin:4;anchors.topMargin:tile.roomy?22:0;text:"↝";color:win.accent}

            }
        }
        Repeater {
            // A coloured edge runs along the top of each passage, with a bar where it starts.
            model:win.named && !win.overview ? Math.ceil(field.height/field.cellH)+1 : 0
            delegate:Item {
                id: strip
                required property int index
                readonly property int line:Math.floor(field.contentY/field.cellH)+index
                Repeater {
                    model:win.passages[strip.line] || []
                    delegate:Item {
                        required property var modelData
                        x:modelData.x*field.cellW;y:strip.line*field.cellH
                        width:(modelData.end-modelData.x)*field.cellW-1
                        Rectangle {width:parent.width;height:2;color:modelData.colour}
                        Rectangle {width:4;height:field.cellH-1;color:modelData.colour}
                    }
                }
            }
        }
        Item {
            // A dashed line runs from the selected flow to the cell where it starts.
            id: route
            readonly property real dx:(win.launchX-win.selectedCol)*field.cellW
            readonly property real dy:(win.launchY-win.selectedRow)*field.cellH
            readonly property real span:Math.hypot(dx,dy)
            visible:win.showFlows && win.launchX>=0 && span>0
            x:win.selectedCol*field.cellW+marker.inset;y:win.selectedRow*field.cellH+marker.drop
            rotation:Math.atan2(dy,dx)*180/Math.PI;transformOrigin:Item.TopLeft
            Repeater {
                model:route.visible ? Math.min(400,Math.floor(route.span/10)) : 0
                delegate:Rectangle {
                    required property int index
                    objectName:"dash"
                    x:index*route.span/Math.max(1,Math.min(400,Math.floor(route.span/10)));y:-1
                    width:5;height:2;color:win.accent;opacity:.75
                }
            }
        }
        Item {
            // The start sits in a corner, clear of the cell's own text.
            id: marker
            readonly property real inset:field.cellW>=44 ? field.cellW-24 : field.cellW/2
            readonly property real drop:field.cellH>=83 ? field.cellH-14 : field.cellH/2
            visible:win.showFlows && win.launchX>=0
            x:win.launchX*field.cellW+inset;y:win.launchY*field.cellH+drop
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
                    visible:win.overview;x:cursor.col*field.cellW;y:cursor.row*field.cellH;width:7;height:Math.max(4,field.cellH);radius:2
                    color:cursor.modelData.colour;border.color:win.paper;border.width:1
                }
                Rectangle {
                    visible:!win.overview
                    // Wide cells start their text at the left, so the tag sits at the right.
                    x:cursor.col*field.cellW+(field.cellW>=70 && field.cellH<83 ? field.cellW-width-4 : 2);y:cursor.row*field.cellH+2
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
        onDoubleClicked:(m)=>{if(win.overview && m.button===Qt.LeftButton){win.opening=false;win.read(Math.max(0,Math.floor((field.contentX+m.x)/field.cellW)-2),Math.max(0,Math.floor((field.contentY+m.y)/field.cellH)-3))}}
        onPressed:(m)=>{win.opening=false;px=m.x;py=m.y;if(m.button===Qt.LeftButton)select(m.x,m.y,!!(m.modifiers&Qt.ShiftModifier))}
        onPositionChanged:(m)=>{
            if(pressedButtons&Qt.LeftButton) select(m.x,m.y,true)
            else if(pressedButtons) win.scroll((px-m.x)/field.cellW,(py-m.y)/field.cellH)
            px=m.x;py=m.y
        }
        // As in Arrangement: scroll to move around, hold Control or Command to zoom.
        onWheel:(e)=>{
            const dx=e.pixelDelta.x||e.angleDelta.x/3, dy=e.pixelDelta.y||e.angleDelta.y/3
            if(e.modifiers&(Qt.ControlModifier|Qt.MetaModifier)) win.zoomAt(Math.exp(dy*.0045),e.x+field.x,e.y+field.y)
            else if(e.modifiers&Qt.ShiftModifier) win.scroll(-(dy+dx)/field.cellW,0)
            else win.scroll(-dx/field.cellW,-dy/field.cellH)
            e.accepted=true
        }
    }
    Rectangle {
        // The section and part at the left edge of each row stay in view while the notes scroll.
        width:win.gutter;height:parent.height;visible:win.gutter>0;color:"#202729";clip:true
        Repeater {
            model:win.gutter>0 ? Math.ceil(field.height/field.cellH)+1 : 0
            delegate:Rectangle {
                id: heading
                required property int index
                readonly property int line:Math.floor(field.contentY/field.cellH)+index
                readonly property real edge:field.contentX/field.cellW
                readonly property var runs:win.passages[line] || []
                readonly property var run:runs.find(p=>p.end>edge+.5) || runs[runs.length-1] || null
                readonly property var home:run ? null : win.heads.find(h=>h.y===line) || null
                readonly property var part:run || (title ? null : home)
                readonly property var title:run ? null : win.titles[line] || null
                readonly property bool tall:height>=30
                y:field.y+line*field.cellH-field.contentY;width:parent.width;height:field.cellH-1
                visible:line<win.rows
                color:line===win.selectedRow ? "#34413c" : line%2 ? "#202729" : "#252d30"
                Rectangle {width:4;height:parent.height;visible:!!heading.part;color:heading.part ? heading.part.colour : "transparent"}
                Label {
                    x:11;y:heading.tall?3:0;width:parent.width-15;height:heading.tall?parent.height/2-1:parent.height
                    font.pixelSize:Math.min(12,parent.height-2);font.weight:Font.DemiBold
                    text:heading.title ? heading.title[0] : !heading.part ? "" : !heading.run ? heading.part.title || "" : heading.tall ? heading.run.section : heading.run.section+" · "+heading.run.part
                }
                Label {
                    visible:heading.tall && !!(heading.part || heading.title);x:11;y:parent.height/2;width:parent.width-15;height:parent.height/2-2
                    font.pixelSize:11;color:win.quiet;text:heading.title ? heading.title[1] : heading.run ? heading.run.part : heading.part && heading.part.instrument || ""
                }
            }
        }
    }
    Rectangle {
        visible:field.contentWidth>field.width+1;color:"#8b9694";opacity:.65;radius:2;height:4
        y:field.y+field.height-6;width:Math.max(24,field.width*field.width/field.contentWidth)
        x:field.x+(field.width-width)*field.contentX/Math.max(1,field.contentWidth-field.width)
    }
    Rectangle {
        visible:field.contentHeight>field.height+1;color:"#8b9694";opacity:.65;radius:2;width:4
        x:field.x+field.width-6;height:Math.max(24,field.height*field.height/field.contentHeight)
        y:field.y+(field.height-height)*field.contentY/Math.max(1,field.contentHeight-field.height)
    }
    PinchHandler {
        target:null;property real previous:1
        onActiveChanged:previous=1
        onActiveScaleChanged:if(active){win.zoomAt(activeScale/previous,centroid.position.x,centroid.position.y);previous=activeScale}
    }
}
