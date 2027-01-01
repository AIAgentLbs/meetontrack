import Testing
@testable import meetingcopilot

struct CallWindowTests {
    typealias Node = CallWindow.Node

    @Test func zoomTilesAndRoster() {
        let window = Node("AXWindow", children: [
            Node("AXTabGroup", "Linn Vale, Computer audio unmuted, Video on"),
            Node("AXTabGroup", "Rye, Una (Host), Computer audio unmuted, Video off, Active speaker"),
            Node("AXTabGroup", "Ira Moss, Computer audio muted"),
            Node("AXTabGroup", "Share screen, Alt+S"),
            Node("AXOutline", "Participants list", children: [
                Node("AXRow", children: [Node("AXCell", children: [Node("AXStaticText", "Linn Vale (Host, me)")])]),
                Node("AXRow", children: [Node("AXStaticText", "Ira Moss (Co-host)")]),
            ]),
        ])
        let result = CallWindow.parse(.zoom, window)
        #expect(result.participants == ["Linn Vale", "Rye, Una", "Ira Moss"])
        #expect(result.me == "Linn Vale")
        #expect(result.speaking == ["Rye, Una"])
    }

    @Test func zoomFloatingAndCaptions() {
        let result = CallWindow.parse(.zoom, Node("AXWindow", children: [
            Node("AXStaticText", "正在发言：林雨"),
            Node("AXStaticText", "Talking: Ready?"),
            Node("AXGroup", id: "captions", children: [Node("AXStaticText", "Talking: First Draft")]),
            Node("AXGroup", "Live Transcript", children: [Node("AXStaticText", "Talking: More Words")]),
            Node("AXStaticText", "Talking points"),
        ]))
        #expect(result.speaking == ["林雨"])
        #expect(result.participants.isEmpty)
        let other = CallWindow.parse(.zoom, Node("AXTabGroup", "Ira Moss, Audio de la computadora no silenciado, Orador activo"))
        #expect(other.speaking == ["Ira Moss"])
    }

    private func tile(_ label: String, mark: String = "") -> Node {
        var node = Node("AXStaticText", label)
        for _ in 0..<6 { node = Node("AXGroup", children: [node]) }
        return Node("AXGroup", classes: [mark], children: [node])
    }

    @Test func meetNeedsCallEvidenceOnlyToBind() {
        let page = Node("AXWindow", "Meet Our Team", children: [tile("Ira Moss")])
        #expect(CallWindow.parse(.meet, page).participants.isEmpty)
        var call = Node("AXWindow", "Meet - abc-defg-hij", children: [tile("Ira Moss")])
        #expect(CallWindow.parse(.meet, call, bound: true).participants == ["Ira Moss"])
        call.children.append(Node("AXButton", "Leave call"))
        #expect(CallWindow.parse(.meet, call).participants == ["Ira Moss"])
        call.children = [tile("Ira Moss", mark: "v5h6Xc")]
        #expect(CallWindow.parse(.meet, call).speaking == ["Ira Moss"])
    }

    @Test func meetTiles() {
        let tree = Node("AXWebArea", "Meet - Team Chat", children: [
            tile("Ira Moss (You)"), tile("Яна Ветрова (Presenting)", mark: "v5h6Xc"),
            tile("Lea van Holt", mark: "changed"), tile("abc-defg-hij"), tile("10:42"), tile("Upgrade"),
            tile("Your camera is on."), tile("Team Chat"), tile("Plan - Google Docs"),
            Node("AXGroup", "Messages", children: [tile("Secret", mark: "v5h6Xc")]),
            Node("AXGroup", subrole: "AXApplicationStatus", children: [tile("Toast")]),
        ])
        let result = CallWindow.parse(.meet, Node("AXWindow", "Meet - Team Chat", children: [tree]))
        #expect(result.participants == ["Ira Moss", "Яна Ветрова", "Lea van Holt"])
        #expect(result.me == "Ira Moss")
        #expect(result.speaking == ["Яна Ветрова"])
        #expect(CallWindow.parse(.meet, Node("AXWindow", "Inbox", children: [tree])).participants.isEmpty)
    }

