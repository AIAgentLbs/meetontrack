import Foundation

/// MEETONTRACK-216. Call-window shapes and labels adapted from Yogurt (MIT).
/// Keep the parser independent of Accessibility so a changed app can be tested from a tree.
struct CallWindow {
    enum Service { case zoom, meet, teams }

    struct Node {
        let role: String
        let text: String
        let id: String
        let subrole: String
        let classes: [String]
        var children: [Node]

        init(_ role: String, _ text: String = "", id: String = "", subrole: String = "",
             classes: [String] = [], children: [Node] = []) {
            self.role = role
            self.text = text.precomposedStringWithCompatibilityMapping.trimmingCharacters(in: .whitespacesAndNewlines)
            self.id = id
            self.subrole = subrole
            self.classes = classes
            self.children = children
        }

        func contains(_ test: (Node) -> Bool) -> Bool {
            test(self) || children.contains { $0.contains(test) }
        }

        var firstLabel: String? {
            if role == "AXStaticText", !text.isEmpty { return text }
            for child in children {
                if let label = child.firstLabel { return label }
            }
            return nil
        }

        var callControl: Bool {
            if id == "hangup-button" { return true }
            guard ["AXButton", "AXMenuItem", "AXCheckBox"].contains(role) else { return false }
            let label = text.prefix { $0 != "(" }.trimmingCharacters(in: .whitespaces).lowercased()
            return ["leave", "leave call", "hang up", "end call", "mute mic", "unmute mic",
                    "close participants pane"].contains(label)
        }
    }

    private(set) var participants: [String] = []
    private(set) var speaking: [String] = []
    private(set) var unnamedCount = 0
    private(set) var unnamedSpeaking = false
    private(set) var me: String?
    private(set) var byMute = false

    private mutating func add(_ name: String, talking: Bool = false, mine: Bool = false, listed: Bool = true) {
        guard Self.valid(name) else {
            if listed { unnamedCount += 1 }
            if talking { unnamedSpeaking = true }
            return
        }
        if listed, !participants.contains(where: { $0.caseInsensitiveCompare(name) == .orderedSame }) {
            participants.append(name)
        }
        if talking, !speaking.contains(where: { $0.caseInsensitiveCompare(name) == .orderedSame }) {
            speaking.append(name)
        }
        if mine { me = name }
    }

    private static func valid(_ name: String) -> Bool {
        guard (2...60).contains(name.count), name.contains(where: \.isLetter),
              !name.contains(where: { $0.isNewline || $0.isNumber || "?!:;…/<>[]".contains($0) }),
              name.rangeOfCharacter(from: .controlCharacters) == nil else { return false }
        let words = name.split(whereSeparator: \.isWhitespace)
        return words.count <= 6 && !words.contains { $0.hasSuffix(".") && $0.count > 3 }
    }

