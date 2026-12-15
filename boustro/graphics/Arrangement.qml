import QtQuick

Rectangle {
    id: timeline
    color: "#151a1c"; clip: true
    property var sections: []
    property var parts: []
    property int choice: 0
    property int partId: -1
    property real gutter: 158
    property real beatScale: 1
    property real panX: 0
    property real panY: 0
    property real beat: 0
    property real tempo: 120
    property real limit: 0
    property real clockBeat: 0
    property double stamp: 0
    property bool running: false
    readonly property int ruler: 58
    readonly property int lane: 30
    function clock(value,bpm,active) {
        beat=value; clockBeat=value; stamp=Date.now(); tempo=bpm; running=active
    }
    FrameAnimation {
        running: timeline.running && timeline.visible
        onTriggered: timeline.clockBeat=Math.min(limit,beat+Math.min(.16,(Date.now()-stamp)/1000)*tempo/60)
    }
    component Caption: Text {
        font.family:"Helvetica Neue"; font.pixelSize:13; color:"#eef1e8"
        elide:Text.ElideRight; verticalAlignment:Text.AlignVCenter
    }
    component Code: Caption {font.family:"Menlo";font.pixelSize:10;color:"#cad5d0"}
    Rectangle {
        width:timeline.gutter; height:parent.height; color:"#202729"; clip:true
        Item {
            anchors.fill:parent; anchors.topMargin:timeline.ruler;clip:true
            Repeater {
                model:timeline.parts
                delegate:Item {
                    required property int index
                    required property var modelData
                    y:index*timeline.lane-timeline.panY; width:parent.width; height:timeline.lane
                    Rectangle {anchors.fill:parent;color:partId===modelData.id?"#34413c":(index%2?"#202729":"#252d30")}
                    Rectangle {x:9;y:7;width:32;height:17;radius:4;color:modelData.colour
                        Code {anchors.centerIn:parent;text:modelData.id+modelData.arrow;color:modelData.ink;font.bold:true}}
                    Caption {x:48;width:Math.max(0,parent.width-x-6);height:parent.height;text:modelData.name}
                }
            }
        }
        Code {x:11;y:0;height:timeline.ruler;text:"PLAYHEAD / PART";font.bold:true;font.letterSpacing:.7}
    }
    Item {
        id: chart; x:timeline.gutter+1; width:Math.max(0,parent.width-x);height:parent.height;clip:true
        Repeater {
            model:timeline.sections
            delegate:Item {
                id: section
                required property var modelData
                required property int index
                readonly property bool selected:timeline.choice===index
                x:modelData.start*timeline.beatScale-timeline.panX
                width:(modelData.end-modelData.start)*timeline.beatScale
                height:chart.height;clip:true
                Rectangle {
                    width:Math.max(0,parent.width-1);height:timeline.ruler-1
                    color:section.selected?"#394b3d":"#262e30"
                    Code {x:6;y:6;width:Math.max(0,parent.width-12);text:(section.width>=62?"BAR ":"")+section.modelData.bar;color:section.selected?"#dcf69b":"#a9b3b1"}
                    Caption {x:6;y:25;width:Math.max(0,parent.width-10);text:section.modelData.name;font.pixelSize:section.width<92?11:13;font.weight:Font.DemiBold}
                    Rectangle {anchors.bottom:parent.bottom;width:parent.width;height:2;color:section.selected?"#dcf69b":"#404c4c"}
                    TapHandler {onTapped:host.section(section.index,-1,false);onDoubleTapped:host.editSection(section.index,-1)}
                }
                Item {
                    anchors.fill:parent;anchors.topMargin:timeline.ruler;clip:true
                    Repeater {
                        model:section.modelData.cells
                        delegate:Rectangle {
                            id: entry
                            required property int index
                            required property var modelData
                            readonly property var part:timeline.parts[index]
                            readonly property bool chosen:section.selected && timeline.partId===part.id
                            y:index*timeline.lane-timeline.panY
                            width:Math.max(0,parent.width-1);height:timeline.lane-1
                            color:chosen?"#485c49":section.selected?"#28322c":timeline.partId===part.id?"#293437":(index%2?"#191f21":"#1d2426")
                            Rectangle {
                                x:2;y:4;width:Math.max(0,parent.width-4);height:parent.height-8;radius:3
                                visible:entry.modelData.on;color:Qt.tint("#263031",Qt.alpha(entry.part.colour,.44))
                                Rectangle {width:Math.min(3,parent.width);height:parent.height;color:entry.part.colour}
                            }
                            Code {
                                x:8;width:Math.max(0,parent.width-13);height:parent.height
                                font.pixelSize:entry.width>100?11:10
                                text:entry.width<44 ? (entry.modelData.label ? "ƒ" : "") : entry.modelData.label || ""
                                color:entry.modelData.on?"#f2f5ec":"#a6b0ae"
                            }
                            Rectangle {visible:entry.chosen; anchors.fill:parent; color:"transparent"; border.color:"#dcf69b"; border.width:2;radius:4}
                            Rectangle {visible:entry.modelData.override;x:parent.width-9;y:2;width:7;height:7;radius:2;color:"#ffd279"}
                            Rectangle {anchors.fill:parent;color:"transparent";border.width:entry.chosen?2:0;border.color:"#dcf69b"}
                            MouseArea {
                                anchors.fill:parent
                                onClicked:(event)=>host.section(section.index,entry.part.id,!!(event.modifiers&Qt.ShiftModifier))
                                onDoubleClicked:(event)=>{
                                    if(event.modifiers&Qt.ShiftModifier) host.section(section.index,entry.part.id,true)
                                    else host.editSection(section.index,entry.part.id)
                                }
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            visible:timeline.sections.length>0
            x:Math.max(-2,Math.min(timeline.limit*timeline.beatScale-2,timeline.clockBeat*timeline.beatScale)-timeline.panX)
            width:2;height:parent.height;color:"#ffb99b"
            Rectangle {x:-4;width:10;height:7;radius:2;color:parent.color}
        }
        Caption {visible:timeline.sections.length===0;anchors.centerIn:parent;text:"Choose Add Section… to arrange this grid.";font.pixelSize:15;color:"#bac4bf"}
    }
    WheelHandler {
        target:null;acceptedDevices:PointerDevice.Mouse|PointerDevice.TouchPad
        onWheel:(e)=>{
            let d=e.pixelDelta, x=d.x||e.angleDelta.x/3, y=d.y||e.angleDelta.y/3
            if(e.modifiers&Qt.ControlModifier) host.zoomSong(Math.exp(y*.0045),point.position.x)
            else if(e.modifiers&Qt.ShiftModifier) host.pan(-y-x,0)
            else host.pan(-x,-y)
            e.accepted=true
        }
    }
}