    @Test func meetKeepsUnusableTileInTheRoster() {
        let window = CallWindow.parse(.meet, Node("AXWebArea", children: [
            tile("Uma Pine (You)"), tile("Ira Moss"), tile("Rye 2", mark: "v5h6Xc"),
        ]))
        var timeline = CallSpeakers()
        timeline.record(window, at: 750)
        #expect(timeline.turns.isEmpty)
    }

    @Test func meetSkipsLargeChatBeforeReadingTiles() throws {
        let chat = Node("AXGroup", "In-call messages", children: Array(
            repeating: Node("AXStaticText", "Chat text"), count: CallWindowReader.nodeLimit))
        let page = Node("AXWebArea", "Meet - Team Chat", children: [
            chat, tile("Uma Pine (You)"), tile("Ira Moss", mark: "v5h6Xc"),
        ])
        var remaining = CallWindowReader.nodeLimit
        let tree = try CallWindowReader.tree(page, service: .meet, remaining: &remaining) { item in
            var header = item
            header.children = []
            return (header, item.children)
        }
        #expect(tree.children[0].children.isEmpty)
        #expect(CallWindow.parse(.meet, tree).speaking == ["Ira Moss"])
    }

    @Test func teamsRosterAndTalkingLabels() {
        let tree = Node("AXWindow", children: [
            Node("AXOutline", "Attendees", children: [
                Node("AXRow", "Ira Moss (You)"), Node("AXRow", "Rye, Una, Organizer, Unmuted"),
                Node("AXRow", "Linn Vale, muted"),
            ]),
            Node("AXGroup", "Rye, Una is speaking"),
            Node("AXStaticText", "You are speaking"),
            Node("AXList", "Chat", children: [Node("AXRow", "Eve Bell, Organizer, Unmuted")]),
        ])
        let result = CallWindow.parse(.teams, tree)
        #expect(result.participants == ["Ira Moss", "Rye, Una", "Linn Vale"])
        #expect(result.speaking == ["Rye, Una"])
        #expect(result.me == "Ira Moss")
    }

    @Test func teamsStage() {
        let ring = Node("AXGroup", classes: ["vdi-frame-occlusion"])
        let tile = Node("AXMenuItem", "Uma Pine, Video is on, Context menu is available",
                        children: [Node("AXStaticText", "Uma Pine"), ring])
        let stage = Node("AXWindow", children: [
            Node("AXToolbar", children: [Node("AXButton", id: "hangup-button")]),
            Node("AXMenuItem", "Myself video, Poor network connection indicator, Linn Vale, Unmuted, Has context menu"),
            tile, Node("AXMenuItem", "Ira Moss, muted, Has context menu", children: [ring, Node("AXStaticText", "Ira Moss")]),
            Node("AXGroup", id: "fluent-default-layer-host", children: [Node("AXMenuItem", "Noise, muted, Has context menu")]),
        ])
        let result = CallWindow.parse(.teams, stage)
        #expect(result.me == "Linn Vale")
        #expect(result.participants == ["Linn Vale", "Uma Pine", "Ira Moss"])
        #expect(result.speaking == ["Uma Pine"])
        #expect(CallWindow.parse(.teams, tile).participants.isEmpty)
    }

    @Test func teamsDirectCall() {
        let buttons = [Node("AXButton", "Leave"), Node("AXButton", id: "hold-button")]
        let window = Node("AXWindow", "Ira Moss | Microsoft Teams", children: buttons)
        #expect(CallWindow.parse(.teams, window).speaking == ["Ira Moss"])
        let conflict = Node("AXWindow", window.text, children: buttons + [
            Node("AXMenuItem", "Uma Pine", children: [Node("AXStaticText", "Uma Pine")]),
        ])
        #expect(CallWindow.parse(.teams, conflict).speaking.isEmpty)
    }
}