    static func parse(_ service: Service, _ root: Node, bound: Bool = false) -> CallWindow {
        var result = CallWindow()
        switch service {
        case .zoom: result.zoom(root)
        case .meet:
            let title = root.role == "AXWindow" ? root.text : ""
            if !title.isEmpty && !title.matches(#"\bMeet\b"#) { break }
            let skip = title.replacingOccurrences(of: #"\s+[-–—]\s+"#, with: " - ", options: .regularExpression)
                .components(separatedBy: " - ").map { $0.lowercased() }
            result.meet(root, skip: skip)
            // A title and name alone can be a team page. Controls can hide after binding.
            if !bound, result.speaking.isEmpty, !result.unnamedSpeaking, !root.contains({ $0.callControl }) {
                return CallWindow()
            }
        case .teams:
            let inCall = root.contains { $0.callControl }
            var muted: [String: Bool]? = [:]
            result.teams(root, inCall: inCall, muted: &muted)
            guard result.unnamedCount == 0 else { break }
            let others = result.participants.filter { $0 != result.me }
            if inCall, result.speaking.isEmpty, root.contains({
                ["hold-button", "transfer-button", "consultative-transfer-button"].contains($0.id)
            }) {
                let title = root.text.components(separatedBy: " | Microsoft Teams")
                if title.count == 2, !title[0].matches(#"[+@|]"#), others.isEmpty || others.contains(title[0]) {
                    result.add(title[0], talking: true)
                } else if title.count == 1, others.count == 1 {
                    result.add(others[0], talking: true)
                }
            } else if inCall, result.speaking.isEmpty, let muted, others.count >= 2,
                      others.allSatisfy({ muted[$0] != nil }) {
                let open = others.filter { muted[$0] == false }
                if open.count == 1 {
                    result.speaking = open
                    result.byMute = true
                }
            }
        }
        return result
    }

    // Audio on/off, active speaker, floating label, roster and self tag.
    private static let zoomWords = [
        ["computer audio unmuted", "computer audio muted", "active speaker", "talking", "participants list", "me"],
        ["bei computeraudio stummschaltung deaktiviert", "bei computeraudio stummschaltung aktiviert", "aktiver sprecher", "sprechen", "teilnehmerliste", "ich"],
        ["audio de la computadora no silenciado", "audio de la computadora silenciado", "orador activo", "hablando", "lista de participantes", "yo"],
        ["son de l'ordinateur rétabli", "ordinateur mis en sourdine", "intervenant actif", "la parole est à", "liste des participants", "moi"],
        ["audio computer attivato", "audio computer disattivato", "oratore attivo", "conversazione in corso", "elenco dei partecipanti", "io"],
        ["áudio do computador ativado", "áudio do computador desativado", "orador ativo", "falando", "lista de participantes", "eu"],
        ["computeraudio ingeschakeld", "computeraudio gedempt", "actieve spreker", "aan het spreken", "deelnemerslijst", "ik"],
        ["datorljudet aktiverades", "datorljudet inaktiverades", "aktiv talare", "talar", "deltagarlista", "jag"],
        ["ミュート解除されたコンピュータ オーディオ", "ミュートされたコンピュータ オーディオ", "アクティブ スピーカー", "発言中", "参加者リスト", "自分"],
        ["电脑音频开启", "电脑音频静音", "当前演讲者", "正在发言", "参会者列表", "我"],
    ]

    private mutating func zoom(_ node: Node, roster: Bool = false) {
        guard !node.id.matches("caption|transcript"),
              !node.text.matches(#"^(?:(?:closed|live|full) )?(?:captions?|transcript(?:ion)?)$"#) else { return }
        if node.role == "AXTabGroup" {
            var fields = node.text.fields
            var tile = false, active = false
            while fields.count > 1, let last = fields.last?.lowercased() {
                if Self.zoomWords.contains(where: { $0[2] == last }) { active = true; tile = true }
                else if Self.zoomWords.contains(where: { $0[0] == last || $0[1] == last }) { tile = true }
                else if !last.matches(#"^(video (on|off)|no audio|telephone.*|screen sharing.*|pinned|spotlighted)$"#) { break }
                fields.removeLast()
            }
            if tile { zoomPerson(fields.joined(separator: ", "), talking: active) }
        } else if node.role == "AXStaticText", let colon = node.text.firstIndex(of: ":") {
            let prefix = node.text[..<colon].trimmingCharacters(in: .whitespaces).lowercased()
            if Self.zoomWords.contains(where: { $0[3] == prefix }) {
                zoomPerson(String(node.text[node.text.index(after: colon)...]), talking: true, listed: false)
            }
        } else if roster, node.role == "AXRow", let label = node.firstLabel {
            zoomPerson(label)
        }
        let list = node.role == "AXOutline" && Self.zoomWords.contains { $0[4] == node.text.lowercased() }
        for child in node.children { zoom(child, roster: roster || list) }
    }

    private mutating func zoomPerson(_ label: String, talking: Bool = false, listed: Bool = true) {
        var name = label.trimmingCharacters(in: .whitespaces)
        var mine = false
        while name.hasSuffix(")"), let start = name.lastIndex(of: "(") {
            let tags = String(name[name.index(after: start)...].dropLast()).lowercased().fields
            let selfTags = Self.zoomWords.map { $0[5] }
            guard tags.allSatisfy({ selfTags.contains($0) ||
                ["host", "co-host", "guest", "interpreter"].contains($0) || $0.hasPrefix("participant id:") }) else { break }
            mine = mine || tags.contains(where: selfTags.contains)
            name = name[..<start].trimmingCharacters(in: .whitespaces)
        }
        if !name.lowercased().hasPrefix("participants (") {
            add(name, talking: talking, mine: mine, listed: listed)
        }
    }

    // Meet puts the name seven levels below its tile. Only a tile with one distinct
    // name can own the moving class. Chat messages and toasts can look like names.
    private static let meetWords: Set<String> = [
        "meet", "reframe", "captions", "chat", "people", "activities", "host controls",
        "present", "raise hand", "reactions", "recaptcha", "upgrade", "am", "pm",
    ]
    private static let particles: Set<String> = [
        "de", "del", "della", "der", "den", "di", "da", "das", "do", "dos", "du", "la", "le",
        "van", "von", "ter", "ten", "y", "e", "bin", "binti", "al", "el", "ibn", "zu",
    ]

    private static func meetName(_ text: String) -> String? {
        let name = text.removing(#"\s*\((?:presenting|presentation|you)[^)]*\)$"#)
        guard !name.isEmpty, !meetWords.contains(name.lowercased()),
              !name.matches(#"^\d{1,2}:\d{2}$|^[a-z]{3}-[a-z]{4}-[a-z]{3}$|says in chat|⌘|\.\.|\s[-–—|]\s"#) else { return nil }
        let words = name.split(whereSeparator: \.isWhitespace)
        if words.count > 5 || (words.count > 1 && words.contains {
            $0.first?.isLowercase == true && !particles.contains(String($0))
        }) { return nil }
        return name
    }

    static func skipMeet(_ node: Node) -> Bool {
        let live = ["AXApplicationAlert", "AXApplicationStatus", "AXApplicationLog",
                    "AXApplicationTimer", "AXApplicationMarquee", "AXToolbar", "AXMenuBar"]
        return live.contains(node.subrole) || live.contains(node.role) ||
            (node.role != "AXWindow" && node.role != "AXWebArea" && node.text.matches(#"\b(chat|messages?)\b"#))
    }

    private mutating func meet(_ node: Node, skip: [String]) {
        guard !Self.skipMeet(node) else { return }
        var names = Set<String>(), mine = false
        func collect(_ item: Node, depth: Int) {
            if depth == 7 {
                if item.role == "AXStaticText", let name = Self.meetName(item.text), !skip.contains(name.lowercased()) {
                    names.insert(name)
                    if item.text.lowercased().hasSuffix("(you)") || name.lowercased() == "you" { mine = true }
                }
            } else {
                for child in item.children where !Self.skipMeet(child) { collect(child, depth: depth + 1) }
            }
        }
        collect(node, depth: 0)
        if names.count == 1, let name = names.first {
            add(name, talking: node.contains { $0.classes.contains("v5h6Xc") }, mine: mine)
        }
        for child in node.children { meet(child, skip: skip) }
    }

    private mutating func teams(_ node: Node, inCall: Bool, muted: inout [String: Bool]?, roster: Bool = false) {
        guard node.id != "fluent-default-layer-host", node.role != "AXToolbar", node.role != "AXMenuBar",
              !node.text.matches(#"^(?:meeting )?(?:chat|messages?)$"#) else { return }
        let list = ["AXOutline", "AXTable", "AXList"].contains(node.role) &&
            node.text.matches(#"^(?:meeting )?(participants|attendees|people|in (this|the) meeting|teilnehmer|personen)\b"#)
        let text = node.text
        if roster && node.role == "AXRow" {
            var fields = text.fields
            if let state = fields.firstIndex(where: { $0.matches(
                #"^(?:muted|unmuted|mic(?:rophone)? (?:on|off)|(?:video|camera) (?:is )?(?:on|off)|(?:nicht )?stummgeschaltet|stummschaltung aufgehoben)$"#) }) {
                fields = Array(fields.prefix(state))
                while fields.count > 1, fields.last?.matches(
                    #"^(?:organizer|presenter|guest|external|co-?organizer|attendee|host|co-?host|interpreter|organisator|referent|gast)$"#) == true {
                    fields.removeLast()
                }
                teamsPerson(fields.joined(separator: ", "), talking: text.matches(#",\s*(speaking|talking|spricht)\b"#))
            } else if text.matches(#"\((you|me|ich|sie|du)\)$"#) { teamsPerson(text) }
        } else if node.id.hasPrefix("calling-roster-item-") {
            _ = node.contains { item in
                guard item.id.hasPrefix("roster-avatar-img-") else { return false }
                let name = item.text.isEmpty ? (item.firstLabel ?? "") : item.text
                guard text == name || text.hasPrefix(name + ",") else { return false }
                teamsPerson(name)
                return true
            }
        } else if node.role == "AXMenuItem", inCall {
            var fields = text.fields
            let mine = fields.first?.lowercased() == "myself video"
            if mine { fields.removeFirst() }
            while fields.first?.matches(#"\b(network|connection|indicator|netzwerk|verbindung)\b|^(raised hand|hand raised|pinned|spotlighted)$"#) == true {
                fields.removeFirst()
            }
            if let first = fields.first {
                let hint = fields.count >= 3 && fields.last?.matches(
                    #"^(context menu is available|has context menu|kontextmenü ist verfügbar)$"#) == true
                let label = node.firstLabel
                let own = label?.matches(#"^\((you|me|ich|sie|du)\)$"#) == true ||
                    (label?.hasPrefix(first + ", ") == true && label?.matches(#", (you|me|ich|sie|du)$"#) == true)
                if hint || own || label == first || label == text {
                    let marked = node.children.last?.classes.contains("vdi-frame-occlusion") == true
                    teamsPerson(first, talking: marked || text.matches(#",\s*(speaking|talking|spricht)\b"#), mine: mine || own)
                    if fields.dropFirst().contains(where: { $0.matches(#"^(muted|stummgeschaltet|mic(?:rophone)? (?:is )?off)$"#) }) {
                        muted?[first] = true
                    } else if fields.dropFirst().contains(where: { $0.matches(#"^(unmuted|nicht stummgeschaltet|stummschaltung aufgehoben|mic(?:rophone)? (?:is )?on)$"#) }) {
                        muted?[first] = false
                    }
                } else if fields.count >= 3 {
                    muted = nil // An unreadable tile might be a second open microphone.
                }
            }
        } else if !text.isEmpty && node.role != "AXWindow" && node.role != "AXWebArea" {
            let name = text.removing(#"^(active speaker|now speaking|speaking now|aktive[rs]? sprecher(?:in)?)[:,]?\s+"#)
                .removing(#"(?:,\s*|\s+is\s+)(?:speaking|talking|spricht(?: gerade)?)(?:,.*)?$"#)
            if name != text { teamsPerson(name, talking: true, listed: false) }
        }
        for child in node.children { teams(child, inCall: inCall, muted: &muted, roster: roster || list) }
    }

    private mutating func teamsPerson(_ raw: String, talking: Bool = false, mine: Bool = false, listed: Bool = true) {
        let name = raw.removing(#"\s*\((you|me|ich|sie|du|organizer|presenter|guest|external)\)$"#)
        guard !name.matches(#"^(you|me|sie|du|ich)\b"#) else { return }
        add(name, talking: talking, mine: mine || raw.matches(#"\((you|me|ich|sie|du)\)$"#), listed: listed)
    }
}

private extension String {
    var fields: [String] {
        split { $0 == "," || $0 == "、" }.map { $0.trimmingCharacters(in: .whitespaces) }
    }

    func matches(_ pattern: String) -> Bool {
        !isEmpty && range(of: pattern, options: [.regularExpression, .caseInsensitive]) != nil
    }

    func removing(_ pattern: String) -> String {
        replacingOccurrences(of: pattern, with: "", options: [.regularExpression, .caseInsensitive])
    }
}
